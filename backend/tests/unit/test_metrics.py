"""The platform's own metric formulas against scikit-learn and hand-worked numbers."""

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sklearn import metrics as sk

from replicalab.verification import metrics as mt

labels = st.lists(
    st.tuples(st.sampled_from("abc"), st.sampled_from("abc")), min_size=2, max_size=60
)


@given(labels)
@settings(max_examples=150, deadline=None)
def test_label_metrics_agree_with_sklearn(pairs):
    y, p = (np.array(v, dtype=object) for v in zip(*pairs, strict=True))
    assert mt.compute("accuracy", y, p) == pytest.approx(sk.accuracy_score(y, p))
    assert mt.compute("mcc", y, p) == pytest.approx(sk.matthews_corrcoef(y, p), abs=1e-12)
    for average in ("macro", "micro", "weighted"):
        for name, fn in (
            ("precision", sk.precision_score),
            ("recall", sk.recall_score),
            ("f1", sk.f1_score),
        ):
            expected = fn(y, p, average=average, zero_division=0)
            assert mt.compute(f"{name}_{average}", y, p) == pytest.approx(expected), (name, average)


@given(st.lists(st.tuples(st.booleans(), st.integers(0, 6)), min_size=4, max_size=80))
@settings(max_examples=150, deadline=None)
def test_ranking_metrics_agree_with_sklearn_including_ties(rows):
    truth = np.array([t for t, _ in rows])
    if truth.all() or not truth.any():
        return
    s = np.array([v / 6 for _, v in rows])
    y = np.where(truth, "yes", "no").astype(object)
    p = np.where(s > 0.5, "yes", "no").astype(object)
    scores = np.column_stack([1 - s, s])
    args = (y, p, scores, ["no", "yes"], "yes")
    assert mt.compute("roc_auc", *args) == pytest.approx(sk.roc_auc_score(truth, s))
    assert mt.compute("pr_auc", *args) == pytest.approx(sk.average_precision_score(truth, s))
    assert mt.compute("log_loss", *args) == pytest.approx(
        sk.log_loss(y, scores, labels=["no", "yes"])
    )


@given(st.lists(st.tuples(st.floats(-1e3, 1e3), st.floats(-1e3, 1e3)), min_size=3, max_size=50))
@settings(max_examples=100, deadline=None)
def test_regression_metrics_agree_with_sklearn(rows):
    y, p = (np.array(v) for v in zip(*rows, strict=True))
    assert mt.compute("mse", y, p) == pytest.approx(sk.mean_squared_error(y, p))
    assert mt.compute("rmse", y, p) == pytest.approx(math.sqrt(sk.mean_squared_error(y, p)))
    assert mt.compute("mae", y, p) == pytest.approx(sk.mean_absolute_error(y, p))
    if np.sum((y - y.mean()) ** 2) > 1e-6:
        assert mt.compute("r2", y, p) == pytest.approx(sk.r2_score(y, p), rel=1e-6)


def test_worked_example():
    # 3 of 4 positives found, 1 false alarm among 6 negatives.
    y = np.array(["1"] * 4 + ["0"] * 6, dtype=object)
    p = np.array(["1", "1", "1", "0", "1", "0", "0", "0", "0", "0"], dtype=object)
    assert mt.compute("accuracy", y, p) == pytest.approx(0.8)
    assert mt.compute("precision_binary", y, p, positive="1") == pytest.approx(3 / 4)
    assert mt.compute("recall_binary", y, p, positive="1") == pytest.approx(3 / 4)
    assert mt.compute("balanced_accuracy", y, p) == pytest.approx((3 / 4 + 5 / 6) / 2)


def test_multiclass_auc_is_the_unweighted_one_vs_rest_mean():
    rng = np.random.default_rng(1)
    scores = rng.dirichlet([1, 1, 1], 90)
    y = np.array(["a", "b", "c"] * 30, dtype=object)
    expected = sk.roc_auc_score(y, scores, multi_class="ovr", labels=["a", "b", "c"])
    got = mt.compute("roc_auc", y, y, scores, ["a", "b", "c"])
    assert got == pytest.approx(expected)


@pytest.mark.parametrize(
    ("metric", "y", "p", "kw"),
    [
        ("accuracy", [], [], {}),
        ("roc_auc", ["a", "b"], ["a", "b"], {}),
        (
            "roc_auc",
            ["a", "a"],
            ["a", "a"],
            {"scores": np.array([[0.5, 0.5]] * 2), "classes": ["a", "b"]},
        ),
        (
            "roc_auc",
            ["a", "b"],
            ["a", "b"],
            {"scores": np.array([[np.nan, 0.5]] * 2), "classes": ["a", "b"]},
        ),
        (
            "log_loss",
            ["a", "b"],
            ["a", "b"],
            {"scores": np.array([[3.0, 1.0]] * 2), "classes": ["a", "b"]},
        ),
        ("f1_binary", ["a", "b", "c"], ["a", "b", "c"], {}),
        ("r2", [1.0, 1.0], [1.0, 2.0], {}),
        ("mse", [1.0, 2.0], [np.inf, 2.0], {}),
        ("mse", [1.0, 2.0], [np.nan, 2.0], {}),
        ("nonsense", ["a"], ["a"], {}),
    ],
)
def test_undefined_inputs_raise_instead_of_returning_a_number(metric, y, p, kw):
    dtype = float if metric in {"r2", "mse"} else object
    with pytest.raises(mt.MetricUndefined):
        mt.compute(metric, np.array(y, dtype=dtype), np.array(p, dtype=dtype), **kw)


def test_differently_defined_metrics_are_not_comparable():
    assert mt.comparable("f1_macro", "f1_macro")[0]
    for a, b in (
        ("f1_macro", "f1_micro"),
        ("f1", "f1_macro"),
        ("accuracy", "balanced_accuracy"),
        ("roc_auc", "pr_auc"),
    ):
        ok, why = mt.comparable(a, b)
        assert not ok and why


def test_every_metric_is_fully_described():
    for spec in mt.METRICS.values():
        assert spec.definition and spec.formula and spec.aggregation and spec.unit
        assert spec.direction in {"higher", "lower"}
    assert {k for k, s in mt.METRICS.items() if s.direction == "lower"} == {
        "error_rate",
        "log_loss",
        "mse",
        "rmse",
        "mae",
        "top5_error",
    }
    for spec in mt.PUBLISHED_ONLY.values():
        assert spec.key not in mt.METRICS and not spec.computable and spec.definition


def test_top5_error_counts_classes_outside_the_five_most_probable():
    from replicalab.verification.auditor import _score

    classes = list("abcdefg")
    scores = np.array(
        [[7, 6, 5, 4, 3, 2, 1], [1, 2, 3, 4, 5, 6, 7], [1, 1, 1, 1, 1, 1, 1]], dtype=float
    )
    scores /= scores.sum(axis=1, keepdims=True)
    y = np.array(["e", "a", "f"], dtype=object)  # rank 5, rank 7, and sixth of seven equal ones
    p = np.array(["a", "g", "a"], dtype=object)
    value = mt.compute("top5_error", y, p, scores=scores, classes=classes)
    assert value == pytest.approx(2 / 3)
    assert _score("top5_error", y, p, scores, classes, None) == pytest.approx(value)
    with pytest.raises(mt.MetricUndefined, match="five classes"):
        mt.compute("top5_error", y[:1], p[:1], scores=scores[:1, :5], classes=classes[:5])
