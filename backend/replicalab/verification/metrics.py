"""Metric definitions and the platform's own implementations.

Reproduced metrics are recomputed here from a run's saved predictions. The formulas are
written out with NumPy on purpose: the experiment code uses scikit-learn, so agreement
between the two is a real cross-check and not the same function called twice.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

IMPLEMENTATION = "replicalab.metrics/1"
Array = npt.NDArray[Any]


class MetricUndefined(ValueError):
    """The metric has no defined value for this input."""


@dataclass(frozen=True)
class MetricSpec:
    key: str
    name: str
    definition: str
    formula: str
    direction: str  # "higher" or "lower"
    unit: str  # "fraction" or "target units"
    aggregation: str
    task: str  # "classification" or "regression"
    needs: str  # "labels" or "scores"
    lower: float | None = 0.0
    upper: float | None = 1.0
    computable: bool = True  # False for metrics that can only be read from a paper.

    @property
    def is_fraction(self) -> bool:
        return self.unit == "fraction"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {"implementation": IMPLEMENTATION}


def _confusion(y: Array, p: Array) -> tuple[list[Any], Array]:
    labels = sorted(set(y.tolist()) | set(p.tolist()))
    index = {v: i for i, v in enumerate(labels)}
    m = np.zeros((len(labels), len(labels)), dtype=float)
    for a, b in zip(y.tolist(), p.tolist(), strict=True):
        m[index[a], index[b]] += 1
    return labels, m


def accuracy(y: Array, p: Array) -> float:
    return float(np.mean(y == p))


def balanced_accuracy(y: Array, p: Array) -> float:
    _, m = _confusion(y, p)
    support = m.sum(axis=1)
    keep = support > 0
    return float(np.mean(np.diag(m)[keep] / support[keep]))


def _prf(y: Array, p: Array, which: str, average: str, positive: Any) -> float:
    labels, m = _confusion(y, p)
    tp, predicted, actual = np.diag(m), m.sum(axis=0), m.sum(axis=1)

    def ratio(a: Array, b: Array) -> Array:
        return np.divide(a, b, out=np.zeros_like(a, dtype=float), where=b > 0)

    if average == "micro":
        return float(tp.sum() / m.sum())
    precision, recall = ratio(tp, predicted), ratio(tp, actual)
    f1 = ratio(2 * tp, predicted + actual)
    values = {"precision": precision, "recall": recall, "f1": f1}[which]
    if average == "binary":
        if len(set(y.tolist())) > 2:
            raise MetricUndefined("Binary averaging needs exactly two classes.")
        if positive not in labels:
            raise MetricUndefined("The positive class never occurs in this split.")
        return float(values[labels.index(positive)])
    if average == "macro":
        return float(values.mean())
    return float((values * actual).sum() / actual.sum())


def _midranks(x: Array) -> Array:
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    ordered = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and ordered[j + 1] == ordered[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def _auc(truth: Array, score: Array) -> float:
    pos, neg = int(truth.sum()), int((~truth).sum())
    if not pos or not neg:
        raise MetricUndefined("ROC-AUC needs both classes in the evaluation split.")
    return float((_midranks(score)[truth].sum() - pos * (pos + 1) / 2) / (pos * neg))


def roc_auc(y: Array, scores: Array, classes: list[Any], positive: Any) -> float:
    """Rank-based (Mann-Whitney) AUC. More than two classes: unweighted one-vs-rest mean."""
    if len(classes) == 2:
        return _auc(y == positive, scores[:, classes.index(positive)])
    return float(np.mean([_auc(y == c, scores[:, i]) for i, c in enumerate(classes)]))


def average_precision(y: Array, scores: Array, classes: list[Any], positive: Any) -> float:
    """Step-wise area under the precision-recall curve, with ties handled as one step."""

    def one(truth: Array, s: Array) -> float:
        total = int(truth.sum())
        if not total:
            raise MetricUndefined("PR-AUC needs at least one positive example.")
        order = np.argsort(-s, kind="mergesort")
        s, truth = s[order], truth[order]
        last = np.append(np.where(np.diff(s) != 0)[0], len(s) - 1)
        tp = np.cumsum(truth)[last]
        precision, recall = tp / (last + 1), tp / total
        return float(np.sum(np.diff(np.append(0.0, recall)) * precision))

    if len(classes) == 2:
        return one(y == positive, scores[:, classes.index(positive)])
    return float(np.mean([one(y == c, scores[:, i]) for i, c in enumerate(classes)]))


def log_loss(y: Array, scores: Array, classes: list[Any], _positive: Any = None) -> float:
    col = np.array([classes.index(v) for v in y.tolist()])
    row_sums = scores.sum(axis=1)
    if not np.allclose(row_sums, 1.0, atol=1e-6):
        raise MetricUndefined("Log loss needs predicted probabilities that sum to one.")
    p = scores[np.arange(len(y)), col]
    eps = np.finfo(float).eps
    return float(-np.mean(np.log(np.clip(p, eps, 1 - eps))))


def top5_error(y: Array, scores: Array, classes: list[Any], _positive: Any = None) -> float:
    if len(classes) <= 5:
        raise MetricUndefined("With five classes or fewer the top-5 error is always zero.")
    col = np.array([classes.index(v) for v in y.tolist()])
    own = scores[np.arange(len(y)), col][:, None]
    # Of equal scores the class with the lower index comes first, so ties cannot flatter the model.
    before = (scores > own) | ((scores == own) & (np.arange(len(classes)) < col[:, None]))
    return float(np.mean(before.sum(axis=1) >= 5))


def mcc(y: Array, p: Array) -> float:
    _, m = _confusion(y, p)
    n, c = m.sum(), np.trace(m)
    t, q = m.sum(axis=1), m.sum(axis=0)
    denominator = math.sqrt((n**2 - (q**2).sum()) * (n**2 - (t**2).sum()))
    return float((c * n - (t * q).sum()) / denominator) if denominator else 0.0


def mse(y: Array, p: Array) -> float:
    return float(np.mean((y - p) ** 2))


def r2(y: Array, p: Array) -> float:
    spread = float(np.sum((y - y.mean()) ** 2))
    if spread == 0:
        raise MetricUndefined("R² is undefined when the target is constant.")
    return 1 - float(np.sum((y - p) ** 2)) / spread


def _c(key: str, name: str, definition: str, formula: str, agg: str = "all samples",
       needs: str = "labels", **kw: Any) -> MetricSpec:  # fmt: skip
    return MetricSpec(key, name, definition, formula, kw.pop("direction", "higher"),
                      kw.pop("unit", "fraction"), agg, "classification", needs, **kw)  # fmt: skip


def _r(key: str, name: str, definition: str, formula: str, **kw: Any) -> MetricSpec:
    merged: dict[str, Any] = {
        "direction": "lower",
        "unit": "target units",
        "lower": 0.0,
        "upper": None,
    } | kw
    kw = merged
    return MetricSpec(key, name, definition, formula, kw.pop("direction"), kw.pop("unit"),
                      "all samples", "regression", "labels", **kw)  # fmt: skip


_AVERAGES = {
    "binary": "positive class only",
    "macro": "unweighted mean over classes",
    "micro": "pooled over all classes",
    "weighted": "mean over classes weighted by support",
}
_specs = [
    _c("accuracy", "Accuracy", "Share of predictions that are correct.", "correct / n"),
    _c("error_rate", "Error rate", "Share of predictions that are wrong.", "wrong / n",
       direction="lower"),
    _c("top5_error", "Top-5 error", "Share of examples whose class is not among the five most probable ones.",
       "1 - (true class in top 5) / n", needs="scores", direction="lower"),
    _c("balanced_accuracy", "Balanced accuracy", "Mean recall over classes.", "mean(recall_c)",
       "unweighted mean over classes"),
    *(
        _c(f"{base}_{avg}", f"{label} ({avg})", definition, formula, text)
        for base, label, definition, formula in (
            ("precision", "Precision", "Share of predicted positives that are correct.",
             "TP / (TP + FP)"),
            ("recall", "Recall", "Share of actual positives that are found.", "TP / (TP + FN)"),
            ("f1", "F1", "Harmonic mean of precision and recall.", "2TP / (2TP + FP + FN)"),
        )
        for avg, text in _AVERAGES.items()
    ),
    _c("roc_auc", "ROC-AUC", "Probability that a random positive outranks a random negative.",
       "(R+ - n+(n+ + 1)/2) / (n+ n-)", "binary, or unweighted one-vs-rest mean", "scores"),
    _c("pr_auc", "PR-AUC", "Average precision over recall steps.", "sum((R_k - R_k-1) P_k)",
       "binary, or unweighted one-vs-rest mean", "scores"),
    _c("log_loss", "Log loss", "Mean negative log-likelihood of the true class.",
       "-mean(log p_true)", needs="scores", direction="lower", unit="nats", upper=None),
    _c("mcc", "Matthews correlation", "Correlation between truth and prediction.",
       "(c n - sum t_k p_k) / sqrt((n^2 - sum p_k^2)(n^2 - sum t_k^2))", lower=-1.0,
       unit="coefficient"),
    _r("mse", "MSE", "Mean squared error.", "mean((y - p)^2)", unit="squared target units"),
    _r("rmse", "RMSE", "Root mean squared error.", "sqrt(mean((y - p)^2))"),
    _r("mae", "MAE", "Mean absolute error.", "mean(|y - p|)"),
    _r("r2", "R²", "Share of target variance explained.", "1 - SS_res / SS_tot",
       direction="higher", unit="coefficient", lower=None, upper=1.0),
]  # fmt: skip
METRICS: dict[str, MetricSpec] = {s.key: s for s in _specs}

# Metrics that papers report and the platform reads, but cannot calculate from saved predictions.
# They are shown with their real name instead of being left out. A plan says why they are skipped.
PUBLISHED_ONLY: dict[str, MetricSpec] = {
    s.key: s for s in (
        MetricSpec("bleu", "BLEU", "Overlap of a translation with reference translations.",
                   "BP exp(sum(w_n log p_n)) x 100", "higher", "points", "whole corpus", "translation", "text",
                   upper=100.0, computable=False),
        MetricSpec("perplexity", "Perplexity", "How surprised a language model is by the next token.",
                   "exp(mean negative log-likelihood per token)", "lower", "tokens", "all tokens",
                   "language modelling", "text", lower=1.0, upper=None, computable=False),
        MetricSpec("map", "mAP", "Mean over classes of the average precision of detected boxes.",
                   "mean(AP_c) at the stated IoU", "higher", "fraction", "mean over classes", "detection", "boxes",
                   computable=False),
    )
}  # fmt: skip


def describe(metric: str) -> MetricSpec | None:
    """The definition of any metric the platform can name."""
    return METRICS.get(metric) or PUBLISHED_ONLY.get(metric)


# Names a paper may use without saying which averaging it means.
UNSPECIFIED = {"precision", "recall", "f1"}


def candidates(metric: str) -> list[str]:
    """Concrete metrics an unqualified name could refer to."""
    return [f"{metric}_{a}" for a in _AVERAGES] if metric in UNSPECIFIED else [metric]


def comparable(published: str, reproduced: str) -> tuple[bool, str]:
    """Whether two metric keys measure the same thing."""
    if published == reproduced:
        return True, "Both sides use the same definition."
    if published in UNSPECIFIED and reproduced in candidates(published):
        avg = reproduced.rsplit("_", 1)[1]
        return False, (
            f"The paper reports {published} without stating the averaging. Confirm in the "
            f"methodology that it means {avg} before comparing."
        )
    a, b = describe(published), describe(reproduced)
    return False, (
        f"{a.name if a else published} and {b.name if b else reproduced} are different metrics."
    )


def compute(
    metric: str,
    y_true: Array,
    y_pred: Array,
    scores: Array | None = None,
    classes: list[Any] | None = None,
    positive: Any = None,
) -> float:
    spec = METRICS.get(metric)
    if spec is None:
        raise MetricUndefined(f"Unknown metric {metric}.")
    if len(y_true) == 0 or len(y_true) != len(y_pred):
        raise MetricUndefined("Predictions are empty or do not line up with the labels.")
    if spec.task == "regression":
        y, p = y_true.astype(float), y_pred.astype(float)
        if not (np.isfinite(y).all() and np.isfinite(p).all()):
            raise MetricUndefined("Predictions contain NaN or infinite values.")
        table: dict[str, Callable[[Array, Array], float]] = {
            "mse": mse, "r2": r2, "rmse": lambda a, b: math.sqrt(mse(a, b)),
            "mae": lambda a, b: float(np.mean(np.abs(a - b))),
        }  # fmt: skip
        value = table[metric](y, p)
    elif spec.needs == "scores":
        if scores is None or not classes:
            raise MetricUndefined("The run saved no class probabilities.")
        if not np.isfinite(scores).all():
            raise MetricUndefined("Predicted scores contain NaN or infinite values.")
        positive = classes[-1] if positive is None else positive
        unknown = set(y_true.tolist()) - set(classes)
        if unknown:
            raise MetricUndefined("The evaluation split has classes the model never saw.")
        fn = {"roc_auc": roc_auc, "pr_auc": average_precision, "log_loss": log_loss,
              "top5_error": top5_error}[metric]  # fmt: skip
        value = fn(y_true, scores, classes, positive)
    elif metric in {"accuracy", "error_rate", "balanced_accuracy", "mcc"}:
        value = {
            "accuracy": accuracy, "balanced_accuracy": balanced_accuracy, "mcc": mcc,
            "error_rate": lambda a, b: float(np.mean(a != b)),
        }[metric](y_true, y_pred)  # fmt: skip
    else:
        base, average = metric.rsplit("_", 1)
        if average == "binary" and positive is None:
            positive = sorted(set(y_true.tolist()) | set(y_pred.tolist()))[-1]
        value = _prf(y_true, y_pred, base, average, positive)
    if not math.isfinite(value):
        raise MetricUndefined("The result is not a finite number.")
    return value
