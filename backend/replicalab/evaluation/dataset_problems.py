"""The dataset checks measured on real tables into which known problems were put.

Each problem is one that makes published scores too good. The untouched tables count as well: a
check that warns about everything would find every problem and be useless.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from replicalab.artifacts import datasets

VERSION = "dataset-problems-1"
LIMITATIONS = [
    "The tables are five public ones that come with scikit-learn. The problems were put in on purpose, one at a time.",
    "Real leakage can be weaker or spread over several columns. No check of a single column finds that.",
]  # fmt: skip
CHECKS = ("duplicate_rows", "entity_overlap", "target_leakage", "future_information", "constant_columns",
          "conflicting_labels")  # fmt: skip


def tables() -> dict[str, tuple[pd.DataFrame, bool]]:
    from sklearn import datasets as public

    out = {}
    for name, labels in (("iris", True), ("wine", True), ("breast_cancer", True), ("digits", True),
                         ("diabetes", False)):  # fmt: skip
        data = getattr(public, f"load_{name}")(as_frame=True)
        frame = data.frame.drop_duplicates().reset_index(drop=True)
        frame = frame.loc[:, frame.nunique() > 1]
        out[name] = (frame, labels)
    return out


def _codes(f: pd.DataFrame) -> pd.Series[Any]:
    """The classes under other numbers, in another order."""
    values = sorted(f["target"].unique())
    return f["target"].map({v: 10 * ((i * 3 + 1) % 11) for i, v in enumerate(values)})


def _flipped(f: pd.DataFrame) -> pd.Series[Any]:
    """A copy of the target with 1 in 500 values changed, at least one."""
    y = f["target"].copy()
    for i in range(0, len(y), 500):
        y.iloc[i] = next(v for v in f["target"].unique() if v != y.iloc[i])
    return y.map(lambda v: f"group {v}")


def _with(frame: pd.DataFrame, **columns: Any) -> pd.DataFrame:
    return frame.assign(**columns)


def _again(f: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    return pd.concat([f, f.iloc[rng.integers(0, len(f), len(f) // 20)]], ignore_index=True)


# Name, check that has to notice it, whether it needs classes (None: for both), what is done
Make = Callable[[pd.DataFrame, np.random.Generator], pd.DataFrame]
PROBLEMS: list[tuple[str, str, bool | None, Make]] = [
    ("copied rows", "duplicate_rows", None, _again),
    ("copied rows with a new record number", "duplicate_rows", None,
     lambda f, r: (g := _again(f, r)).assign(record_id=range(len(g)))),
    ("several rows per patient", "entity_overlap", None,
     lambda f, r: _with(f, patient_id=r.integers(0, len(f) // 4, len(f)))),
    ("the target under another name", "target_leakage", None, lambda f, r: _with(f, result=f["target"])),
    ("the classes as other numbers", "target_leakage", True, lambda f, r: _with(f, code=_codes(f))),
    ("the classes as words", "target_leakage", True,
     lambda f, r: _with(f, verdict=f["target"].map(lambda v: f"type {v}"))),
    ("the classes with a few errors", "target_leakage", True, lambda f, r: _with(f, noted=_flipped(f))),
    ("a score computed from the target", "target_leakage", None,
     lambda f, r: _with(f, score=f["target"] * 3 + r.normal(0, 0.05, len(f)) * f["target"].std())),
    ("the logarithm of the target", "target_leakage", False,
     lambda f, r: _with(f, log_value=np.log(f["target"]) ** 3)),
    ("a column that is filled in for one class only", "target_leakage", True,
     lambda f, r: _with(f, follow_up=pd.Series(r.normal(size=len(f))).where(
         f["target"] == f["target"].iloc[0]))),
    ("the date of each record", "future_information", None,
     lambda f, r: _with(f, visited=pd.date_range("2024-01-01", periods=len(f)).astype(str))),
    ("a column with one value", "constant_columns", None, lambda f, r: _with(f, site="A")),
    ("the same inputs with another target", "conflicting_labels", None,
     lambda f, r: pd.concat([f, f.head(5).assign(target=f["target"].iloc[::-1].head(5).to_numpy())],
                            ignore_index=True)),
]  # fmt: skip


def alarms(frame: pd.DataFrame) -> set[str]:
    checks = datasets.analyze(frame, "target")["checks"]
    return {
        c["key"] for c in checks if c["state"] in {"WARNING", "DETECTED"} and c["key"] in CHECKS
    }


def run() -> dict[str, Any]:
    found = cases = false = quiet = 0
    groups: dict[str, dict[str, Any]] = {}
    errors = []
    for name, (frame, labels) in tables().items():
        usual = alarms(frame)
        quiet += len(CHECKS)
        false += len(usual)
        errors += [{"document": name, "field": k, "kind": "false alarm", "expected": None,
                    "found": "warning on the untouched table"} for k in sorted(usual)]  # fmt: skip
        for problem, check, needs, make in PROBLEMS:
            if needs is not None and needs != labels:
                continue
            seen = check in alarms(make(frame.copy(), np.random.default_rng(7))) - usual
            g = groups.setdefault(problem, {"right": 0, "expected": 0})
            g["right"], g["expected"] = g["right"] + seen, g["expected"] + 1
            found, cases = found + seen, cases + 1
            if not seen:
                errors.append({"document": name, "field": check, "kind": "missed",
                               "expected": problem, "found": None})  # fmt: skip
    return {
        "examples": cases, "errors": errors,
        "results": {
            "overall": {"found": found, "expected": cases, "recall": round(found / cases, 4),
                        "false_alarms": false, "clean_checks": quiet},
            "groups": groups,
        },
    }  # fmt: skip
