# Product specification

## The problem

A machine-learning paper describes data, a method and results. Repeating that experiment is hard:
seeds, splits and preprocessing are missing, code differs from the text, data moves, and a number
such as "94.2%" does not say how it was averaged. ReplicaLab turns the paper into an experiment that
can be run and checked, and records what stood in the way.

The goal is not to make every paper reproducible. The goal is to measure and explain how
reproducible it is.

## Who it is for

- Researchers and students who repeat published work.
- ML engineers who want to know whether a published result holds before they build on it.
- Reviewers who check someone else's reproduction.

## The journey

| Step | What the person does | What ReplicaLab does | Where |
|---|---|---|---|
| 1. Project | Names the study and the question | Creates an isolated workspace | Projects |
| 2. Paper | Uploads a PDF or gives a DOI, arXiv link or URL | Reads text and tables, finds metadata | Paper |
| 3. Methodology | Checks values, corrects, approves | Stores each value with its sentence, page and state | Methodology |
| 4. Material | Attaches data and, if available, code | Checks leakage, pins the commit, compares code with paper | Datasets, Repository |
| 5. Graph | Looks for gaps and contradictions | Draws the stored relationships | Graph |
| 6. Plan | Reviews and changes the configuration | Fills it in from the paper and marks every other origin | Experiments |
| 7. Criteria | Sets metrics and tolerances, locks them | Stores them with a checksum and a time | Experiments |
| 8. Approval | Approves configuration, criteria and cost | Queues the job | Experiments |
| 9. Execution | Watches or cancels | Runs every seed in a container without network | Experiments |
| 10. Decision | Reads it | Recomputes metrics, tests, decides by fixed rules | Verification |
| 11. Audit | Reads objections | Recomputes everything a second time with other code | Verification |
| 12. Report | Exports HTML, PDF and a manifest | Builds it from stored evidence only | Reports |

## Evidence states

Each methodology value has one state: in the paper, inferred, entered by hand, not stated, ambiguous
or conflicting. An inferred or entered value never replaces the paper's value. Both are stored.

## Outcomes

`REPRODUCED`, `PARTIALLY_REPRODUCED`, `NOT_REPRODUCED`, `BLOCKED` and `INCONCLUSIVE`. The exact rules
are in [VERIFICATION_PROTOCOL.md](VERIFICATION_PROTOCOL.md).

## What can be run

- scikit-learn templates: logistic regression, linear regression, ridge, random forest, extra trees,
  gradient boosting, SVM, k nearest neighbours, decision tree, naive Bayes, multilayer perceptron.
- PyTorch templates for tables: fully connected, residual and attention networks, and deep networks without
  shortcuts, with a choice of optimizer, schedule, momentum, warm-up, label smoothing, dropout, weight decay
  and early stopping.
- The authors' own Python script, unchanged, if it writes `predictions.csv` and needs only packages
  that the sandbox image contains.

## Outside the scope

- Training of large models, GPUs, and data that is not a table.
- Judging novelty, wording or ethics of a paper.
- Certifying research. A report documents one attempt.
