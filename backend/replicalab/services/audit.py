"""Hash-chained audit trail and state transitions."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from replicalab.core.enums import EXPERIMENT_TRANSITIONS, PAPER_TRANSITIONS
from replicalab.core.errors import Conflict
from replicalab.core.observability import trace_id
from replicalab.db.models import AuditEvent, Experiment, Paper, Project, StateTransition, User

GENESIS = "0" * 64


def canonical(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False)


def digest_of(data: Any) -> str:
    return hashlib.sha256(canonical(data).encode()).hexdigest()


def _event_digest(event: AuditEvent) -> str:
    return digest_of(
        {
            "project": event.project_id,
            "sequence": event.sequence,
            "at": event.created_at.astimezone(UTC).isoformat(),
            "actor": [event.actor_id, event.actor_name],
            "action": event.action,
            "subject": [event.subject_type, event.subject_id],
            "summary": event.summary,
            "data": event.data,
            "previous": event.previous_digest,
        }
    )


def record(
    db: Session,
    project_id: str,
    action: str,
    summary: str,
    *,
    actor: User | str = "system",
    subject: tuple[str, str] = ("", ""),
    data: dict[str, Any] | None = None,
) -> AuditEvent:
    # The project row lock serialises writers, so the chain cannot fork on PostgreSQL.
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    db.flush()
    db.execute(update(Project).where(Project.id == project_id).values(updated_at=datetime.now(UTC)))
    last = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.project_id == project_id)
        .order_by(AuditEvent.sequence.desc())
        .limit(1)
    ).first()
    is_user = isinstance(actor, User)
    event = AuditEvent(
        project_id=project_id,
        created_at=datetime.now(UTC),
        sequence=(last.sequence + 1) if last else 1,
        actor_id=actor.id if isinstance(actor, User) else str(actor),
        actor_name=actor.name if isinstance(actor, User) else str(actor),
        action=action,
        subject_type=subject[0],
        subject_id=subject[1],
        summary=summary,
        # A JSON round trip makes the hashed value identical to the stored one.
        data=json.loads(canonical(data or {})),
        trace_id=trace_id.get(),
        previous_digest=last.digest if last else GENESIS,
    )
    assert is_user or event.actor_id
    event.digest = _event_digest(event)
    db.add(event)
    db.flush()
    return event


def verify_chain(db: Session, project_id: str) -> dict[str, Any]:
    previous, count = GENESIS, 0
    rows = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.project_id == project_id)
        .order_by(AuditEvent.sequence)
        .execution_options(yield_per=500)
    )
    for event in rows:
        count += 1
        if (
            event.sequence != count
            or event.previous_digest != previous
            or _event_digest(event) != event.digest
        ):
            return {"intact": False, "events": count, "broken_at": event.sequence}
        previous = event.digest
    return {"intact": True, "events": count, "broken_at": None}


def next_number(db: Session, column: Any, *where: Any) -> int:
    return int(db.scalar(select(func.coalesce(func.max(column), 0)).where(*where)) or 0) + 1


def transition(
    db: Session, entity: Experiment | Paper, to: str, *, reason: str = "", actor: str = "system"
) -> None:
    """Move an entity along its state machine, or raise Conflict."""
    kind = "experiment" if isinstance(entity, Experiment) else "paper"
    table = EXPERIMENT_TRANSITIONS if kind == "experiment" else PAPER_TRANSITIONS
    if to not in table.get(entity.state, set()):
        raise Conflict(
            f"This {kind} is {entity.state} and cannot become {to}.", code="invalid_transition"
        )
    db.add(
        StateTransition(
            entity_type=kind,
            entity_id=entity.id,
            from_state=entity.state,
            to_state=str(to),
            reason=reason,
            actor=actor,
        )
    )
    entity.state = str(to)
    if isinstance(entity, Experiment):
        entity.state_reason = reason
    db.flush()
