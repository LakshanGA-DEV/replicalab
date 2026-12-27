"""Papers, methodology, knowledge graph, datasets and repositories."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Form, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from replicalab.api import schemas as sc
from replicalab.api.deps import CurrentUser, Db, Paged, Upload, store_upload
from replicalab.core.config import get_settings
from replicalab.core.enums import PaperState
from replicalab.core.errors import Conflict, Invalid, NotFound, TooLarge, Unavailable
from replicalab.core.storage import Storage
from replicalab.db.models import (
    AgentExecution,
    Dataset,
    DatasetVersion,
    Methodology,
    Paper,
    Project,
    Repository,
    RepositorySnapshot,
    ResearchClaim,
    StateTransition,
    User,
)
from replicalab.extraction.catalogue import affects_run, spec_for
from replicalab.providers import datasets as dataset_providers
from replicalab.services import access, artifacts, audit, graph, papers, verification
from replicalab.services.access import Can
from replicalab.verification.metrics import METRICS, PUBLISHED_ONLY

router = APIRouter(prefix="/projects/{project_id}")
library = APIRouter()  # The same material over every project the user can see.


# --- Papers ---


def _history(db: Session, entity_id: str) -> list[sc.TransitionOut]:
    rows = db.scalars(
        select(StateTransition)
        .where(StateTransition.entity_id == entity_id)
        .order_by(StateTransition.created_at)
    )
    return [sc.TransitionOut.model_validate(r) for r in rows]


@router.get("/papers", tags=["Papers"])
def list_papers(project_id: str, user: CurrentUser, db: Db) -> list[sc.PaperOut]:
    access.require_project(db, user, project_id)
    rows = db.scalars(
        select(Paper).where(Paper.project_id == project_id).order_by(Paper.created_at.desc())
    )
    return [sc.PaperOut.model_validate(p) for p in rows]


@router.post("/papers/upload", status_code=202, tags=["Papers"])
def upload_paper(project_id: str, file: Upload, user: CurrentUser, db: Db) -> sc.PaperOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    if file.file.read(1024).find(b"%PDF-") < 0:
        raise Invalid("This file is not a PDF.", code="not_a_pdf")
    file.file.seek(0)
    digest, size = store_upload(file, get_settings().max_paper_bytes)
    paper = papers.start(
        db, p, user, source_type="upload", digest=digest, size=size,
        source_ref=artifacts.safe_name(file.filename or "paper.pdf"),
    )  # fmt: skip
    db.commit()
    return sc.PaperOut.model_validate(paper)


@router.post("/papers/reference", status_code=202, tags=["Papers"])
def add_reference(project_id: str, body: sc.ReferenceIn, user: CurrentUser, db: Db) -> sc.PaperOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    kind, value = papers.classify_reference(body.reference)
    paper = papers.start(db, p, user, source_type=kind, source_ref=value)
    db.commit()
    return sc.PaperOut.model_validate(paper)


@router.get("/papers/{paper_id}", tags=["Papers"])
def get_paper(project_id: str, paper_id: str, user: CurrentUser, db: Db) -> sc.PaperDetail:
    access.require_project(db, user, project_id)
    paper = papers.get_paper(db, project_id, paper_id)
    claims = db.scalars(select(ResearchClaim).where(ResearchClaim.paper_id == paper.id))
    base = sc.PaperOut.model_validate(paper).model_dump()
    return sc.PaperDetail(
        **base,
        sections=[sc.SectionOut.model_validate(s) for s in paper.sections],
        claims=[sc.ClaimOut.model_validate(c) for c in claims],
        history=_history(db, paper.id),
    )


@router.post("/papers/{paper_id}/retry", status_code=202, tags=["Papers"])
def retry_paper(project_id: str, paper_id: str, user: CurrentUser, db: Db) -> sc.PaperOut:
    access.require_project(db, user, project_id, Can.EDIT)
    paper = papers.get_paper(db, project_id, paper_id)
    if paper.state != PaperState.FAILED:
        raise Conflict("Only a failed paper can be read again.")
    attempts = sum(h.to_state == "FAILED" for h in _history(db, paper.id))
    papers.submit(db, paper, attempts + 1)
    audit.record(db, project_id, "paper.retried", "Asked to read the paper again.", actor=user, subject=("paper", paper.id))  # fmt: skip
    db.commit()
    return sc.PaperOut.model_validate(paper)


@router.get("/evidence", tags=["Evidence"])
def list_evidence(project_id: str, user: CurrentUser, db: Db) -> list[dict[str, Any]]:
    """Every value of the newest methodology with the passage it rests on."""
    access.require_project(db, user, project_id)
    m = papers.latest(db, project_id)
    if m is None:
        return []
    rows = [(f.key, f.label, f.value, f.state, f.evidence) for f in m.fields if f.evidence]
    rows += [
        (r.metric, f"Published {r.metric}", r.value, r.state, r.evidence)
        for r in m.results
        if r.evidence
    ]
    return [
        {"key": k, "label": label, "value": v, "state": s, "evidence": sc.EvidenceOut.model_validate(e).model_dump()}
        for k, label, v, s, e in rows
    ]  # fmt: skip


# --- Methodology ---


def methodology_out(db: Session, m: Methodology) -> sc.MethodologyOut:
    fields = []
    values = {f.key: f.value for f in m.fields}
    for f in m.fields:
        out = sc.FieldOut.model_validate(f)
        out.kind, out.affects_run = spec_for(f.key).kind, affects_run(f.key, values)
        fields.append(out)
    newest = papers.latest(db, m.project_id)
    last = db.scalars(
        select(AgentExecution).where(
            AgentExecution.subject_id == m.id, AgentExecution.agent == "methodology_auditor",
            AgentExecution.state == "SUCCEEDED",
        ).order_by(AgentExecution.created_at.desc()).limit(1)
    ).first()  # fmt: skip
    return sc.MethodologyOut(
        id=m.id, version=m.version, parent_id=m.parent_id, note=m.note, created_at=m.created_at,
        approved_at=m.approved_at, is_latest=newest is not None and newest.id == m.id, fields=fields,
        results=[sc.ResultOut.model_validate(r) for r in m.results], audit=last.output if last else None,
    )  # fmt: skip


def _methodology(db: Session, project_id: str, methodology_id: str) -> Methodology:
    m = (
        papers.latest(db, project_id)
        if methodology_id == "latest"
        else db.get(Methodology, methodology_id)
    )
    if m is None or m.project_id != project_id:
        raise NotFound("There is no methodology yet.", code="no_methodology")
    return m


@router.get("/methodologies", tags=["Methodology"])
def list_methodologies(
    project_id: str, user: CurrentUser, db: Db
) -> list[sc.MethodologyVersionOut]:
    access.require_project(db, user, project_id)
    rows = db.scalars(select(Methodology).where(Methodology.project_id == project_id).order_by(Methodology.version.desc())).all()  # fmt: skip
    people = {
        u.id: u.name
        for u in db.scalars(select(User).where(User.id.in_([m.created_by for m in rows])))
    }
    return [
        sc.MethodologyVersionOut(id=m.id, version=m.version, note=m.note, created_at=m.created_at,
                                 approved_at=m.approved_at, author=people.get(m.created_by, "Research Analyst"))
        for m in rows
    ]  # fmt: skip


@router.post("/methodologies", status_code=201, tags=["Methodology"])
def start_by_hand(project_id: str, user: CurrentUser, db: Db) -> sc.MethodologyOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    m = papers.blank(db, p, user)
    db.commit()
    return methodology_out(db, m)


@router.get("/methodologies/{methodology_id}", tags=["Methodology"])
def get_methodology(
    project_id: str, methodology_id: str, user: CurrentUser, db: Db
) -> sc.MethodologyOut:
    access.require_project(db, user, project_id)
    return methodology_out(db, _methodology(db, project_id, methodology_id))


@router.post("/methodologies/revise", status_code=201, tags=["Methodology"])
def revise(
    project_id: str, body: sc.MethodologyRevision, user: CurrentUser, db: Db
) -> sc.MethodologyOut:
    access.require_project(db, user, project_id, Can.EDIT)
    base = _methodology(db, project_id, body.base_id)
    m = papers.revise(
        db, base, user, changes=[c.model_dump() for c in body.changes], note=body.note,
        results=[r.model_dump() for r in body.results] if body.results is not None else None,
        targets=body.targets,
    )  # fmt: skip
    db.commit()
    verification.audit_methodology(db, m)
    artifacts.refresh_comparisons(db, project_id)
    db.commit()
    return methodology_out(db, m)


@router.post("/methodologies/{methodology_id}/approve", tags=["Methodology"])
def approve_methodology(
    project_id: str, methodology_id: str, user: CurrentUser, db: Db
) -> sc.MethodologyOut:
    access.require_project(db, user, project_id, Can.EDIT)
    m = _methodology(db, project_id, methodology_id)
    papers.approve(db, m, user)
    db.commit()
    return methodology_out(db, m)


@router.get("/graph", tags=["Methodology"])
def knowledge_graph(project_id: str, user: CurrentUser, db: Db) -> sc.GraphOut:
    return sc.GraphOut(**graph.build(db, access.require_project(db, user, project_id)))


# --- Datasets ---


def dataset_out(db: Session, v: DatasetVersion) -> sc.DatasetVersionOut:
    d = v.dataset
    report = artifacts.dataset_report(db, v.id)
    return sc.DatasetVersionOut(
        id=v.id, dataset_id=d.id, name=d.name, provider=d.provider, source_url=d.source_url, license=d.license,
        license_note=artifacts.license_note(d.license), attribution=d.attribution, is_synthetic=d.is_synthetic,
        version=v.version, label=v.label, filename=v.filename, digest=v.digest, size=v.size, rows=v.rows,
        columns=v.columns, target=v.target, created_at=v.created_at, compatible=report["compatible"],
        compatibility=report["compatibility"], profile=v.profile, analysis=v.analysis,
    )  # fmt: skip


@router.get("/datasets", tags=["Datasets"])
def list_datasets(project_id: str, user: CurrentUser, db: Db) -> list[sc.DatasetVersionOut]:
    access.require_project(db, user, project_id)
    rows = db.scalars(select(DatasetVersion).join(DatasetVersion.dataset).where(Dataset.project_id == project_id)
                      .order_by(DatasetVersion.created_at.desc()))  # fmt: skip
    return [dataset_out(db, v) for v in rows]


@router.post("/datasets/upload", status_code=201, tags=["Datasets"])
def upload_dataset(
    project_id: str, file: Upload, user: CurrentUser, db: Db,
    name: Annotated[str, Form(max_length=200)] = "", target: Annotated[str, Form(max_length=200)] = "",
    license: Annotated[str, Form(max_length=160)] = "", source_url: Annotated[str, Form(max_length=2000)] = "",
    attribution: Annotated[str, Form(max_length=2000)] = "", label: Annotated[str, Form(max_length=80)] = "",
) -> sc.DatasetVersionOut:  # fmt: skip
    p = access.require_project(db, user, project_id, Can.EDIT)
    digest, size = store_upload(file, get_settings().max_dataset_bytes)
    filename = artifacts.safe_name(file.filename or "data.csv", "data.csv")
    v = artifacts.add_dataset(
        db, p, user, name=name or filename.rsplit(".", 1)[0], filename=filename, digest=digest, size=size,
        license_=license, source_url=source_url, attribution=attribution, target=target, label=label,
    )  # fmt: skip
    db.commit()
    return dataset_out(db, v)


@router.post("/datasets/import", status_code=201, tags=["Datasets"])
def import_dataset(
    project_id: str, body: sc.DatasetReferenceIn, user: CurrentUser, db: Db
) -> sc.DatasetVersionOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    if body.provider == "huggingface":
        v = artifacts.import_huggingface(db, p, user, body.reference, body.file, body.target)
    elif body.provider == "url":
        v = artifacts.import_url(db, p, user, body.reference, body.license, body.target)
    else:
        info = dataset_providers.kaggle(body.reference)
        raise Unavailable(
            f"Kaggle lists {info['id']} (license: {info['license'] or 'not stated'}). Direct import is not "
            "supported. Download the file from Kaggle and upload it here.", code="manual_download",
        )  # fmt: skip
    db.commit()
    return dataset_out(db, v)


@router.post("/datasets/{version_id}/target", status_code=201, tags=["Datasets"])
def choose_target(
    project_id: str, version_id: str, body: sc.TargetIn, user: CurrentUser, db: Db
) -> sc.DatasetVersionOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    v = artifacts.retarget(
        db, p, user, artifacts.get_dataset_version(db, version_id, project_id), body.target
    )
    db.commit()
    return dataset_out(db, v)


@router.get("/datasets/{version_id}/preview", tags=["Datasets"])
def preview_dataset(
    project_id: str,
    version_id: str,
    user: CurrentUser,
    db: Db,
    rows: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    access.require_project(db, user, project_id)
    from replicalab.artifacts.datasets import load

    v = artifacts.get_dataset_version(db, version_id, project_id)
    frame = load(Storage().path(v.digest), v.filename).head(rows)
    return {
        "columns": list(frame.columns),
        "rows": frame.astype("string").fillna("").values.tolist(),
    }


# --- Repositories ---


def snapshot_out(s: RepositorySnapshot) -> sc.SnapshotOut:
    r = s.repository
    return sc.SnapshotOut(
        id=s.id, repository_id=r.id, name=r.name, provider=r.provider, url=r.url, license=r.license,
        license_note=artifacts.license_note(r.license), default_branch=r.default_branch, commit_sha=s.commit_sha,
        requested_ref=s.requested_ref, archive_digest=s.archive_digest, size=s.size, file_count=s.file_count,
        created_at=s.created_at, metadata=r.provider_metadata, inspection=s.inspection, comparison=s.comparison,
    )  # fmt: skip


@router.get("/repositories", tags=["Repositories"])
def list_repositories(project_id: str, user: CurrentUser, db: Db) -> list[sc.SnapshotOut]:
    access.require_project(db, user, project_id)
    rows = db.scalars(select(RepositorySnapshot).join(RepositorySnapshot.repository).where(
        Repository.project_id == project_id).order_by(RepositorySnapshot.created_at.desc()))  # fmt: skip
    return [snapshot_out(s) for s in rows]


@router.post("/repositories/github", status_code=201, tags=["Repositories"])
def add_github(project_id: str, body: sc.RepositoryIn, user: CurrentUser, db: Db) -> sc.SnapshotOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    s = artifacts.add_github(db, p, user, body.url)
    db.commit()
    return snapshot_out(s)


@router.post("/repositories/upload", status_code=201, tags=["Repositories"])
def upload_repository(project_id: str, file: Upload, user: CurrentUser, db: Db) -> sc.SnapshotOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    limit = get_settings().max_archive_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise TooLarge(f"The archive is larger than {limit >> 20} MB.")
    name = artifacts.safe_name(file.filename or "source.zip").removesuffix(".zip")
    s = artifacts.add_snapshot(db, p, user, data, provider="upload", name=name)
    db.commit()
    return snapshot_out(s)


@router.post("/repositories/{snapshot_id}/adopt", status_code=201, tags=["Repositories"])
def adopt_settings(
    project_id: str, snapshot_id: str, body: sc.AdoptIn, user: CurrentUser, db: Db
) -> sc.MethodologyOut:
    p = access.require_project(db, user, project_id, Can.EDIT)
    m = artifacts.adopt(db, p, user, artifacts.get_snapshot(db, snapshot_id, project_id), body.keys)
    db.commit()
    verification.audit_methodology(db, m)
    db.commit()
    return methodology_out(db, m)


@router.get("/repositories/{snapshot_id}/file", tags=["Repositories"])
def read_file(
    project_id: str, snapshot_id: str, path: str, user: CurrentUser, db: Db
) -> sc.FileOut:
    access.require_project(db, user, project_id)
    from replicalab.artifacts.repository import read_text

    s = artifacts.get_snapshot(db, snapshot_id, project_id)
    return sc.FileOut(path=path, text=read_text(Storage().path(s.archive_digest), path, 300_000))


@router.get("/metrics", tags=["Metrics"])
def metric_catalogue(project_id: str, user: CurrentUser, db: Db) -> list[sc.MetricOut]:
    access.require_project(db, user, project_id)
    return [sc.MetricOut(**m.as_dict()) for m in (*METRICS.values(), *PUBLISHED_ONLY.values())]


@library.get("/datasets", tags=["Datasets"])
def all_datasets(user: CurrentUser, db: Db, page: Paged) -> sc.Page[sc.LibraryItem]:
    where = Dataset.project_id.in_(access.visible_projects(user))
    total = db.scalar(
        select(func.count(DatasetVersion.id)).join(DatasetVersion.dataset).where(where)
    )
    rows = db.execute(select(DatasetVersion, Project).join(DatasetVersion.dataset)
                      .join(Project, Project.id == Dataset.project_id).where(where)
                      .order_by(DatasetVersion.created_at.desc()).limit(page.limit).offset(page.offset))  # fmt: skip
    items = []
    for v, p in rows:
        flagged = sum(c["state"] in {"WARNING", "DETECTED"} for c in v.analysis["checks"])
        items.append(sc.LibraryItem(
            id=v.id, project_id=p.id, project_name=p.name, name=v.dataset.name, provider=v.dataset.provider,
            license=v.dataset.license, license_state=artifacts.license_note(v.dataset.license)["state"],
            detail=f"{v.rows:,} rows, {v.columns} columns", revision=f"Version {v.version}", digest=v.digest,
            size=v.size, warnings=flagged, created_at=v.created_at,
        ))  # fmt: skip
    return sc.Page(items=items, total=total or 0, limit=page.limit, offset=page.offset)


@library.get("/repositories", tags=["Repositories"])
def all_repositories(user: CurrentUser, db: Db, page: Paged) -> sc.Page[sc.LibraryItem]:
    where = Repository.project_id.in_(access.visible_projects(user))
    total = db.scalar(
        select(func.count(RepositorySnapshot.id)).join(RepositorySnapshot.repository).where(where)
    )
    rows = db.execute(select(RepositorySnapshot, Project).join(RepositorySnapshot.repository)
                      .join(Project, Project.id == Repository.project_id).where(where)
                      .order_by(RepositorySnapshot.created_at.desc()).limit(page.limit).offset(page.offset))  # fmt: skip
    items = [sc.LibraryItem(
        id=s.id, project_id=p.id, project_name=p.name, name=s.repository.name, provider=s.repository.provider,
        license=s.repository.license, license_state=artifacts.license_note(s.repository.license)["state"],
        detail=f"{s.file_count} files", revision=s.commit_sha[:10] or "Uploaded archive", digest=s.archive_digest,
        size=s.size, warnings=s.comparison.get("mismatches", 0) + len(s.inspection["leaks"]), created_at=s.created_at,
    ) for s, p in rows]  # fmt: skip
    return sc.Page(items=items, total=total or 0, limit=page.limit, offset=page.offset)
