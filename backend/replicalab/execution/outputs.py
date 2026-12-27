"""Reading what a run left behind. Everything here is untrusted input."""

from __future__ import annotations

import csv
import io
import json
import math
import os
import stat
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from replicalab.core.storage import Storage
from replicalab.verification import metrics as mt

KINDS = {
    "predictions.csv": "predictions", "metrics.json": "metrics", "split.json": "split",
    "curves.csv": "curves", "environment.json": "environment", "model.joblib": "model",
}  # fmt: skip
MAX_FILES = 50


def collect(
    output: Path, storage: Storage, max_bytes: int
) -> tuple[list[dict[str, Any]], list[str]]:
    """Store regular files. Links and special files are refused, so a run cannot point the
    collector at a file on the host."""
    stored: list[dict[str, Any]] = []
    problems: list[str] = []
    total = 0
    for base, dirs, names in os.walk(output, followlinks=False):
        dirs.sort()
        for n in sorted(names):
            path = Path(base) / n
            rel = path.relative_to(output).as_posix()
            if len(rel) > 180 or not rel.isprintable():
                problems.append("A file with an unusable name was skipped.")
                continue
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode):
                problems.append(f"{rel} is not a regular file and was skipped.")
                continue
            if len(stored) >= MAX_FILES or total + info.st_size > max_bytes:
                problems.append(f"{rel} was skipped because the artifact limit is reached.")
                continue
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as f:
                digest, size = storage.put_stream(f, max_bytes)
            total += size
            stored.append({"name": rel, "kind": KINDS.get(rel, "other"), "digest": digest,
                           "size": size})  # fmt: skip
    return stored, problems


def read_json(raw: bytes) -> dict[str, Any] | list[Any]:
    def reject(token: str) -> None:
        raise ValueError(f"{token} is not allowed")

    if len(raw) > 200 * 1024 * 1024:
        raise ValueError("The file is too large.")
    try:
        data = json.loads(raw, parse_constant=reject)
    except RecursionError as exc:
        raise ValueError("The file is nested too deeply.") from exc
    if not isinstance(data, dict | list):
        raise ValueError("Unexpected content.")
    return data


def finite(value: Any) -> float | None:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except OverflowError:  # JSON allows whole numbers of any length.
        return None
    return number if math.isfinite(number) else None


def words(value: Any, limit: int = 200) -> str:
    """Text for the database, which cannot store the null character."""
    return str(value).replace("\x00", "")[:limit]


def mapping(value: Any) -> dict[str, Any]:
    return {words(k, 60): v for k, v in value.items()} if isinstance(value, dict) else {}


def listing(value: Any, limit: int) -> list[str]:
    return [words(v) for v in value[:limit]] if isinstance(value, list) else []


def small(value: Any) -> str | int | float | bool | None:
    """A value from a run that is safe to keep in a JSON column and to send to a browser."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and abs(value) < 2**53:
        return value
    return words(value) if isinstance(value, str) else finite(value)


def curves(raw: bytes, limit: int = 20_000) -> list[dict[str, Any]]:
    out = []
    for i, row in enumerate(csv.DictReader(io.StringIO(raw.decode("utf-8", errors="replace")))):
        if i >= limit:
            break
        try:
            value = float(row["value"])
            step, fold = int(row["step"]), int(row.get("fold") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(value) and fold == 0 and 0 <= step < 2**31:
            out.append({"step": step, "name": words(row["name"], 40), "value": value})
    return out


def evaluate(
    predictions: bytes | None, reported: dict[str, Any], *, task: str, positive: str | None,
    wanted: list[str], classes: list[str] | None,
) -> list[dict[str, Any]]:  # fmt: skip
    """Recompute metrics from predictions. Falls back to reported values, clearly marked."""
    theirs = {k: finite(v) for k, v in mapping(reported.get("metrics")).items()}
    results: list[dict[str, Any]] = []
    if predictions is None:
        for key in dict.fromkeys([*wanted, *theirs]):
            if key not in mt.METRICS or theirs.get(key) is None:
                continue
            results.append({"metric": key, "value": theirs[key], "n": 0, "source": "reported",
                            "implementation": "repository code", "reported_value": theirs[key],
                            "agrees": None, "note": "Reported by the code. No predictions were "
                            "saved, so it was not recomputed."})  # fmt: skip
        return results
    frame = pd.read_csv(
        io.BytesIO(predictions),
        dtype={"y_true": str, "y_pred": str},
        keep_default_na=False,
        na_values=["", "nan", "NaN"],
    )  # A class can be called "None" or "NA".

    if not {"y_true", "y_pred"} <= set(frame.columns) or frame.empty:
        raise ValueError("predictions.csv needs y_true and y_pred columns and at least one row.")
    score_columns = [c for c in frame.columns if c.startswith("score_")]
    if frame[["y_true", "y_pred"]].isna().any().any():
        raise ValueError("predictions.csv has empty labels.")
    if score_columns and (not classes or len(classes) != len(score_columns)):
        score_columns = []
    folds = frame["fold"] if "fold" in frame else pd.Series(0, index=frame.index)
    if folds.isna().any():
        raise ValueError("predictions.csv has rows without a fold.")
    for key, spec in mt.METRICS.items():
        if spec.task != task:
            continue
        values, note = [], ""
        for _, part in frame.groupby(folds):
            scores = part[score_columns].to_numpy(dtype=float) if score_columns else None
            try:
                values.append(mt.compute(key, part["y_true"].to_numpy(dtype=object),
                                         part["y_pred"].to_numpy(dtype=object), scores, classes,
                                         positive))  # fmt: skip
            except (mt.MetricUndefined, ValueError) as exc:
                note = str(exc)
                break
        value = float(np.mean(values)) if values and not note else None
        if value is None and key not in wanted:
            continue
        other = theirs.get(key)
        agrees = None
        if value is not None and other is not None:
            agrees = abs(value - other) <= 1e-9 * max(1.0, abs(value))
        results.append({"metric": key, "value": value, "n": len(frame), "source": "predictions",
                        "implementation": mt.IMPLEMENTATION, "reported_value": other,
                        "agrees": agrees, "note": note})  # fmt: skip
    return results
