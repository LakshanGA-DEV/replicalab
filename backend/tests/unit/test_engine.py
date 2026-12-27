"""The decision table, one rule at a time."""

import copy
from datetime import UTC, datetime, timedelta

import pytest

from replicalab.planning.config import ExperimentConfig, ProtocolDefinition
from replicalab.verification.engine import Evidence, RunEvidence, verify, within

T0 = datetime(2026, 1, 1, tzinfo=UTC)
FIELDS = {
    "sample_count": 100, "feature_count": 4, "test_fraction": 0.2, "stratified": True, "normalization": "standard",
    "missing_values": "none", "model": "random_forest", "hp.n_estimators": 50, "hp.max_depth": 5, "seeds": [0, 1, 2],
}  # fmt: skip


def field(value, state="EXTRACTED"):
    return {"value": value, "state": state, "label": "x", "explanation": "", "affects_run": True}


def evidence(
    values=(0.90, 0.91, 0.92), published=0.91, tolerance=0.02, metric="accuracy", **protocol
):
    config = ExperimentConfig(
        target="y", seeds=list(range(len(values))) or [0], split={"test_fraction": 0.2, "stratified": True},
        preprocessing={"scaling": "standard"}, model={"name": "random_forest", "parameters": {"n_estimators": 50, "max_depth": 5}},
    ).model_dump()  # fmt: skip
    target = {
        "metric": metric,
        "published_metric": metric,
        "published_value": published,
        "tolerance": tolerance,
    }
    definition = {"metrics": [target], "required_runs": min(3, max(1, len(values))),
                  "conditions": ["dataset_identity", "split_match", "model_match", "hyperparameters_match"]} | protocol  # fmt: skip
    runs = [
        RunEvidence(i, "COMPLETED", {metric: {"value": v, "note": "", "source": "predictions", "agrees": True}}, True, True, T0 + timedelta(minutes=i + 1))
        for i, v in enumerate(values)
    ]  # fmt: skip
    return Evidence(
        "COMPLETED", "", ProtocolDefinition.model_validate(definition), True, T0, False, runs,
        {k: field(v) for k, v in FIELDS.items()}, [{"metric": metric, "value": published}], config,
        {"rows": 100, "features": 4, "intact": True, "has_categorical": False},
    )  # fmt: skip


def outcome(e):
    return verify(e).outcome


def state(e, key):
    return next(c.state for c in verify(e).criteria if c.key == key)


def test_reproduced():
    v = verify(evidence())
    assert v.outcome == "REPRODUCED"
    c = v.comparisons[0]
    assert c["difference"] == pytest.approx(0.0, abs=1e-12) and c["state"] == "PASSED"


def test_difference_units_follow_the_specification_example():
    c = verify(evidence(values=(0.9387,) * 3, published=0.9420)).comparisons[0]
    assert c["percentage_points"] == pytest.approx(0.33)
    assert c["relative_difference_percent"] == pytest.approx(0.33 / 94.20 * 100)
    assert c["difference"] == pytest.approx(-0.0033)


def test_not_reproduced_when_the_method_matches_and_the_metric_misses():
    assert outcome(evidence(published=0.80)) == "NOT_REPRODUCED"


def test_a_miss_with_a_changed_method_is_inconclusive():
    e = evidence(published=0.80)
    e.config["split"]["test_fraction"] = 0.5
    assert outcome(e) == "INCONCLUSIVE"


def test_a_hit_with_a_changed_method_is_only_partial():
    e = evidence()
    e.config["split"]["test_fraction"] = 0.3
    v = verify(e)
    assert v.outcome == "PARTIALLY_REPRODUCED" and "in its data split" in v.rationale


def test_a_required_condition_the_paper_leaves_open_prevents_full_reproduction():
    e = evidence()
    for key in ("test_fraction", "stratified"):
        e.fields[key] = field(None, "MISSING")
    assert state(e, "split_match") == "NOT_EVALUABLE"
    assert outcome(e) == "PARTIALLY_REPRODUCED"


def test_different_dataset_makes_the_comparison_invalid():
    e = evidence()
    e.dataset["rows"] = 80
    assert outcome(e) == "INCONCLUSIVE"


def test_changed_files_protocol_or_numbers_invalidate_the_result():
    for change in (
        lambda e: e.dataset.update(intact=False),
        lambda e: setattr(e, "protocol_intact", False),
        lambda e: setattr(e, "protocol_locked_at", T0 + timedelta(minutes=5)),
        lambda e: setattr(e, "protocol_locked_at", None),
        lambda e: setattr(e.runs[0], "artifacts_intact", False),
        lambda e: e.runs[0].metrics["accuracy"].update(agrees=False),
    ):
        e = evidence()
        change(e)
        assert outcome(e) == "INCONCLUSIVE"


def test_blocked_and_failed_experiments_say_nothing_about_the_paper():
    e = evidence(values=())
    e.runs = [RunEvidence(0, "FAILED", {}, False, True, None, "boom")]
    e.experiment_state, e.state_reason = "FAILED", "Unavailable: Docker is not installed."
    assert outcome(e) == "BLOCKED"
    e.state_reason = "The script ended with an error."
    assert outcome(e) == "INCONCLUSIVE"
    e.experiment_state = "TIMED_OUT"
    assert outcome(e) == "INCONCLUSIVE"


def test_too_few_completed_runs():
    e = evidence()
    e.runs[1].state = "FAILED"
    v = verify(e)
    assert v.outcome == "INCONCLUSIVE"
    assert any("did not complete" in text for text in v.limitations)


