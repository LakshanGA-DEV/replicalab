# Acceptance benchmarks

| # | Benchmark | How and with what | Threshold | Observed | Limits |
|---|---|---|---|---|---|
| 1 | Complete journey in a browser | Playwright, demonstration study, Docker sandbox, SQLite and compose with PostgreSQL | Passes without script errors | Passed on both | One browser (Chromium) |
| 2 | Pages without accessibility violations | axe-core, 31 pages, 4 combinations | 0 | 0 | Automatic rules only |
| 3 | Pages without sideways scrolling | 1440, 834, 390 px | 0 | 0 | |
| 4 | Stranger is refused on every project route | HTTP, list of routes from the application | 100% | 100% | |
| 5 | Extraction on held-out documents, F1 | 6 synthetic documents, 66 values | 0.90 | 0.977 (first run 0.969) | Synthetic, same author |
| 6 | Quotes exist in the document | The same | 100% | 51 of 51 | |
| 7 | Results tables of real papers never seen before | 8 papers, 357 values, first run | None was set before this run. For the next set: precision 0.90 | Precision 0.938, recall 0.423 | Machine learning only, one annotation |
| 8 | Metrics equal scikit-learn | Random inputs | Relative difference below 1e-6 | Passed | |
| 9 | Statistics equal statsmodels and SciPy | Random inputs | Rounding | Passed | |
| 10 | Right decision in controlled scenarios | 8 scenarios | 8 of 8 | 8 of 8 | One dataset |
| 11 | Same seed gives the same predictions | Docker, two runs | Identical | Identical | CPU, same image |
| 12 | Limits of the sandbox hold | Hostile scripts in Docker | All stopped | All stopped | One kernel, one Docker version |
| 13 | Work survives the death of a worker | Integration test | Only the open seed is repeated | Passed | |
| 14 | Backup can be restored | PostgreSQL, two databases | No difference | 65 files, no difference | Small installation |
| 15 | No errors under 50 parallel readers | Compose installation | 0 errors | 0 errors, median 1.4 s | See the performance report |
| 16 | Real people finish the journey | | 4 of 5 people | **Not measured** | No test with users |
