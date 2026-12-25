"""Controlled reproduction attempts with a known right answer.

Each scenario trains real models on the synthetic demonstration data with the sandbox runner
and passes the recomputed metrics to the verification engine. Nothing is mocked except the
defect that the scenario is about.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from replicalab.demo import fixture
from replicalab.execution.outputs import evaluate
from replicalab.execution.sandbox import RUNNER
from replicalab.planning.config import ExperimentConfig, Limits, ProtocolDefinition
from replicalab.planning.planner import estimate, preflight
from replicalab.verification.engine import Evidence, RunEvidence, verify

VERSION = "scenarios-1"
SEEDS = [0, 1, 2]
START = datetime(2026, 1, 1, tzinfo=UTC)
LIMITATIONS = [
    "Eight scenarios on one synthetic dataset. They check the decision rules, not real papers.",
    "The runner is called directly, without a container. Container isolation has its own tests.",
]
CONFIG = ExperimentConfig.model_validate(
    {"target": "failure", "positive_label": "1", "seeds": SEEDS, "split": {"test_fraction": 0.2, "stratified": True},
     "preprocessing": {"missing": "median", "scaling": "standard", "encoding": "one-hot"},
     "model": {"name": "random_forest", "parameters": fixture.FOREST}}
).model_dump()  # fmt: skip


def execute(config: dict[str, Any], seed: int) -> dict[str, Any] | None:
    """One real run of the sandbox runner. None when it fails."""
    with tempfile.TemporaryDirectory() as folder:
        source, out = Path(folder) / "input", Path(folder) / "output"
        source.mkdir()
        out.mkdir()
        (source / "data.csv").write_bytes(fixture.csv())
        (source / "config.json").write_text(json.dumps(config))
        env = {
            "PATH": os.environ.get("PATH", ""),
            "REPLICALAB_INPUT": str(source),
            "REPLICALAB_OUTPUT": str(out),
        }
        done = subprocess.run(
            [sys.executable, "-B", str(RUNNER), str(seed)],
            env=env,
            capture_output=True,
            check=False,
        )
        if done.returncode:
            return None
        reported = json.loads((out / "metrics.json").read_text())
        rows = evaluate(
            (out / "predictions.csv").read_bytes(),
            reported,
            task="classification",
            positive="1",
            wanted=["accuracy"],
            classes=reported["classes"],
        )
        return {r["metric"]: r for r in rows}


def baseline(config: dict[str, Any]) -> Evidence:
    published = [
        {"metric": m, "value": v[0]} for m, v in fixture.PUBLISHED["Random forest"].items()
    ]
    fields = {
        k: {"value": v, "state": "EXTRACTED", "label": k, "explanation": "", "affects_run": True}
        for k, v in fixture.as_facts().items()
    }
    protocol = ProtocolDefinition.model_validate({
        "metrics": [{"metric": p["metric"], "published_metric": p["metric"], "published_value": p["value"], "tolerance": 0.025} for p in published],
        "conditions": ["dataset_identity", "split_match", "preprocessing_match", "model_match", "hyperparameters_match"]})  # fmt: skip
    runs = []
    for i, seed in enumerate(SEEDS):
        got = execute(config, seed)
        runs.append(
            RunEvidence(
                seed,
                "COMPLETED" if got else "FAILED",
                got or {},
                bool(got),
                True,
                START + timedelta(minutes=i + 1),
                "" if got else "The run failed.",
            )
        )
    return Evidence("COMPLETED", "", protocol, True, START, False, runs, fields, published, config,
                    {"rows": fixture.ROWS, "features": 10, "intact": True, "has_categorical": True}, synthetic=True)  # fmt: skip


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    expected: str
    signal: str  # The criterion that must point at the defect.
    signal_state: str
    build: Callable[[], Evidence]


def _with(**changes: Any) -> dict[str, Any]:
    config = copy.deepcopy(CONFIG)
    for key, value in changes.items():
        config[key] = {**config[key], **value} if isinstance(value, dict) else value
    return config


def _missing_hyperparameters() -> Evidence:
    e = baseline(_with(model={"parameters": {}}))
    for key in ("hp.n_estimators", "hp.max_depth"):
        e.fields[key] = {**e.fields[key], "value": None, "state": "MISSING"}
    return e


def _different_results() -> Evidence:
    e = baseline(CONFIG)
    for p, target in zip(e.published, e.protocol.metrics, strict=True):
        p["value"] = target.published_value = round(p["value"] - 0.2, 4)
    return e


def _blocked(reason: str) -> Evidence:
    e = baseline(CONFIG)
    e.runs, e.experiment_state, e.state_reason = [], "BLOCKED", reason
    return e


def _preflight(**kw: Any) -> str:
    """The reason the real preflight check gives for a missing prerequisite."""
    from replicalab.artifacts import datasets, repository

    config = ExperimentConfig.model_validate(_with(framework="repository", entrypoint="train.py"))
    found = repository.inspect(fixture.repository())
    found["imports"] = [*found["imports"], *kw.pop("imports", [])]
    options: dict[str, Any] = {"blob_ok": True, "archive_ok": True, "workers": []} | kw
    checks = preflight(config, Limits(**options.pop("limits", {})), profile=datasets.profile(fixture.dataset()), inspection=found,
                       est=estimate(config, 100, 5, 1000), **options)  # fmt: skip
    return " ".join(c["detail"] for c in checks if c["state"] == "BLOCKED")


SCENARIOS = [
    Scenario("reproducible", "Everything matches the paper", "REPRODUCED", "metric:accuracy", "PASSED", lambda: baseline(CONFIG)),
    Scenario("missing-hyperparameters", "The paper leaves out its hyperparameters", "PARTIALLY_REPRODUCED", "hyperparameters_match", "NOT_EVALUABLE", _missing_hyperparameters),
    Scenario("modified-split", "A different test share is used", "PARTIALLY_REPRODUCED", "split_match", "FAILED", lambda: baseline(_with(split={"test_fraction": 0.4}))),
    Scenario("different-preprocessing", "Scaling and imputation differ", "PARTIALLY_REPRODUCED", "preprocessing_match", "FAILED",
             lambda: baseline(_with(preprocessing={"missing": "zero", "scaling": "none"}))),
    Scenario("incompatible-dependency", "The code needs a package the sandbox lacks", "BLOCKED", "execution_evidence", "FAILED",
             lambda: _blocked(_preflight(imports=["tensorflow"]))),
    Scenario("missing-artifact", "The dataset file is gone", "BLOCKED", "execution_evidence", "FAILED", lambda: _blocked(_preflight(blob_ok=False))),
    Scenario("different-results", "The published numbers are 20 points lower", "NOT_REPRODUCED", "metric:accuracy", "FAILED", _different_results),
    Scenario("missing-prerequisite", "The experiment asks for a GPU that does not exist", "BLOCKED", "execution_evidence", "FAILED",
             lambda: _blocked(_preflight(limits={"gpus": 1}))),
]  # fmt: skip


def run() -> dict[str, Any]:
    rows, errors = [], []
    for s in SCENARIOS:
        e = s.build()
        v = verify(e)
        state = next((c.state for c in v.criteria if c.key == s.signal), None)
        ok = v.outcome == s.expected and state == s.signal_state
        rows.append(
            {
                "scenario": s.key,
                "title": s.title,
                "expected": s.expected,
                "decided": v.outcome,
                "reason": v.rationale,
                "correct": ok,
            }
        )
        if not ok:
            errors.append(rows[-1] | {"signal": s.signal, "signal_state": state})
    return {
        "examples": len(rows),
        "errors": errors,
        "results": {"correct": sum(r["correct"] for r in rows), "scenarios": rows},
    }
