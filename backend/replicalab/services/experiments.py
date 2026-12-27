"""Experiment versions, protocols, approval and cancellation."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from replicalab.agents import runtime, team
from replicalab.artifacts import datasets as ds
from replicalab.core.enums import ExperimentState as E
from replicalab.core.enums import JobState
from replicalab.core.errors import Conflict, Invalid, NotFound
from replicalab.core.storage import Storage
from replicalab.db.models import (
    DatasetVersion,
    Experiment,
    ExperimentRun,
    Job,
    Methodology,
    Project,
    Protocol,
    User,
    VerificationResult,
    Worker,
    utcnow,
)
from replicalab.planning import planner
from replicalab.planning.config import ExperimentConfig, Limits, MetricTarget, ProtocolDefinition
from replicalab.services import artifacts, audit, jobs, papers, usage
from replicalab.verification import stats
from replicalab.verification.metrics import METRICS, describe

WORKER_TIMEOUT = timedelta(seconds=30)


def explain(exc: ValidationError) -> Invalid:
    """Pydantic errors as short, readable messages tied to a field."""
    issues = [{"field": ".".join(str(p) for p in e["loc"]),
               "message": e["msg"].removeprefix("Value error, ")} for e in exc.errors()]  # fmt: skip
    return Invalid(issues[0]["message"], code="invalid_configuration", details=issues)


def approved_methodology(db: Session, project_id: str) -> Methodology:
    m = papers.latest(db, project_id)
    if m is None:
        raise Conflict("Add a paper or a methodology first.", code="no_methodology")
    if not m.approved_at:
        raise Conflict(
            f"Review and approve methodology version {m.version} first.", code="not_approved"
        )
    return m


def _analysis(v: DatasetVersion) -> dict[str, Any]:
    if not v.target:
        raise Conflict("Choose the target column of the dataset first.", code="no_target")
    kinds = {c["name"]: c["kind"] for c in v.profile["columns"]}
    return v.analysis | {
        "missing_cells": sum(
            c["missing"] for c in v.profile["columns"] if c["name"] != v.target
        ),
        "has_categorical": any(k != "numeric" for n, k in kinds.items() if n != v.target),
    }  # fmt: skip


def _draft(db: Session, methodology_id: str, version_id: str) -> dict[str, Any]:
    m, v = db.get(Methodology, methodology_id), db.get(DatasetVersion, version_id)
    assert m is not None and v is not None
    try:
        config, origins, gaps = planner.draft(
            papers.fields_of(m), _analysis(v), ds.separator_of(Storage().path(v.digest), v.filename)
        )
    except ValidationError as exc:
        raise explain(exc) from exc
    for key in dict.fromkeys(r.metric for r in m.results if r.is_primary):
        spec = METRICS.get(key)
        if spec and spec.task != config.task:
            gaps.append(
                f"The target {spec.name} is a {spec.task} metric, but the column {config.target} "
                f"makes this a {config.task}. They cannot be compared."
            )
    return {"config": config.model_dump(), "origins": origins, "gaps": list(dict.fromkeys(gaps)),
            "estimate": planner.estimate(config, v.rows, v.columns, v.size)}  # fmt: skip


def draft(db: Session, project: Project, version_id: str) -> team.ExperimentDraft:
    m = approved_methodology(db, project.id)
    v = artifacts.get_dataset_version(db, version_id, project.id)
    return runtime.execute(
        db, team.EXPERIMENT_PLANNER,
        team.PlanTask(methodology_id=m.id, dataset_version_id=v.id), project_id=project.id,
        subject_id=v.id, tools={"draft_experiment": lambda a, b: _draft(db, a, b)},
    )  # fmt: skip


def online_workers(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(Worker).where(Worker.heartbeat_at > utcnow() - WORKER_TIMEOUT))
    return [
        {"name": w.name, "cpus": w.capacity.get("cpus", 0),
         "memory_mb": w.capacity.get("memory_mb", 0), "sandbox_ready": w.sandbox.get("ready", False),
         "sandbox_error": w.sandbox.get("error", ""), "current_jobs": w.current_jobs}
        for w in rows if "execution" in w.capacity.get("queues", []) and w.state == "ONLINE"
    ]  # fmt: skip


def create(
    db: Session, project: Project, user: User, *, name: str, config: dict[str, Any],
    limits: dict[str, Any], dataset_version_id: str, snapshot_id: str | None = None,
    parent_id: str | None = None, change_note: str = "", idempotency_key: str | None = None,
    priority: int = 0,
) -> Experiment:  # fmt: skip
    if idempotency_key:
        same = db.scalar(select(Experiment).where(Experiment.project_id == project.id,
                                                  Experiment.idempotency_key == idempotency_key))  # fmt: skip
        if same:
            return same
    m = approved_methodology(db, project.id)
    v = artifacts.get_dataset_version(db, dataset_version_id, project.id)
    snapshot = artifacts.get_snapshot(db, snapshot_id, project.id) if snapshot_id else None
    parent = get(db, project.id, parent_id) if parent_id else None
    try:
        parsed, lim = ExperimentConfig.model_validate(config), Limits.model_validate(limits)
    except ValidationError as exc:
        raise explain(exc) from exc
    # Origins are recomputed here, so a client cannot label its own value as the paper's.
    base = _draft(db, m.id, v.id)
    final = parsed.model_dump()
    origins, changes = planner.mark_changes(base["config"], final, base["origins"])
    # A gap is solved when the researcher replaced the value it is about.
    notes = lambda o: {x["note"] for x in o.values()}
    solved = notes(base["origins"]) - notes(origins)
    gaps = [g for g in base["gaps"] if g not in solved]
    if parsed.framework == "repository":
        origins, gaps = {}, []
        changes = [f"Runs {parsed.entrypoint} from the repository instead of a template."]
    plan = planner.build_plan(parsed, origins, gaps) | {"changes_from_paper": changes}
    exp = Experiment(
        project_id=project.id, name=name.strip()[:160] or "Experiment", created_by=user.id,
        number=audit.next_number(db, Experiment.number, Experiment.project_id == project.id),
        parent_id=parent.id if parent else None, change_note=change_note, methodology_id=m.id,
        dataset_version_id=v.id, snapshot_id=snapshot.id if snapshot else None, config=final,
        config_digest=audit.digest_of(final), plan=plan, limits=lim.model_dump(),
        estimate=planner.estimate(parsed, v.rows, v.columns, v.size), priority=priority,
        idempotency_key=idempotency_key,
    )  # fmt: skip
    db.add(exp)
    db.flush()
    audit.record(db, project.id, "experiment.created", f"Created experiment #{exp.number}.",
                 actor=user, subject=("experiment", exp.id),
                 data={"config_sha256": exp.config_digest, "parent": exp.parent_id,
                       "note": change_note})  # fmt: skip
    validate(db, exp, user)
    return exp


def validate(db: Session, exp: Experiment, user: User) -> None:
    audit.transition(db, exp, E.VALIDATING, reason="Checking prerequisites", actor=user.name)
    v = artifacts.get_dataset_version(db, exp.dataset_version_id)
    snapshot = artifacts.get_snapshot(db, exp.snapshot_id) if exp.snapshot_id else None
    storage = Storage()
    checks = planner.preflight(
        ExperimentConfig.model_validate(exp.config), Limits.model_validate(exp.limits),
        profile=v.profile, inspection=snapshot.inspection if snapshot else None,
        blob_ok=storage.verify(v.digest), est=exp.estimate, workers=online_workers(db),
        archive_ok=storage.verify(snapshot.archive_digest) if snapshot else False,
        analysis=v.analysis,
    )  # fmt: skip
    exp.preflight = checks
    blocked = [c for c in checks if c["state"] == "BLOCKED"]
    if blocked:
        audit.transition(db, exp, E.BLOCKED, reason=" ".join(c["detail"] for c in blocked))
    else:
        audit.transition(db, exp, E.APPROVAL_REQUIRED, reason="Ready for approval")


def approve(
    db: Session, project: Project, exp: Experiment, user: User, *, protocol_id: str,
    accept_cost: bool = False,
) -> Experiment:  # fmt: skip
    """A person approves the exact configuration and protocol. Creates the runs and the job."""
    db.refresh(exp, with_for_update=True)
    if exp.state == E.QUEUED and exp.protocol_id == protocol_id:
        return exp  # A repeated click changes nothing.
    if exp.state != E.APPROVAL_REQUIRED:
        raise Conflict(f"This experiment is {exp.state} and cannot be approved.",
                       code="invalid_transition")  # fmt: skip
    protocol = get_protocol(db, project.id, protocol_id)
    if not protocol.locked_at:
        raise Conflict("Lock the verification protocol first.", code="protocol_not_locked")
    if audit.digest_of(protocol.definition) != protocol.digest:
        raise Conflict("The protocol does not match its digest.", code="protocol_changed")
    m = db.get(Methodology, exp.methodology_id)
    known = {(r.metric, round(r.value, 12)) for r in m.results} if m else set()
    if not any((t["published_metric"], round(t["published_value"], 12)) in known
               for t in protocol.definition["metrics"]):  # fmt: skip
        raise Conflict(
            f"This plan rests on methodology version {m.version if m else 0}, which has none of the "
            "published values of this protocol. Make a new plan from the current methodology.",
            code="methodology_changed",
        )
    seeds = exp.config["seeds"]
    if len(seeds) < protocol.definition["required_runs"]:
        raise Conflict(
            f"The protocol asks for {protocol.definition['required_runs']} runs, but this "
            f"experiment has {len(seeds)} seeds.", code="too_few_runs",
        )  # fmt: skip
    expected = float(exp.estimate.get("cpu_seconds") or 0)
    ceiling = exp.limits["cpus"] * exp.limits["timeout_seconds"] * len(seeds)
    threshold = expected or ceiling
    if threshold > project.approval_cpu_seconds and not accept_cost:
        raise Conflict(
            f"This experiment may use about {threshold:.0f} CPU seconds. The project asks for a "
            f"separate confirmation above {project.approval_cpu_seconds}.",
            code="cost_confirmation_required", details={"cpu_seconds": threshold},
        )  # fmt: skip
    usage.check_execution_quota(db, project, user.id, expected)
    exp.protocol_id = protocol.id
    exp.approved_by, exp.approved_at = user.id, utcnow()
    for i, seed in enumerate(seeds):
        db.add(ExperimentRun(experiment_id=exp.id, position=i, seed=seed))
    audit.transition(db, exp, E.QUEUED, reason="Approved", actor=user.name)
    jobs.enqueue(
        db, queue=jobs.EXECUTION, kind="experiment.run", subject_id=exp.id, project_id=project.id,
        dedupe_key=f"experiment:{exp.id}", priority=exp.priority, max_attempts=3,
        needs={"cpus": exp.limits["cpus"], "memory_mb": exp.limits["memory_mb"]},
    )  # fmt: skip
    audit.record(
        db, project.id, "experiment.approved", f"Approved experiment #{exp.number}.", actor=user,
        subject=("experiment", exp.id),
        data={"config_sha256": exp.config_digest, "protocol_sha256": protocol.digest,
              "limits": exp.limits, "cost_accepted": accept_cost},
    )  # fmt: skip
    return exp


def cancel(db: Session, exp: Experiment, user: User) -> None:
    db.refresh(exp, with_for_update=True)
    if exp.state in {E.CREATED, E.APPROVAL_REQUIRED, E.BLOCKED, E.QUEUED}:
        exp.finished_at = utcnow()  # Before the transition: a cancelled experiment is history.
        audit.transition(db, exp, E.CANCELLED, reason="Cancelled", actor=user.name)
        for run in exp.runs:
            if run.state == "PENDING":
                run.state = "CANCELLED"
        job = db.scalar(select(Job).where(Job.dedupe_key == f"experiment:{exp.id}"))
        if job and job.state == JobState.QUEUED:
            jobs.finish(db, job, JobState.CANCELLED)
    elif exp.state in {E.COMPLETED, E.FAILED, E.CANCELLED, E.TIMED_OUT}:
        raise Conflict("This experiment has already ended.", code="invalid_transition")
    else:
        exp.cancel_requested = True
    audit.record(db, exp.project_id, "experiment.cancelled",
                 f"Asked to cancel experiment #{exp.number}.", actor=user,
                 subject=("experiment", exp.id))  # fmt: skip


def get(db: Session, project_id: str, experiment_id: str) -> Experiment:
    exp = db.get(Experiment, experiment_id)
    if exp is None or exp.project_id != project_id:
        raise NotFound("Experiment not found.")
    return exp


# --- Protocols --------------------------------------------------------------------------


def suggest_protocol(db: Session, project: Project) -> dict[str, Any]:
    """A starting point built from the paper's main results. Tolerances are for a person to set."""
    m = papers.latest(db, project.id)
    if m is None:
        raise Conflict("Add a methodology first.", code="no_methodology")
    targets: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for r in m.results:
        if not r.is_primary or any(t["metric"] == r.metric for t in targets):
            continue
        spec = METRICS.get(r.metric)
        if spec is None:
            known = describe(r.metric)
            reason = (
                f"{known.name} is read from the paper, but it cannot be calculated from the "
                "predictions of a run here." if known else r.ambiguity
            )  # fmt: skip
            skipped.append({"metric": r.metric, "reason": reason})
            continue
        step = 0.02 if spec.is_fraction or spec.unit == "coefficient" else 0.05
        targets.append(
            {"metric": r.metric, "published_metric": r.metric, "published_value": r.value,
             "tolerance": step, "mode": "two_sided", "required": not targets,
             "tolerance_kind": "absolute" if step == 0.02 else "relative"}
        )  # fmt: skip
    return {"metrics": targets, "skipped": skipped, "results_seen": results_seen(db, project.id)}


