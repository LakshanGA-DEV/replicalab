# Changelog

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
