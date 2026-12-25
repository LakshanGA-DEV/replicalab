"""Statistical methods. Each returns its assumptions, or a reason it cannot be used.

A result with `ok = False` is an answer too: the question cannot be settled with these data.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from scipy import stats

Result = dict[str, Any]


def _no(reason: str, **extra: Any) -> Result:
    return {"ok": False, "reason": reason, **extra}


def clean(values: Sequence[float]) -> tuple[list[float], int]:
    """Finite values and how many were not."""
    good = [float(v) for v in values if v is not None and math.isfinite(v)]
    return good, len(values) - len(good)


def constant(values: Sequence[float]) -> bool:
    spread = max(values) - min(values)
    return spread <= 1e-12 * max(1.0, max(abs(v) for v in values))


def describe(values: Sequence[float], confidence: float = 0.95) -> Result:
    """Mean, sample variance (n - 1) and a Student t interval for the mean."""
    good, dropped = clean(values)
    n = len(good)
    if n == 0:
        return _no("There are no finite values.", n=0, dropped=dropped)
    mean = float(np.mean(good))
    out: Result = {"ok": True, "n": n, "mean": mean, "dropped": dropped,
                   "min": min(good), "max": max(good), "std": None, "variance": None,
                   "sem": None, "ci": None, "confidence": confidence, "note": ""}  # fmt: skip
    if n == 1:
        out["note"] = "One run gives no information about the spread between runs."
        return out
    if constant(good):
        out |= {"std": 0.0, "variance": 0.0, "sem": 0.0, "ci": [mean, mean],
                "note": "Every run gave the same value."}  # fmt: skip
        return out
    std = float(np.std(good, ddof=1))
    sem = std / math.sqrt(n)
    half = float(stats.t.ppf((1 + confidence) / 2, n - 1)) * sem
    out |= {"std": std, "variance": std**2, "sem": sem, "ci": [mean - half, mean + half]}
    if n < 5:
        out["note"] = f"With {n} runs the interval leans heavily on the normality assumption."
    return out


def bootstrap(
    n: int,
    statistic: Callable[[np.ndarray[Any, Any]], float],
    *,
    confidence: float = 0.95,
    resamples: int = 2000,
    seed: int = 0,
) -> Result:
    """Percentile bootstrap over n exchangeable units. `statistic` gets resampled positions."""
    if n < 10:
        return _no("A bootstrap needs at least 10 independent units.", n=n)
    rng = np.random.default_rng(seed)
    draws, undefined = [], 0
    for _ in range(resamples):
        try:
            value = statistic(rng.integers(0, n, n))
        except ValueError:
            undefined += 1
            continue
        if math.isfinite(value):
            draws.append(value)
        else:
            undefined += 1
    if undefined > 0.05 * resamples:
        return _no("The statistic is undefined in too many resamples.", n=n)
    tail = (1 - confidence) / 2
    low, high = np.quantile(draws, [tail, 1 - tail])
    return {"ok": True, "n": n, "ci": [float(low), float(high)], "std_error": float(np.std(draws, ddof=1)),
            "confidence": confidence, "resamples": resamples, "undefined": undefined, "seed": seed,
            "method": "percentile bootstrap"}  # fmt: skip


def wilson(successes: int, n: int, confidence: float = 0.95) -> Result:
    """Wilson score interval for a proportion such as accuracy on one test set."""
    if n <= 0 or not 0 <= successes <= n:
        return _no("The counts are not valid.")
    z = float(stats.norm.ppf((1 + confidence) / 2))
    p = successes / n
    d = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / d
    return {"ok": True, "estimate": p, "ci": [max(0.0, centre - half), min(1.0, centre + half)],
            "confidence": confidence, "method": "Wilson score"}  # fmt: skip


def one_sample_t(values: Sequence[float], reference: float) -> Result:
    """Is the mean over runs different from a fixed published number?"""
    good, _ = clean(values)
    if len(good) < 3:
        return _no("At least three runs are needed for this test.", n=len(good))
    if constant(good):
        return _no("The runs do not vary, so a t test is undefined.", n=len(good))
    t = stats.ttest_1samp(good, reference)
    return {"ok": True, "test": "one-sample t test", "n": len(good), "statistic": float(t.statistic),
            "df": len(good) - 1, "p_value": float(t.pvalue),
            "assumptions": ["Runs are independent given the data.",
                            "Run means are approximately normal.",
                            "The published value is treated as exact."]}  # fmt: skip


def paired(a: Sequence[float], b: Sequence[float]) -> Result:
    """Paired t and Wilcoxon tests. Position i must be the same split and seed on both sides."""
    if len(a) != len(b):
        return _no("The samples are not paired: they have different lengths.")
    pairs = [(x, y) for x, y in zip(a, b, strict=True) if math.isfinite(x) and math.isfinite(y)]
    if len(pairs) < 3:
        return _no("At least three complete pairs are needed.", n=len(pairs))
    d = np.array([x - y for x, y in pairs])
    if constant(d.tolist()):
        return _no("Every pair differs by the same amount, so the test is undefined.",
                   n=len(pairs), mean_difference=float(d.mean()))  # fmt: skip
    t = stats.ttest_1samp(d, 0.0)
    w = stats.wilcoxon(d) if np.any(d != 0) else None
    return {"ok": True, "test": "paired t test", "n": len(pairs), "mean_difference": float(d.mean()),
            "statistic": float(t.statistic), "df": len(pairs) - 1, "p_value": float(t.pvalue),
            "wilcoxon_p": float(w.pvalue) if w is not None else None,
            "effect_size": {"name": "Cohen's dz", "value": float(d.mean() / d.std(ddof=1))},
            "assumptions": ["Each pair shares its split and seed.",
                            "Differences are approximately normal (Wilcoxon does not need this)."],
            }  # fmt: skip


def independent(a: Sequence[float], b: Sequence[float]) -> Result:
    """Welch's test for two unrelated sets of runs."""
    x, y = clean(a)[0], clean(b)[0]
    if min(len(x), len(y)) < 3:
        return _no("Each side needs at least three runs.", n=[len(x), len(y)])
    if constant(x) and constant(y):
        return _no("Neither side varies, so the test is undefined.", n=[len(x), len(y)])
    t = stats.ttest_ind(x, y, equal_var=False)
    return {"ok": True, "test": "Welch t test", "n": [len(x), len(y)],
            "mean_difference": float(np.mean(x) - np.mean(y)), "statistic": float(t.statistic),
            "df": float(t.df), "p_value": float(t.pvalue),
            "effect_size": {"name": "Hedges' g", "value": hedges_g(x, y)},
            "assumptions": ["The two sets of runs are independent.",
                            "Run means are approximately normal."]}  # fmt: skip


