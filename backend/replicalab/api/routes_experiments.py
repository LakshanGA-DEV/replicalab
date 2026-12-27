"""Experiment planning, approval, execution, verification and reports."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from replicalab.api import schemas as sc
from replicalab.api.deps import CurrentUser, Db, Paged
from replicalab.api.routes_research import _history
from replicalab.core.enums import JobState
from replicalab.core.errors import NotFound
from replicalab.core.storage import Storage
from replicalab.db.models import (
    Artifact,
    EvaluationResult,
    Experiment,
    ExperimentRun,
    GeneratedReport,
    Job,
    Project,
    Protocol,
    TrainingMetric,
    VerificationResult,
)
from replicalab.planning.config import NETWORKS, model_options
from replicalab.services import access, artifacts, experiments, reports, verification
from replicalab.services.access import Can
from replicalab.verification.metrics import METRICS

router = APIRouter()
P = "/projects/{project_id}"


def _outcome(db: Session, experiment_id: str) -> str | None:
    return db.scalar(select(VerificationResult.outcome).where(VerificationResult.experiment_id == experiment_id)
                     .order_by(VerificationResult.created_at.desc()).limit(1))  # fmt: skip


def experiment_card(db: Session, e: Experiment, project_name: str) -> sc.ExperimentCard:
    metric = value = None
    if e.protocol_id and (protocol := db.get(Protocol, e.protocol_id)):
        metric = protocol.definition["metrics"][0]["metric"]
        value = db.scalar(select(func.avg(EvaluationResult.value)).join(
            ExperimentRun, ExperimentRun.id == EvaluationResult.run_id).where(
            ExperimentRun.experiment_id == e.id, EvaluationResult.metric == metric))  # fmt: skip
    framework = e.config["framework"]
    model = {
        "repository": e.config["entrypoint"],
        "pytorch": NETWORKS[e.config["training"].get("architecture", "mlp")].lower(),
    }.get(framework, e.config["model"]["name"])
    return sc.ExperimentCard(
        id=e.id, project_id=e.project_id, project_name=project_name, number=e.number, name=e.name, state=e.state,
        state_reason=e.state_reason, parent_id=e.parent_id, change_note=e.change_note, model=model.replace("_", " "),
        framework=framework, runs_total=len(e.config["seeds"]), runs_completed=sum(r.state == "COMPLETED" for r in e.runs),
        primary_metric=metric, primary_value=value,
        primary_label=METRICS[metric].name if metric else "", primary_is_fraction=bool(metric and METRICS[metric].is_fraction), outcome=_outcome(db, e.id), created_at=e.created_at,
        started_at=e.started_at, finished_at=e.finished_at,
    )  # fmt: skip


def experiment_out(db: Session, e: Experiment) -> sc.ExperimentOut:
    out = sc.ExperimentOut.model_validate(e)
    out.history, out.outcome = _history(db, e.id), _outcome(db, e.id)
    if e.state == "QUEUED":
        job = db.scalar(select(Job).where(Job.dedupe_key == f"experiment:{e.id}"))
        if job:
            ahead = db.scalar(select(func.count(Job.id)).where(
                Job.queue == job.queue, Job.state == JobState.QUEUED,
                (Job.priority > job.priority) | ((Job.priority == job.priority) & (Job.created_at < job.created_at))))  # fmt: skip
            out.queue_position = (ahead or 0) + 1
    return out


@router.get("/experiments", tags=["Experiments"])
def all_experiments(
    user: CurrentUser, db: Db, page: Paged, state: str = "", q: str = ""
) -> sc.Page[sc.ExperimentCard]:
    """Experiment history over every project the user can see."""
    where: list[Any] = [Experiment.project_id.in_(access.visible_projects(user))]
    if state:
        where.append(Experiment.state == state.upper())
    if q.strip():
        like = f"%{q.strip()[:100]}%"
        named = select(Project.id).where(Project.name.ilike(like))
        where.append(or_(Experiment.name.ilike(like), Experiment.project_id.in_(named)))
    total = db.scalar(select(func.count(Experiment.id)).where(*where)) or 0
    rows = db.execute(select(Experiment, Project.name).join(Project, Project.id == Experiment.project_id).where(*where)
                      .order_by(Experiment.created_at.desc()).limit(page.limit).offset(page.offset)).all()  # fmt: skip
    return sc.Page(
        items=[experiment_card(db, e, n) for e, n in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(P + "/experiments", tags=["Experiments"])
def project_experiments(project_id: str, user: CurrentUser, db: Db) -> list[sc.ExperimentCard]:
    p = access.require_project(db, user, project_id)
    rows = db.scalars(
        select(Experiment).where(Experiment.project_id == p.id).order_by(Experiment.number.desc())
    )
    return [experiment_card(db, e, p.name) for e in rows]


@router.post(P + "/experiments/draft", tags=["Experiments"])
def draft(project_id: str, body: sc.DraftIn, user: CurrentUser, db: Db) -> sc.DraftOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    made = experiments.draft(db, p, body.dataset_version_id).model_dump()
    return sc.DraftOut(**made, models=model_options())


@router.post(P + "/experiments", status_code=201, tags=["Experiments"])
def create(project_id: str, body: sc.ExperimentIn, user: CurrentUser, db: Db) -> sc.ExperimentOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    e = experiments.create(db, p, user, **body.model_dump())
    db.commit()
    db.refresh(e)
    return experiment_out(db, e)


@router.get(P + "/experiments/{experiment_id}", tags=["Experiments"])
def get_experiment(
    project_id: str, experiment_id: str, user: CurrentUser, db: Db
) -> sc.ExperimentOut:
    access.require_project(db, user, project_id)
    return experiment_out(db, experiments.get(db, project_id, experiment_id))


@router.post(P + "/experiments/{experiment_id}/validate", tags=["Experiments"])
def validate(project_id: str, experiment_id: str, user: CurrentUser, db: Db) -> sc.ExperimentOut:
    access.require_project(db, user, project_id, Can.EDIT)
    e = experiments.get(db, project_id, experiment_id)
    experiments.validate(db, e, user)
    db.commit()
    return experiment_out(db, e)


@router.post(P + "/experiments/{experiment_id}/approve", tags=["Execution"])
def approve(
    project_id: str, experiment_id: str, body: sc.ApproveIn, user: CurrentUser, db: Db
) -> sc.ExperimentOut:
    p = access.require_project(db, user, project_id, Can.EXECUTE)
    e = experiments.approve(
        db, p, experiments.get(db, project_id, experiment_id), user, **body.model_dump()
    )
    db.commit()
    db.refresh(e)
    return experiment_out(db, e)


@router.post(P + "/experiments/{experiment_id}/cancel", tags=["Execution"])
def cancel(project_id: str, experiment_id: str, user: CurrentUser, db: Db) -> sc.ExperimentOut:
    access.require_project(db, user, project_id, Can.EXECUTE)
    e = experiments.get(db, project_id, experiment_id)
    experiments.cancel(db, e, user)
    db.commit()
    return experiment_out(db, e)


def _run(db: Session, project_id: str, experiment_id: str, run_id: str) -> ExperimentRun:
    e = experiments.get(db, project_id, experiment_id)
    run = db.get(ExperimentRun, run_id)
    if run is None or run.experiment_id != e.id:
        raise NotFound("Run not found.")
    return run


@router.get(P + "/experiments/{experiment_id}/runs/{run_id}/logs", tags=["Execution"])
def logs(project_id: str, experiment_id: str, run_id: str, user: CurrentUser, db: Db) -> sc.LogOut:
    access.require_project(db, user, project_id)
    run = _run(db, project_id, experiment_id, run_id)
    clean = lambda t: "\n".join(
        ln for ln in t.splitlines() if not ln.startswith(("@@progress", "@@usage"))
    )
    return sc.LogOut(stdout=clean(run.stdout), stderr=clean(run.stderr), state=run.state)


@router.get(P + "/experiments/{experiment_id}/curves", tags=["Metrics"])
def curves(project_id: str, experiment_id: str, user: CurrentUser, db: Db) -> list[sc.CurvePoint]:
    access.require_project(db, user, project_id)
    e = experiments.get(db, project_id, experiment_id)
    rows = db.execute(select(ExperimentRun.seed, TrainingMetric.step, TrainingMetric.name, TrainingMetric.value)
                      .join(TrainingMetric, TrainingMetric.run_id == ExperimentRun.id)
                      .where(ExperimentRun.experiment_id == e.id)
                      .order_by(ExperimentRun.position, TrainingMetric.step).limit(50_000))  # fmt: skip
    return [sc.CurvePoint(seed=r[0], step=r[1], name=r[2], value=r[3]) for r in rows]


@router.get(P + "/experiments/{experiment_id}/diagnostics", tags=["Metrics"])
def diagnostics(
    project_id: str, experiment_id: str, run_id: str, user: CurrentUser, db: Db
) -> dict[str, Any]:
    """Confusion matrix, ROC and precision-recall points, from the run's saved predictions."""
    access.require_project(db, user, project_id)
    from replicalab.verification.curves import diagnose

    run = _run(db, project_id, experiment_id, run_id)
    e = experiments.get(db, project_id, experiment_id)
    found = next((a for a in run.artifacts if a.kind == "predictions"), None)
    if found is None:
        raise NotFound("This run saved no predictions.")
    return diagnose(
        Storage().read(found.digest),
        e.config["task"],
        run.details.get("classes"),
        e.config["positive_label"],
    )


