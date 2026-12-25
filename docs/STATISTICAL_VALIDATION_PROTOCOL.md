# Statistical validation protocol

Implementation: `backend/replicalab/verification/stats.py` and `metrics.py`. Each method returns its
assumptions, or the reason why it cannot be used.

| Question | Method | Refuses when |
|---|---|---|
| Where is the mean over runs? | Mean, sample variance (n − 1), Student t interval | Fewer than 2 runs: no interval |
| The same without a normal distribution | Percentile bootstrap with a fixed seed | Fewer than 2 values |
| Share on one test set | Wilson interval | Empty test set |
| Is the mean different from the published number? | One-sample t test | Fewer than 3 runs, or no variation |
| Are two experiments different, same splits? | Paired t test and Wilcoxon | Fewer than 3 pairs, or runs that do not share their test rows |
| Are two experiments different, other splits? | Welch's t test | Fewer than 3 runs on a side |
| Are two classifiers different on the same rows? | Exact McNemar test | No disagreement |
| Is the mean close enough? | TOST equivalence test | Fewer than 3 runs, or no variation |
| Is it not worse? | One-sided non-inferiority test in the direction of the metric | The same |
| How large is the difference? | Standardized gap, Hedges' g | No variation |
| Could a difference have been found? | Power for a gap as large as the tolerance, and runs needed for 80% | No variation |
| Several tests at once | Holm or Benjamini-Hochberg | |

## Rules

- A test that finds no difference is never used as proof of equality. Equivalence has its own test,
  and the interface repeats this next to the p value.
- Runs are paired only when both experiments give the same test rows for the same seed: the same
  template split, or the same script, snapshot and arguments. The authors' script splits the data
  itself, so a comparison with a template uses Welch's test.
- Experiments on different data are shown side by side and not tested.
- The published value is treated as exact. Its own spread is shown, but it is rarely clear whether it
  comes from seeds, folds or a test set.
- Runs on random splits of one dataset overlap in their training rows. They are not fully
  independent, so the intervals are somewhat too narrow. The decision lists this as a limitation.

## How it was validated

| Check | Reference | Test |
|---|---|---|
| Classification, ranking and regression metrics | scikit-learn, on random inputs with ties | `test_metrics.py` |
| Mean and interval, TOST, power, corrections | statsmodels | `test_stats.py` |
| Paired, Welch, Wilcoxon | SciPy | `test_paired_and_independent_tests` |
| Coverage of the t interval | Simulation | `test_t_interval_covers_the_true_mean_as_often_as_promised` |
| Hedges' g, the worked example of the specification (94.20% and 93.87%) | By hand | `test_hedges_g_by_hand`, `test_difference_units_follow_the_specification_example` |
| No difference is not equivalence | Constructed case | `test_no_significant_difference_is_not_equivalence` |
| NaN, infinite, empty, single class, zero published value | Constructed cases | `test_undefined_inputs_raise_instead_of_returning_a_number`, `test_zero_published_value` |

## Metrics

Each metric has a name, definition, formula, direction, unit, averaging, input, range and
implementation version. The list with formulas is on the experiment page and at
`GET /projects/{id}/metrics`. An undefined value is an explicit "not evaluable", never zero.