def hedges_g(a: Sequence[float], b: Sequence[float]) -> float | None:
    n1, n2 = len(a), len(b)
    pooled = ((n1 - 1) * np.var(a, ddof=1) + (n2 - 1) * np.var(b, ddof=1)) / (n1 + n2 - 2)
    if pooled <= 0:
        return None
    d = (np.mean(a) - np.mean(b)) / math.sqrt(pooled)
    return float(d * (1 - 3 / (4 * (n1 + n2) - 9)))


def standardized_gap(values: Sequence[float], reference: float) -> float | None:
    good, _ = clean(values)
    if len(good) < 2 or constant(good):
        return None
    return float((np.mean(good) - reference) / np.std(good, ddof=1))


def tost(values: Sequence[float], reference: float, margin: float, alpha: float = 0.05) -> Result:
    """Two one-sided tests: is the mean within reference ± margin?

    Equivalence is claimed only when both one-sided tests reject. A non-significant
    difference test never leads here.
    """
    good, _ = clean(values)
    if margin <= 0:
        return _no("The equivalence margin must be positive.")
    if len(good) < 3:
        return _no("Equivalence testing needs at least three runs.", n=len(good))
    if constant(good):
        return _no("The runs do not vary, so equivalence cannot be tested.", n=len(good))
    low = stats.ttest_1samp(good, reference - margin, alternative="greater")
    high = stats.ttest_1samp(good, reference + margin, alternative="less")
    p = max(float(low.pvalue), float(high.pvalue))
    return {"ok": True, "test": "TOST equivalence test", "n": len(good), "margin": margin,
            "p_lower": float(low.pvalue), "p_upper": float(high.pvalue), "p_value": p,
            "equivalent": p < alpha, "alpha": alpha}  # fmt: skip


