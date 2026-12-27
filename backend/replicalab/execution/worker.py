"""Background worker: leases jobs, runs them and renews the lease while they run."""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from sqlalchemy import func, select

from replicalab.agents import runtime, team
from replicalab.core.config import get_settings
from replicalab.core.enums import JobState
from replicalab.core.errors import AppError, Unavailable
from replicalab.core.observability import metrics, trace_id
from replicalab.core.storage import Storage
from replicalab.db.models import Experiment, Job, Methodology, Paper, ResearchClaim, Worker, utcnow
from replicalab.db.session import session_scope
from replicalab.execution import executor
from replicalab.execution.sandbox import Sandbox, make_sandbox
from replicalab.services import artifacts, jobs, papers, verification

log = logging.getLogger("replicalab.worker")


class WorkerProcess:
    def __init__(
        self, name: str = "", queues: list[str] | None = None, sandbox: Sandbox | None = None
    ) -> None:
        self.settings = get_settings()
        self.name = name or f"{socket.gethostname()}-{os.getpid()}"
        self.queues = queues or [jobs.PROCESSING, jobs.EXECUTION]
        self.sandbox = sandbox or make_sandbox(self.name)
        # A worker that only reads papers needs no Docker and gets no access to it.
        self.runs_experiments = jobs.EXECUTION in self.queues
        self.stopping = threading.Event()
        self._told_to_stop = False
        self._active: dict[str, dict[str, Any]] = {}
        self._lost: set[str] = set()
        self._lock = threading.Lock()

    # --- Registration and health ---

    def _capacity(self) -> dict[str, Any]:
        return {"cpus": self.settings.worker_cpu, "memory_mb": self.settings.worker_memory_mb,
                "gpus": 0, "slots": self.settings.worker_concurrency, "queues": self.queues}  # fmt: skip

    def _free(self) -> dict[str, Any]:
        with self._lock:
            used = list(self._active.values())
        total = self._capacity()
        return {
            k: total[k] - sum(float(n.get(k, 0)) for n in used)
            for k in ("cpus", "memory_mb", "gpus")
        }

    def register(self, state: str = "ONLINE") -> None:
        ready, problem = (
            self.sandbox.probe(self.settings.runner_image)
            if state == "ONLINE" and self.runs_experiments
            else (False, "")
        )
        torch_ready = ready and self.sandbox.probe(self.settings.torch_runner_image)[0]
        with session_scope() as db:
            row = db.scalar(select(Worker).where(Worker.name == self.name)) or Worker(
                name=self.name
            )
            row.state, row.capacity, row.heartbeat_at = state, self._capacity(), utcnow()
            row.sandbox = {"isolation": self.sandbox.isolation, "ready": ready, "error": problem,
                           "pytorch": torch_ready}  # fmt: skip
            row.current_jobs = len(self._active)
            db.add(row)

    def _heartbeat(self) -> None:
        with self._lock:
            active = list(self._active)
        with session_scope() as db:
            row = db.scalar(select(Worker).where(Worker.name == self.name))
            if row:
                row.heartbeat_at, row.current_jobs = utcnow(), len(active)
            for job_id in active:
                if not jobs.renew(db, job_id, self.name, self.settings.lease_seconds):
                    with self._lock:
                        self._lost.add(job_id)

    def _heartbeat_loop(self) -> None:
        interval = min(5.0, self.settings.lease_seconds / 3)
        while not self.stopping.wait(interval):
            try:
                self._heartbeat()
            except Exception:
                log.exception("heartbeat failed")

    # --- Jobs ---

    def lease(self) -> Job | None:
        with session_scope() as db:
            lost = jobs.give_up(db, self.queues)
        for dead in lost:
            # Without this the experiment or paper would look busy for ever.
            log.error("job given up", extra={"fields": {"job": dead.id, "kind": dead.kind}})
            self._report_failure(dead, AppError(dead.error))
        with session_scope() as db:
            job = jobs.lease(db, self.name, self.queues, self.settings.lease_seconds, self._free())
            if job:
                with self._lock:
                    self._active[job.id] = job.needs
            return job

    def still_ours(self, job_id: str) -> bool:
        with self._lock:
            return job_id not in self._lost

    def handle(self, job: Job) -> None:
        token = trace_id.set(job.trace_id or job.id)
        started, state, error = time.monotonic(), JobState.DONE, ""
        try:
            self._dispatch(job)
        except Unavailable as exc:
            state, error = JobState.FAILED, exc.message
        except Exception as exc:
            log.exception("job failed", extra={"fields": {"job": job.id, "kind": job.kind}})
            state, error = JobState.FAILED, f"{type(exc).__name__}: {exc}"
            self._report_failure(job, exc)
        finally:
            with self._lock:
                self._active.pop(job.id, None)
                ours = job.id not in self._lost
                self._lost.discard(job.id)
            if ours:
                with session_scope() as db:
                    row = db.get(Job, job.id)
                    if row and row.worker_id == self.name:
                        jobs.finish(db, row, state, error)
            metrics.observe("replicalab_job_seconds", time.monotonic() - started)
            metrics.count("replicalab_jobs_total", kind=job.kind, state=state)
            log.info(
                "job finished", extra={"fields": {"job": job.id, "kind": job.kind, "state": state}}
            )
            trace_id.reset(token)

    def _report_failure(self, job: Job, exc: Exception) -> None:
        message = (
            exc.message if isinstance(exc, AppError) else "An internal error stopped this step."
        )
        try:
            if job.kind == "experiment.run":
                executor.fail(job.subject_id, message)
            elif job.kind == "paper.ingest":
                with session_scope() as db:
                    paper = db.get(Paper, job.subject_id)
                    if paper and paper.state not in {"REVIEW_REQUIRED", "COMPLETED", "FAILED"}:
                        papers.fail(db, job.subject_id, message)
        except AppError:
            log.warning("could not record the failure", extra={"fields": {"job": job.id}})

    def _dispatch(self, job: Job) -> None:
        table: dict[str, Callable[[Job], None]] = {
            "paper.ingest": self._ingest, "experiment.run": self._experiment, "experiment.verify": self._verify,
        }  # fmt: skip
        table[job.kind](job)

    def _ingest(self, job: Job) -> None:
        with session_scope() as db:
            paper = db.get(Paper, job.subject_id)
            if paper is None:
                return

            def extract(paper_id: str) -> dict[str, Any]:
                papers.ingest(db, paper_id)
                p = db.get(Paper, paper_id)
                assert p is not None
                db.refresh(p)
                if p.state == "FAILED":
                    raise AppError(p.error, code="ingestion_failed")
                m = papers.latest(db, p.project_id)
                assert m is not None
                states = [f.state for f in m.fields]
                return {
                    "methodology_id": m.id, "fields_missing": states.count("MISSING"),
                    "fields_found": sum(s in {"EXTRACTED", "INFERRED"} for s in states),
                    "fields_unclear": sum(s in {"AMBIGUOUS", "CONFLICTING"} for s in states),
                    "published_results": len(m.results), "warnings": p.warnings,
                    "claims": db.scalar(select(func.count(ResearchClaim.id)).where(ResearchClaim.paper_id == p.id)) or 0,
                }  # fmt: skip

            mode = "assisted" if get_settings().llm_configured else "deterministic"
            try:
                spec = runtime.execute(
                    db, team.RESEARCH_ANALYST, team.PaperTask(paper_id=paper.id),
                    project_id=paper.project_id, subject_id=paper.id, tools={"extract_paper": extract}, mode=mode,
                )  # fmt: skip
            except AppError as exc:
                if exc.code == "ingestion_failed":
                    return  # Already stored on the paper, where the user sees it.
                raise
            m = db.get(Methodology, spec.methodology_id)
            assert m is not None
            verification.audit_methodology(db, m)
            artifacts.refresh_comparisons(db, paper.project_id)

    def _experiment(self, job: Job) -> None:
        def run(experiment_id: str) -> dict[str, Any]:
            executor.execute(
                experiment_id, self.sandbox, self.name, lambda: self.still_ours(job.id)
            )
            with session_scope() as inner:
                exp = inner.get(Experiment, experiment_id)
                assert exp is not None
                states = [r.state for r in exp.runs]
                return {"state": exp.state, "reason": exp.state_reason, "runs_completed": states.count("COMPLETED"),
                        "runs_failed": sum(s in {"FAILED", "TIMED_OUT"} for s in states)}  # fmt: skip

        with session_scope() as db:
            runtime.execute(
                db, team.EXECUTION_CONTROLLER, team.ExecutionTask(experiment_id=job.subject_id),
                project_id=job.project_id, subject_id=job.subject_id, tools={"run_approved_experiment": run},
            )  # fmt: skip
        if not self.still_ours(job.id):
            return
        with session_scope() as db:
            exp = db.get(Experiment, job.subject_id)
            if exp and exp.state in {"COMPLETED", "FAILED", "TIMED_OUT"}:
                jobs.enqueue(db, queue=jobs.PROCESSING, kind="experiment.verify", subject_id=exp.id,
                             project_id=exp.project_id, dedupe_key=f"verify:{exp.id}")  # fmt: skip

    def _verify(self, job: Job) -> None:
        with session_scope() as db:
            verification.verify_and_audit(db, job.subject_id)

    # --- Loops ---

    def run_until_idle(self, limit: int = 100) -> int:
        """Process queued jobs in this thread. Used by tests and by the demo command."""
        self.register()
        beat = threading.Thread(target=self._heartbeat_loop, daemon=True)
        beat.start()
        done = 0
        try:
            while done < limit and (job := self.lease()):
                self.handle(job)
                done += 1
        finally:
            self.stopping.set()
            beat.join(timeout=5)
            self.stopping.clear()
            self.register("OFFLINE")
        return done

    def run_forever(self) -> None:
        # The handler only sets a flag. Event.set() takes a lock, and a second signal that arrives
        # while the first one holds it would block this thread for ever.
        def stop(*_: object) -> None:
            self._told_to_stop = True

        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, stop)
        if self.runs_experiments:
            self.sandbox.cleanup(self.name)
        self.register()
        sweep_uploads()
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        log.info("worker started", extra={"fields": {"worker": self.name, "queues": self.queues}})
        pool = ThreadPoolExecutor(self.settings.worker_concurrency)
        futures: set[Future[None]] = set()
        next_probe = time.monotonic() + 30
        while not (self._told_to_stop or self.stopping.is_set()):
            futures = {f for f in futures if not f.done()}
            if time.monotonic() > next_probe:
                self.register()
                next_probe = time.monotonic() + 30
            job = self.lease() if len(futures) < self.settings.worker_concurrency else None
            if job:
                futures.add(pool.submit(self.handle, job))
            else:
                self.stopping.wait(self.settings.worker_poll_seconds)
        # Finish what is running, and keep its lease alive meanwhile. Anything cut off here is
        # resumed after its lease expires.
        self.register("DRAINING")
        pool.shutdown(wait=True)
        self.stopping.set()
        self.register("OFFLINE")


def sweep_uploads(max_age: float = 3600) -> int:
    """Delete partial uploads left by interrupted requests."""
    root, removed = Storage().root, 0
    for path in root.glob(".upload-*") if root.exists() else []:
        if time.time() - path.stat().st_mtime > max_age:
            path.unlink(missing_ok=True)
            removed += 1
    return removed