MOST_RUNS = 50


def advise_runs(db: Session, project: Project, targets: list[MetricTarget]) -> list[dict[str, Any]]:
    """The spread between runs is taken from the last experiment, else from the paper."""
    last = db.scalars(select(VerificationResult).where(VerificationResult.project_id == project.id)
                      .order_by(VerificationResult.created_at.desc()).limit(1)).first()  # fmt: skip
    m = papers.latest(db, project.id)
    out = []
    for t in targets:
        std, source = None, ""
        for c in last.comparisons if last else []:
            if c["metric"] == t.metric and (c.get("summary") or {}).get("std"):
                std, source = c["summary"]["std"], "the last experiment"
        if std is None and m:
            r = next((r for r in m.results if r.metric == t.published_metric and r.spread
                      and r.spread_kind == "standard deviation"
                      and abs(r.value - t.published_value) <= 1e-9 * max(1, abs(r.value))), None)  # fmt: skip
            std, source = (r.spread, "the paper") if r else (None, "")
        margin = t.tolerance * (abs(t.published_value) if t.tolerance_kind == "relative" else 1)
        runs = stats.runs_needed(margin / std, limit=MOST_RUNS) if std else None
        out.append({"metric": t.metric, "std": std, "source": source, "runs": runs,
                    "too_many": bool(std) and runs is None, "limit": MOST_RUNS})  # fmt: skip
    return out


