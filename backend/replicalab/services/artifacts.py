"""Datasets and repositories attached to a project."""

from __future__ import annotations

import io
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from replicalab.agents import runtime, team
from replicalab.artifacts import datasets as ds
from replicalab.artifacts import repository as rp
from replicalab.core.config import get_settings
from replicalab.core.errors import Conflict, Invalid, NotFound
from replicalab.core.storage import Storage
from replicalab.db.models import (
    Dataset,
    DatasetVersion,
    Methodology,
    Project,
    Repository,
    RepositorySnapshot,
    User,
)
from replicalab.providers import datasets as dataset_providers
from replicalab.providers import github
from replicalab.services import audit, papers

_FILENAME = re.compile(r"[^\w.()-]+")
OPEN_LICENSES = ("cc0", "cc-by", "cc by", "mit", "bsd", "apache", "odc", "public domain", "pddl",
                 "odbl")  # fmt: skip


def safe_name(name: str, fallback: str = "file") -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return _FILENAME.sub("_", base).strip("._")[:120] or fallback


def license_note(text: str) -> dict[str, str]:
    low = text.lower().strip()
    if not low or low in {"unknown", "noassertion", "unrecognised"}:
        return {"state": "UNKNOWN", "text": "No license is recorded. Being downloadable does not "
                "mean every use is allowed."}  # fmt: skip
    if "nc" in re.split(r"[\s_-]", low) or "noncommercial" in low.replace("-", ""):
        return {"state": "RESTRICTED", "text": "Non-commercial use only."}
    if "nd" in re.split(r"[\s_-]", low):
        return {"state": "RESTRICTED", "text": "Changed versions may not be shared."}
    if low.startswith(OPEN_LICENSES):
        by = low.startswith(("cc-by", "cc by"))
        return {"state": "OPEN", "text": "Open license." + (" Attribution is required." if by else "")}  # fmt: skip
    return {"state": "REVIEW", "text": "Read this license before sharing data or results."}


# --- Datasets ---------------------------------------------------------------------------


def add_dataset(
    db: Session, project: Project, user: User, *, name: str, filename: str, digest: str, size: int,
    provider: str = "upload", source_url: str = "", license_: str = "", attribution: str = "",
    label: str = "", target: str = "", metadata: dict[str, Any] | None = None,
) -> DatasetVersion:  # fmt: skip
    """Store a table as a new dataset, or as the next version of one with the same name."""
    name = name.strip()[:200] or safe_name(filename)
    dataset = db.scalar(
        select(Dataset).where(Dataset.project_id == project.id, Dataset.name == name)
    )
    if dataset is None:
        dataset = Dataset(project_id=project.id, name=name, provider=provider,
                          source_url=source_url, license=license_.strip()[:160],
                          attribution=attribution, provider_metadata=metadata or {},
                          is_synthetic=project.is_demo)  # fmt: skip
        db.add(dataset)
        db.flush()
    frame = ds.load(Storage().path(digest), filename)
    target = target.strip() or ds.guess_target(frame)
    same = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset.id, DatasetVersion.digest == digest,
            DatasetVersion.target == target,
        ).limit(1)
    )  # fmt: skip
    if same:
        raise Conflict("This exact file is already stored.", code="duplicate_dataset",
                       details={"dataset_id": dataset.id})  # fmt: skip
    analysis = ds.analyze(frame, target)
    version = DatasetVersion(
        dataset_id=dataset.id,
        version=audit.next_number(db, DatasetVersion.version, DatasetVersion.dataset_id == dataset.id),
        label=label or (metadata or {}).get("revision", "")[:12], filename=safe_name(filename),
        digest=digest, size=size, rows=frame.shape[0], columns=frame.shape[1], target=target,
        profile=ds.profile(frame), analysis=analysis,
    )  # fmt: skip
    db.add(version)
    db.flush()
    audit.record(db, project.id, "dataset.added", f"Stored {name}, version {version.version}.",
                 actor=user, subject=("dataset", dataset.id),
                 data={"sha256": digest, "rows": version.rows, "source": source_url,
                       "provider": provider})  # fmt: skip
    analyse_dataset(db, project.id, version)
    return version


