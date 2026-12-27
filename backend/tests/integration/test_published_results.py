"""Choosing what to reproduce from the many numbers of a paper."""

import pytest

from replicalab.demo.pdf_builder import PaperSpec, TableSpec, build
from replicalab.evaluation import real_papers

TEXT = (
    "We compare two methods on three public datasets and report intervals over repeated runs. " * 3
)


@pytest.fixture
def many(lab):
    """A paper with several datasets, so that no result is the obvious target."""
    table = TableSpec(
        "Table 1: AUROC with 95% confidence intervals.",
        [["Method", "MNIST AUROC", "SVHN AUROC", "MNIST F1"],
         ["CNN", "0.95 (0.93-0.97)", "0.91 (0.88-0.94)", "0.90"],
         ["MLP", "0.90 (0.88-0.92)", "0.85 (0.80-0.90)", "0.86"]],
    )  # fmt: skip
    lab.files = {
        "paper": build(
            PaperSpec("Two methods", ["Ann Lee"], "", TEXT, [("1 Results", [TEXT, table])])
        )
    }
    lab.paper()
    return lab, lab.ok("GET", "/methodologies/latest")


def test_datasets_and_intervals_survive_import(many):
    _, m = many
    got = {(r["model"], r["dataset"], r["metric"]): r for r in m["results"]}
    assert len(got) == 6
    r = got["CNN", "SVHN", "roc_auc"]
    assert r["value"] == 0.91 and r["spread"] == pytest.approx(0.03)
    assert r["spread_kind"] == "95% confidence interval"
    # Nothing is chosen for the reader, and each remark is made once, not once per row.
    assert not any(r["is_primary"] for r in m["results"])
    issues = [i["detail"] for i in m["audit"]["issues"]]
    assert sum("averaged" in i for i in issues) == 1
    assert any("Choose the published results" in i for i in issues)


def test_targets_are_chosen_by_id_and_change_nothing_else(many):
    lab, m = many
    chosen = next(r for r in m["results"] if (r["model"], r["dataset"]) == ("CNN", "SVHN"))
    body = {"base_id": m["id"], "targets": [chosen["id"]], "note": "Chose the targets."}
    new = lab.ok("POST", "/methodologies/revise", 201, json=body)
    assert [r["value"] for r in new["results"] if r["is_primary"]] == [0.91]
    drop = {"id", "is_primary"}
    plain = lambda rows: [{k: v for k, v in r.items() if k not in drop} for r in rows]
    assert plain(new["results"]) == plain(m["results"]) and new["fields"] != []
    s = lab.ok("GET", "/protocols/suggestion")
    assert [(x["metric"], x["published_value"]) for x in s["metrics"]] == [("roc_auc", 0.91)]


def test_one_target_for_each_metric(many):
    lab, m = many
    auc = [r["id"] for r in m["results"] if r["metric"] == "roc_auc"]
    r = lab.ok("POST", "/methodologies/revise", 422, json={"base_id": m["id"], "targets": auc[:2]})
    assert r["error"]["code"] == "duplicate_target"
    rows = [
        {k: r[k] for k in ("id", "metric", "value")} | {"is_primary": True} for r in m["results"]
    ]
    r = lab.ok("POST", "/methodologies/revise", 422, json={"base_id": m["id"], "results": rows})
    assert r["error"]["code"] == "duplicate_target"
    r = lab.ok(
        "POST", "/methodologies/revise", 422, json={"base_id": m["id"], "targets": ["other"]}
    )
    assert r["error"]["code"] == "unknown_result"


def test_editing_a_result_keeps_its_dataset(many):
    lab, m = many
    keep = (
        "id",
        "metric",
        "value",
        "spread",
        "spread_kind",
        "model",
        "dataset",
        "split",
        "is_primary",
    )
    rows = [{k: r[k] for k in keep} for r in m["results"]]
    rows[0]["value"] = 0.96
    new = lab.ok("POST", "/methodologies/revise", 201, json={"base_id": m["id"], "results": rows})
    assert [r["dataset"] for r in new["results"]] == [r["dataset"] for r in m["results"]]
    assert new["results"][0]["state"] == "USER_SUPPLIED" and new["results"][0]["evidence"] is None
    assert new["results"][1]["evidence"] == m["results"][1]["evidence"]


def test_measured_papers_reach_the_interface(client, monkeypatch):
    result = {"examples": 2, "errors": [], "results": {"overall": {}, "groups": {}}}
    monkeypatch.setattr(real_papers, "run", lambda split, folder: result)
    real_papers.run_all()
    shown = client.ok("GET", "/evaluation")["benchmarks"]
    assert {(b["benchmark"], b["split"]) for b in shown} == {
        ("Published papers", "held-out"), ("Published papers", "fresh"), ("Published papers", "landmark"),
        ("Published papers", "fresh-2"), ("Published papers", "fresh-3")}  # fmt: skip
    assert all("first run" in b["limitations"][0] for b in shown)
