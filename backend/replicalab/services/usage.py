"""Usage records, quotas and model pricing."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from replicalab.core.config import get_settings
from replicalab.core.enums import ACTIVE_EXPERIMENT_STATES
from replicalab.core.errors import QuotaExceeded
from replicalab.db.models import (
    Experiment,
    Notification,
    Organization,
    OrganizationMember,
    Project,
    UsageRecord,
)


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_total(db: Session, column: Any, *where: Any) -> float:
    return float(
        db.scalar(
            select(func.coalesce(func.sum(column), 0)).where(
                UsageRecord.created_at >= month_start(), *where
            )
        )
        or 0
    )


def quota_status(db: Session, org: Organization) -> dict[str, Any]:
    mine = UsageRecord.organization_id == org.id
    tokens = UsageRecord.input_tokens + UsageRecord.output_tokens
    active = db.scalar(
        select(func.count(Experiment.id))
        .join(Project, Project.id == Experiment.project_id)
        .where(
            Project.organization_id == org.id,
            Experiment.state.in_([str(s) for s in ACTIVE_EXPERIMENT_STATES]),
        )
    )
    return {
        "cpu_seconds": {
            "used": round(month_total(db, UsageRecord.cpu_seconds, mine), 2),
            "limit": org.monthly_cpu_seconds,
        },
        "llm_tokens": {
            "used": int(month_total(db, tokens, mine)),
            "limit": org.monthly_llm_tokens,
        },
        "concurrent_experiments": {"used": active or 0, "limit": org.max_concurrent_runs},
    }


def check_execution_quota(
    db: Session, project: Project, user_id: str, estimated_cpu_seconds: float
) -> None:
    """Refuse a new experiment that would not fit. Running experiments are never stopped."""
    org = db.get(Organization, project.organization_id)
    assert org is not None
    status = quota_status(db, org)
    if status["concurrent_experiments"]["used"] >= org.max_concurrent_runs:
        raise QuotaExceeded(
            f"Your organization already has {org.max_concurrent_runs} active experiments. "
            "Wait for one to finish or raise the limit in organization settings."
        )
    if status["cpu_seconds"]["used"] + estimated_cpu_seconds > org.monthly_cpu_seconds:
        raise QuotaExceeded("This experiment would exceed the organization's monthly CPU quota.")
    if org.member_cpu_seconds:
        used = month_total(db, UsageRecord.cpu_seconds, UsageRecord.organization_id == org.id,
                           UsageRecord.user_id == user_id)  # fmt: skip
        if used + estimated_cpu_seconds > org.member_cpu_seconds:
            raise QuotaExceeded("This experiment would exceed your personal monthly CPU quota.")
    if project.monthly_cpu_seconds is not None:
        used = month_total(db, UsageRecord.cpu_seconds, UsageRecord.project_id == project.id)
        if used + estimated_cpu_seconds > project.monthly_cpu_seconds:
            raise QuotaExceeded("This experiment would exceed the project's monthly CPU quota.")


def llm_budget_left(db: Session, organization_id: str) -> int:
    org = db.get(Organization, organization_id)
    assert org is not None
    used = month_total(
        db,
        UsageRecord.input_tokens + UsageRecord.output_tokens,
        UsageRecord.organization_id == org.id,
    )
    return max(0, org.monthly_llm_tokens - int(used))


def record_usage(db: Session, **values: Any) -> UsageRecord:
    row = UsageRecord(**values)
    db.add(row)
    db.flush()
    org = db.get(Organization, row.organization_id)
    assert org is not None
    status = quota_status(db, org)
    for key, label in (("cpu_seconds", "CPU time"), ("llm_tokens", "language-model tokens")):
        used, limit = status[key]["used"], status[key]["limit"]
        title = f"80% of this month's {label} is used"
        if limit and used >= 0.8 * limit:
            _notify_admins_once(db, org.id, title, f"{used:g} of {limit:g} used.")
    return row


def _notify_admins_once(db: Session, organization_id: str, title: str, body: str) -> None:
    admins = db.scalars(
        select(OrganizationMember.user_id).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.role.in_(["OWNER", "ADMINISTRATOR"]),
        )
    ).all()
    for user_id in admins:
        seen = db.scalar(
            select(Notification.id).where(
                Notification.user_id == user_id,
                Notification.title == title,
                Notification.created_at >= month_start(),
            )
        )
        if not seen:
            db.add(
                Notification(
                    user_id=user_id, level="warning", title=title, body=body, link="/app/usage"
                )
            )


def estimate_llm_cost(
    model: str, input_tokens: int, output_tokens: int, pricing_file: Path | None = None
) -> tuple[float | None, str]:
    """Cost from the external price list. An unlisted model has no estimate, never a guess."""
    path = pricing_file or get_settings().llm_pricing_file
    if not path.is_file():
        return None, ""
    table = yaml.safe_load(path.read_text()) or {}
    price = (table.get("models") or {}).get(model)
    if not price:
        return None, ""
    cost = (
        input_tokens * float(price["input_per_million"])
        + output_tokens * float(price["output_per_million"])
    ) / 1_000_000
    return cost, str(table.get("currency", "USD"))
