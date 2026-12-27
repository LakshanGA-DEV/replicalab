"""What happens when parts break."""

import os
import signal
import subprocess
import sys
import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import select

from replicalab.core.config import get_settings
from replicalab.core.errors import Conflict, NotFound, Unavailable
from replicalab.core.storage import Storage
from replicalab.db.models import (
    AgentExecution,
    Experiment,
    Job,
    Organization,
    UsageRecord,
    Worker,
    utcnow,
)
from replicalab.db.session import session_scope
from replicalab.execution import sandbox as sb
from replicalab.execution.worker import WorkerProcess
from replicalab.providers.llm import Completion
from replicalab.services import jobs, papers


def queued(lab, **kw):
    data = lab.ready()
    exp = lab.experiment(data["id"], **kw)
    lab.ok(
        "POST",
        f"/experiments/{exp['id']}/approve",
        json={"protocol_id": lab.protocol()["id"], "accept_cost": True},
    )
    return exp


def test_unreadable_paper_can_be_replaced(lab):
    lab.ok(
        "POST", "/papers/upload", 422, files={"file": ("x.pdf", b"not a pdf", "application/pdf")}
    )
    lab.ok(
        "POST",
        "/papers/upload",
        202,
        files={"file": ("x.pdf", b"%PDF-1.4 broken", "application/pdf")},
    )
    lab.work()
    p = lab.ok("GET", "/papers")[0]
    assert p["state"] == "FAILED" and "damaged" in p["error"]
    assert lab.ok("GET", "/overview")["steps"][0]["state"] == "problem"
    lab.ok("POST", f"/papers/{p['id']}/retry", 202)
    lab.work()
    assert lab.ok("GET", "/papers")[0]["state"] == "FAILED"
    assert lab.paper()["state"] == "REVIEW_REQUIRED"  # Other work goes on.


@pytest.mark.parametrize(("error", "text"), [
    (NotFound("No provider knows this DOI. Check it for typos.", code="doi_not_found"), "typos"),
    (Unavailable("Crossref is not responding."), "not responding")])  # fmt: skip
def test_provider_problems_reach_the_user(lab, monkeypatch, error, text):
    monkeypatch.setattr(
        "replicalab.providers.research.resolve_doi", lambda d: (_ for _ in ()).throw(error)
    )
    lab.ok("POST", "/papers/reference", 202, json={"reference": "10.1234/abc"})
    lab.work()
    assert text in lab.ok("GET", "/papers")[0]["error"]


def test_metadata_without_an_open_pdf(lab, monkeypatch):
    from replicalab.providers.research import PaperRecord

    monkeypatch.setattr(
        "replicalab.providers.research.resolve_doi",
        lambda d: PaperRecord("crossref", title="Closed paper", doi=d),
    )
    lab.ok("POST", "/papers/reference", 202, json={"reference": "10.1234/abc"})
    lab.work()
    p = lab.ok("GET", "/papers")[0]
    assert p["state"] == "FAILED" and "Upload the PDF" in p["error"]


def test_references_to_internal_addresses_are_not_fetched(lab):
    lab.ok(
        "POST",
        "/papers/reference",
        202,
        json={"reference": "http://169.254.169.254/latest/meta-data/"},
    )
    lab.work()
    assert lab.ok("GET", "/papers")[0]["error"] == "This address is not allowed."
    r = lab.ok(
        "POST",
        "/datasets/import",
        422,
        json={"provider": "url", "reference": "http://127.0.0.1:5432/"},
    )
    assert r["error"]["code"] == "blocked_address"


def test_sandbox_missing(lab, monkeypatch):
    exp = queued(lab)
    monkeypatch.setattr(
        sb.ProcessSandbox,
        "probe",
        lambda self, image: (False, "Docker is not installed on the worker."),
    )
    lab.work()
    done = lab.ok("GET", f"/experiments/{exp['id']}")
    assert done["state"] == "FAILED" and done["state_reason"].startswith("Unavailable:")
    v = lab.ok("GET", "/verifications")[0]
    assert v["outcome"] == "BLOCKED" and "says nothing about the paper" in v["rationale"]


