# Acceptance benchmarks

| # | Benchmark | How and with what | Threshold | Observed | Limits |
|---|---|---|---|---|---|
| 1 | Complete journey in a browser | Playwright, demonstration study, Docker sandbox, SQLite and compose with PostgreSQL | Passes without script errors | Passed on both | One browser (Chromium) |
| 2 | Pages without accessibility violations | axe-core, 31 pages, 4 combinations | 0 | 0 | Automatic rules only |
| 3 | Pages without sideways scrolling | 1440, 834, 390 px | 0 | 0 | |
| 4 | Stranger is refused on every project route | HTTP, list of routes from the application | 100% | 100% | |
| 5 | Extraction on held-out documents, F1 | 6 synthetic documents, 67 values | 0.90 | 0.977 (first run 0.969) | Synthetic, same author, two answers corrected later |
| 6 | Quotes exist in the document | The same | 100% | 52 of 52 | |
| 7 | Results tables of real papers never seen before | 8 papers, 357 values, first run | None was set before this run. For the next set: precision 0.90 | Precision 0.938, recall 0.423 | Machine learning only, one annotation |
| 7b | All results tables of three famous papers, first run | 3 papers, 277 values | Precision 0.90 | Precision 0.953, recall 0.513 | Chosen papers, not a random sample |
| 7d | Results of 24 more random papers, first run | 664 and 520 values | Precision 0.90, set after row 7 | **Not reached.** Version 1.2.0: precision 0.584 and 0.702, recall 0.226 and 0.425. Improved reader on the second of them: 0.789 and 0.560 | Machine learning only, one annotation |
| 7e | Settings of 15 random public scripts, first run | 58 settings | None was set before | Precision 0.982, recall 0.931 | Mostly examples |
| 7f | Problems put into public datasets | 57 cases, 30 clean checks | None was set before | 57 noticed, 0 false alarms, after improvement | Same author for problems and checks |
| 7c | A deep network with shortcuts learns, the same one without fails | Digits, 5 seeds each, Docker | Error of the first at most half of the second | 2.11% and 47.94% | Small dataset for tables, not CIFAR-10. The threshold was written down after the run |
| 8 | Metrics equal scikit-learn | Random inputs | Relative difference below 1e-6 | Passed | |
| 9 | Statistics equal statsmodels and SciPy | Random inputs | Rounding | Passed | |
| 10 | Right decision in controlled scenarios | 8 scenarios | 8 of 8 | 8 of 8 | One dataset |
| 11 | Same seed gives the same predictions | Docker, two runs | Identical | Identical | CPU, same image |
| 12 | Limits of the sandbox hold | Hostile scripts in Docker | All stopped | All stopped | One kernel, one Docker version |
| 13 | Work survives the death of a worker | Integration test | Only the open seed is repeated | Passed | |
| 14 | Backup can be restored | PostgreSQL, two databases | No difference | 65 files, no difference | Small installation |
| 15 | No errors under 50 parallel readers | Compose installation | 0 errors | 0 errors, median 1.4 s | See the performance report |
| 16 | Real people finish the journey | | 4 of 5 people | **Not measured** | No test with users |
