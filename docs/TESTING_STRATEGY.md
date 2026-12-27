# Testing strategy

| Command | What it runs | Needs |
|---|---|---|
| `make test` | All backend tests and the frontend unit tests | Docker and the sandbox image for the sandbox tests. Without them those tests are skipped and say so. |
| `make test-postgres` | Integration tests on PostgreSQL | `TEST_DATABASE_URL` |
| `make e2e` | A temporary installation in a real browser. Stops when a port is already in use. | Docker, Chromium |
| `make evaluate-papers` | Reading of 47 published papers and 36 public scripts | Internet, once |
| `make lint` | Style, types, and whether the generated references are current | |
| `make audit` | Known vulnerabilities in dependencies | Internet |
| `make restore-drill` | Backup, restore and comparison | Running compose installation |
| `make load`, `make measure` | Times and errors | Running installation |

## Principles

- **Compare with something independent.** Metrics are checked against scikit-learn, statistics against
  statsmodels and SciPy, decisions against controlled experiments with a known answer.
- **Use the real thing.** Sandbox tests start real containers with hostile scripts. The queue tests use
  real transactions. The main workflow test runs the complete way from PDF to report.
- **Break it on purpose.** Lost files, dead workers, wrong answers of providers, forged results.
- **SQLite is as strict as PostgreSQL in the tests.** A text that is too long for its column fails there too.
- **Answers of outside services are recorded**, so tests do not depend on them. That also means that a
  change at the service is not noticed by the tests.

## Categories

| Category | Where |
|---|---|
| PDF, extraction, evidence, injected instructions | `unit/test_extraction.py` |
| Layouts of real papers, each drawn for the test | `unit/test_tables.py` |
| Counting in the benchmarks with published papers and public code | `unit/test_real_papers.py`, `unit/test_real_repositories.py` |
| The script inside the sandbox, on untidy data | `unit/test_runner.py` |
| Malformed output of a run | `integration/test_untrusted_output.py` |
| Metrics and statistics | `unit/test_metrics.py`, `unit/test_stats.py` |
| Decision rules and edge cases | `unit/test_engine.py` |
| Plans made from papers, networks and their limits | `unit/test_planner.py` |
| Data checks, leakage, archives, code inspection | `unit/test_artifacts.py` |
| Addresses, redirects, providers, retries | `unit/test_net_and_providers.py` |
| Language model client | `unit/test_language_model.py`, against a local server |
| Workflow, versions, immutability, audit, untidy data | `integration/test_workflow.py` |
| Choosing and editing published results | `integration/test_published_results.py` |
| Roles, isolation, sessions | `integration/test_accounts_and_permissions.py` |
| Failures, queue, workers, quotas, agents | `integration/test_failures.py` |
| Sandbox | `integration/test_docker_sandbox.py` |
| Backup, purge, migrations, logs, API description | `integration/test_operations.py` |
| Extraction and decision benchmarks | `integration/test_benchmarks.py` |
| Formatting and forms | `frontend/tests` |
| Browser journeys, every page in four combinations, accessibility | `frontend/e2e` |

Deterministic tests decide pass or fail. The benchmark numbers are measurements. Only a drop on the
development set fails a test, and the held-out set is never used for that.

## Last run

27 December 2026, version 1.3.0, Python 3.13, Node 22, Docker 29, 2 CPU cores.

| Check | Result |
|---|---|
| Backend, SQLite and Docker sandbox | 489 passed. Coverage was 92% of the lines with 1.2.0 and was not measured again |
| Backend integration tests, PostgreSQL 16 | 119 passed, 1 skipped (SQLite only), 16 Docker tests left out here |
| Frontend unit tests | 15 passed |
| Browser (`make e2e`) | 10 passed. 31 pages in four combinations of size and theme, no violation found by axe-core |
| Browser journeys against the compose installation | 4 passed with version 1.0.0, not repeated |
| Update of a database written by version 1.0.0 | Data complete, decisions unchanged. Done with 1.1.0. Versions 1.2.0 and 1.3.0 have no new migration. |
| ruff, mypy strict, ESLint, TypeScript | No findings |
| pip-audit, npm audit | One accepted finding, none |
| CI on GitHub: Python 3.12, PostgreSQL 17, official images | All four jobs passed |
| Restore drill, PostgreSQL | 65 files and all rows identical with version 1.0.0, not repeated |

## Not run

- Tests against live arXiv, Crossref, OpenAlex, GitHub, Hugging Face and Kaggle.
- Browsers other than Chromium. Screen readers.
- The full experiments of the three papers in the benchmark: translation, ImageNet, COCO and Google News.
- macOS and Windows.
- GPU, several hosts, database and storage outage.