def non_inferiority(
    values: Sequence[float], reference: float, margin: float, higher_is_better: bool, alpha: float
) -> Result:
    good, _ = clean(values)
    if len(good) < 3:
        return _no("Non-inferiority testing needs at least three runs.", n=len(good))
    if constant(good):
        return _no("The runs do not vary, so the test is undefined.", n=len(good))
    bound = reference - margin if higher_is_better else reference + margin
    t = stats.ttest_1samp(good, bound, alternative="greater" if higher_is_better else "less")
    return {"ok": True, "test": "one-sided non-inferiority test", "n": len(good), "bound": bound,
            "p_value": float(t.pvalue), "non_inferior": float(t.pvalue) < alpha}  # fmt: skip


def power(effect: float, n: int, alpha: float = 0.05) -> float:
    """Power of a two-sided one-sample t test for a standardized effect."""
    if n < 2:
        return 0.0
    df, shift = n - 1, abs(effect) * math.sqrt(n)
    critical = stats.t.ppf(1 - alpha / 2, df)
    value = stats.nct.sf(critical, df, shift) + stats.nct.cdf(-critical, df, shift)
    return float(min(1.0, max(0.0, value)))


def runs_needed(
    effect: float, target: float = 0.8, alpha: float = 0.05, limit: int = 1000
) -> int | None:
    """Smallest number of runs that reaches the target power, up to a limit."""
    if effect == 0:
        return None
    return next((n for n in range(2, limit + 1) if power(effect, n, alpha) >= target), None)


def sensitivity(values: Sequence[float], margin: float, alpha: float = 0.05) -> Result:
    """Could this many runs have detected a gap as large as the tolerance?"""
    good, _ = clean(values)
    if len(good) < 2 or constant(good):
        return _no("The spread between runs is unknown or zero.", n=len(good))
    effect = margin / float(np.std(good, ddof=1))
    return {"ok": True, "effect": effect, "n": len(good), "power": power(effect, len(good), alpha),
            "runs_for_80_percent": runs_needed(effect, 0.8, alpha)}  # fmt: skip


def adjust(p_values: Sequence[float | None], method: str) -> list[float | None]:
    """Holm or Benjamini-Hochberg adjusted p values. Missing entries stay missing."""
    if method == "none":
        return list(p_values)
    present = [(i, p) for i, p in enumerate(p_values) if p is not None]
    m = len(present)
    out: list[float | None] = [None] * len(p_values)
    ordered = sorted(present, key=lambda x: x[1])
    if method == "holm":
        running = 0.0
        for rank, (i, p) in enumerate(ordered):
            running = max(running, min(1.0, (m - rank) * p))
            out[i] = running
    elif method == "benjamini-hochberg":
        running = 1.0
        for rank, (i, p) in reversed(list(enumerate(ordered, 1))):
            running = min(running, p * m / rank)
            out[i] = running
    else:
        raise ValueError(f"Unknown correction {method}.")
    return out


def mcnemar(only_a_right: int, only_b_right: int) -> Result:
    """Exact test for two classifiers scored on the same test rows."""
    n = only_a_right + only_b_right
    if n == 0:
        return _no("Both models are right and wrong on the same rows.")
    p = float(stats.binomtest(min(only_a_right, only_b_right), n, 0.5).pvalue)
    return {"ok": True, "test": "exact McNemar test", "n": n, "p_value": p,
            "assumptions": ["Both models were scored on the same rows."]}  # fmt: skip
