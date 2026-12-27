"""The script inside the sandbox, on data that is not tidy. It runs here as a plain program."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from replicalab.execution import outputs
from replicalab.planning.config import ExperimentConfig

RUNNER = Path(__file__).parents[2] / "runner" / "replicalab_runner.py"
N = 200
RNG = np.random.default_rng(0)
X = RNG.normal(size=(N, 3))


def table(**columns):
    f = pd.DataFrame(X, columns=list("abc")).assign(y=(X[:, 0] > 0).astype(int))
    return f.assign(**columns)


@pytest.fixture
def run(tmp_path):
    def go(frame, wanted=(), **config):
        (tmp_path / "in").mkdir()
        (tmp_path / "out").mkdir()
        frame.to_csv(tmp_path / "in" / "data.csv", index=False)
        base = {"target": "y", "positive_label": "1", "model": {"name": "logistic_regression"}}
        c = ExperimentConfig.model_validate(base | config | {"seeds": [0]}).model_dump()
        (tmp_path / "in" / "config.json").write_text(json.dumps(c))
        done = subprocess.run(
            [sys.executable, RUNNER, "0"], capture_output=True, text=True, check=False,
            env=os.environ | {"REPLICALAB_INPUT": str(tmp_path / "in"),
                              "REPLICALAB_OUTPUT": str(tmp_path / "out")},
        )  # fmt: skip
        if done.returncode:
            return None, done.stderr
        said = json.loads((tmp_path / "out" / "metrics.json").read_text())
        rows = outputs.evaluate(
            (tmp_path / "out" / "predictions.csv").read_bytes(), said, task=c["task"],
            positive=c["positive_label"], wanted=list(wanted), classes=said["classes"],
        )  # fmt: skip
        assert all(r["agrees"] is not False for r in rows)  # Two implementations, one answer.
        return said, {r["metric"]: r["value"] for r in rows}

    return go


def test_gaps_in_a_column_that_is_left_out_cost_no_rows(run):
    notes = [None] * 190 + ["x"] * 10
    said, _ = run(table(notes=notes), drop_columns=["notes"], preprocessing={"missing": "drop"})
    assert said["rows_dropped"] == 0


def test_dropping_every_row_is_explained(run):
    said, error = run(table(notes=[None] * N), preprocessing={"missing": "drop"})
    assert said is None and "leaves no data" in error


@pytest.mark.parametrize("split", [
    {"method": "group", "group_column": "part"}, {"method": "chronological", "time_column": "part"},
])  # fmt: skip
def test_rows_without_a_group_or_date_are_refused(run, split):
    part = pd.Series(pd.date_range("2020", periods=N).astype(str)).where(np.arange(N) > 20)
    said, error = run(table(part=part), split=split)
    assert said is None and "21 empty cells" in error


@pytest.mark.parametrize("model", ["svm", "ridge"])
def test_models_without_probabilities_still_have_a_roc_curve(run, model):
    _, metrics = run(table(), wanted=["roc_auc", "pr_auc"], model={"name": model})
    assert metrics["roc_auc"] > 0.9 and metrics["pr_auc"] > 0.9


def test_a_missing_positive_class_and_other_label_forms_are_no_crash(run):
    said, metrics = run(table(y=np.where(X[:, 0] > 0, "yes", "no")), positive_label=None)
    assert metrics["accuracy"] > 0.9 and said["classes"] == ["no", "yes"]


def test_three_classes_across_folds(run):
    y = np.where(X[:, 0] > 0.8, "c", np.where(X[:, 0] > 0, "b", "a"))
    split = {"method": "cross_validation", "folds": 3, "stratified": True}
    _, metrics = run(table(y=y), wanted=["roc_auc"], positive_label=None, split=split)
    assert metrics["roc_auc"] > 0.8
