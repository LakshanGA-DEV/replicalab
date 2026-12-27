"""Confusion matrix, ROC and precision-recall points for plots."""

from __future__ import annotations

import io
from typing import Any

import numpy as np
import pandas as pd

from replicalab.core.errors import Invalid
from replicalab.verification.metrics import _confusion


def _thin(points: list[list[float]], limit: int = 300) -> list[list[float]]:
    if len(points) <= limit:
        return points
    keep = np.unique(np.linspace(0, len(points) - 1, limit).astype(int))
    return [points[i] for i in keep]


def threshold_curves(truth: Any, score: Any) -> dict[str, list[list[float]]]:
    """Exact step points: one per distinct score."""
    order = np.argsort(-score, kind="mergesort")
    truth, score = truth[order], score[order]
    last = np.append(np.where(np.diff(score) != 0)[0], len(score) - 1)
    tp = np.cumsum(truth)[last]
    fp = last + 1 - tp
    pos, neg = truth.sum(), (~truth).sum()
    if not pos or not neg:
        return {"roc": [], "pr": []}
    roc = [[0.0, 0.0]] + [[float(f / neg), float(t / pos)] for f, t in zip(fp, tp, strict=True)]
    pr = [[float(t / pos), float(t / (t + f))] for f, t in zip(fp, tp, strict=True)]
    return {"roc": _thin(roc), "pr": _thin(pr)}


def diagnose(
    raw: bytes, task: str, classes: list[str] | None, positive: str | None
) -> dict[str, Any]:
    frame = pd.read_csv(
        io.BytesIO(raw),
        dtype={"y_true": str, "y_pred": str},
        keep_default_na=False,
        na_values=["", "nan", "NaN"],
    )  # A class can be called "None" or "NA".

    if not {"y_true", "y_pred"} <= set(frame.columns):
        raise Invalid("The saved predictions have no y_true and y_pred columns.")
    out: dict[str, Any] = {"task": task, "n": len(frame), "positive": positive}
    if task == "regression":
        sample = frame.sample(min(len(frame), 600), random_state=0)
        out["points"] = sample[["y_true", "y_pred"]].astype(float).values.tolist()
        return out
    labels, matrix = _confusion(frame["y_true"].to_numpy(), frame["y_pred"].to_numpy())
    out["labels"], out["confusion"] = labels, matrix.astype(int).tolist()
    columns = [c for c in frame.columns if c.startswith("score_")]
    if classes and len(classes) == 2 and len(columns) == 2:
        positive = positive if positive in classes else classes[1]
        score = frame[columns[classes.index(positive)]].to_numpy(dtype=float)
        truth = (frame["y_true"] == positive).to_numpy()
        out |= threshold_curves(truth, score)
        out["base_rate"] = float(truth.mean())
    return out