def test_workers_start_without_docker(lab, monkeypatch):
    """Paper workers never touch Docker. Execution workers report that it is missing."""
    lab.ok("POST", "/papers/upload", 202, files={"file": ("p.pdf", lab.files["paper"], "application/pdf")})  # fmt: skip
    missing = sb.DockerSandbox("w")
    missing.binary = "/nonexistent/docker"
    calls = []
    monkeypatch.setattr(missing, "cleanup", lambda w: calls.append(w))
    monkeypatch.setattr("replicalab.execution.worker.signal.signal", lambda *_: None)
    reader = WorkerProcess("reader", [jobs.PROCESSING], sandbox=missing)
    thread = threading.Thread(target=reader.run_forever)
    thread.start()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and lab.ok("GET", "/papers")[0]["state"] != "REVIEW_REQUIRED":
        time.sleep(0.2)
    reader.stopping.set()
    thread.join(timeout=20)
    assert lab.ok("GET", "/papers")[0]["state"] == "REVIEW_REQUIRED" and calls == []

    runner = sb.DockerSandbox("w2")
    runner.binary = "/nonexistent/docker"
    runner.cleanup("w2")
    assert runner.probe("any") == (False, "Docker is not installed on the worker.")


def test_a_worker_stops_cleanly_even_when_told_many_times():
    env = os.environ | {"REPLICALAB_WORKER_POLL_SECONDS": "0.2"}
    command = [sys.executable, "-m", "replicalab.cli", "worker", "--name", "stopping"]
    process = subprocess.Popen(
        command, env=env, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL
    )

    def state() -> str | None:
        with session_scope() as db:
            return db.scalar(select(Worker.state).where(Worker.name == "stopping"))

    try:
        end = time.monotonic() + 30
        while state() != "ONLINE":
            assert time.monotonic() < end and process.poll() is None
            time.sleep(0.2)
        time.sleep(0.5)
        for _ in range(200):
            process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=20) == 0
        assert state() == "OFFLINE"
    finally:
        process.kill()


def test_a_worker_that_is_not_ready_blocks_planning(lab, monkeypatch):
    data = lab.ready()
    monkeypatch.setattr(
        sb.ProcessSandbox, "probe", lambda self, image: (False, "The image is not built.")
    )
    WorkerProcess("w").register()
    exp = lab.experiment(data["id"])
    assert exp["state"] == "BLOCKED" and "not built" in exp["state_reason"]
    monkeypatch.undo()
    WorkerProcess("w").register()
    assert lab.ok("POST", f"/experiments/{exp['id']}/validate")["state"] == "APPROVAL_REQUIRED"


def test_time_limit(lab):
    exp = queued(lab, limits={"timeout_seconds": 5}, seeds=(0, 1, 2), framework="sklearn",
                 model={"name": "random_forest", "parameters": {"n_estimators": 5000}})  # fmt: skip
    started = time.monotonic()
    lab.work()
    done = lab.ok("GET", f"/experiments/{exp['id']}")
    assert done["state"] == "TIMED_OUT" and "limit of 5 seconds" in done["runs"][0]["failure"]
    assert time.monotonic() - started < 40
    assert lab.ok("GET", "/verifications")[0]["outcome"] == "INCONCLUSIVE"


