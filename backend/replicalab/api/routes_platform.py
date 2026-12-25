"""Agents, evaluation lab, health, metrics and system status."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from sqlalchemy import func, select, text

from replicalab import __version__
from replicalab.agents.team import TEAM
from replicalab.api import schemas as sc
from replicalab.api.deps import CurrentUser, Db, Paged
from replicalab.core.config import get_settings
from replicalab.core.enums import JobState
from replicalab.core.errors import Unavailable
from replicalab.core.observability import metrics
from replicalab.db.models import AgentExecution, BenchmarkRun, Job, UsageRecord
from replicalab.providers import datasets as dataset_providers
from replicalab.providers import github, research
from replicalab.services import access, experiments

router = APIRouter()


@router.get("/agents", tags=["Agents"])
def agents(user: CurrentUser) -> list[dict[str, Any]]:
    return [a.card() for a in TEAM]


@router.get("/agents/runs", tags=["Agents"])
def agent_runs(
    user: CurrentUser, db: Db, page: Paged, project_id: str = "", agent: str = ""
) -> sc.Page[sc.AgentRunOut]:
    if project_id:
        access.require_project(db, user, project_id)
        where = [AgentExecution.project_id == project_id]
    else:
        where = [AgentExecution.project_id.in_(access.visible_projects(user))]
    if agent:
        where.append(AgentExecution.agent == agent)
    total = db.scalar(select(func.count(AgentExecution.id)).where(*where)) or 0
    rows = db.scalars(select(AgentExecution).where(*where).order_by(AgentExecution.created_at.desc())
                      .limit(page.limit).offset(page.offset))  # fmt: skip
    return sc.Page(
        items=[sc.AgentRunOut.model_validate(r) for r in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/evaluation", tags=["Evaluation"])
def evaluation(user: CurrentUser, db: Db) -> dict[str, Any]:
    """Measured results only. An empty list means that no evaluation has been run."""
    runs = db.scalars(select(BenchmarkRun).order_by(BenchmarkRun.created_at.desc()).limit(40))
    A = AgentExecution
    visible = access.visible_projects(user)
    ops = db.execute(select(A.agent, func.count(A.id), func.sum(func.coalesce(A.duration_ms, 0)), A.state)
                     .where(A.project_id.in_(visible)).group_by(A.agent, A.state)).all()  # fmt: skip
    table: dict[str, dict[str, Any]] = {}
    for agent, n, ms, state in ops:
        row = table.setdefault(
            agent, {"agent": agent, "runs": 0, "succeeded": 0, "failed": 0, "total_ms": 0}
        )
        row["runs"] += n
        row["total_ms"] += int(ms or 0)
        if state in {"SUCCEEDED", "FAILED"}:
            row[state.lower()] += n
    U = UsageRecord
    llm = db.execute(select(func.sum(U.requests), func.sum(U.input_tokens + U.output_tokens), func.sum(U.estimated_cost))
                     .where(U.kind == "llm", U.project_id.in_(visible))).one()  # fmt: skip
    return {
        "benchmarks": [sc.BenchmarkOut.model_validate(r).model_dump() for r in runs],
        "agents": sorted(table.values(), key=lambda r: r["agent"]),
        "llm": {"requests": int(llm[0] or 0), "tokens": int(llm[1] or 0), "estimated_cost": llm[2]},
    }


@router.get("/system", tags=["System"])
def system(user: CurrentUser, db: Db) -> sc.SystemOut:
    s = get_settings()
    queue = db.execute(
        select(Job.queue, func.count(Job.id))
        .where(Job.state == JobState.QUEUED)
        .group_by(Job.queue)
    ).all()
    return sc.SystemOut(
        version=__version__, environment=s.environment, workers=experiments.online_workers(db),
        queue={k: int(n) for k, n in queue}, llm_configured=s.llm_configured, sandbox=s.sandbox,
        providers={**research.provider_status(), "GitHub": github.status(), **dataset_providers.status()},
        limits={"paper_mb": s.max_paper_bytes >> 20, "dataset_mb": s.max_dataset_bytes >> 20,
                "archive_mb": s.max_archive_bytes >> 20, "paper_pages": s.max_paper_pages},
    )  # fmt: skip


health = APIRouter()


@health.get("/health/live", tags=["System"])
def live() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@health.get("/health/ready", tags=["System"])
def ready(db: Db) -> dict[str, Any]:
    """Ready means the database answers and the storage folder can be written."""
    try:
        db.execute(text("SELECT 1"))
        root = get_settings().storage_dir
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".ready"
        probe.write_bytes(b"")
        probe.unlink(missing_ok=True)
    except Exception as exc:
        raise Unavailable("A required service is not ready.", code="not_ready") from exc
    return {"status": "ok", "workers": len(experiments.online_workers(db))}


@health.get("/metrics", tags=["System"], include_in_schema=False)
def prometheus(db: Db) -> Response:
    """For a scraper on the private network. The public proxy must not forward this path."""
    depth = db.execute(
        select(Job.queue, func.count(Job.id))
        .where(Job.state == JobState.QUEUED)
        .group_by(Job.queue)
    ).all()
    gauges: dict[str, float] = {
        f'replicalab_queue_depth{{queue="{q}"}}': float(n) for q, n in depth
    }
    gauges["replicalab_workers_online"] = len(experiments.online_workers(db))
    gauges["replicalab_storage_bytes"] = float(
        db.scalar(select(func.coalesce(func.sum(UsageRecord.storage_bytes), 0))) or 0
    )
    return Response(metrics.render(gauges), media_type="text/plain; version=0.0.4")
