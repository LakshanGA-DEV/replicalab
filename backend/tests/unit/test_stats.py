"""Statistics against statsmodels, SciPy's own routines and textbook numbers."""

import math

import numpy as np
import pytest
from scipy import stats as sp
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.power import TTestPower
from statsmodels.stats.proportion import proportion_confint
from statsmodels.stats.weightstats import DescrStatsW

from replicalab.verification import stats

RUNS = [0.931, 0.942, 0.938, 0.935, 0.944, 0.929]


def test_summary_matches_statsmodels():
    d, ref = stats.describe(RUNS), DescrStatsW(RUNS)
    assert d["mean"] == pytest.approx(ref.mean)
    assert d["std"] == pytest.approx(np.std(RUNS, ddof=1))
    assert d["variance"] == pytest.approx(d["std"] ** 2)
    assert d["ci"] == pytest.approx(ref.tconfint_mean(0.05))


def test_summary_of_one_equal_or_broken_values():
    one = stats.describe([0.9])
    assert one["mean"] == 0.9 and one["ci"] is None and one["std"] is None and one["note"]
    same = stats.describe([0.9, 0.9, 0.9])
    assert same["std"] == 0 and same["ci"] == [0.9, 0.9]
    assert stats.describe([math.nan, math.inf])["ok"] is False
    assert stats.describe([0.5, math.nan, 0.7])["dropped"] == 1
    assert stats.describe([])["ok"] is False


def test_t_interval_covers_the_true_mean_as_often_as_promised():
    rng = np.random.default_rng(7)
    hits = 0
    for _ in range(2000):
        low, high = stats.describe(rng.normal(5, 2, 8).tolist())["ci"]
        hits += low <= 5 <= high
    assert 0.935 <= hits / 2000 <= 0.965


def test_wilson_interval():
    got = stats.wilson(45, 50)
    assert got["ci"] == pytest.approx(proportion_confint(45, 50, method="wilson"))
    assert stats.wilson(50, 50)["ci"][1] == 1.0
    assert not stats.wilson(5, 0)["ok"]


def test_equivalence_matches_statsmodels_and_needs_both_sides():
    got = stats.tost(RUNS, 0.94, 0.02)
    p = DescrStatsW(RUNS).ttost_mean(0.92, 0.96)[0]
    assert got["p_value"] == pytest.approx(p) and got["equivalent"]
    assert not stats.tost(RUNS, 0.94, 0.001)["equivalent"]


def test_no_significant_difference_is_not_equivalence():
    noisy = [0.80, 0.99, 0.70, 0.97]
    assert stats.one_sample_t(noisy, 0.86)["p_value"] > 0.5
    assert not stats.tost(noisy, 0.86, 0.02)["equivalent"]


def test_tests_refuse_data_that_cannot_answer():
    assert not stats.tost([0.9, 0.9], 0.9, 0.01)["ok"]
    assert not stats.tost([0.9, 0.9, 0.9], 0.9, 0.01)["ok"]
    assert not stats.tost(RUNS, 0.9, 0)["ok"]
    assert not stats.one_sample_t([0.9, 0.9, 0.9], 0.8)["ok"]
    assert not stats.paired([1, 2, 3], [1, 2])["ok"]
    assert not stats.paired([1, 2, 3], [0, 1, 2])["ok"]
    assert not stats.independent([1, 2], [3, 4, 5])["ok"]


def test_paired_and_independent_tests():
    a, b = np.array(RUNS), np.array([0.92, 0.94, 0.93, 0.93, 0.94, 0.92])
    assert stats.paired(a, b)["p_value"] == pytest.approx(sp.ttest_rel(a, b).pvalue)
    assert stats.paired(a, b)["wilcoxon_p"] == pytest.approx(sp.wilcoxon(a - b).pvalue)
    welch = sp.ttest_ind(a, b[:4], equal_var=False)
    assert stats.independent(a, b[:4])["p_value"] == pytest.approx(welch.pvalue)


def test_hedges_g_by_hand():
    a, b = [2.0, 4.0, 6.0], [1.0, 2.0, 3.0]
    # Pooled SD = sqrt((2*4 + 2*1) / 4), d = 2 / 1.5811, correction 1 - 3/15.
    assert stats.hedges_g(a, b) == pytest.approx(2 / math.sqrt(2.5) * 0.8)


def test_power_matches_statsmodels():
    for effect, n in ((0.5, 10), (1.0, 6), (2.0, 4)):
        assert stats.power(effect, n) == pytest.approx(
            TTestPower().power(effect, n, 0.05), abs=1e-6
        )
    n = stats.runs_needed(0.8)
    assert stats.power(0.8, n) >= 0.8 > stats.power(0.8, n - 1)


@pytest.mark.parametrize(("method", "name"), [("holm", "holm"), ("benjamini-hochberg", "fdr_bh")])
def test_corrections_match_statsmodels(method, name):
    p = [0.04, 0.001, 0.03, 0.2, 0.03]
    assert stats.adjust(p, method) == pytest.approx(multipletests(p, method=name)[1].tolist())
    with_gap = stats.adjust([0.01, None, 0.02], method)
    assert with_gap[1] is None and with_gap[0] == pytest.approx(0.02)


def test_non_inferiority_follows_the_direction():
    assert stats.non_inferiority(RUNS, 0.94, 0.02, True, 0.05)["non_inferior"]
    assert not stats.non_inferiority([0.90, 0.91, 0.90], 0.94, 0.02, True, 0.05)["non_inferior"]
    assert stats.non_inferiority([1.01, 1.02, 1.0], 1.0, 0.1, False, 0.05)["non_inferior"]


def test_bootstrap_is_repeatable_and_close_to_theory():
    x = np.random.default_rng(3).normal(10, 2, 200)
    a, b = (stats.bootstrap(200, lambda i: float(x[i].mean())) for _ in range(2))
    assert a == b
    assert a["std_error"] == pytest.approx(x.std(ddof=1) / math.sqrt(200), rel=0.1)
    assert not stats.bootstrap(5, lambda i: 0.0)["ok"]


def test_mcnemar_is_the_exact_binomial_test():
    assert stats.mcnemar(9, 2)["p_value"] == pytest.approx(sp.binomtest(2, 11).pvalue)
    assert not stats.mcnemar(0, 0)["ok"]
