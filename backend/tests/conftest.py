"""Shared fixtures. Set TEST_DATABASE_URL to run the same tests on PostgreSQL."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="replicalab-tests-"))
os.environ.update(
    REPLICALAB_ENVIRONMENT="testing",
    REPLICALAB_DATABASE_URL=os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{ROOT / 'test.db'}",
    REPLICALAB_STORAGE_DIR=str(ROOT / "storage"),
    REPLICALAB_RUNTIME_DIR=str(ROOT / "runtime"),
    REPLICALAB_SANDBOX="process",
    REPLICALAB_RATE_LIMIT_PER_MINUTE="100000",
    REPLICALAB_AUTH_RATE_LIMIT_PER_MINUTE="1000",
    REPLICALAB_LEASE_SECONDS="30",
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from replicalab.api.app import create_app
from replicalab.cli import migrate
from replicalab.core.security import limiter
from replicalab.db.models import Base
from replicalab.db.session import get_engine, session_scope
from replicalab.demo import fixture
from replicalab.execution.worker import WorkerProcess


@event.listens_for(Base, "before_insert", propagate=True)
@event.listens_for(Base, "before_update", propagate=True)
def _respect_lengths(mapper, connection, row):
    """SQLite stores text of any length. PostgreSQL refuses it, so the tests do that as well."""
    for column in mapper.columns:
        size = getattr(column.type, "length", None)
        text = getattr(row, mapper.get_property_by_column(column).key, None)
        assert not size or not isinstance(text, str) or len(text) <= size, (column, len(text), text)


PASSWORD = "correct-horse-battery"
HEADERS = {"X-Requested-With": "replicalab"}


@pytest.fixture(scope="session", autouse=True)
def schema():
    if "TEST_DATABASE_URL" in os.environ:
        Base.metadata.drop_all(get_engine())
        with get_engine().begin() as c:
            c.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    migrate()  # The tests run on the migrated schema, not on create_all().


@pytest.fixture(autouse=True)
def clean(schema):
    yield
    limiter.reset()
    with session_scope() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())


@pytest.fixture(scope="session")
def app():
    return create_app()


class Client(TestClient):
    """A browser session of one user."""

    user: dict

    def ok(self, method: str, path: str, status: int = 200, **kw):
        r = self.request(method, f"/api/v1{path}", **kw)
        assert r.status_code == status, f"{method} {path}: {r.status_code} {r.text[:600]}"
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r


@pytest.fixture
def new_user(app):
    made = []

    def make(name: str = "Asha Rao", email: str = "") -> Client:
        c = Client(app, headers=HEADERS)
        email = email or f"user{len(made)}@example.org"
        c.user = c.ok(
            "POST", "/auth/register", 201, json={"email": email, "name": name, "password": PASSWORD}
        )["user"]
        made.append(c)
        return c

    yield make
    for c in made:
        c.close()


@pytest.fixture
def client(new_user):
    return new_user()


@pytest.fixture
def work():
    """Runs queued jobs in this thread."""

    def run(limit: int = 100, name: str = "test-worker") -> int:
        return WorkerProcess(name).run_until_idle(limit)

    return run


@pytest.fixture(scope="session")
def files():
    return {"paper": fixture.paper(), "csv": fixture.csv(), "zip": fixture.repository()}


class Lab:
    """Drives the workflow over HTTP, step by step."""

    def __init__(self, client: Client, files: dict, work) -> None:
        self.c, self.files, self.work = client, files, work
        self.id = client.ok("POST", "/projects", 201, json={"name": "Pump study"})["id"]
        self.root = f"/projects/{self.id}"

    def ok(self, method: str, path: str, status: int = 200, **kw):
        return self.c.ok(method, self.root + path, status, **kw)

    def paper(self):
        self.ok(
            "POST",
            "/papers/upload",
            202,
            files={"file": ("study.pdf", self.files["paper"], "application/pdf")},
        )
        self.work()
        return self.ok("GET", "/papers")[0]

    def approve(self):
        m = self.ok("GET", "/methodologies/latest")
        return self.ok("POST", f"/methodologies/{m['id']}/approve")

    def dataset(self, data: bytes | None = None, target: str = "failure", name: str = "pump.csv"):
        return self.ok("POST", "/datasets/upload", 201, files={"file": (name, data or self.files["csv"], "text/csv")},
                       data={"target": target, "license": "CC0-1.0"})  # fmt: skip

    def protocol(self, tolerance: float = 0.03, lock: bool = True, **extra):
        s = self.ok("GET", "/protocols/suggestion")
        metrics = [m | {"tolerance": tolerance, "required": True} for m in s["metrics"]]
        definition = {"metrics": metrics, "required_runs": 3} | extra
        return self.ok("POST", "/protocols", 201, json={"definition": definition, "lock": lock})

    def experiment(
        self, dataset_id: str, seeds=(0, 1, 2), status: int = 201, limits=None, **changes
    ):
        d = self.ok("POST", "/experiments/draft", json={"dataset_version_id": dataset_id})
        config = d["config"] | {"seeds": list(seeds)}
        for key, value in changes.items():
            if isinstance(value, dict):
                config[key] = config[key] | value
            else:
                config[key] = value
        return self.ok("POST", "/experiments", status, json={
            "name": "Test", "config": config, "dataset_version_id": dataset_id, "limits": limits or {}})  # fmt: skip

    def ready(self):
        self.paper()
        self.approve()
        return self.dataset()

    def run(self, experiment, protocol):
        self.ok(
            "POST",
            f"/experiments/{experiment['id']}/approve",
            json={"protocol_id": protocol["id"], "accept_cost": True},
        )
        self.work()
        return self.ok("GET", f"/experiments/{experiment['id']}")


@pytest.fixture
def lab(client, files, work):
    return Lab(client, files, work)
