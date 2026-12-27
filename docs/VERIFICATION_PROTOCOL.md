# Verification protocol

The decision is made by `verification/engine.py`, version 1.3.0. It is a pure function: the same
stored evidence always gives the same decision. No language model takes part.

## Before the first run

The researcher locks a protocol: metrics, published values, tolerances, number of runs, conditions,
confidence level and correction. It is stored with a SHA-256 and a time.

- A locked protocol cannot be changed. A revision is a new version with a reason.
- A protocol written after a result of the project was known is marked, also in the report.
- A published value must exist in the approved methodology, so a target cannot be invented.
- An experiment cannot be approved with fewer seeds than the protocol asks for.
- An experiment cannot be approved when its methodology has none of the protocol's published values.
- While the criteria are written, the interface says how many runs give an 80% chance to notice a gap as large as the
  tolerance. The spread comes from the last experiment, else from a standard deviation that the paper prints.

## Criteria

| Level | Meaning |
|---|---|
| Critical | If it fails or cannot be evaluated, there is no positive decision |
| Required | Needed for `REPRODUCED` |
| Informative | Shown, not decisive |

| Criterion | Question |
|---|---|
| Enough completed runs | Did at least the required number finish? |
| Criteria fixed before execution | Was the protocol locked first, and is it unchanged? |
| Artifacts unchanged | Does every stored file match its checksum? |
| Metrics recomputed independently | Do the values follow from the saved predictions? |
| Same dataset | Do rows and features match the paper? |
| Same data split, preprocessing, model, hyperparameters | Does the experiment use the paper's values? |
| Compatible random seeds | Does the paper state its seeds? |
| Overlap of training and test rows | Did test rows occur in training? |
| One criterion per metric | Is the mean within the tolerance? |

## Decision, first match wins

1. The experiment could not run because something was unavailable: `BLOCKED`.
2. A critical criterion failed or cannot be evaluated: `INCONCLUSIVE`.
3. No required metric could be compared: `INCONCLUSIVE`.
4. Every compared required metric missed the tolerance:
   `INCONCLUSIVE` if the method also differs from the paper, because that may be the cause.
   Otherwise `NOT_REPRODUCED`.
5. Every required metric is within the tolerance, every required condition holds and the numbers come
   from predictions: `REPRODUCED`.
6. Everything else: `PARTIALLY_REPRODUCED`, with the reasons.

`NOT_REPRODUCED` describes this attempt. It does not say that the paper is wrong.

## Comparing one metric

- Difference = mean over completed runs − published value. For shares it is given in percentage
  points. The relative difference is `|reproduced − published| / |published| × 100` and undefined for
  a published value of zero.
- A tolerance is absolute or relative to the published value. The limit itself passes.
- "Not worse than published" follows the direction of the metric.
- Macro, micro, weighted and binary F1 are different metrics. If a paper only says "F1", the value is
  ambiguous and not compared until a person decides.
- A metric that fewer completed runs produced than the protocol asks for is not evaluated.
- A stated test share against cross-validation is a deviation, unless the paper cross-validates too. With a predefined
  split column the share is not compared, and the criterion says so.
- A setting left at the library's default counts as equal to a paper that states this value.
- Failed runs are disclosed. They are not part of the mean, and their number is a limitation.

## The second check

The auditor (`verification/auditor.py`) starts again from the files: it recomputes the metrics with
scikit-learn, applies the tolerance itself, checks digests, the lock time and the audit chain, and
derives the decision with its own code. The result is `CONFIRMED` or `CHALLENGED` with objections.
It cannot change the decision, and the interface shows a warning when it disagrees.
