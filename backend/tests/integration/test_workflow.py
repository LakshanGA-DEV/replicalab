"""The complete journey over HTTP with real runs, and what must not be possible on the way."""

import io
import json
import zipfile

import pytest

from replicalab.db.models import (
    AuditEvent,
    Experiment,
    ExperimentRun,
    ImmutableRecordError,
    Methodology,
    Protocol,
    VerificationResult,
)
from replicalab.db.session import session_scope
from replicalab.demo import fixture
from replicalab.services import audit
from replicalab.services.verification import _same_test_rows


def test_from_paper_to_report(lab):
    paper = lab.paper()
    assert paper["state"] == "REVIEW_REQUIRED" and paper["page_count"] == 2
    detail = lab.ok("GET", f"/papers/{paper['id']}")
    assert [h["to_state"] for h in detail["history"]] == [
        "PROCESSING",
        "EXTRACTING",
        "REVIEW_REQUIRED",
    ]
    m = lab.ok("GET", "/methodologies/latest")
    field = next(f for f in m["fields"] if f["key"] == "hp.n_estimators")
    assert (
        field["value"] == 200
        and field["evidence"]["page"] == 1
        and "Table 1" in field["evidence"]["location"]
    )
    assert m["audit"]["quotes_missing"] == 0 and m["audit"]["quotes_checked"] > 15
    lab.approve()
    data = lab.dataset()
    assert data["compatible"] is True
    snapshot = lab.ok(
        "POST",
        "/repositories/upload",
        201,
        files={"file": ("code.zip", lab.files["zip"], "application/zip")},
    )
    assert snapshot["comparison"]["mismatches"] == 1
    protocol = lab.protocol()
    exp = lab.experiment(data["id"])
    assert (
        exp["state"] == "APPROVAL_REQUIRED"
        and exp["plan"]["origins"]["split.test_fraction"]["origin"] == "PAPER"
    )
    assert exp["plan"]["origins"]["seeds"]["origin"] == "USER"
    done = lab.run(exp, protocol)
    assert done["state"] == "COMPLETED"
    assert [h["to_state"] for h in done["history"]] == [
        "VALIDATING", "APPROVAL_REQUIRED", "QUEUED", "PROVISIONING", "PREPARING", "RUNNING", "COLLECTING", "EVALUATING", "COMPLETED"]  # fmt: skip
    run = done["runs"][0]
    accuracy = next(x for x in run["metrics"] if x["metric"] == "accuracy")
    assert (
        accuracy["source"] == "predictions" and accuracy["agrees"] is True and accuracy["n"] == 400
    )
    assert {a["kind"] for a in run["artifacts"]} >= {
        "predictions",
        "metrics",
        "split",
        "environment",
        "model",
    }
    v = lab.ok("GET", "/verifications")[0]
    assert v["outcome"] == "REPRODUCED" and v["audit_verdict"] == "CONFIRMED"
    assert all(x["present"] or x["optional"] for x in v["lineage"])
    published = fixture.PUBLISHED["Random forest"]["accuracy"][0]
    assert v["comparisons"][0]["published"] == published
    report = lab.ok("POST", "/reports", 201, json={"verification_id": v["id"]})
    html = lab.ok("GET", f"/reports/{report['id']}/html").text
    assert "Reproduced" in html and "Synthetic" in html and "<script" not in html
    pdf = lab.ok("GET", f"/reports/{report['id']}/pdf")
    assert pdf.content.startswith(b"%PDF")
    manifest = lab.ok("GET", f"/verifications/{v['id']}/manifest")
    assert (
        manifest["schema"] == "replicalab.manifest/1"
        and manifest["dataset"]["sha256"] == data["digest"]
    )
    assert manifest["experiment"]["config_sha256"] == exp["config_digest"]
    graph = lab.ok("GET", "/graph")
    kinds = {n["kind"] for n in graph["nodes"]}
    assert kinds >= {
        "paper",
        "dataset",
        "model",
        "published",
        "reproduced",
        "execution",
        "repository",
    }
    ids = {n["id"] for n in graph["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in graph["edges"])
    chain = lab.ok("GET", "/audit/verify")
    assert chain["intact"] and chain["events"] > 10
    overview = lab.ok("GET", "/overview")
    assert [s["state"] for s in overview["steps"]] == ["done"] * 5
    stages = {s["label"]: s for s in overview["workflow"]}
    assert list(stages) == ["Ingested", "Analysed", "Configured", "Provisioned", "Running", "Evaluating", "Completed"]  # fmt: skip
    assert {s["state"] for s in stages.values()} == {"done"}
    assert all(stages[k]["seconds"] is not None for k in ("Ingested", "Provisioned", "Running", "Evaluating"))  # fmt: skip
    board = overview["board"]
    assert board["source"] == {"label": "Uploaded PDF", "url": ""}
    assert board["dataset"]["features"] == 10 and board["dataset"]["digest"] == data["digest"]
    assert board["repository"]["language"] == "Python" and board["repository"]["mismatches"] == 1
    assert {"model", "hp.n_estimators"} <= {f["key"] for f in board["specification"]["fields"]}
    assert len(board["parts"]["tables"]) == 2 and len(board["events"]) == 5
    named = lab.c.ok("GET", "/experiments", params={"q": done["name"][:8]})
    assert [e["id"] for e in named["items"]] == [done["id"]]
    assert lab.c.ok("GET", "/experiments", params={"q": "nothing like it"})["items"] == []
    curves = lab.ok("GET", f"/experiments/{exp['id']}/diagnostics", params={"run_id": run["id"]})
    assert (
        sum(map(sum, curves["confusion"])) == 400
        and curves["roc"][0] == [0, 0]
        and curves["roc"][-1] == [1, 1]
    )
    for path in (
        "/dashboard",
        "/evaluation",
        "/agents",
        "/agents/runs",
        "/reports",
        "/experiments",
        "/system",
        "/notifications",
    ):
        lab.c.ok("GET", path)
    export = lab.ok("GET", "/export")
    assert export.content[:2] == b"PK"


def test_nothing_runs_without_approval_and_a_locked_protocol(lab):
    lab.paper()
    data = lab.dataset()
    lab.ok(
        "POST", "/experiments/draft", 409, json={"dataset_version_id": data["id"]}
    )  # Methodology not approved.
    lab.approve()
    exp = lab.experiment(data["id"])
    assert lab.work() == 0
    open_protocol = lab.protocol(lock=False)
    r = lab.ok(
        "POST", f"/experiments/{exp['id']}/approve", 409, json={"protocol_id": open_protocol["id"]}
    )
    assert r["error"]["code"] == "protocol_not_locked"
    lab.ok("POST", f"/protocols/{open_protocol['id']}/lock")
    more = lab.protocol(required_runs=5)
    r = lab.ok("POST", f"/experiments/{exp['id']}/approve", 409, json={"protocol_id": more["id"]})
    assert r["error"]["code"] == "too_few_runs"
    lab.ok("POST", f"/experiments/{exp['id']}/approve", json={"protocol_id": open_protocol["id"]})


def test_repeated_requests_do_not_repeat_work(lab):
    data = lab.ready()
    d = lab.ok("POST", "/experiments/draft", json={"dataset_version_id": data["id"]})
    body = {"config": d["config"], "dataset_version_id": data["id"], "idempotency_key": "click-1"}
    a, b = (lab.ok("POST", "/experiments", 201, json=body) for _ in range(2))
    assert a["id"] == b["id"]
    p = lab.protocol()
    for _ in range(3):
        lab.ok(
            "POST",
            f"/experiments/{a['id']}/approve",
            json={"protocol_id": p["id"], "accept_cost": True},
        )
    fresh = lab.ok("GET", f"/experiments/{a['id']}")
    assert len(fresh["runs"]) == len(d["config"]["seeds"]) and fresh["queue_position"] == 1


def test_duplicate_files_are_recognised(lab):
    lab.paper()
    r = lab.ok(
        "POST",
        "/papers/upload",
        409,
        files={"file": ("again.pdf", lab.files["paper"], "application/pdf")},
    )
    assert r["error"]["code"] == "duplicate_paper"


def test_corrections_make_versions_and_keep_the_paper_value(lab):
    lab.paper()
    first = lab.ok("GET", "/methodologies/latest")
    second = lab.ok("POST", "/methodologies/revise", 201, json={
        "base_id": first["id"], "changes": [{"key": "hp.max_depth", "value": 12, "explanation": "Appendix"}, {"key": "seeds", "value": [1, 2]}],
        "note": "Checked the appendix"})  # fmt: skip
    f = {x["key"]: x for x in second["fields"]}
    assert second["version"] == 2 and f["hp.max_depth"]["value"] == 12
    assert f["hp.max_depth"]["state"] == "USER_SUPPLIED" and f["hp.max_depth"]["paper_value"] == 10
    old = lab.ok("GET", f"/methodologies/{first['id']}")
    assert next(x for x in old["fields"] if x["key"] == "hp.max_depth")["value"] == 10
    r = lab.ok("POST", "/methodologies/revise", 409, json={"base_id": first["id"], "changes": []})
    assert r["error"]["code"] == "stale_version"
    lab.ok(
        "POST",
        "/methodologies/revise",
        422,
        json={"base_id": second["id"], "changes": [{"key": "test_fraction", "value": 20}]},
    )
    lab.ok("POST", f"/methodologies/{first['id']}/approve", 409)


def test_changing_a_setting_is_a_new_experiment_with_a_visible_origin(lab):
    data = lab.ready()
    done = lab.run(lab.experiment(data["id"]), lab.protocol())
    d = lab.ok("POST", "/experiments/draft", json={"dataset_version_id": data["id"]})
    config = d["config"] | {
        "seeds": [0, 1, 2],
        "split": d["config"]["split"] | {"test_fraction": 0.4},
    }
    second = lab.ok("POST", "/experiments", 201, json={"config": config, "dataset_version_id": data["id"],
                                                       "parent_id": done["id"], "change_note": "Larger test set"})  # fmt: skip
    origin = second["plan"]["origins"]["split.test_fraction"]
    assert origin == {
        "origin": "USER",
        "value": 0.4,
        "paper_value": 0.2,
        "note": "Changed from 0.2.",
    }
    second = lab.run(second, lab.ok("GET", "/protocols")[0])
    assert lab.ok("GET", "/verifications")[0]["outcome"] == "PARTIALLY_REPRODUCED"
    assert lab.ok("GET", f"/experiments/{done['id']}")["config"]["split"]["test_fraction"] == 0.2
    c = lab.ok("POST", "/experiments/compare", json={"experiment_ids": [done["id"], second["id"]]})
    assert [x["path"] for x in c["differences"]] == ["split.test_fraction"]
    tested = c["metrics"][0]["experiments"][1]["test"]
    assert tested["test"] == "Welch t test" or not tested["ok"]  # Different splits are not paired.


def test_the_plan_names_what_the_paper_states_but_the_template_cannot_use(lab):
    lab.paper()
    m = lab.ok("GET", "/methodologies/latest")
    lab.ok("POST", "/methodologies/revise", 201, json={
        "base_id": m["id"], "changes": [{"key": "hp.warm_restarts", "value": 3}]})  # fmt: skip
    lab.approve()
    data = lab.dataset()
    d = lab.ok("POST", "/experiments/draft", json={"dataset_version_id": data["id"]})
    unused = "The paper sets warm_restarts to 3. The random forest template has no such parameter, so it is not used."
    seeds = "The paper does not state its seeds. Seeds 0 to 9 are used."
    assert d["gaps"] == [unused, seeds]
    assert d["models"]["random_forest"]["max_features"]["choices"] == ["sqrt", "log2"]
    e = lab.ok("POST", "/experiments", 201, json={"config": d["config"] | {"seeds": [3, 4, 5]},
                                                  "dataset_version_id": data["id"]})  # fmt: skip
    assert e["plan"]["gaps"] == [unused]  # The seeds were chosen, so that gap is solved.


def test_runs_are_paired_only_when_they_share_their_test_rows():
    split = {"method": "holdout", "test_fraction": 0.2}
    template = {"framework": "sklearn", "split": split, "target": "y", "entrypoint": "", "arguments": [],
                "preprocessing": {"missing": "median"}}  # fmt: skip
    script = template | {"framework": "repository", "entrypoint": "train.py"}

    def same(a, b, snapshots=(None, None)):
        first, second = (
            Experiment(config=c, snapshot_id=s) for c, s in zip((a, b), snapshots, strict=True)
        )
        return _same_test_rows(first, second)

    assert same(template, template | {"model": "other"})
    assert same(template, template | {"framework": "pytorch"})
    assert same(script, script, ("s1", "s1"))
    assert not same(template, script, (None, "s1"))  # The script splits the data itself.
    assert not same(script, script, ("s1", "s2"))
    assert not same(script, script | {"arguments": ["--fast"]}, ("s1", "s1"))
    assert not same(template, template | {"split": split | {"test_fraction": 0.25}})
    assert not same(template, template | {"preprocessing": {"missing": "drop"}})


def test_material_of_every_visible_project_is_listed(lab, new_user):
    lab.dataset()
    lab.ok("POST", "/repositories/upload", 201, files={"file": ("code.zip", lab.files["zip"], "application/zip")})  # fmt: skip
    for path, name in (("/datasets", "pump"), ("/repositories", "code")):
        page = lab.c.ok("GET", path)
        assert [i["name"] for i in page["items"]] == [name] and page["total"] == 1
        assert page["items"][0]["project_id"] == lab.id
        assert new_user("Someone Else").ok("GET", path)["items"] == []


def test_protocols_written_after_results_are_marked(lab):
    data = lab.ready()
    lab.run(lab.experiment(data["id"]), lab.protocol())
    later = lab.protocol(tolerance=0.5)
    assert later["results_seen"] is True
    lab.run(lab.experiment(data["id"]), later)
    assert any("exploratory" in x for x in lab.ok("GET", "/verifications")[0]["limitations"])


def test_protocol_values_must_come_from_the_methodology(lab):
    lab.ready()
    target = {
        "metric": "accuracy",
        "published_metric": "accuracy",
        "published_value": 0.42,
        "tolerance": 0.01,
    }
    r = lab.ok("POST", "/protocols", 422, json={"definition": {"metrics": [target]}})
    assert r["error"]["code"] == "unknown_published_value"


@pytest.mark.parametrize("change", [
    {"model": {"name": "rm -rf"}}, {"model": {"parameters": {"n_jobs": 64}}}, {"seeds": [1, 1]}, {"seeds": []},
    {"split": {"test_fraction": 1.5}}, {"framework": "shell"}, {"unknown": 1}, {"target": ""},
    {"framework": "repository", "entrypoint": "../../etc/passwd.py"}])  # fmt: skip
def test_invalid_configurations_are_not_stored(lab, change):
    data = lab.ready()
    kw = dict(change)
    seeds = kw.pop("seeds", (0, 1, 2))
    lab.experiment(data["id"], seeds=seeds, status=422, **kw)
    assert lab.ok("GET", "/experiments") == []


def test_history_cannot_be_rewritten(lab):
    data = lab.ready()
    exp = lab.run(lab.experiment(data["id"]), lab.protocol())
    changes = [
        (Experiment, exp["id"], "config", {"x": 1}), (ExperimentRun, exp["runs"][0]["id"], "reported_metrics", {}),
        (Protocol, exp["protocol_id"], "definition", {}), (Methodology, exp["methodology_id"], "version", 9),
        (VerificationResult, lab.ok("GET", "/verifications")[0]["id"], "outcome", "REPRODUCED!"),
    ]  # fmt: skip
    for model, key, attribute, value in changes:
        with pytest.raises(ImmutableRecordError), session_scope() as db:
            setattr(db.get(model, key), attribute, value)


def test_tampering_with_the_audit_trail_is_found(lab):
    from sqlalchemy import update

    lab.paper()
    with session_scope() as db:
        assert audit.verify_chain(db, lab.id)["intact"]
        db.execute(
            update(AuditEvent)
            .where(AuditEvent.project_id == lab.id, AuditEvent.sequence == 2)
            .values(summary="Nothing happened")
        )
    got = lab.ok("GET", "/audit/verify")
    assert not got["intact"] and got["broken_at"] == 2


def test_audit_challenges_a_forged_result(lab):
    """Someone with database access changes a stored metric. The auditor recomputes it."""
    from sqlalchemy import update

    from replicalab.db.models import EvaluationResult
    from replicalab.services import verification

    data = lab.ready()
    exp = lab.run(lab.experiment(data["id"]), lab.protocol())
    with session_scope() as db:
        db.execute(
            update(EvaluationResult)
            .where(EvaluationResult.metric == "accuracy")
            .values(value=0.8972)
        )
        v = verification.verify_and_audit(db, exp["id"])
        assert v.audit_verdict == "CHALLENGED"
        assert any("does not match" in f["title"] for f in v.audit_findings)


def test_reviews_and_comments(lab, new_user):
    lab.paper()
    m = lab.ok("GET", "/methodologies/latest")
    reviewer = new_user("Reviewer")
    body = {
        "reviewer_id": reviewer.user["id"],
        "subject_type": "methodology",
        "subject_id": m["id"],
    }
    lab.ok("POST", "/reviews", 409, json=body)
    lab.ok("POST", "/invitations", 201, json={"email": reviewer.user["email"], "role": "REVIEWER"})
    reviewer.ok("POST", f"/invitations/{reviewer.ok('GET', '/invitations')[0]['id']}/accept")
    review = lab.ok("POST", "/reviews", 201, json=body)[0]
    path = f"{lab.root}/reviews/{review['id']}"
    lab.ok(
        "POST", f"/reviews/{review['id']}", 404, json={"decision": "APPROVED"}
    )  # Not the reviewer.
    done = reviewer.ok(
        "POST", path, json={"decision": "CHANGES_REQUESTED", "feedback": "Check Table 1"}
    )
    assert done[0]["feedback"] == "Check Table 1"
    reviewer.ok("POST", path, 409, json={"decision": "APPROVED"})
    assert reviewer.ok("GET", "/notifications")["total"] >= 1


def test_deleting_a_project_needs_its_name(lab):
    lab.ok("DELETE", "", 409, params={"confirm": "wrong"})
    lab.ok("DELETE", "", 204, params={"confirm": "Pump study"})
    lab.ok("GET", "", 404)
    assert lab.c.ok("GET", "/projects")["total"] == 0


def test_demo_project_starts_unapproved(client, work):
    p = client.ok("POST", "/projects/demo", 201)
    assert p["is_demo"]
    work()
    overview = client.ok("GET", f"/projects/{p['id']}/overview")
    assert [s["state"] for s in overview["steps"]] == ["done", "current", "done", "todo", "todo"]
    assert [s["state"] for s in overview["workflow"]] == ["done", "current"] + ["todo"] * 5
    assert overview["paper"]["is_synthetic"] and overview["repository"]["mismatches"] == 1
    json.dumps(overview)


def test_a_class_called_none_in_a_semicolon_file_survives_the_whole_way(lab):
    """The class would vanish if any step read the word as a missing value."""
    import numpy as np

    rng = np.random.default_rng(0)
    names = ["None", "Insomnia", "Apnea"]
    y = rng.integers(0, 3, 240)
    x = rng.normal(size=(240, 2)) + y[:, None]
    rows = "".join(f"{a:.4f};{b:.4f};{names[k]}\n" for (a, b), k in zip(x, y, strict=True))
    lab.paper()
    lab.approve()
    data = lab.dataset(("x1;x2;disorder\n" + rows).encode(), target="disorder", name="sleep.csv")
    counts = {c["label"]: c["count"] for c in data["analysis"]["class_distribution"]}
    assert counts == {n: int((y == k).sum()) for k, n in enumerate(names)}
    done = lab.run(lab.experiment(data["id"], seeds=(0,), split={"test_fraction": 0.25}),
                   lab.protocol(required_runs=1))  # fmt: skip
    run = done["runs"][0]
    assert run["state"] == "COMPLETED", run
    values = {m["metric"]: m for m in run["metrics"]}
    # Recomputed by the platform from the saved predictions, and equal to the runner's own number.
    assert values["accuracy"]["n"] == 60 and values["accuracy"]["agrees"] is True
    v = lab.ok("GET", "/verifications")[0]
    assert v["audit_verdict"] == "CONFIRMED"


def test_a_target_of_another_task_is_named_early_and_judged_fairly(lab):
    """The paper reports accuracy, but the chosen column holds prices."""
    rows = "".join(f"{i % 17},{i % 5},{(i % 17) * 2.5 + i / 100}\n" for i in range(120))
    lab.paper()
    lab.approve()
    data = lab.dataset(("a,b,price\n" + rows).encode(), target="price", name="price.csv")
    d = lab.ok("POST", "/experiments/draft", json={"dataset_version_id": data["id"]})
    assert d["config"]["task"] == "regression"
    assert any(g.startswith("The target Accuracy is a classification metric") for g in d["gaps"])
    lab.run(lab.experiment(data["id"], seeds=(0,), split={"stratified": False},
                           model={"name": "ridge", "parameters": {}}), lab.protocol(required_runs=1))  # fmt: skip
    v = lab.ok("GET", "/verifications")[0]
    assert v["outcome"] == "INCONCLUSIVE"
    assert all("but the experiment is a regression" in c["reason"] for c in v["comparisons"])
    # The second check agrees. Accuracy of predicted prices would be a number, but a meaningless one.
    assert v["audit_verdict"] == "CONFIRMED", v["audit_findings"]


def test_a_score_that_cannot_be_calculated_is_shown_but_never_a_target(lab):
    """BLEU is read from papers. A run here saves class predictions, not translations."""
    m = lab.ok("POST", "/methodologies", 201)
    names = {x["key"]: x for x in lab.ok("GET", "/metrics")}
    assert names["bleu"]["computable"] is False and names["accuracy"]["computable"] is True
    m = lab.ok(
        "POST", "/methodologies/revise", 201,
        json={"base_id": m["id"], "results": [
            {"metric": "bleu", "value": 28.4, "is_primary": True}, {"metric": "accuracy", "value": 0.9, "is_primary": True}]},
    )  # fmt: skip
    assert {r["metric"]: r["value"] for r in m["results"]} == {"bleu": 28.4, "accuracy": 0.9}
    suggestion = lab.ok("GET", "/protocols/suggestion")
    assert [t["metric"] for t in suggestion["metrics"]] == ["accuracy"]
    assert suggestion["skipped"][0]["metric"] == "bleu"
    assert "cannot be calculated" in suggestion["skipped"][0]["reason"]


def test_time_in_a_stage_counts_only_finished_parts():
    from datetime import datetime, timedelta

    from replicalab.services.board import seconds_in

    start = datetime(2026, 1, 1)
    moves = [(s, start + timedelta(seconds=t)) for s, t in (("QUEUED", 0), ("RUNNING", 2), ("QUEUED", 5), ("RUNNING", 6))]  # fmt: skip
    assert seconds_in(moves, {"RUNNING"}) == 3
    assert seconds_in(moves, {"QUEUED"}) == 3
    assert seconds_in(moves, {"EVALUATING"}) is None
    assert seconds_in([], {"RUNNING"}) is None


def test_gaps_of_the_paper_can_be_filled_from_the_code(lab):
    lab.paper()
    code = (
        b"learning_rate = 0.03\nbatch_size = 64\nseed = 7\nepochs = 5\nepochs = 9\nmodel.fit(x)\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("train.py", code)
    snapshot = lab.ok("POST", "/repositories/upload", 201,
                      files={"file": ("code.zip", buffer.getvalue(), "application/zip")})  # fmt: skip
    rows = {r["key"]: r["state"] for r in snapshot["comparison"]["rows"]}
    assert rows["learning_rate"] == rows["batch_size"] == rows["epochs"] == "CODE_ONLY"
    url = f"/repositories/{snapshot['id']}/adopt"
    # Two values, and a value the paper itself states: neither may be taken over.
    for key in ("epochs", "test_fraction", "nonsense"):
        assert lab.ok("POST", url, 409, json={"keys": [key]})["error"]["code"] == "not_adoptable"
    before = lab.ok("GET", "/methodologies/latest")
    m = lab.ok("POST", url, 201, json={"keys": ["learning_rate", "batch_size"]})
    fields = {f["key"]: f for f in m["fields"]}
    assert m["version"] == before["version"] + 1 and m["approved_at"] is None
    assert fields["learning_rate"]["value"] == 0.03 and fields["batch_size"]["value"] == 64
    assert fields["learning_rate"]["state"] == "USER_SUPPLIED"
    assert "train.py, line 1" in fields["learning_rate"]["explanation"]
    again = lab.ok("GET", "/repositories")[0]["comparison"]
    assert {r["key"]: r["state"] for r in again["rows"]}["learning_rate"] == "MATCH"


def test_the_number_of_runs_is_advised_before_the_experiment(lab):
    data = lab.ready()
    s = lab.ok("GET", "/protocols/suggestion")
    wide = [m | {"tolerance": 0.05} for m in s["metrics"]]
    tight = [m | {"tolerance": 0.0001} for m in s["metrics"]]
    first = lab.ok("POST", "/protocols/runs", json={"metrics": wide})[0]
    assert first["source"] == "the paper" and first["std"] > 0 and 2 <= first["runs"] <= 50
    none = lab.ok("POST", "/protocols/runs", json={"metrics": tight})[0]
    assert none["runs"] is None and none["too_many"]
    lab.run(lab.experiment(data["id"]), lab.protocol())
    assert (
        lab.ok("POST", "/protocols/runs", json={"metrics": wide})[0]["source"]
        == "the last experiment"
    )