def results_seen(db: Session, project_id: str) -> bool:
    return bool(db.scalar(select(func.count(Experiment.id)).where(
        Experiment.project_id == project_id, Experiment.state == E.COMPLETED)))  # fmt: skip


def create_protocol(
    db: Session, project: Project, user: User, definition: dict[str, Any], *, note: str = "",
    parent_id: str | None = None,
) -> Protocol:  # fmt: skip
    try:
        parsed = ProtocolDefinition.model_validate(definition)
    except ValidationError as exc:
        raise explain(exc) from exc
    m = papers.latest(db, project.id)
    listed = papers.published_of(m) if m else []
    for t in parsed.metrics:
        if not any(p["metric"] == t.published_metric
                   and abs(p["value"] - t.published_value) <= 1e-9 * max(1, abs(p["value"]))
                   for p in listed):  # fmt: skip
            raise Invalid(
                f"The published value for {t.published_metric} is not in the methodology. Add it "
                "there first, with its source.", code="unknown_published_value",
            )  # fmt: skip
    parent = get_protocol(db, project.id, parent_id) if parent_id else None
    data = parsed.model_dump(mode="json")
    protocol = Protocol(
        project_id=project.id, definition=data, digest=audit.digest_of(data), created_by=user.id,
        version=audit.next_number(db, Protocol.version, Protocol.project_id == project.id),
        parent_id=parent.id if parent else None, revision_note=note,
        results_seen=results_seen(db, project.id),
    )  # fmt: skip
    db.add(protocol)
    db.flush()
    audit.record(db, project.id, "protocol.created",
                 f"Wrote verification protocol version {protocol.version}.", actor=user,
                 subject=("protocol", protocol.id),
                 data={"sha256": protocol.digest, "after_results": protocol.results_seen,
                       "note": note})  # fmt: skip
    return protocol


def lock_protocol(db: Session, protocol: Protocol, user: User) -> None:
    if protocol.locked_at:
        return
    protocol.locked_at, protocol.locked_by = utcnow(), user.id
    db.flush()
    audit.record(db, protocol.project_id, "protocol.locked",
                 f"Locked verification protocol version {protocol.version}.", actor=user,
                 subject=("protocol", protocol.id), data={"sha256": protocol.digest})  # fmt: skip


def get_protocol(db: Session, project_id: str, protocol_id: str) -> Protocol:
    p = db.get(Protocol, protocol_id)
    if p is None or p.project_id != project_id:
        raise NotFound("Protocol not found.")
    return p