def test_cancel_while_waiting_and_while_running(lab):
    exp = queued(lab)
    lab.ok("POST", f"/experiments/{exp['id']}/cancel")
    assert lab.work() == 0 and lab.ok("GET", f"/experiments/{exp['id']}")["state"] == "CANCELLED"
    data = lab.ok("GET", "/datasets")[0]
    slow = lab.experiment(data["id"], model={"parameters": {"n_estimators": 5000}})
    lab.ok(
        "POST",
        f"/experiments/{slow['id']}/approve",
        json={"protocol_id": lab.ok("GET", "/protocols")[0]["id"], "accept_cost": True},
    )
    t = threading.Thread(target=lab.work)
    t.start()
    for _ in range(100):
        if lab.ok("GET", f"/experiments/{slow['id']}")["state"] == "RUNNING":
            break
        time.sleep(0.1)
    lab.ok("POST", f"/experiments/{slow['id']}/cancel")
    t.join(timeout=30)
    done = lab.ok("GET", f"/experiments/{slow['id']}")
    assert done["state"] == "CANCELLED" and {r["state"] for r in done["runs"]} == {"CANCELLED"}
    lab.ok("POST", f"/experiments/{slow['id']}/cancel", 409)


def test_a_dead_worker_loses_only_the_run_it_was_doing(lab, monkeypatch):
    exp = queued(lab)
    original, calls = sb.ProcessSandbox.run, []

    def dies_on_second_run(self, spec, on_line, cancelled):
        calls.append(spec.seed)
        if len(calls) == 2:
            raise SystemExit("power cut")
        return original(self, spec, on_line, cancelled)

    monkeypatch.setattr(sb.ProcessSandbox, "run", dies_on_second_run)
    w = WorkerProcess("first")
    monkeypatch.setattr(
        "replicalab.execution.worker.jobs.finish", lambda *a, **k: None
    )  # A dead process writes nothing.
    with pytest.raises(SystemExit):
        w.handle(w.lease())
    monkeypatch.undo()
    half = lab.ok("GET", f"/experiments/{exp['id']}")
    assert half["state"] == "RUNNING" and [r["state"] for r in half["runs"]] == [
        "COMPLETED",
        "RUNNING",
        "PENDING",
    ]
    kept = half["runs"][0]["artifacts"][0]["digest"]
    assert WorkerProcess("second").lease() is None  # The lease has not expired yet.
    with session_scope() as db:
        db.scalars(select(Job).where(Job.kind == "experiment.run")).one().lease_until = (
            utcnow() - timedelta(seconds=1)
        )
    lab.work(name="second")
    done = lab.ok("GET", f"/experiments/{exp['id']}")
    assert done["state"] == "COMPLETED" and [r["attempt"] for r in done["runs"]] == [1, 2, 1]
    assert done["runs"][0]["artifacts"][0]["digest"] == kept
    assert "previous worker stopped" in " ".join(h["reason"] for h in done["history"])
    assert done["config_digest"] == exp["config_digest"]


def test_a_job_that_kills_every_worker_is_given_up(lab):
    with session_scope() as db:
        jobs.enqueue(
            db,
            queue="processing",
            kind="paper.ingest",
            subject_id="x",
            project_id=lab.id,
            dedupe_key="k",
            max_attempts=2,
        )
    for i in range(2):
        with session_scope() as db:
            job = jobs.lease(db, f"w{i}", ["processing"], 30, {})
            job.lease_until = utcnow() - timedelta(seconds=1)
    with session_scope() as db:
        assert jobs.lease(db, "w3", ["processing"], 30, {}) is None
        assert [j.dedupe_key for j in jobs.give_up(db, ["processing"])] == ["k"]
        assert db.scalars(select(Job)).one().state == "FAILED"


