"""Verification decisions.

Pure functions over plain data: no database, no language model, no clock. The rules are
described in docs/VERIFICATION_PROTOCOL.md and tested case by case.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from replicalab.core.enums import CriterionState as C
from replicalab.core.enums import EvidenceState, Outcome
from replicalab.planning.config import (
    LIBRARY_DEFAULTS,
    MODEL_PARAMETERS,
    TRAINING_NAMES,
    MetricTarget,
    ProtocolDefinition,
)
from replicalab.verification import stats
from replicalab.verification.metrics import METRICS, comparable

ENGINE_VERSION = "1.3.0"
_EPS = 1e-12

CRITICAL, MAJOR, INFO = "critical", "required", "informative"


@dataclass
class RunEvidence:
    seed: int
    state: str
    metrics: dict[str, dict[str, Any]]
    has_predictions: bool
    artifacts_intact: bool
    started_at: datetime | None = None
    failure: str = ""
    split_overlap: int | None = None


@dataclass
class Evidence:
    experiment_state: str
    state_reason: str
    protocol: ProtocolDefinition
    protocol_intact: bool
    protocol_locked_at: datetime | None
    protocol_revised_after_results: bool
    runs: list[RunEvidence]
    fields: dict[str, dict[str, Any]]
    published: list[dict[str, Any]]
    config: dict[str, Any]
    dataset: dict[str, Any]
    comparison: dict[str, Any] | None = None
    deviations: list[dict[str, Any]] = field(default_factory=list)
    synthetic: bool = False


@dataclass
class Criterion:
    key: str
    label: str
    category: str
    level: str
    state: str
    explanation: str
    expected: str = ""
    observed: str = ""


@dataclass
class Verdict:
    outcome: str
    rationale: str
    criteria: list[Criterion]
    comparisons: list[dict[str, Any]]
    limitations: list[str]
    deviations: list[dict[str, Any]]


def _plain(value: Any, missing: str = "not stated") -> str:
    if value is None:
        return missing
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(map(str, value))
    return str(value).replace("_", " ")


def _show(metric: str, value: float | None) -> str:
    if value is None:
        return "—"
    spec = METRICS[metric]
    return f"{value * 100:.2f}%" if spec.is_fraction else f"{value:.6g}"


def within(published: float, reproduced: float, target: MetricTarget) -> tuple[bool, float]:
    """Apply the locked tolerance. Returns the decision and the margin in metric units."""
    margin = target.tolerance
    if target.tolerance_kind == "relative":
        margin = target.tolerance * abs(published)
    gap = reproduced - published
    slack = margin + _EPS * max(1.0, abs(published))
    if target.mode == "non_inferior":
        worse = -gap if METRICS[target.metric].direction == "higher" else gap
        return worse <= slack, margin
    return abs(gap) <= slack, margin


def compare_metric(target: MetricTarget, evidence: Evidence) -> dict[str, Any]:
    p = evidence.protocol
    spec = METRICS[target.metric]
    completed = [r for r in evidence.runs if r.state == "COMPLETED"]
    task = evidence.config.get("task", spec.task)
    out: dict[str, Any] = {
        "metric": target.metric, "label": spec.name, "direction": spec.direction,
        "unit": spec.unit, "is_fraction": spec.is_fraction, "required": target.required,
        "published": target.published_value, "published_metric": target.published_metric,
        "mode": target.mode, "tolerance": target.tolerance,
        "tolerance_kind": target.tolerance_kind, "state": C.NOT_EVALUABLE, "reason": "",
        "runs": [], "summary": None, "difference": None, "relative_difference_percent": None,
        "percentage_points": None, "margin": None, "difference_test": None, "equivalence": None,
        "non_inferiority": None, "effect_size": None, "sensitivity": None,
    }  # fmt: skip
    ok, why = comparable(target.published_metric, target.metric)
    if ok and task != spec.task:
        ok, why = False, f"{spec.name} is a {spec.task} metric, but the experiment is a {task}."
    if not ok:
        out["reason"] = why
        return out
    source = [
        r for r in evidence.published
        if r["metric"] == target.published_metric
        and abs(r["value"] - target.published_value) <= 1e-9 * max(1.0, abs(r["value"]))
    ]  # fmt: skip
    # Two rows can show the same number. The one that was chosen as the target is quoted.
    source.sort(key=lambda r: not r.get("is_primary"))
    if not source:
        out["reason"] = "The published value is not in the approved methodology."
        return out
    out["published_spread"] = source[0].get("spread")
    out["published_spread_kind"] = source[0].get("spread_kind", "")
    out["published_evidence"] = source[0].get("evidence")
    out["published_model"] = source[0].get("model", "")
    out["published_dataset"] = source[0].get("dataset", "")
    values = []
    for r in completed:
        m = r.metrics.get(target.metric)
        value = m["value"] if m else None
        out["runs"].append({"seed": r.seed, "value": value, "note": (m or {}).get("note", "")})
        if value is not None:
            values.append(value)
    if not values:
        notes = {r["note"] for r in out["runs"] if r["note"]}
        out["reason"] = "No completed run produced this metric. " + " ".join(sorted(notes))
        return out
    summary = stats.describe(values, p.confidence_level)
    out["summary"] = summary
    if len(values) < p.required_runs:
        # A run can complete and still have no value, such as a ROC-AUC without both classes.
        out["reason"] = (
            f"Only {len(values)} of {len(completed)} completed runs produced this metric. The "
            f"protocol asks for {p.required_runs}."
        )
        return out
    if not summary["ok"]:
        out["reason"] = summary["reason"]
        return out
    mean, published = summary["mean"], target.published_value
    passed, margin = within(published, mean, target)
    difference = mean - published
    out |= {
        "reproduced": mean,
        "difference": difference,
        "absolute_difference": abs(difference),
        # |reproduced - published| / |published| x 100. Undefined for a published zero.
        "relative_difference_percent": abs(difference) / abs(published) * 100
        if published else None,
        "percentage_points": abs(difference) * 100 if spec.is_fraction else None,
        "margin": margin,
        "difference_test": stats.one_sample_t(values, published),
        "equivalence": stats.tost(values, published, margin, p.alpha),
        "effect_size": stats.standardized_gap(values, published),
        "sensitivity": stats.sensitivity(values, margin, p.alpha),
        "within_tolerance": passed,
    }  # fmt: skip
    if target.mode == "non_inferior":
        out["non_inferiority"] = stats.non_inferiority(
            values, published, margin, spec.direction == "higher", p.alpha
        )
    unit = f"{margin * 100:.2f} percentage points" if spec.is_fraction else f"{margin:.4g}"
    gap = f"{abs(difference) * 100:.2f} percentage points" if spec.is_fraction else (
        f"{abs(difference):.4g}")  # fmt: skip
    out["reason"] = (
        f"The mean over {summary['n']} runs is {gap} from the published value. "
        f"The tolerance is {unit}."
    )
    if target.mode == "non_inferior" and passed and abs(difference) > margin:
        out["reason"] += " It is better than published, which this protocol accepts."
    if p.equivalence_required and passed:
        eq = out["equivalence"]
        if not eq["ok"]:
            out["state"] = C.NOT_EVALUABLE
            out["reason"] += f" Equivalence could not be tested: {eq['reason']}"
            return out
        if not eq["equivalent"]:
            passed = False
            out["reason"] += f" The equivalence test did not succeed (p = {eq['p_value']:.3g})."
    out["state"] = C.PASSED if passed else C.FAILED
    return out


def _stated(f: dict[str, Any] | None) -> bool:
    return bool(f) and f is not None and f.get("value") is not None and f["state"] in {
        EvidenceState.EXTRACTED, EvidenceState.INFERRED, EvidenceState.USER_SUPPLIED}  # fmt: skip


def _equal(a: Any, b: Any) -> bool:
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(a)), abs(float(b)))
    if isinstance(a, list | tuple) and isinstance(b, list | tuple):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b, strict=True))
    return str(a).lower() == str(b).lower()


def _condition(
    key: str, label: str, level: str, pairs: list[tuple[str, Any, Any]], open_: list[str],
    when_empty: str,
) -> Criterion:  # fmt: skip
    """One methodology condition from (name, paper value, used value) pairs."""
    wrong = [p for p in pairs if not _equal(p[1], p[2])]
    expected = "; ".join(f"{n}: {_plain(a)}" for n, a, _ in pairs)
    observed = "; ".join(f"{n}: {_plain(b, 'not set')}" for n, _, b in pairs)
    if wrong:
        text = "Different from the paper: " + "; ".join(
            f"{n} is {_plain(b, 'not set')}, the paper says {_plain(a)}" for n, a, b in wrong
        )
        return Criterion(key, label, "methodology", level, C.FAILED, text + ".", expected, observed)
    if not pairs:
        return Criterion(key, label, "methodology", level, C.NOT_EVALUABLE, when_empty)
    text = "Matches what the paper states."
    if open_:
        text += f" Not stated in the paper: {', '.join(open_)}."
    return Criterion(key, label, "methodology", level, C.PASSED, text, expected, observed)


def conditions(e: Evidence) -> list[Criterion]:
    f, c = e.fields, e.config
    required = set(e.protocol.conditions)
    level = lambda k: MAJOR if k in required else INFO
    out: list[Criterion] = []

    pairs: list[tuple[str, Any, Any]] = []
    if _stated(f.get("sample_count")):
        pairs.append(("rows", f["sample_count"]["value"], e.dataset["rows"]))
    if _stated(f.get("feature_count")):
        pairs.append(("features", f["feature_count"]["value"], e.dataset["features"]))
    identity = _condition(
        "dataset_identity", "Same dataset", CRITICAL if "dataset_identity" in required else INFO,
        pairs, [], "The paper gives no size to compare with, so the dataset cannot be matched.",
    )  # fmt: skip
    if not e.dataset["intact"]:
        identity.state, identity.level = C.FAILED, CRITICAL
        identity.explanation = "The dataset file no longer matches its recorded checksum."
    out.append(identity)

    if c["framework"] == "repository":
        out += _repository_conditions(e, level)
    else:
        s = c["split"]
        method = s["method"]
        pairs, open_ = [], []
        for name, key, used in (
            ("test share", "test_fraction", s["test_fraction"]),
            ("validation share", "validation_fraction", s["validation_fraction"]),
            ("folds", "cross_validation", s["folds"]),
            ("stratified", "stratified", s["stratified"]),
        ):
            if key == "cross_validation":
                used = used if method == "cross_validation" else "none"
            elif key == "test_fraction" and method == "cross_validation":
                # A paper that validates across folds often names the share of one fold as well.
                if _stated(f.get("cross_validation")) or not _stated(f.get(key)):
                    continue
                used = f"{s['folds']}-fold cross-validation"
            elif key in {"test_fraction", "validation_fraction"} and method == "predefined":
                continue
            if _stated(f.get(key)):
                pairs.append((name, f[key]["value"], used))
            elif key in {"test_fraction", "stratified"}:
                open_.append(name)
        if not any(p[0] in {"test share", "folds"} for p in pairs):
            pairs = [p for p in pairs if not _equal(p[1], p[2])]
        empty = (
            f"The test rows are the ones marked in the column {s['split_column']}. Their share is "
            "not compared with the paper." if method == "predefined"
            else "The paper does not state its split sizes."
        )  # fmt: skip
        split = _condition(
            "split_match", "Same data split", level("split_match"), pairs, open_, empty
        )
        if split.state == C.PASSED and method in {"group", "chronological"}:
            rule = "whole groups" if method == "group" else "the latest rows"
            split.explanation += f" This experiment tests on {rule}. Check that the paper does too."
        out.append(split)

        pre = c["preprocessing"]
        pairs, open_ = [], []
        for name, key, used in (
            ("scaling", "normalization", pre["scaling"]),
            ("missing values", "missing_values", pre["missing"]),
            ("encoding", "encoding", pre["encoding"]),
        ):
            if _stated(f.get(key)):
                if key == "encoding" and not e.dataset.get("has_categorical"):
                    continue
                pairs.append((name, f[key]["value"], used))
            elif key != "encoding" or e.dataset.get("has_categorical"):
                open_.append(name)
        out.append(_condition("preprocessing_match", "Same preprocessing",
                              level("preprocessing_match"), pairs, open_,
                              "The paper does not describe its preprocessing."))  # fmt: skip

        torch = c["framework"] == "pytorch"
        used_model = c["training"].get("architecture", "mlp") if torch else c["model"]["name"]
        pairs = [("model", f["model"]["value"], used_model)] if _stated(f.get("model")) else []
        # The template follows the idea of such a network, never its exact layers.
        deep = used_model in {"resnet", "transformer"}
        same = _condition("model_match", "Same kind of model" if deep else "Same model",
                          level("model_match"), pairs, [],
                          "The paper does not name one main model.")  # fmt: skip
        if deep:
            same.explanation += " The template builds this kind of network for tables, not the exact layers of the paper."
        out.append(same)

        params = c["model"]["parameters"]
        training = c["training"]
        pairs, open_ = [], []
        accepted = MODEL_PARAMETERS.get(c["model"]["name"], {})
        for key, x in f.items():
            name = key.removeprefix("hp.")
            if key.startswith("hp."):
                short = "hidden_layer_sizes" if name == "hidden_layers" and not torch else name
                trained = TRAINING_NAMES.get(name, name)
                if torch and used_model == "mlp" and trained != name:
                    continue
                if torch and trained in training:
                    used = training[trained]
                elif not torch and short in accepted:
                    known = LIBRARY_DEFAULTS.get(c["model"]["name"], {})
                    used = params.get(short, known.get(short, "library default"))
                else:
                    continue
            elif torch and key in {"epochs", "batch_size", "learning_rate", "optimizer"}:
                used = training[key]
            else:
                continue
            if _stated(x):
                pairs.append((name, x["value"], used))
            else:
                open_.append(name)
        for d in e.deviations:
            stated = d.get("paper_value") is not None
            if (
                d["path"].startswith("model.parameters.")
                and d["origin"] == "DEFAULT"
                and not stated
            ):
                open_.append(d["path"].rsplit(".", 1)[1])
        out.append(_condition("hyperparameters_match", "Same hyperparameters",
                              level("hyperparameters_match"), pairs, sorted(set(open_)),
                              "The paper states no hyperparameters."))  # fmt: skip

    seeds = f.get("seeds")
    if _stated(seeds):
        assert seeds is not None
        missing = [s for s in seeds["value"] if s not in c["seeds"]]
        out.append(
            Criterion(
                "seed_policy", "Compatible random seeds", "methodology", level("seed_policy"),
                C.FAILED if missing else C.PASSED,
                f"The paper's seeds {missing} were not run." if missing
                else "Every seed the paper names was run.",
                str(seeds["value"]), str(c["seeds"]),
            )
        )  # fmt: skip
    else:
        out.append(
            Criterion("seed_policy", "Compatible random seeds", "methodology",
                      level("seed_policy"), C.NOT_EVALUABLE,
                      "The paper does not state its random seeds.", "", str(c["seeds"]))
        )  # fmt: skip
    return out


def _repository_conditions(e: Evidence, level: Any) -> list[Criterion]:
    groups = {
        "split_match": ("Same data split", {"test_fraction", "train_fraction", "stratified",
                                            "cross_validation"}),
        "preprocessing_match": ("Same preprocessing", {"normalization", "missing_values",
                                                       "encoding"}),
        "model_match": ("Same model", {"model"}),
        "hyperparameters_match": ("Same hyperparameters", None),
    }  # fmt: skip
    rows = (e.comparison or {}).get("rows", [])
    out = []
    for key, (label, names) in groups.items():
        mine = [r for r in rows
                if (r["key"] in names if names else r["key"].startswith("hp.")
                    or r["key"] in {"optimizer", "learning_rate", "batch_size", "epochs"})
                and r["paper"] is not None]  # fmt: skip
        bad = [r for r in mine if r["state"] == "MISMATCH"]
        good = [r for r in mine if r["state"] == "MATCH"]
        if bad:
            state, text = C.FAILED, "The code differs from the paper: " + "; ".join(
                f"{r['label']} is {_plain(r['code'])}, the paper says {_plain(r['paper'])}" for r in bad) + "."  # fmt: skip
        elif good and len(good) == len(mine):
            state, text = C.PASSED, "Static inspection found the paper's values in the code."
        else:
            state, text = C.NOT_EVALUABLE, "Static inspection cannot confirm this from the code."
        out.append(
            Criterion(key, label, "methodology", level(key), state, text,
                      "; ".join(f"{r['label']}: {_plain(r['paper'])}" for r in mine),
                      "; ".join(f"{r['label']}: {_plain(r['code'], 'not found')}" for r in mine))
        )  # fmt: skip
    return out


def verify(e: Evidence) -> Verdict:
    p = e.protocol
    completed = [r for r in e.runs if r.state == "COMPLETED"]
    failed = [r for r in e.runs if r.state in {"FAILED", "TIMED_OUT", "CANCELLED"}]
    criteria: list[Criterion] = []

    enough = len(completed) >= p.required_runs
    criteria.append(
        Criterion("execution_evidence", "Enough completed runs", "execution", CRITICAL,
                  C.PASSED if enough else C.FAILED,
                  f"{len(completed)} of {len(e.runs)} runs completed. "
                  f"The protocol asks for {p.required_runs}.",
                  str(p.required_runs), str(len(completed)))
    )  # fmt: skip
    first = min((r.started_at for r in e.runs if r.started_at), default=None)
    locked = bool(e.protocol_locked_at) and e.protocol_intact
    if locked and first and e.protocol_locked_at and e.protocol_locked_at > first:
        locked = False
    criteria.append(
        Criterion("protocol_locked", "Criteria fixed before execution", "integrity", CRITICAL,
                  C.PASSED if locked else C.FAILED,
                  "The protocol was locked before the first run and has not changed." if locked
                  else "The protocol was not locked before the first run, or it has changed.",
                  "locked before the first run",
                  e.protocol_locked_at.isoformat() if e.protocol_locked_at else "not locked")
    )  # fmt: skip
    if completed:
        intact = all(r.artifacts_intact for r in completed)
        criteria.append(
            Criterion("artifact_integrity", "Artifacts unchanged", "integrity", CRITICAL,
                      C.PASSED if intact else C.FAILED,
                      "Every stored artifact matches its checksum." if intact
                      else "At least one stored artifact is missing or was changed.")
        )  # fmt: skip
        recomputed = [m for r in completed for m in r.metrics.values()
                      if m.get("source") == "predictions" and m.get("agrees") is not None]  # fmt: skip
        clash = [m for m in recomputed if not m["agrees"]]
        unbacked = [r for r in completed if not r.has_predictions]
        if clash:
            state, text = C.FAILED, "Recomputed metrics differ from the run's own numbers."
        elif unbacked:
            state = C.NOT_EVALUABLE
            text = ("Some runs saved no predictions, so their numbers come from the code itself "
                    "and could not be recomputed.")  # fmt: skip
        elif recomputed:
            state = C.PASSED
            text = (
                f"{len(recomputed)} metric values were recomputed from saved predictions and agree."
            )
        else:
            state = C.PASSED
            text = (
                "The platform calculated every metric from the saved predictions. The code reported "
                "no numbers of its own to compare with."
            )
        criteria.append(Criterion("metric_recalculation", "Metrics recomputed independently",
                                  "integrity", CRITICAL, state, text))  # fmt: skip
    if completed or e.experiment_state != "BLOCKED":
        criteria += conditions(e)
    overlaps = [r.split_overlap for r in completed if r.split_overlap]
    if completed and any(r.split_overlap is not None for r in completed):
        criteria.append(
            Criterion("split_overlap", "No copies across the split", "data", INFO,
                      C.FAILED if overlaps else C.PASSED,
                      f"Up to {max(overlaps)} test rows have the same inputs as a training row. "
                      "Scores can be too high." if overlaps
                      else "No test row repeats the inputs of a training row.")
        )  # fmt: skip

    comparisons = [compare_metric(t, e) for t in p.metrics]
    raw = [c["difference_test"]["p_value"] if (c["difference_test"] or {}).get("ok") else None
           for c in comparisons]  # fmt: skip
    for c, adjusted in zip(comparisons, stats.adjust(raw, p.correction), strict=True):
        if adjusted is not None:
            c["difference_test"]["p_adjusted"] = adjusted
            c["difference_test"]["correction"] = p.correction
        criteria.append(
            Criterion(f"metric:{c['metric']}", f"{c['label']} within tolerance", "metric",
                      MAJOR if c["required"] else INFO, c["state"], c["reason"],
                      _show(c["metric"], c["published"]), _show(c["metric"], c.get("reproduced")))
        )  # fmt: skip

    outcome, rationale = decide(e, criteria, bool(completed))
    return Verdict(outcome, rationale, criteria, comparisons,
                   limitations(e, criteria, comparisons, failed), e.deviations)  # fmt: skip


def decide(e: Evidence, criteria: list[Criterion], ran: bool) -> tuple[str, str]:
    """First matching rule wins. The order is part of the documented protocol."""
    if not ran and e.experiment_state in {"BLOCKED", "FAILED"} and _is_blocked(e):
        return Outcome.BLOCKED, (
            f"The experiment could not run: {e.state_reason} This says nothing about the paper."
        )
    critical = [c for c in criteria if c.level == CRITICAL and c.state == C.FAILED]
    if critical:
        names = ", ".join(c.label.lower() for c in critical)
        return Outcome.INCONCLUSIVE, (
            f"No conclusion is possible because a basic condition is not met: {names}. "
            "A failed or invalid run is not evidence against the paper."
        )
    metrics = [c for c in criteria if c.category == "metric" and c.level == MAJOR]
    passed = [c for c in metrics if c.state == C.PASSED]
    missed = [c for c in metrics if c.state == C.FAILED]
    open_ = [c for c in metrics if c.state == C.NOT_EVALUABLE]
    if not passed and not missed:
        return Outcome.INCONCLUSIVE, "None of the required metrics could be compared."
    methods = [c for c in criteria if c.category == "methodology" and c.level != INFO]
    deviating = [c for c in methods if c.state == C.FAILED]
    unknown = [c for c in methods if c.state == C.NOT_EVALUABLE]
    recomputed = next((c for c in criteria if c.key == "metric_recalculation"), None)
    unbacked = recomputed is not None and recomputed.state == C.NOT_EVALUABLE
    if missed and not passed:
        if deviating:
            return Outcome.INCONCLUSIVE, (
                "No required metric is within tolerance, but the experiment also differs from the "
                f"paper in its {_names(deviating)}. The gap may come from that difference."
            )
        return Outcome.NOT_REPRODUCED, (
            "The experiment ran as specified and no required metric is within tolerance."
        )
    if not missed and not open_ and not deviating and not unknown and not unbacked:
        return Outcome.REPRODUCED, (
            f"All {len(passed)} required metrics are within the tolerance fixed before the runs, "
            "and every required methodology condition holds."
        )
    parts = [f"{len(passed)} of {len(metrics)} required metrics are within tolerance"]
    if open_:
        parts.append(f"{len(open_)} could not be compared")
    if deviating:
        parts.append(f"the experiment differs from the paper in its {_names(deviating)}")
    if unknown:
        parts.append(f"the paper leaves its {_names(unknown)} open")
    if unbacked:
        parts.append("some numbers could not be recomputed from predictions")
    return Outcome.PARTIALLY_REPRODUCED, _sentence("; ".join(parts))


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + "."


def _names(items: list[Criterion]) -> str:
    """ "Same data split" and "Compatible random seeds" as "data split" and "random seeds"."""
    names = [c.label.lower().removeprefix("same ").removeprefix("compatible ") for c in items]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _is_blocked(e: Evidence) -> bool:
    return e.experiment_state == "BLOCKED" or e.state_reason.startswith("Unavailable:")


def limitations(
    e: Evidence,
    criteria: list[Criterion],
    comparisons: list[dict[str, Any]],
    failed: list[RunEvidence],
) -> list[str]:
    out: list[str] = []
    if e.synthetic:
        out.append("This project uses synthetic demonstration material, not a published study.")
    if failed:
        listed = "; ".join(f"seed {r.seed}: {r.failure or r.state.lower()}" for r in failed)
        out.append(
            f"{len(failed)} runs did not complete and are left out of the averages ({listed})."
        )
    if e.protocol_revised_after_results:
        out.append(
            "This protocol version was written after earlier results were visible. Treat the "
            "outcome as exploratory, not confirmatory."
        )
    method = e.config["split"]["method"]
    if e.config["framework"] != "repository" and e.runs:
        fixed = e.config["split"]["split_seed"] is not None or method in {
            "predefined", "chronological"}  # fmt: skip
        out.append(
            "All runs share one test split, so the spread shows training randomness only, not "
            "uncertainty about the data." if fixed
            else "Runs resample one dataset, so their test sets overlap. Intervals between runs "
            "are therefore narrower than they would be with new data."
        )  # fmt: skip
        out.append(
            "The implementation was reconstructed from the paper. It is not the authors' code."
        )
    for c in comparisons:
        eq = c["equivalence"]
        if c["state"] == C.PASSED and eq and not e.protocol.equivalence_required:
            if not eq["ok"]:
                out.append(f"{c['label']}: equivalence was not tested. {eq['reason']}")
            elif not eq["equivalent"]:
                out.append(
                    f"{c['label']}: the mean is within tolerance, but the runs vary too much to "
                    f"show equivalence (TOST p = {eq['p_value']:.2g})."
                )
        power_ = c["sensitivity"]
        if power_ and power_["ok"] and power_["power"] < 0.8:
            more = power_["runs_for_80_percent"]
            out.append(
                f"{c['label']}: these runs had a {power_['power']:.0%} chance to detect a gap as "
                "large as the tolerance." + (f" {more} runs would give 80%." if more else "")
            )
    out += [f"{c.label}: {c.explanation}" for c in criteria
            if c.state == C.NOT_EVALUABLE and c.category == "methodology"]  # fmt: skip
    inferred = [f["label"] for f in e.fields.values()
                if f["state"] == EvidenceState.INFERRED and f.get("affects_run")]  # fmt: skip
    if inferred:
        out.append(f"Inferred, not stated in the paper: {', '.join(inferred).lower()}.")
    return out