def dataset_report(db: Session, version_id: str) -> dict[str, Any]:
    v = get_dataset_version(db, version_id)
    warnings = [
        c["explanation"] for c in v.analysis["checks"] if c["state"] in {"WARNING", "DETECTED"}
    ]
    m = papers.latest(db, v.dataset.project_id)
    ok, text = None, "There is no methodology to compare with yet."
    if m:
        fields = papers.fields_of(m)
        rows = (fields.get("sample_count") or {}).get("value")
        cols = (fields.get("feature_count") or {}).get("value")
        used = v.columns - (1 if v.target else 0)
        problems = []
        if rows is not None and rows != v.rows:
            problems.append(f"the paper reports {rows} rows and the file has {v.rows}")
        if cols is not None and cols != used:
            problems.append(f"the paper reports {cols} features and the file has {used}")
        if rows is None and cols is None:
            text = "The paper gives no sizes to compare with."
        else:
            ok = not problems
            text = ("Rows and features match the paper." if ok
                    else "The data does not fit the paper: " + " and ".join(problems) + ".")  # fmt: skip
    return {"rows": v.rows, "columns": v.columns, "target": v.target, "warnings": warnings,
            "compatible": ok, "compatibility": text}  # fmt: skip


def analyse_dataset(db: Session, project_id: str, version: DatasetVersion) -> team.DatasetReport:
    return runtime.execute(
        db, team.DATASET_ANALYST, team.DatasetTask(dataset_version_id=version.id),
        project_id=project_id, subject_id=version.id,
        tools={"read_dataset": lambda i: dataset_report(db, i)},
    )  # fmt: skip


def get_dataset_version(
    db: Session, version_id: str, project_id: str | None = None
) -> DatasetVersion:
    v = db.get(DatasetVersion, version_id)
    if v is None or (project_id and v.dataset.project_id != project_id):
        raise NotFound("Dataset not found.")
    return v


def retarget(db: Session, project: Project, user: User, version: DatasetVersion, target: str) -> DatasetVersion:  # fmt: skip
    """Choosing another target changes the analysis, so it makes a new version of the record."""
    return add_dataset(
        db, project, user, name=version.dataset.name, filename=version.filename,
        digest=version.digest, size=version.size, target=target, label=version.label,
    )  # fmt: skip


def import_huggingface(db: Session, project: Project, user: User, dataset: str, path: str, target: str) -> DatasetVersion:  # fmt: skip
    info = dataset_providers.huggingface(dataset)
    if not path:
        if len(info["tabular_files"]) != 1:
            raise Invalid("Choose which file to import.", code="choose_file",
                          details={"files": info["tabular_files"]})  # fmt: skip
        path = info["tabular_files"][0]
    body = dataset_providers.huggingface_file(info, path)
    digest, size = Storage().put_bytes(body)
    return add_dataset(
        db, project, user, name=info["id"], filename=path, digest=digest, size=size,
        provider="huggingface", source_url=info["url"], license_=info["license"], target=target,
        metadata=info,
    )  # fmt: skip


def import_url(db: Session, project: Project, user: User, url: str, license_: str, target: str) -> DatasetVersion:  # fmt: skip
    name, body = dataset_providers.direct(url)
    digest, size = Storage().put_bytes(body)
    return add_dataset(db, project, user, name=safe_name(name), filename=name, digest=digest,
                       size=size, provider="url", source_url=url, license_=license_, target=target)  # fmt: skip


# --- Repositories -----------------------------------------------------------------------


def add_github(db: Session, project: Project, user: User, url: str) -> RepositorySnapshot:
    ref = github.parse_url(url)
    info = github.metadata(ref)
    archive = github.download(ref, info["commit_sha"])
    return add_snapshot(
        db, project, user, archive, provider="github", name=info["full_name"],
        url=f"https://github.com/{info['full_name']}", commit=info["commit_sha"],
        ref=info["requested_ref"], branch=info["default_branch"], license_=info["license"],
        metadata=info,
    )  # fmt: skip


def add_snapshot(
    db: Session, project: Project, user: User, archive: bytes, *, provider: str, name: str,
    url: str = "", commit: str = "", ref: str = "", branch: str = "", license_: str = "",
    metadata: dict[str, Any] | None = None,
) -> RepositorySnapshot:  # fmt: skip
    inspection = rp.inspect(archive)
    digest, size = Storage().put_stream(io.BytesIO(archive), get_settings().max_archive_bytes)
    repo = db.scalar(select(Repository).where(Repository.project_id == project.id,
                                              Repository.name == name,
                                              Repository.provider == provider))  # fmt: skip
    if repo is None:
        repo = Repository(project_id=project.id, provider=provider, name=name[:200], url=url,
                          default_branch=branch, license=license_ or inspection["license"],
                          provider_metadata=metadata or {})  # fmt: skip
        db.add(repo)
        db.flush()
    existing = db.scalar(
        select(RepositorySnapshot).where(RepositorySnapshot.repository_id == repo.id,
                                         RepositorySnapshot.archive_digest == digest)
    )  # fmt: skip
    if existing or (commit and db.scalar(
        select(RepositorySnapshot).where(RepositorySnapshot.repository_id == repo.id,
                                         RepositorySnapshot.commit_sha == commit))):  # fmt: skip
        raise Conflict("This snapshot is already stored.", code="duplicate_snapshot")
    snapshot = RepositorySnapshot(
        repository_id=repo.id, commit_sha=commit, requested_ref=ref, archive_digest=digest,
        size=size, file_count=inspection["file_count"], inspection=inspection,
    )  # fmt: skip
    db.add(snapshot)
    db.flush()
    audit.record(db, project.id, "repository.snapshot", f"Stored a snapshot of {name}.", actor=user,
                 subject=("repository", repo.id), data={"commit": commit, "sha256": digest})  # fmt: skip
    inspect_snapshot(db, project.id, snapshot)
    return snapshot