@router.get(P + "/artifacts/{artifact_id}", tags=["Execution"])
def download(project_id: str, artifact_id: str, user: CurrentUser, db: Db) -> Response:
    access.require_project(db, user, project_id)
    a = db.get(Artifact, artifact_id)
    run = db.get(ExperimentRun, a.run_id) if a else None
    e = db.get(Experiment, run.experiment_id) if run else None
    if a is None or e is None or e.project_id != project_id:
        raise NotFound("Artifact not found.")
    name = artifacts.safe_name(a.name)
    return Response(Storage().read(a.digest), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Content-SHA256": a.digest})  # fmt: skip


@router.post(P + "/experiments/compare", tags=["Experiments"])
def compare(project_id: str, body: sc.CompareIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    access.require_project(db, user, project_id)
    return verification.compare_experiments(db, project_id, body.experiment_ids)


# --- Protocols ---


@router.get(P + "/protocols", tags=["Verification"])
def list_protocols(project_id: str, user: CurrentUser, db: Db) -> list[sc.ProtocolOut]:
    access.require_project(db, user, project_id)
    rows = db.scalars(
        select(Protocol).where(Protocol.project_id == project_id).order_by(Protocol.version.desc())
    )
    return [sc.ProtocolOut.model_validate(r) for r in rows]


@router.get(P + "/protocols/suggestion", tags=["Verification"])
def suggest_protocol(project_id: str, user: CurrentUser, db: Db) -> dict[str, Any]:
    return experiments.suggest_protocol(db, access.require_project(db, user, project_id, Can.EDIT))


@router.post(P + "/protocols/runs", tags=["Verification"])
def advise_runs(
    project_id: str, body: sc.RunsIn, user: CurrentUser, db: Db
) -> list[dict[str, Any]]:
    """How many runs it takes to notice a gap as large as each tolerance."""
    return experiments.advise_runs(db, access.require_project(db, user, project_id), body.metrics)


@router.post(P + "/protocols", status_code=201, tags=["Verification"])
def create_protocol(
    project_id: str, body: sc.ProtocolIn, user: CurrentUser, db: Db
) -> sc.ProtocolOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    protocol = experiments.create_protocol(
        db, p, user, body.definition, note=body.note, parent_id=body.parent_id
    )
    if body.lock:
        experiments.lock_protocol(db, protocol, user)
    db.commit()
    return sc.ProtocolOut.model_validate(protocol)


@router.post(P + "/protocols/{protocol_id}/lock", tags=["Verification"])
def lock_protocol(project_id: str, protocol_id: str, user: CurrentUser, db: Db) -> sc.ProtocolOut:
    access.require_project(db, user, project_id, Can.EDIT)
    protocol = experiments.get_protocol(db, project_id, protocol_id)
    experiments.lock_protocol(db, protocol, user)
    db.commit()
    return sc.ProtocolOut.model_validate(protocol)


# --- Verification ---


def verification_out(db: Session, v: VerificationResult) -> sc.VerificationOut:
    out = sc.VerificationOut.model_validate(v)
    e = db.get(Experiment, v.experiment_id)
    out.experiment_number = e.number if e else 0
    out.lineage = verification.lineage(db, v)
    return out


def _verification(db: Session, project_id: str, verification_id: str) -> VerificationResult:
    v = db.get(VerificationResult, verification_id)
    if v is None or v.project_id != project_id:
        raise NotFound("Verification not found.")
    return v


@router.get(P + "/verifications", tags=["Verification"])
def list_verifications(project_id: str, user: CurrentUser, db: Db) -> list[sc.VerificationOut]:
    access.require_project(db, user, project_id)
    rows = db.scalars(select(VerificationResult).where(VerificationResult.project_id == project_id)
                      .order_by(VerificationResult.created_at.desc()).limit(50))  # fmt: skip
    return [verification_out(db, v) for v in rows]


@router.post(P + "/experiments/{experiment_id}/verify", status_code=201, tags=["Verification"])
def verify_again(
    project_id: str, experiment_id: str, user: CurrentUser, db: Db
) -> sc.VerificationOut:
    """Recomputes from stored evidence. The earlier decision stays in the history."""
    access.require_project(db, user, project_id, Can.EDIT)
    e = experiments.get(db, project_id, experiment_id)
    v = verification.verify_and_audit(db, e.id)
    db.commit()
    db.refresh(v)
    return verification_out(db, v)


@router.get(P + "/verifications/{verification_id}/manifest", tags=["Verification"])
def manifest(project_id: str, verification_id: str, user: CurrentUser, db: Db) -> dict[str, Any]:
    access.require_project(db, user, project_id)
    return verification.build_manifest(db, _verification(db, project_id, verification_id))


# --- Reports ---


def _report(db: Session, r: GeneratedReport, project_name: str) -> sc.ReportOut:
    v = db.get(VerificationResult, r.verification_id)
    e = db.get(Experiment, v.experiment_id) if v else None
    return sc.ReportOut(
        id=r.id, version=r.version, verification_id=r.verification_id, experiment_number=e.number if e else 0,
        outcome=v.outcome if v else "", lineage_complete=r.lineage_complete, html_digest=r.html_digest,
        pdf_digest=r.pdf_digest, created_at=r.created_at, project_id=r.project_id, project_name=project_name,
    )  # fmt: skip


@router.get("/reports", tags=["Reports"])
def all_reports(user: CurrentUser, db: Db, page: Paged) -> sc.Page[sc.ReportOut]:
    where = GeneratedReport.project_id.in_(access.visible_projects(user))
    total = db.scalar(select(func.count(GeneratedReport.id)).where(where)) or 0
    rows = db.execute(select(GeneratedReport, Project.name).join(Project, Project.id == GeneratedReport.project_id)
                      .where(where).order_by(GeneratedReport.created_at.desc()).limit(page.limit).offset(page.offset)).all()  # fmt: skip
    return sc.Page(
        items=[_report(db, r, n) for r, n in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(P + "/reports", tags=["Reports"])
def project_reports(project_id: str, user: CurrentUser, db: Db) -> list[sc.ReportOut]:
    p = access.require_project(db, user, project_id)
    rows = db.scalars(
        select(GeneratedReport)
        .where(GeneratedReport.project_id == p.id)
        .order_by(GeneratedReport.version.desc())
    )
    return [_report(db, r, p.name) for r in rows]


@router.post(P + "/reports", status_code=201, tags=["Reports"])
def generate_report(project_id: str, body: sc.ReportIn, user: CurrentUser, db: Db) -> sc.ReportOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    r = reports.generate(db, _verification(db, project_id, body.verification_id), user)
    db.commit()
    return _report(db, r, p.name)


@router.get(P + "/reports/{report_id}/{kind}", tags=["Reports"])
def download_report(project_id: str, report_id: str, kind: str, user: CurrentUser, db: Db,
                    inline: Annotated[bool, Query()] = False) -> Response:  # fmt: skip
    access.require_project(db, user, project_id)
    r = db.get(GeneratedReport, report_id)
    if r is None or r.project_id != project_id or kind not in {"html", "pdf"}:
        raise NotFound("Report not found.")
    digest = r.html_digest if kind == "html" else r.pdf_digest
    where = "inline" if inline else "attachment"
    headers = {
        "Content-Disposition": f'{where}; filename="replicalab-report-v{r.version}.{kind}"',
        "X-Content-SHA256": digest,
    }
    if kind == "html":
        headers["Content-Security-Policy"] = (
            "sandbox; default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'"
        )
    media = "text/html; charset=utf-8" if kind == "html" else "application/pdf"
    return Response(Storage().read(digest), media_type=media, headers=headers)
