"""Durable job queue stored in the application database.

A job and the records it belongs to are written in one transaction, so a job can never
exist without its experiment or the other way round. Workers hold a lease that they renew;
a lease that expires means the worker died, and the job is offered again.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from replicalab.core.enums import JobState
from replicalab.core.observability import trace_id
from replicalab.db.models import Job, utcnow

PROCESSING, EXECUTION = "processing", "execution"


def enqueue(
    db: Session,
    *,
    queue: str,
    kind: str,
    subject_id: str,
    project_id: str,
    dedupe_key: str,
    payload: dict[str, Any] | None = None,
    priority: int = 0,
    needs: dict[str, Any] | None = None,
    max_attempts: int = 2,
) -> Job:
    """Add a job. Repeating the call with the same key returns the first job."""
    existing = db.scalar(select(Job).where(Job.dedupe_key == dedupe_key))
    if existing:
        return existing
    job = Job(
        queue=queue,
        kind=kind,
        subject_id=subject_id,
        project_id=project_id,
        dedupe_key=dedupe_key,
        payload=payload or {},
        priority=priority,
        needs=needs or {},
        max_attempts=max_attempts,
        trace_id=trace_id.get(),
    )
    db.add(job)
    db.flush()
    return job


def lease(
    db: Session, worker: str, queues: list[str], seconds: int, capacity: dict[str, Any]
) -> Job | None:
    """Claim the next job this worker has room for."""
    now = utcnow()
    available = or_(
        Job.state == JobState.QUEUED,
        and_(Job.state == JobState.LEASED, Job.lease_until < now),
    )
    candidates = db.scalars(
        select(Job)
        .where(available, Job.queue.in_(queues), Job.not_before <= now)
        .order_by(Job.priority.desc(), Job.created_at)
        .limit(20)
        .with_for_update(skip_locked=True)
    ).all()
    for job in candidates:
        if any(float(v) > float(capacity.get(k, 0)) for k, v in job.needs.items()):
            continue
        if job.attempts >= job.max_attempts:
            job.state = JobState.FAILED
            job.error = job.error or "The worker stopped responding on every attempt."
            job.finished_at = now
            continue
        # The guarded UPDATE also makes the claim safe on SQLite, which has no row locks.
        claimed = db.execute(
            update(Job)
            .where(Job.id == job.id, Job.state == job.state, Job.attempts == job.attempts)
            .values(
                state=JobState.LEASED,
                attempts=Job.attempts + 1,
                worker_id=worker,
                lease_until=now + timedelta(seconds=seconds),
            )
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount == 1:  # type: ignore[attr-defined]
            db.refresh(job)
            return job
    return None


def renew(db: Session, job_id: str, worker: str, seconds: int) -> bool:
    """Extend a lease. False means the job now belongs to someone else."""
    done = db.execute(
        update(Job)
        .where(Job.id == job_id, Job.worker_id == worker, Job.state == JobState.LEASED)
        .values(lease_until=utcnow() + timedelta(seconds=seconds))
    )
    return done.rowcount == 1  # type: ignore[attr-defined]


def finish(db: Session, job: Job, state: str, error: str = "") -> None:
    job.state, job.error = state, error[:4000]
    job.finished_at, job.lease_until = utcnow(), None


def retry_later(db: Session, job: Job, error: str, delay: int) -> None:
    job.state, job.error = JobState.QUEUED, error[:4000]
    job.lease_until, job.not_before = None, utcnow() + timedelta(seconds=delay)