def _inspection(s: RepositorySnapshot) -> dict[str, Any]:
    """The stored inspection never changes. One of an older release is made again for comparing."""
    if s.inspection.get("inspector") == rp.INSPECTOR:
        return s.inspection
    return rp.inspect(Storage().path(s.archive_digest))


def compare_snapshot(db: Session, snapshot_id: str) -> dict[str, Any]:
    s = get_snapshot(db, snapshot_id)
    m = papers.latest(db, s.repository.project_id)
    s.comparison = rp.compare(_inspection(s), papers.fields_of(m) if m else {}) | {
        "inspector": rp.INSPECTOR,
        "methodology_id": m.id if m else None,
        "methodology_version": m.version if m else None,
    }
    db.flush()
    return {
        "files": s.file_count, "entrypoints": s.inspection["entrypoints"][:50],
        "models": sorted({x["model"] for x in s.inspection["models"]}),
        "matches": s.comparison["matches"], "mismatches": s.comparison["mismatches"],
        "missing_components": [x["component"] for x in s.comparison["missing_components"]],
        "leaks": len(s.inspection["leaks"]),
    }  # fmt: skip


def inspect_snapshot(db: Session, project_id: str, snapshot: RepositorySnapshot) -> None:
    runtime.execute(
        db, team.REPOSITORY_INSPECTOR, team.SnapshotTask(snapshot_id=snapshot.id),
        project_id=project_id, subject_id=snapshot.id,
        tools={"inspect_snapshot": lambda i: compare_snapshot(db, i)},
    )  # fmt: skip


def get_snapshot(
    db: Session, snapshot_id: str, project_id: str | None = None
) -> RepositorySnapshot:
    s = db.get(RepositorySnapshot, snapshot_id)
    if s is None or (project_id and s.repository.project_id != project_id):
        raise NotFound("Repository snapshot not found.")
    return s


def refresh_comparisons(db: Session, project_id: str) -> None:
    """Compare stored snapshots again after the methodology has changed."""
    for repo in db.scalars(select(Repository).where(Repository.project_id == project_id)):
        if repo.snapshots:
            compare_snapshot(db, repo.snapshots[-1].id)


def adopt(
    db: Session, project: Project, user: User, snapshot: RepositorySnapshot, keys: list[str]
) -> Methodology:
    """Fill gaps of the paper with what the authors' code does, and say where each value is from.

    The values come from the stored inspection, never from the request, so a source cannot be made up.
    """
    base = papers.latest(db, project.id)
    if base is None:
        raise Conflict("Add a methodology first.", code="no_methodology")
    rows = {r["key"]: r for r in rp.compare(_inspection(snapshot), papers.fields_of(base))["rows"]}
    commit = f" at commit {snapshot.commit_sha[:10]}" if snapshot.commit_sha else ""
    changes = []
    for key in dict.fromkeys(keys):
        row = rows.get(key)
        if row is None or row["state"] != "CODE_ONLY" or isinstance(row["code"], list):
            raise Conflict(
                "Only a setting that the paper leaves open and the code sets to one value can be taken over.",
                code="not_adoptable", details={"field": key},
            )  # fmt: skip
        e = row["evidence"][0]
        changes.append({
            "key": key, "value": [row["code"]] if key == "seeds" else row["code"],
            "explanation": f"The paper leaves this open. The code of {snapshot.repository.name} uses it in "
                           f"{e['file']}, line {e['line']}{commit}: {e['code']}",
        })  # fmt: skip
    m = papers.revise(db, base, user, changes=changes, results=None,
                      note=f"Settings taken from the code of {snapshot.repository.name}")  # fmt: skip
    refresh_comparisons(db, project.id)
    return m
