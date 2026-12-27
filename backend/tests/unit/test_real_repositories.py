"""The benchmark of public scripts: its bookkeeping, not its scores."""

import hashlib

import pytest

from replicalab.core.errors import Invalid
from replicalab.evaluation import dataset_problems, real_repositories


def test_the_answers_are_complete_and_the_first_runs_stay_as_they_were():
    data = real_repositories.load()
    for split, r in data["first_runs"].items():
        mine = [s for s in data["sources"] if s["split"] == split]
        assert len(mine) == r["repositories"]
        assert sum(len(v) for s in mine for v in s["uses"].values()) == r["values"]
        assert all(len(s["commit"]) == 40 for s in mine)
    assert real_repositories.first_run("code-random") == {
        "precision": 0.9818, "recall": 0.931, "f1": 0.9558, "found": 55, "right": 54, "expected": 58}  # fmt: skip


def test_right_wrong_and_allowed_values(tmp_path):
    code = b"lr = 0.1\nbatch_size = 8\nepochs = 5\n"
    (tmp_path / "a__b__t.py").write_bytes(code)
    source = {
        "repository": "a/b", "files": {"t.py": hashlib.sha256(code).hexdigest()},
        "uses": {"learning_rate": [0.1], "seeds": [1]}, "also": {"batch_size": [8]},
    }  # fmt: skip
    r = real_repositories.score([source], tmp_path)
    assert r["results"]["overall"] == {
        "precision": 0.5, "recall": 0.5, "f1": 0.5, "found": 2, "right": 1, "expected": 2}  # fmt: skip
    assert {(e["field"], e["kind"]) for e in r["errors"]} == {
        ("seeds", "missing"),
        ("epochs", "wrong"),
    }
    source["files"]["t.py"] = "0" * 64
    with pytest.raises(Invalid):
        real_repositories.score([source], tmp_path)


def test_every_injected_problem_is_noticed_and_clean_tables_stay_quiet():
    r = dataset_problems.run()
    assert r["results"]["overall"] | {} == {
        "found": 57, "expected": 57, "recall": 1.0, "false_alarms": 0, "clean_checks": 30}  # fmt: skip
