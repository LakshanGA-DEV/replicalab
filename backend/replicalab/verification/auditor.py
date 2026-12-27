"""Independent audit of a verification.

It does not read the verification engine's reasoning. It starts again from stored files and
the locked protocol, uses scikit-learn where the engine uses its own formulas, and applies
the decision table separately. Then it compares its result with what was recorded.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

_TOLERANCE = 1e-9
_REGRESSION = {"mse", "rmse", "mae", "r2"}


@dataclass
class AuditInput:
    outcome: str
    protocol: dict[str, Any]
    protocol_digest_stored: str
    protocol_digest_actual: str
    protocol_locked_before_runs: bool
    config_digest_matches: bool
    chain_intact: bool
    runs: list[dict[str, Any]]  # seed, state, predictions (bytes or None), classes, metrics
    positive_label: str | None
    comparisons: list[dict[str, Any]]
    criteria: list[dict[str, Any]]
    limitations: list[str]
    published: list[dict[str, Any]]
    evidence_checks: list[dict[str, Any]]  # key, quoted, found
    task: str = "classification"


@dataclass
class AuditReport:
    verdict: str
    findings: list[dict[str, str]] = field(default_factory=list)
    recomputed: dict[str, float | None] = field(default_factory=dict)


def _score(
    metric: str, y: Any, p: Any, scores: Any, classes: list[str], positive: str | None
) -> float:
    from sklearn import metrics as m

    if metric in _REGRESSION:
        y, p = y.astype(float), p.astype(float)
        table = {"mse": m.mean_squared_error, "mae": m.mean_absolute_error, "r2": m.r2_score}
        return float(
            math.sqrt(m.mean_squared_error(y, p)) if metric == "rmse" else table[metric](y, p)
        )
    if metric == "error_rate":
        return float(m.zero_one_loss(y, p))
    if metric in {"accuracy", "balanced_accuracy", "mcc"}:
        fn = {"accuracy": m.accuracy_score, "balanced_accuracy": m.balanced_accuracy_score,
              "mcc": m.matthews_corrcoef}[metric]  # fmt: skip
        return float(fn(y, p))
    if metric in {"roc_auc", "pr_auc", "log_loss"}:
        if scores is None:
            raise ValueError("The run saved no class probabilities.")
        if metric == "log_loss":
            return float(m.log_loss(y, scores, labels=classes))
        fn = m.roc_auc_score if metric == "roc_auc" else m.average_precision_score
        if len(classes) == 2:
            positive = positive or classes[-1]
            return float(fn(y == positive, scores[:, classes.index(positive)]))
        return float(sum(fn(y == c, scores[:, i]) for i, c in enumerate(classes)) / len(classes))
    if metric == "top5_error":
        if scores is None or len(classes) <= 5:
            raise ValueError("The top-5 error needs probabilities of more than five classes.")
        ranks = pd.DataFrame(scores).rank(axis=1, method="first", ascending=False).to_numpy()
        own = [ranks[i, classes.index(v)] for i, v in enumerate(y)]
        return sum(r > 5 for r in own) / len(own)
    base, average = metric.rsplit("_", 1)
    fn = {"precision": m.precision_score, "recall": m.recall_score, "f1": m.f1_score}[base]
    extra = {"pos_label": positive or classes[-1]} if average == "binary" else {}
    return float(fn(y, p, average=average, zero_division=0, **extra))


def recompute(
    run: dict[str, Any], metric: str, positive: str | None, task: str = "classification"
) -> float | None:
    # Accuracy of predicted prices would be a number too, but it means nothing.
    if not run["predictions"] or (metric in _REGRESSION) != (task == "regression"):
        return None
    frame = pd.read_csv(
        io.BytesIO(run["predictions"]),
        dtype={"y_true": str, "y_pred": str},
        keep_default_na=False,
        na_values=["", "nan", "NaN"],
    )  # A class can be called "None" or "NA".

    columns = [c for c in frame.columns if c.startswith("score_")]
    classes = run["classes"] or sorted(set(frame["y_true"]) | set(frame["y_pred"]))
    values = []
    for _, part in frame.groupby(frame["fold"] if "fold" in frame else [0] * len(frame)):
        scores = part[columns].to_numpy(dtype=float) if columns else None
        values.append(
            _score(
                metric,
                part["y_true"].to_numpy(),
                part["y_pred"].to_numpy(),
                scores,
                classes,
                positive,
            )
        )
    return sum(values) / len(values)


def audit(a: AuditInput) -> AuditReport:
    findings: list[dict[str, str]] = []

    def note(level: str, title: str, detail: str) -> None:
        findings.append({"level": level, "title": title, "detail": detail})

    if a.protocol_digest_stored != a.protocol_digest_actual:
        note(
            "problem",
            "Protocol changed",
            "The protocol no longer matches the digest it was locked with.",
        )
    if not a.protocol_locked_before_runs:
        note(
            "problem",
            "Protocol locked too late",
            "The criteria were fixed after the first run started.",
        )
    if not a.config_digest_matches:
        note("problem", "Configuration changed", "The configuration differs from the approved one.")
    if not a.chain_intact:
        note("problem", "Audit trail broken", "An event in the project's audit trail was altered.")

    completed = [r for r in a.runs if r["state"] == "COMPLETED"]
    recomputed: dict[str, float | None] = {}
    decisions: list[tuple[bool, bool | None]] = []
    for target in a.protocol["metrics"]:
        metric, required = target["metric"], target["required"]
        shown = next((c for c in a.comparisons if c["metric"] == metric), None)
        values, unbacked = [], 0
        for r in completed:
            stored = (r["metrics"].get(metric) or {}).get("value")
            try:
                own = recompute(r, metric, a.positive_label, a.task)
            except (ValueError, KeyError, ArithmeticError):
                own = None
            if own is None:
                unbacked += stored is not None
                own = stored
            elif stored is not None and abs(own - stored) > _TOLERANCE * max(1.0, abs(own)):
                note("problem", f"{metric} does not match",
                     f"Seed {r['seed']}: stored {stored:.10g}, recomputed {own:.10g}.")  # fmt: skip
            if own is not None and math.isfinite(own):
                values.append(own)
        if unbacked:
            note("remark", f"{metric} rests on reported numbers",
                 f"{unbacked} runs have no predictions, so their value cannot be recomputed.")  # fmt: skip
        mean = sum(values) / len(values) if values else None
        recomputed[metric] = mean
        listed = [p for p in a.published if p["metric"] == target["published_metric"]
                  and abs(p["value"] - target["published_value"]) <= 1e-9 * max(1, abs(p["value"]))]  # fmt: skip
        same_metric = target["published_metric"] == metric
        enough = len(values) >= a.protocol.get("required_runs", 1)
        if mean is None or not listed or not same_metric or not enough:
            decisions.append((required, None))
            if shown and shown["state"] in {"PASSED", "FAILED"}:
                note("problem", f"{metric} was judged without a basis",
                     "There is no comparable published value, or too few runs have a value.")  # fmt: skip
            continue
        margin = target["tolerance"]
        if target["tolerance_kind"] == "relative":
            margin *= abs(target["published_value"])
        gap = mean - target["published_value"]
        if target["mode"] == "non_inferior":
            lower_better = (shown or {}).get("direction") == "lower"
            gap = max(0.0, gap if lower_better else -gap)
        ok: bool | None = abs(gap) <= margin + 1e-12 * max(1.0, abs(target["published_value"]))
        if ok and a.protocol.get("equivalence_required"):
            eq = (shown or {}).get("equivalence") or {}
            ok = bool(eq.get("equivalent")) if eq.get("ok") else None
        decisions.append((required, ok))
        expected = {True: "PASSED", False: "FAILED", None: "NOT_EVALUABLE"}[ok]
        if shown is None or shown["state"] != expected:
            note("problem", f"{metric} was judged differently",
                 f"The audit finds {expected}, the record says {shown['state'] if shown else 'nothing'}.")  # fmt: skip

    must = [ok for required, ok in decisions if required]
    if a.outcome == "REPRODUCED":
        if not must or not all(must):
            note(
                "problem",
                "Outcome not justified",
                "Not every required metric passes the audit's own check.",
            )
        if len(completed) < a.protocol["required_runs"]:
            note("problem", "Too few runs", "Fewer runs completed than the protocol requires.")
        for key in a.protocol["conditions"]:
            state = next((c["state"] for c in a.criteria if c["key"] == key), None)
            if state != "PASSED":
                note(
                    "problem",
                    "Condition not met",
                    f"The protocol requires {key}, which is {state}.",
                )
    if a.outcome == "NOT_REPRODUCED" and any(must):
        note(
            "problem",
            "Outcome not justified",
            "At least one required metric passes the audit's own check.",
        )
    if a.outcome in {"REPRODUCED", "NOT_REPRODUCED", "PARTIALLY_REPRODUCED"} and not completed:
        note("problem", "No execution evidence", "The outcome needs at least one completed run.")
    dropped = [r for r in a.runs if r["state"] in {"FAILED", "TIMED_OUT"}]
    if dropped and not any("did not complete" in text for text in a.limitations):
        note("problem", "Failed runs not disclosed", f"{len(dropped)} failed runs are missing from the limitations.")  # fmt: skip
    for check in a.evidence_checks:
        if not check["found"]:
            note("problem", "Quote not in the paper",
                 f"The evidence for {check['key']} does not occur in the stored text.")  # fmt: skip
    if not findings:
        note(
            "remark", "No objections", "Every number and decision was confirmed from stored files."
        )
    verdict = "CHALLENGED" if any(f["level"] == "problem" for f in findings) else "CONFIRMED"
    return AuditReport(verdict, findings, recomputed)
