"""Backup, restore and retention."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from replicalab import __version__
from replicalab.core.config import get_settings
from replicalab.core.storage import Storage, sha256_file
from replicalab.db.models import (
    Artifact,
    AuditEvent,
    Base,
    DatasetVersion,
    Experiment,
    ExperimentRun,
    GeneratedReport,
    Job,
    Notification,
    Paper,
    Project,
    RepositorySnapshot,
    UserSession,
    utcnow,
)
from replicalab.db.session import get_engine, reset_engine, session_scope
from replicalab.services import audit


def _pg(url: Any) -> tuple[list[str], dict[str, str]]:
    args = [
        "-h",
        url.host or "localhost",
        "-p",
        str(url.port or 5432),
        "-U",
        url.username or "postgres",
    ]
    return args, {**os.environ, "PGPASSWORD": url.password or ""}


def _dump(target: Path) -> str:
    url = make_url(get_settings().database_url)
    if url.get_backend_name() == "sqlite":
        file = target / "database.sqlite"
        with sqlite3.connect(str(url.database)) as source, sqlite3.connect(file) as copy:
            source.backup(copy)
        copy.close()
        return file.name
    args, env = _pg(url)
    file = target / "database.dump"
    subprocess.run(
        ["pg_dump", *args, "-Fc", "-f", str(file), str(url.database)], env=env, check=True
    )
    return file.name


def counts() -> dict[str, int]:
    with session_scope() as db:
        return {
            t.name: int(db.scalar(select(func.count()).select_from(t)) or 0)
            for t in Base.metadata.sorted_tables
        }


def backup(folder: Path, keep: int = 14) -> Path:
    """Database first, then blobs. Blobs never change, so every row's file is included."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
    work = folder / f"replicalab-{stamp}"
    work.mkdir(parents=True, mode=0o700)
    rows = counts()
    database = _dump(work)
    root = get_settings().storage_dir
    with tarfile.open(work / "storage.tar", "w") as tar:
        for path in sorted(root.glob("??/*")) if root.exists() else []:
            tar.add(path, arcname=path.relative_to(root).as_posix())
    manifest = {
        "schema": "replicalab.backup/1", "version": __version__, "created_at": datetime.now(UTC).isoformat(),
        "database": database, "rows": rows,
        "sha256": {n: sha256_file(work / n) for n in (database, "storage.tar")},
    }  # fmt: skip
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2))
    for old in sorted(folder.glob("replicalab-*"))[:-keep]:
        shutil.rmtree(old)
    return work


def check_backup(work: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads((work / "manifest.json").read_text())
    for name, digest in manifest["sha256"].items():
        if sha256_file(work / name) != digest:
            raise ValueError(f"{name} is damaged.")
    return manifest


def restore(work: Path) -> dict[str, Any]:
    """Restore into an EMPTY installation, then verify rows, files and audit chains."""
    manifest = check_backup(work)
    s, url = get_settings(), make_url(get_settings().database_url)
    if s.storage_dir.exists() and any(s.storage_dir.glob("??/*")):
        raise ValueError("The storage folder is not empty. Restore into a new installation.")
    reset_engine()
    if url.get_backend_name() == "sqlite":
        target = Path(str(url.database))
        if target.exists():
            raise ValueError("The database file already exists. Restore into a new installation.")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(work / manifest["database"], target)
    else:
        args, env = _pg(url)
        subprocess.run(
            ["pg_restore", *args, "--no-owner", "--exit-on-error", "-d", str(url.database), str(work / manifest["database"])],
            env=env, check=True,
        )  # fmt: skip
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(work / "storage.tar") as tar:
        tar.extractall(s.storage_dir, filter="data")
    return verify_installation(manifest["rows"])


def verify_installation(expected: dict[str, int] | None = None) -> dict[str, Any]:
    """Row counts, every referenced file's checksum, and every audit chain."""
    get_engine()
    rows, storage = counts(), Storage()
    wrong = {k: [v, rows.get(k)] for k, v in (expected or {}).items() if rows.get(k) != v}
    with session_scope() as db:
        digests = referenced(db)
        missing = [d for d in digests if not storage.verify(d)]
        broken = [
            p for p in db.scalars(select(Project.id)) if not audit.verify_chain(db, p)["intact"]
        ]
    return {"ok": not (wrong or missing or broken), "rows_changed": wrong, "files": len(digests),
            "files_damaged": missing, "audit_chains_broken": broken}  # fmt: skip


def referenced(db: Session) -> set[str]:
    columns = (Paper.file_digest, DatasetVersion.digest, RepositorySnapshot.archive_digest, Artifact.digest,
               GeneratedReport.html_digest, GeneratedReport.pdf_digest)  # fmt: skip
    return {d for c in columns for d in db.scalars(select(c).distinct()) if d}


def purge(days: int = 30) -> dict[str, int]:
    """Erase projects deleted longer ago than the retention period, and files nobody refers to.

    Projects that still exist keep all their records, including failed runs.
    """
    limit, removed = (
        utcnow() - timedelta(days=days),
        {"projects": 0, "files": 0, "jobs": 0, "notifications": 0},
    )
    with session_scope() as db:
        for p in db.scalars(
            select(Project).where(Project.deleted_at.is_not(None), Project.deleted_at < limit)
        ):
            # Restricted references are removed first, in dependency order.
            runs = select(Experiment.id).where(Experiment.project_id == p.id)
            db.execute(delete(ExperimentRun).where(ExperimentRun.experiment_id.in_(runs)))
            from replicalab.db.models import VerificationResult

            db.execute(delete(GeneratedReport).where(GeneratedReport.project_id == p.id))
            db.execute(delete(VerificationResult).where(VerificationResult.project_id == p.id))
            db.execute(delete(Experiment).where(Experiment.project_id == p.id))
            db.execute(delete(AuditEvent).where(AuditEvent.project_id == p.id))
            db.execute(delete(Project).where(Project.id == p.id))
            removed["projects"] += 1
        old = utcnow() - timedelta(days=90)
        for key, model, where in (
            ("jobs", Job, Job.finished_at < old), ("notifications", Notification, Notification.read_at < old),
        ):  # fmt: skip
            removed[key] = db.execute(delete(model).where(where)).rowcount  # type: ignore[attr-defined]
        db.execute(delete(UserSession).where(UserSession.expires_at < utcnow()))
    with session_scope() as db:
        keep = referenced(db)
    root = get_settings().storage_dir
    recent = datetime.now(UTC).timestamp() - 86_400
    for path in root.glob("??/*") if root.exists() else []:
        # Files stored in the last day may belong to a request that has not committed yet.
        if path.name not in keep and path.stat().st_mtime < recent:
            path.unlink()
            removed["files"] += 1
    return removed
