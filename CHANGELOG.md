# Changelog

## Unreleased

- A showcase page at `/landing.html`, linked from the footer of the start page.

## 1.3.0 (27 December 2026)

An audit of every module, better accuracy where it could be measured, and help for the gaps of a paper.
The look of the interface is unchanged.

**New**

- *Fill gaps in the paper*: settings that only the authors' code states can be taken into the methodology, with
  file and line. It becomes a new version that a person approves.
- Advice on the number of runs while the criteria are written, from the tolerance and the known spread.
- The plan names columns that identify a record or give away the target, and leaves them out with one click.
- Published results can be downloaded as CSV. Text that a spreadsheet would run as a formula is made harmless.
- The Evaluation lab measures reading public code and noticing problems in datasets as well.

**Reading papers** (rules 1.4.0)

- Two new random sets with 24 papers and 1,184 values. The first runs were 58% right and 23% found (set 3,
  version 1.2.0), then 79% right and 56% found (set 4, improved reader, against 70% and 43% for version 1.2.0).
- Read now: small spreads beside a number, numbers split at their point, several values in one cell, labels printed
  upwards, changes in brackets, abbreviations explained in the text, tables next to text, headings over several rows.
- "Algorithm 5-way" is no longer taken for a caption, and a method called MAE no longer for an error.
- A learning rate that lost its exponent is left out instead of being read as 2.
- A page with a very large drawing no longer uses up the memory.

**Reading code** (inspector 2)

- Follows command-line options, constants, configuration files, `**parameters`, loops over epochs and optimizer
  arguments to the value that is used. 54 of 58 settings of unseen scripts were found, version 1.2.0 found 38.
- A network class named like the paper's model counts as a match. Another name is no longer called a mismatch.
- Variables such as `latest` are no longer taken for the test set. Scripts without a main block are entry points.

**Checking data** (analyst 3)

- With more than two classes, even a plain copy of the target went unnoticed. Fixed, also for coded copies, copies
  with a few errors, logarithms of a numeric target and columns filled in for one class only.
- Copied rows with a new record number are found. Columns that are left out no longer hide copies across the split.

**Corrected**

- Verification: a metric that fewer runs produced than the protocol asks for is not evaluated. A paper's holdout
  share against cross-validation counts as a deviation. A setting equal to the library default does not.
- Planning: one value that the template cannot use no longer stops the whole plan. It is named as an open point.
- A plan can no longer be approved after its published values were changed.
- When a worker dies on every attempt, the experiment or paper is marked as failed instead of running for ever.
- Many large jobs no longer hide a small one in the queue.
- Malformed output of a run can no longer cause an internal error.
- ROC-AUC works for SVM and ridge classifiers. Rows are only dropped for gaps in columns that are used. Empty cells in
  a split column are refused with a clear message.
- The same data file cannot be stored twice by leaving out its target.
- The repository page showed "[object Object]" for missing parts.
- The home page was two pixels too wide on phones with 360 px. The browser tests use this narrower size now.

**Upgrade:** build the sandbox images again with `make images` (and `make image-torch`). There is no database migration.

## 1.2.0 (26 December 2026)

A new interface after the design picture, a better reader, and networks to train.

**Interface**

- Every page follows the design picture: graphite, coral, amber and turquoise, a glowing frame, and the sidebar
  with the account at its foot. The light theme uses darker versions of the same colors.
- The overview of a project is one board with decision, metrics, interval, stages, comparison, checks, graph,
  evidence, data, code, runs, statistics and audit trail. On a phone the numbers and the decision come first.
- Search finds projects, papers, experiments and pages.
- Buttons for sharing, exporting and running are in the head of each project.
- Long lists of columns are folded, compared settings have readable names, and Escape closes the search.
- Reports use the same colors.

**Reading papers**

- Tested with "Attention Is All You Need", "Deep Residual Learning" and "Word2Vec", with all their results tables.
  Version 1.1.0 found 142 of 277 values. All 277 are found now that its errors were used.
- New metrics: BLEU, perplexity, top-5 error and mAP. Top-5 error can also be calculated from a run.
- New settings: momentum, warm-up steps, label smoothing, attention heads, layers, width, feed-forward size, β₁, β₂.
- Titles and years of papers from arXiv, counts such as "4.5 million", headings over several columns, group labels and
  tables with their metric in the corner are read correctly.
- The benchmark has 23 papers. It skips a set whose source cannot be reached.

**Experiments**

- Residual networks, attention networks and deep networks without shortcuts for tables, with momentum, label
  smoothing and step, cosine or warm-up schedules. The plan fills them in from the paper.
- A network that follows the idea of a paper but not its exact layers is named as an open point.
- A score that cannot be calculated from a run is not offered as a target.

## 1.1.0 (25 December 2026)

A check of the whole project, mostly with real papers and untidy data.

**Reading papers**

- New reader for tables without borders: headings over several columns, repeated headings, merged and
  grouped labels, tables side by side, captions above or below. Charts are no longer read as tables.
- Pages with the usual narrow gap between two columns were read across both columns. Fixed.
- "5 × 10⁻⁴" was read as 5. Exponents are kept now.
- Metrics are recognised in column headings, row labels and captions. A drop in accuracy or a top-5
  accuracy is no longer taken for the accuracy. New metric: error rate.
- Wrong readings fixed for splits, optimizer, early stopping, stratification, encoding, number of rows
  and features, authors and year.
- Benchmark with 20 published papers, `make evaluate-papers`, shown in the Evaluation lab.

**Using the results**

- The list of published results can be searched and filtered, shows the dataset, and targets are
  ticked in the list. One target per metric, because a plan compares only one.
- Editing a result no longer loses its dataset, and an F1 without stated averaging no longer appears
  as accuracy in the form.
- Verification and report name the row of the paper that a number comes from.

**Data and decisions**

- A class called "None" was read as missing, so all its rows were dropped. Fixed in the profile, the
  sandbox, the metrics and the second check.
- Files separated by semicolons are accepted. Decimal commas and other encodings get a clear message.
- The second check objected without reason when a target did not fit the task. Now the plan names such a
  target early, and both checks agree.
- A 95% confidence interval in a paper stopped the import on PostgreSQL. Fixed with migration 0003.
- The page of the methodology showed empty remarks for papers with more than 30 of them. Fixed.

After the update, build the sandbox images again (`make images`). The database is migrated on start.

## 1.0.0 (25 December 2026)

First complete version: from a paper to a verified, explained result.

- Papers from PDF, DOI, arXiv and web address. Methodology with quote, page and state of evidence.
- Tables with leakage checks. Code from GitHub or an archive, inspected without running it.
- Methodology graph.
- Plans for scikit-learn, PyTorch and the authors' own script.
- Isolated runs in Docker with repeated seeds, live state and logs.
- Verification with locked criteria, statistics, five outcomes and an independent second check.
- Reports as HTML and PDF, manifests as JSON.
- Teams, roles, reviews, comments, quotas, audit trail.
- Backup, restore, health, metrics and CI.

Known limits are listed in [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).