def test_failed_runs_are_disclosed_even_when_enough_completed():
    e = evidence(values=(0.90, 0.91, 0.92, 0.91))
    e.runs[3].state, e.runs[3].failure = "TIMED_OUT", "too slow"
    v = verify(e)
    assert v.outcome == "REPRODUCED" and any("seed 3: too slow" in text for text in v.limitations)


def test_lower_is_better_and_non_inferiority():
    better = evidence(values=(0.10, 0.11, 0.12), published=0.30, metric="log_loss")
    assert outcome(better) == "NOT_REPRODUCED"  # Two-sided: a much better score is not a match.
    better.protocol.metrics[0].mode = "non_inferior"
    assert outcome(better) == "REPRODUCED"
    worse = evidence(values=(0.50, 0.51, 0.52), published=0.30, metric="log_loss")
    worse.protocol.metrics[0].mode = "non_inferior"
    assert outcome(worse) == "NOT_REPRODUCED"


def test_zero_published_value():
    c = verify(evidence(values=(0.001, 0.0, 0.002), published=0.0, metric="mcc")).comparisons[0]
    assert c["relative_difference_percent"] is None and c["state"] == "PASSED"


def test_nan_and_missing_metrics_are_not_evaluable():
    for value in (float("nan"), float("inf"), None):
        e = evidence()
        for r in e.runs:
            r.metrics["accuracy"]["value"] = value
        v = verify(e)
        assert v.comparisons[0]["state"] == "NOT_EVALUABLE" and v.outcome == "INCONCLUSIVE"


def test_unqualified_f1_is_never_compared():
    e = evidence(metric="f1_macro")
    e.protocol.metrics[0].published_metric = "f1"
    e.published = [{"metric": "f1", "value": 0.91}]
    c = verify(e).comparisons[0]
    assert c["state"] == "NOT_EVALUABLE" and "averaging" in c["reason"]


def test_published_value_must_come_from_the_methodology():
    e = evidence()
    e.published = [{"metric": "accuracy", "value": 0.5}]
    assert verify(e).comparisons[0]["state"] == "NOT_EVALUABLE"


def test_equivalence_can_be_required():
    e = evidence(values=(0.88, 0.91, 0.94), equivalence_required=True)
    assert outcome(e) == "NOT_REPRODUCED"  # Within tolerance on average, but too noisy.
    tight = evidence(values=(0.909, 0.910, 0.911), equivalence_required=True)
    assert outcome(tight) == "REPRODUCED"
    same = evidence(values=(0.91, 0.91, 0.91), equivalence_required=True)
    assert outcome(same) == "INCONCLUSIVE"  # No spread, so the test is undefined.


def test_mixed_metrics_are_partial():
    e = evidence()
    e.protocol = ProtocolDefinition.model_validate({"required_runs": 3, "conditions": [], "metrics": [
        {"metric": "accuracy", "published_metric": "accuracy", "published_value": 0.91, "tolerance": 0.02},
        {"metric": "f1_macro", "published_metric": "f1_macro", "published_value": 0.50, "tolerance": 0.02}]})  # fmt: skip
    e.published.append({"metric": "f1_macro", "value": 0.50})
    for r in e.runs:
        r.metrics["f1_macro"] = {"value": 0.9, "note": "", "source": "predictions", "agrees": True}
    assert outcome(e) == "PARTIALLY_REPRODUCED"


def test_reported_only_numbers_cannot_give_full_reproduction():
    e = evidence()
    for r in e.runs:
        r.has_predictions = False
        r.metrics["accuracy"].update(source="reported", agrees=None)
    assert outcome(e) == "PARTIALLY_REPRODUCED"


def test_exploratory_protocols_are_labelled():
    e = evidence()
    e.protocol_revised_after_results = True
    assert any("exploratory" in text for text in verify(e).limitations)


def test_tolerance_boundary_is_inclusive_and_relative_uses_the_published_value():
    t = evidence().protocol.metrics[0]
    assert within(0.91, 0.93, t)[0] and within(0.91, 0.89, t)[0] and not within(0.91, 0.9301, t)[0]
    t.tolerance, t.tolerance_kind = 0.1, "relative"
    assert within(200.0, 219.9, t)[0] and not within(200.0, 220.1, t)[0]


def test_verification_is_deterministic():
    e = evidence()
    assert verify(copy.deepcopy(e)) == verify(e)


def test_runs_without_a_value_do_not_count_as_enough_runs():
    e = evidence()
    e.runs[2].metrics["accuracy"]["value"] = None
    metric = verify(e).comparisons[0]
    assert metric["state"] == "NOT_EVALUABLE" and "2 of 3" in metric["reason"]
    assert outcome(e) != "REPRODUCED"


def test_a_stated_holdout_against_cross_validation_is_a_deviation():
    e = evidence()
    e.config["split"] |= {"method": "cross_validation", "folds": 5}
    assert state(e, "split_match") == "FAILED"
    e.fields["cross_validation"] = field(5)
    assert state(e, "split_match") == "PASSED"


def test_a_predefined_split_says_that_its_share_is_not_compared():
    e = evidence()
    e.config["split"] |= {"method": "predefined", "split_column": "part", "stratified": False}
    e.fields.pop("stratified")
    text = next(c.explanation for c in verify(e).criteria if c.key == "split_match")
    assert "column part" in text


def test_a_value_equal_to_the_library_default_is_no_deviation():
    e = evidence()
    e.config["model"]["parameters"].pop("n_estimators")
    e.fields["hp.n_estimators"] = field(100)
    assert state(e, "hyperparameters_match") == "PASSED"
    e.fields["hp.n_estimators"] = field(50)
    assert state(e, "hyperparameters_match") == "FAILED"