def test_two_workers_never_get_the_same_job(lab):
    with session_scope() as db:
        for i in range(30):
            jobs.enqueue(
                db,
                queue="processing",
                kind="x",
                subject_id=str(i),
                project_id=lab.id,
                dedupe_key=str(i),
            )
    taken, lock = [], threading.Lock()

    def drain(name):
        misses = 0
        while misses < 5:
            try:
                with session_scope() as db:
                    job = jobs.lease(db, name, ["processing"], 60, {})
                    found = job.id if job else None
            except Exception:  # SQLite reports a busy database. A real worker would try again.
                found = None
            if found:
                with lock:
                    taken.append(found)
            else:
                misses += 1
                time.sleep(0.02)

    threads = [threading.Thread(target=drain, args=(f"w{i}",)) for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(taken) == len(set(taken)) == 30


def test_big_jobs_wait_for_a_big_worker(lab):
    with session_scope() as db:
        jobs.enqueue(
            db,
            queue="execution",
            kind="x",
            subject_id="1",
            project_id=lab.id,
            dedupe_key="big",
            needs={"cpus": 8},
        )
        jobs.enqueue(
            db,
            queue="execution",
            kind="x",
            subject_id="2",
            project_id=lab.id,
            dedupe_key="small",
            needs={"cpus": 1},
        )
    with session_scope() as db:
        assert jobs.lease(db, "w", ["execution"], 60, {"cpus": 2}).dedupe_key == "small"
        assert jobs.lease(db, "w", ["execution"], 60, {"cpus": 1}) is None


def test_priority_order(lab):
    with session_scope() as db:
        for key, priority in (("low", -1), ("high", 5), ("normal", 0)):
            jobs.enqueue(
                db,
                queue="execution",
                kind="x",
                subject_id=key,
                project_id=lab.id,
                dedupe_key=key,
                priority=priority,
            )
    with session_scope() as db:
        assert [jobs.lease(db, "w", ["execution"], 60, {}).dedupe_key for _ in range(3)] == [
            "high",
            "normal",
            "low",
        ]


def test_lost_dataset_file(lab):
    data = lab.ready()
    exp = lab.experiment(data["id"])
    path = Storage().path(data["digest"])
    path.chmod(0o600)
    path.write_bytes(path.read_bytes() + b"x")
    lab.ok(
        "POST",
        f"/experiments/{exp['id']}/approve",
        json={"protocol_id": lab.protocol()["id"], "accept_cost": True},
    )
    lab.work()
    done = lab.ok("GET", f"/experiments/{exp['id']}")
    assert done["state"] == "FAILED" and "missing or changed" in done["state_reason"]
    fresh = lab.experiment(data["id"])
    assert fresh["state"] == "BLOCKED" and "checksum" in fresh["state_reason"]
    path.unlink()


def test_quotas_and_cost_confirmation(lab):
    data = lab.ready()
    p = lab.protocol()
    lab.ok("PATCH", "", json={"approval_cpu_seconds": 1})
    exp = lab.experiment(data["id"])
    r = lab.ok("POST", f"/experiments/{exp['id']}/approve", 409, json={"protocol_id": p["id"]})
    assert r["error"]["code"] == "cost_confirmation_required"
    org = lab.c.ok("GET", "/me")["organizations"][0]["id"]
    lab.c.ok("PATCH", f"/organizations/{org}", json={"monthly_cpu_seconds": 1})
    r = lab.ok(
        "POST",
        f"/experiments/{exp['id']}/approve",
        409,
        json={"protocol_id": p["id"], "accept_cost": True},
    )
    assert r["error"]["code"] == "quota_exceeded"
    lab.c.ok(
        "PATCH",
        f"/organizations/{org}",
        json={"monthly_cpu_seconds": 10_000, "max_concurrent_runs": 1, "member_cpu_seconds": 1},
    )
    r = lab.ok(
        "POST",
        f"/experiments/{exp['id']}/approve",
        409,
        json={"protocol_id": p["id"], "accept_cost": True},
    )
    assert "personal" in r["error"]["message"]
    lab.c.ok("PATCH", f"/organizations/{org}", json={"member_cpu_seconds": 0})
    lab.ok(
        "POST",
        f"/experiments/{exp['id']}/approve",
        json={"protocol_id": p["id"], "accept_cost": True},
    )
    second = lab.experiment(data["id"])
    r = lab.ok(
        "POST",
        f"/experiments/{second['id']}/approve",
        409,
        json={"protocol_id": p["id"], "accept_cost": True},
    )
    assert "active experiments" in r["error"]["message"]
    lab.work()
    usage = lab.c.ok("GET", f"/organizations/{org}/usage")
    assert usage["quotas"]["cpu_seconds"]["used"] > 0 and usage["by_project"][0]["id"] == lab.id


class Model:
    def __init__(self, answer):
        self.answer = answer

    def complete_json(self, *_):
        if isinstance(self.answer, Exception):
            raise self.answer
        return Completion(self.answer, "localhost", "small-model", 9000, 400, 100, None)


@pytest.mark.parametrize(("answer", "warning"), [
    (Unavailable("The language model did not answer in time."), "Only rules were applied"),
    ({"unexpected": 1}, "did not follow the format"),
    ({"fields": [{"key": "epochs", "value": 9, "quote": "We trained for 9 epochs."}]}, "Rejected an unsupported value")])  # fmt: skip
def test_language_model_problems_never_stop_ingestion(lab, answer, warning):
    lab.ok(
        "POST",
        "/papers/upload",
        202,
        files={"file": ("p.pdf", lab.files["paper"], "application/pdf")},
    )
    paper = lab.ok("GET", "/papers")[0]
    with session_scope() as db:
        papers.ingest(db, paper["id"], Model(answer))
    paper = lab.ok("GET", "/papers")[0]
    assert paper["state"] == "REVIEW_REQUIRED" and any(warning in w for w in paper["warnings"])


def test_language_model_usage_is_recorded_without_inventing_a_price(lab):
    lab.ok(
        "POST",
        "/papers/upload",
        202,
        files={"file": ("p.pdf", lab.files["paper"], "application/pdf")},
    )
    with session_scope() as db:
        papers.ingest(db, lab.ok("GET", "/papers")[0]["id"], Model({"fields": []}))
        u = db.scalars(select(UsageRecord).where(UsageRecord.kind == "llm")).one()
        assert (
            u.input_tokens,
            u.output_tokens,
            u.cached_tokens,
            u.estimated_cost,
            u.reported_cost,
        ) == (9000, 400, 100, None, None)


def test_language_model_budget(lab):
    lab.ok(
        "POST",
        "/papers/upload",
        202,
        files={"file": ("p.pdf", lab.files["paper"], "application/pdf")},
    )
    with session_scope() as db:
        db.scalars(select(Organization)).one().monthly_llm_tokens = 10
    with session_scope() as db:
        papers.ingest(
            db, lab.ok("GET", "/papers")[0]["id"], Model(AssertionError("must not be called"))
        )
    assert any("budget" in w for w in lab.ok("GET", "/papers")[0]["warnings"])


def test_agents_log_failures_and_cannot_use_other_tools(lab):
    from replicalab.agents import runtime, team
    from replicalab.core.errors import Forbidden

    with session_scope() as db:
        naps, calls = [], []

        def flaky(_):
            calls.append(1)
            raise Unavailable("down")

        with pytest.raises(Unavailable):
            runtime.execute(
                db,
                team.RESEARCH_ANALYST,
                team.PaperTask(paper_id="x"),
                project_id=lab.id,
                tools={"extract_paper": flaky},
                sleep=naps.append,
            )
        assert len(calls) == 2 and len(naps) == 1
        with pytest.raises(runtime.AgentFailed):
            runtime.execute(db, team.EXECUTION_CONTROLLER, team.ExecutionTask(experiment_id="x"), project_id=lab.id,
                            tools={"run_approved_experiment": lambda i: {"state": "OK"}})  # fmt: skip
        states = [r.state for r in db.scalars(select(AgentExecution))]
        assert states == ["FAILED", "FAILED"]
        with pytest.raises(Forbidden):
            runtime.Tools(team.EXPERIMENT_PLANNER.tools, {"approve_experiment": lambda: 1})(
                "approve_experiment"
            )
    for agent in team.TEAM:
        assert not any("approve" in t.split("_") or "lock" in t for t in agent.tools)


def test_execution_controller_refuses_unapproved_experiments(lab):
    from replicalab.execution import executor

    data = lab.ready()
    exp = lab.experiment(data["id"])
    with session_scope() as db:
        db.get(Experiment, exp["id"]).state = "QUEUED"
    with pytest.raises(Conflict):
        executor.execute(exp["id"], sb.ProcessSandbox("w"), "w", lambda: True)


def test_repository_code_never_runs_in_the_process_sandbox(lab):
    data = lab.ready()
    s = lab.ok(
        "POST",
        "/repositories/upload",
        201,
        files={"file": ("code.zip", lab.files["zip"], "application/zip")},
    )
    d = lab.ok("POST", "/experiments/draft", json={"dataset_version_id": data["id"]})
    config = d["config"] | {
        "framework": "repository",
        "entrypoint": "train.py",
        "arguments": [],
        "seeds": [0, 1, 2],
    }
    exp = lab.ok(
        "POST",
        "/experiments",
        201,
        json={"config": config, "dataset_version_id": data["id"], "snapshot_id": s["id"]},
    )
    done = lab.run(exp, lab.protocol())
    assert done["state"] == "FAILED" and "only in the Docker sandbox" in done["state_reason"]


def test_production_settings_are_strict(monkeypatch):
    from pydantic import ValidationError

    from replicalab.core.config import Settings

    base = {
        "environment": "production",
        "sandbox": "docker",
        "cookie_secure": True,
        "database_url": "postgresql://x/y",
    }
    assert Settings(**base)
    for bad in ({"sandbox": "process"}, {"cookie_secure": False}, {"database_url": "sqlite:///x"}):
        with pytest.raises(ValidationError):
            Settings(**(base | bad))
    assert get_settings().environment == "testing"


def test_a_worker_that_dies_on_every_attempt_frees_the_experiment(lab):
    exp = queued(lab)
    with session_scope() as db:
        job = db.scalars(select(Job).where(Job.subject_id == exp["id"])).one()
        job.state, job.attempts = "LEASED", job.max_attempts
        job.worker_id, job.lease_until = "gone", utcnow() - timedelta(seconds=1)
    lab.work()
    e = lab.ok("GET", f"/experiments/{exp['id']}")
    assert e["state"] == "FAILED" and "every attempt" in e["state_reason"]


def test_many_big_jobs_do_not_hide_a_small_one(lab):
    with session_scope() as db:
        for i in range(25):
            jobs.enqueue(db, queue="processing", kind="paper.ingest", subject_id=f"b{i}", project_id=lab.id,
                         dedupe_key=f"b{i}", needs={"cpus": 64})  # fmt: skip
        jobs.enqueue(db, queue="processing", kind="paper.ingest", subject_id="s", project_id=lab.id,
                     dedupe_key="s", needs={"cpus": 1})  # fmt: skip
    with session_scope() as db:
        assert jobs.lease(db, "w", ["processing"], 30, {"cpus": 2}).subject_id == "s"


def test_the_same_file_twice_is_refused_without_a_target(lab):
    lab.dataset(target="")
    r = lab.ok("POST", "/datasets/upload", 409, files={"file": ("pump.csv", lab.files["csv"], "text/csv")},
               data={"target": "", "license": "CC0-1.0"})  # fmt: skip
    assert "already" in str(r).lower()


def test_a_plan_cannot_be_approved_after_its_published_values_changed(lab):
    data = lab.ready()
    e = lab.experiment(data["id"])
    m = lab.ok("GET", "/methodologies/latest")
    keep = ("metric", "model", "dataset", "split", "is_primary")
    results = [{k: r[k] for k in keep} | {"value": r["value"] / 2} for r in m["results"]]
    lab.ok("POST", "/methodologies/revise", 201,
           json={"base_id": m["id"], "changes": [], "note": "typing error", "results": results})  # fmt: skip
    lab.approve()
    r = lab.ok("POST", f"/experiments/{e['id']}/approve", 409,
               json={"protocol_id": lab.protocol()["id"], "accept_cost": True})  # fmt: skip
    assert r["error"]["code"] == "methodology_changed"
