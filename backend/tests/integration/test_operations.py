"""Backup, restore, retention, migrations, health and the command line."""

import json
import os
import subprocess
import sys
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from replicalab.api.app import create_app
from replicalab.core.config import get_settings
from replicalab.core.storage import Storage
from replicalab.db.models import Project, utcnow
from replicalab.db.session import get_engine, session_scope
from replicalab.services import operations

sqlite_only = pytest.mark.skipif(
    "TEST_DATABASE_URL" in os.environ,
    reason="PostgreSQL restore is tested by scripts/restore_drill.sh",
)


@sqlite_only
def test_a_backup_can_be_restored_elsewhere(lab, tmp_path):
    """Restores in a separate process with its own empty database and storage folder."""
    data = lab.ready()
    exp = lab.run(lab.experiment(data["id"]), lab.protocol())
    v = lab.ok("GET", "/verifications")[0]
    lab.ok("POST", "/reports", 201, json={"verification_id": v["id"]})
    folder = operations.backup(tmp_path / "backups")
    env = os.environ | {
        "REPLICALAB_DATABASE_URL": f"sqlite:///{tmp_path / 'new' / 'db.sqlite'}",
        "REPLICALAB_STORAGE_DIR": str(tmp_path / "new" / "storage"),
    }
    done = subprocess.run(
        [sys.executable, "-m", "replicalab.cli", "restore", str(folder)],
        env=env,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert result["ok"] and result["files"] > 10 and not result["rows_changed"]
    script = (
        "from replicalab.db.session import session_scope\nfrom replicalab.db.models import Experiment\n"
        f"with session_scope() as db: print(db.get(Experiment, '{exp['id']}').state)"
    )
    out = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
    assert out.stdout.strip() == "COMPLETED"
    again = subprocess.run(
        [sys.executable, "-m", "replicalab.cli", "restore", str(folder)],
        env=env,
        capture_output=True,
        text=True,
    )
    assert again.returncode != 0 and "not empty" in again.stderr


def test_damaged_backups_are_found_before_restoring(lab, tmp_path):
    lab.paper()
    folder = operations.backup(tmp_path)
    with (folder / "storage.tar").open("ab") as f:
        f.write(b"x")
    with pytest.raises(ValueError, match="damaged"):
        operations.check_backup(folder)


def test_old_backups_are_rotated(tmp_path):
    folders = [operations.backup(tmp_path, keep=2) for _ in range(4)]
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(f.name for f in folders[-2:])


def test_installation_check_finds_damaged_files(lab):
    p = lab.paper()
    assert operations.verify_installation()["ok"]
    path = Storage().path(p["file_digest"])
    path.chmod(0o600)
    original = path.read_bytes()
    path.write_bytes(b"changed")
    result = operations.verify_installation()
    path.write_bytes(original)
    assert not result["ok"] and result["files_damaged"] == [p["file_digest"]]


def test_purge_keeps_live_projects_and_shared_files(lab, files, work):
    from tests.conftest import Lab

    data = lab.ready()
    lab.run(lab.experiment(data["id"]), lab.protocol())
    other = Lab(lab.c, files, work)
    other.ready()  # The same paper and data, stored once.
    lab.ok("DELETE", "", 204, params={"confirm": "Pump study"})
    assert operations.purge(30)["projects"] == 0
    with session_scope() as db:
        db.execute(
            update(Project)
            .where(Project.id == lab.id)
            .values(deleted_at=utcnow() - timedelta(days=31))
        )
    for path in Storage().root.glob("??/*"):
        os.utime(path, (0, 0))
    removed = operations.purge(30)
    assert removed["projects"] == 1 and removed["files"] > 0
    assert Storage().verify(data["digest"])
    with session_scope() as db:
        assert db.scalars(select(Project.id)).all() == [other.id]
    assert operations.verify_installation()["ok"]


def test_models_and_migrations_agree():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from replicalab.db.models import Base

    with get_engine().connect() as c:
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
    assert diff == []


def test_health_and_metrics(client):
    assert client.get("/health/live").json()["status"] == "ok"
    assert client.get("/health/ready").status_code == 200
    text = client.get("/metrics").text
    assert "replicalab_requests_total" in text and "replicalab_workers_online" in text


def test_published_api_description_is_current():
    from replicalab.core.config import ROOT

    stored = json.loads((ROOT.parent / "frontend" / "openapi.json").read_text())
    assert stored == json.loads(json.dumps(create_app().openapi())), "Run: make types"


def test_logs_hide_secrets():
    from replicalab.core.observability import redact

    text = redact('password="hunter2" Authorization: Bearer abc.def api_key=XYZ')
    assert "hunter2" not in text and "XYZ" not in text


def test_failed_transactions_leave_nothing_behind(lab, monkeypatch):
    """An error after the first of several related writes must undo all of them."""
    from replicalab.services import jobs

    data = lab.ready()
    exp, p = lab.experiment(data["id"]), lab.protocol()
    monkeypatch.setattr(
        jobs, "enqueue", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("queue down"))
    )
    from fastapi.testclient import TestClient

    quiet = TestClient(
        lab.c.app,
        headers=dict(lab.c.headers),
        cookies=dict(lab.c.cookies),
        raise_server_exceptions=False,
    )
    r = quiet.post(
        f"/api/v1{lab.root}/experiments/{exp['id']}/approve",
        json={"protocol_id": p["id"], "accept_cost": True},
    )
    assert r.status_code == 500 and "queue down" not in r.text
    after = lab.ok("GET", f"/experiments/{exp['id']}")
    assert (
        after["state"] == "APPROVAL_REQUIRED"
        and after["runs"] == []
        and after["protocol_id"] is None
    )
    assert get_settings().environment == "testing"
