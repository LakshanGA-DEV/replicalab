# Requirements traceability

Sources: **M** master specification, **G** gap closure addendum, **U** interface specification,
**R** integration and release specification. The number is the section.

Statuses: `VERIFIED COMPLETE` (a named check ran and passed), `IMPLEMENTED, NOT VERIFIED`,
`PARTIALLY IMPLEMENTED`, `NOT IMPLEMENTED`, `BLOCKED`. "Verified" always means verified within the
limits in the last column and in [TESTING_STRATEGY.md](TESTING_STRATEGY.md).

Priority: P0 essential, P1 advanced, P2 platform. `journey` and `screens` are the browser tests in
`frontend/e2e`. Module paths are relative to `backend/replicalab`, `web` is `frontend/src`.

## Workspace and papers

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| M4.1 | Project with domain, objective, description, members, history, own records | P0 | `api/routes_projects`, access | `test_every_project_route_hides_other_peoples_projects`, journey | | VERIFIED COMPLETE |
| M4.2a | PDF upload | P0 | `services/papers`, ingestion | `test_from_paper_to_report`, journey | 25 MB, 120 pages, no scans | VERIFIED COMPLETE |
| M4.2b | DOI, arXiv, direct address, open-access sources | P0 | `providers/research`, net | `test_arxiv_record_from_a_recorded_answer`, `test_crossref_and_openalex_records_from_recorded_answers` | Recorded answers. No live call in the tests. | IMPLEMENTED, NOT VERIFIED |
| M4.2c | Title, authors, year, abstract, problem, method, data, settings, metrics, limitations, references | P0 | `extraction/rules` | `test_demo_paper_is_read_completely`, `test_development_set_does_not_regress`, `test_sentences_from_real_papers` | First run on 12 published papers: 26 of 42 stated settings read, 10 offered as a choice, 6 missing | PARTIALLY IMPLEMENTED |
| M4.2d | Use tables, equations, figures, sections | P0 | `ingestion/pdf`, `ingestion/tables`, `extraction/results` | `test_table_values_keep_scale_spread_and_model`, `test_ruled_table_with_metrics_as_rows`, `test_heading_over_several_columns_names_the_dataset`, `test_heading_repeated_for_the_next_datasets` | First run on 12 unseen papers: precision 0.789, recall 0.560. Equations and pictures are not interpreted | PARTIALLY IMPLEMENTED |
| M4.2e | Page, section, table and quote for each value | P0 | `services/papers` | `test_every_extracted_value_quotes_the_document` | | VERIFIED COMPLETE |
| M4.2f | Interpretation is never shown as a quote | P0 | `extraction/assisted` | `test_model_answers_need_a_real_quote`, `test_inferred_answers_stay_labelled` | | VERIFIED COMPLETE |
| G3.1a | Missing metadata, duplicates, limits, outages, disagreement | P1 | `providers/research` | `test_one_provider_outage_does_not_stop_the_other`, `test_retries_outages_and_honours_retry_after`, `test_duplicate_files_are_recognised` | | VERIFIED COMPLETE |
| G3.1b | Preprint and published version are different texts | P1 | `providers/research` | `test_arxiv_record_from_a_recorded_answer` | Versions of one work are not linked automatically | VERIFIED COMPLETE |
| R3.A | Failed ingestion can be repaired, state is shown truthfully | P0 | `services/papers`, web | `test_unreadable_paper_can_be_replaced` | | VERIFIED COMPLETE |

## Methodology

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| M4.3a | Structured definition, data, experiment and evaluation fields | P0 | `extraction/catalogue` | `test_demo_paper_is_read_completely`, `test_deep_learning_settings` | | VERIFIED COMPLETE |
| M4.3b | Six evidence states | P0 | `core/enums`, extraction | `test_missing_values_stay_missing`, `test_conflicting_values_are_reported_not_chosen`, `test_unstated_averaging_is_ambiguous`, `test_inferred_split_says_how` | | VERIFIED COMPLETE |
| M4.3c | Inspect and edit before execution, the paper's value stays | P0 | `services/papers`, web | `test_corrections_make_versions_and_keep_the_paper_value`, journey | | VERIFIED COMPLETE |
| M4.3d | Visual view of the methodology | P0 | web | screens | | VERIFIED COMPLETE |
| M4.5 | Interactive graph with real relations, evidence, gaps, contradictions | P0 | `services/graph`, web | `test_from_paper_to_report`, screens | | VERIFIED COMPLETE |

## Data and code

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| M4.4a | GitHub address, archive, uploaded source | P0 | `services/artifacts`, `providers/github` | `test_github_pins_the_commit`, `test_archives_cannot_leave_their_folder` | GitHub with constructed answers | IMPLEMENTED, NOT VERIFIED |
| M4.4b | Scripts, models, loaders, dependencies, configuration, checkpoints, documentation | P0 | `artifacts/repository` | `test_inspection_reads_code_without_running_it`, `test_settings_from_config_files_arguments_and_notebooks`, `test_settings_are_followed_to_where_they_are_defined`, `test_gaps_of_the_paper_can_be_filled_from_the_code` | Python only. First run on 15 unseen scripts: precision 0.982, recall 0.931 | VERIFIED COMPLETE |
| M4.4c | Compare code with the paper | P0 | `artifacts/repository` | `test_demo_repository_against_the_paper` | Values that are calculated at run time are not seen | VERIFIED COMPLETE |
| M4.4d | Model checkpoints as own upload | P1 | | | Only recognised inside an archive | PARTIALLY IMPLEMENTED |
| G3.2 | Default branch, commit, release, README, dependencies, snapshot | P1 | `providers/github` | `test_github_pins_the_commit` | Constructed answers | IMPLEMENTED, NOT VERIFIED |
| M6.4 | Structure, missing values, classes, compatibility, leakage | P0 | `artifacts/datasets` | `test_profile_counts_missing_and_infinite_values`, `test_entities_dates_and_constants` | CSV and TSV | VERIFIED COMPLETE |
| G5.4 | Duplicates across splits, entities, target, future, preprocessing, selection, cross-validation, tuning on the test set | P1 | `artifacts/` | `test_target_leakage`, `test_leakage_with_more_than_two_classes`, `test_copies_with_a_new_record_number_are_copies`, `test_overlap_of_an_executed_split`, `test_leaks_in_code` | Leaks in code are found by pattern. What cannot be checked is said. | VERIFIED COMPLETE |
| G3.3a | Hugging Face, open links, uploads | P1 | `providers/datasets` | `test_huggingface_from_a_recorded_answer` | Recorded answer. CSV and TSV files only. | IMPLEMENTED, NOT VERIFIED |
| G3.3b | Kaggle where authorized | P1 | `providers/datasets` | `test_kaggle_without_credentials_says_so` | Metadata only. Needs an account. | BLOCKED |
| G3.4 | One interface with checks, limits, retries, time limits, state | P1 | `providers/net` | `test_circuit_opens_after_repeated_failures`, `test_provider_hosts_are_pinned` | | VERIFIED COMPLETE |
| G10.4 | Record licenses, mark missing or restrictive ones | P1 | `services/artifacts` | `test_huggingface_from_a_recorded_answer`, journey | No legal judgment | VERIFIED COMPLETE |

## Plan and execution

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| M4.6a | Plan with all ten parts | P0 | `planning/` | `test_from_paper_to_report`, journey | | VERIFIED COMPLETE |
| M4.6b | scikit-learn | P0 | `planning/config`, runner | `test_from_paper_to_report` | | VERIFIED COMPLETE |
| M4.6c | PyTorch | P0 | runner | `test_pytorch_template`, `test_deep_networks_learn_and_repeat`, `test_a_residual_paper_becomes_a_residual_network_for_tables` | Networks for tables, CPU | PARTIALLY IMPLEMENTED |
| M4.6d | Reuse source code where suitable, label reconstructions | P0 | `planning/planner` | `test_repository_code_never_runs_in_the_process_sandbox`, demonstration | Python scripts that follow the output contract | VERIFIED COMPLETE |
| M4.6e | Deviations are documented, approval before execution | P0 | `services/experiments` | `test_nothing_runs_without_approval_and_a_locked_protocol`, `test_the_plan_names_what_the_paper_states_but_the_template_cannot_use` | | VERIFIED COMPLETE |
| M4.7a | Docker, no root, limits, no network, no secrets, cleanup | P0 | `execution/sandbox` | `test_hostile_code_reaches_nothing`, `test_memory_limit`, `test_disk_limit`, `test_process_limit`, `test_time_limit` | Shares the kernel of the host | VERIFIED COMPLETE |
| M4.7b | Approved exceptions for network access | P1 | | | Runs never have a network. Data is attached before. | NOT IMPLEMENTED |
| M4.7c | Record commit, data, image, versions, hardware, seed, times, logs, artifacts | P0 | `execution/executor` | `test_from_paper_to_report` | | VERIFIED COMPLETE |
| M4.7d | Live progress and clear failures | P0 | web, worker | `test_script_errors_are_reported`, journey | Polling, no push | VERIFIED COMPLETE |
| G7.1a | Registration, health, availability, queue, priorities, CPU and memory scheduling, concurrency, shutdown, recovery | P1 | `execution/worker`, `services/jobs` | `test_big_jobs_wait_for_a_big_worker`, `test_priority_order`, `test_two_workers_never_get_the_same_job` | One host | VERIFIED COMPLETE |
| G7.1b | GPU detection and allocation | P2 | `planning/planner` | Scenario "asks for a GPU" | A GPU request is refused honestly. No GPU was available. | BLOCKED |
| G7.2 | Limits per experiment and preflight | P0 | `planning/` | `test_every_controlled_scenario_gets_the_right_decision` | | VERIFIED COMPLETE |
| G7.3 | Job states with stored history, invalid changes refused | P0 | `core/enums`, `services/audit` | `test_history_cannot_be_rewritten` | | VERIFIED COMPLETE |
| G7.4a | Retry, idempotency, cancel, timeout, worker failure, restart, cleanup | P0 | `services/jobs` | `test_a_dead_worker_loses_only_the_run_it_was_doing`, `test_a_job_that_kills_every_worker_is_given_up`, `test_cancel_while_waiting_and_while_running`, `test_repeated_requests_do_not_repeat_work` | | VERIFIED COMPLETE |
| G7.4b | Checkpoints | P1 | `execution/executor` | `test_a_dead_worker_loses_only_the_run_it_was_doing` | Between seeds, not inside one run | PARTIALLY IMPLEMENTED |
| G7.5 | Estimates with ranges, separate from measured use, extra approval | P1 | `planning/planner` | `test_quotas_and_cost_confirmation` | Rough estimate. No cloud prices, because nothing runs in a cloud. | VERIFIED COMPLETE |

## Verification

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| M5.1 | Absolute and relative difference, points and percent apart, direction | P0 | `verification/engine` | `test_difference_units_follow_the_specification_example`, `test_zero_published_value` | | VERIFIED COMPLETE |
| M5.2 | Seeds, mean, deviation, variance, intervals, bootstrap, paired tests, equivalence | P0 | `verification/stats` | `test_summary_matches_statsmodels`, `test_bootstrap_is_repeatable_and_close_to_theory`, `test_no_significant_difference_is_not_equivalence` | | VERIFIED COMPLETE |
| M5.3 | Same data, split, evaluation, target, preprocessing, features, model, metric, seeds | P0 | `verification/engine` | `test_different_dataset_makes_the_comparison_invalid`, `test_a_miss_with_a_changed_method_is_inconclusive` | | VERIFIED COMPLETE |
| M5.4 | Tolerances per metric, fixed before the run, with time | P0 | `services/experiments` | `test_protocols_written_after_results_are_marked`, `test_tolerance_boundary_is_inclusive_and_relative_uses_the_published_value` | | VERIFIED COMPLETE |
| M5.5 | Five outcomes with documented rules | P0 | `verification/engine` | `test_reproduced`, `test_mixed_metrics_are_partial`, `test_blocked_and_failed_experiments_say_nothing_about_the_paper` | | VERIFIED COMPLETE |
| M5.6 | Report with all parts, HTML and PDF, no certificate | P0 | `reporting/` | `test_from_paper_to_report`, journey | | VERIFIED COMPLETE |
| G5.1a | Metrics with definition, formula, direction, unit, averaging, source. Different kinds of F1 are never mixed. | P1 | `verification/metrics` | `test_every_metric_is_fully_described`, `test_differently_defined_metrics_are_not_comparable`, `test_unqualified_f1_is_never_compared`, `test_a_score_that_cannot_be_calculated_is_shown_but_never_a_target` | | VERIFIED COMPLETE |
| G5.1b | Metrics with a target range | P2 | | | No supported metric needs one | NOT IMPLEMENTED |
| G5.2 | Effect size, power, independent tests, corrections, non-inferiority | P1 | `verification/stats` | `test_hedges_g_by_hand`, `test_power_matches_statsmodels`, `test_corrections_match_statsmodels`, `test_non_inferiority_follows_the_direction` | | VERIFIED COMPLETE |
| G5.3 | Failed runs are shown and explained | P0 | `verification/engine` | `test_failed_runs_are_disclosed_even_when_enough_completed` | | VERIFIED COMPLETE |
| G5.5 | Locked protocol with version and time | P0 | `services/experiments` | `test_nothing_runs_without_approval_and_a_locked_protocol`, `test_changed_files_protocol_or_numbers_invalidate_the_result` | | VERIFIED COMPLETE |
| G5.6 | Each criterion with result, no single score | P0 | engine, web | `test_reproduced`, journey | | VERIFIED COMPLETE |

## Agents and their evaluation

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| M6.1–8 | Eight agents with typed input, output and tools | P0 | `agents/team` | `test_from_paper_to_report`, `test_agents_log_failures_and_cannot_use_other_tools` | Rule based. Only extraction can use a language model. | VERIFIED COMPLETE |
| M6.6 | The controller refuses unapproved experiments | P0 | `agents/team` | `test_execution_controller_refuses_unapproved_experiments` | | VERIFIED COMPLETE |
| M6.8 | The auditor calculates by itself | P0 | `verification/auditor` | `test_audit_challenges_a_forged_result` | | VERIFIED COMPLETE |
| M6.R | Contracts, state, retry and time limits, logs, no loops | P0 | `agents/runtime` | `test_agents_log_failures_and_cannot_use_other_tools` | | VERIFIED COMPLETE |
| M8.L | Language model behind an interface, checked output | P1 | `providers/llm`, `extraction/assisted` | `test_request_and_usage`, `test_unusable_answers`, `test_language_model_problems_never_stop_ingestion` | Tested against a local server with scripted answers, not with a real model | IMPLEMENTED, NOT VERIFIED |
| G6.1 | Benchmark with papers from several fields, annotated by people | P1 | `evaluation/corpus`, `evaluation/real_papers` | `test_sets_are_separate`, `test_every_paper_has_a_checksum_an_address_and_answers`, `test_the_first_run_is_reported_as_it_was` | 12 synthetic documents, 47 published papers and 36 public scripts, one annotation, machine learning only | PARTIALLY IMPLEMENTED |
| G6.2 | Precision, recall, F1, exact, numeric, evidence | P1 | `evaluation/benchmark` | `test_development_set_does_not_regress` | | VERIFIED COMPLETE |
| G6.3 | Evidence exists, right place, right value, contradictions | P1 | `evaluation/benchmark` | `test_every_extracted_value_quotes_the_document` | | VERIFIED COMPLETE |
| G6.4 | Contract, failures and reliability for each agent | P1 | `agents/`, web | [AGENT_ARCHITECTURE.md](AGENT_ARCHITECTURE.md), screens | Counted from use. No separate test set for each agent. | PARTIALLY IMPLEMENTED |
| G6.5 | Missing stays missing | P0 | extraction | `test_missing_values_stay_missing` | | VERIFIED COMPLETE |
| G6.6 | Versions, held-out set, history | P1 | `evaluation/benchmark` | `test_sets_are_separate`, `test_saved_results_reach_the_interface` | | VERIFIED COMPLETE |
| G6.7 | Page with measured quality, failures, time, tokens, cost | P1 | web | `test_saved_results_reach_the_interface`, screens | | VERIFIED COMPLETE |
| R5.1 | Corpus of real papers from six fields | P1 | `evaluation/papers.yaml` | `test_every_paper_has_a_checksum_an_address_and_answers` | 23 machine learning papers, some about health and time series, not six fields | PARTIALLY IMPLEMENTED |
| R5.2 | Eight controlled situations | P0 | `evaluation/scenarios` | `test_every_controlled_scenario_gets_the_right_decision` | One dataset | VERIFIED COMPLETE |
| R5.3 | Annotations reviewed by people | P1 | | | Needs people who did not write the rules | BLOCKED |

## Interface

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| M7, G2.3 | All listed pages with real function | P0 | web | screens (31 pages), journey | | VERIFIED COMPLETE |
| U2, U3, U4 | Palette, light effects, typography. The design picture replaces the written palette. | P0 | web `globals.css`, `board` | screens (contrast), journey (overview board), comparison of screenshots with the picture | A matter of taste in part | VERIFIED COMPLETE |
| G2.2 | Tokens, dark and light theme | P0 | web | screens in both themes | | VERIFIED COMPLETE |
| U6 | Scientific charts, axes, units, legends, table view | P0 | web `charts` | screens, unit tests of ticks and formats | On the panel color as in the design picture, not on white | VERIFIED COMPLETE |
| G2.4 | Loading, empty, error, disabled, restricted, partial and retry states | P0 | web `ui` | journey (roles), screens | Not each state of each part has its own test | IMPLEMENTED, NOT VERIFIED |
| U8 | Motion with a purpose, respects reduced motion | P1 | web | Code review | | IMPLEMENTED, NOT VERIFIED |
| U9 | Desktop, tablet, phone | P0 | web | screens at 1440, 834, 390 px | Chromium | VERIFIED COMPLETE |
| U10, R6.4 | No dead controls, no invented values | P0 | web | journey, search for placeholders | Not each control has a test | IMPLEMENTED, NOT VERIFIED |
| R6.3 | WCAG 2.2 AA as target | P0 | web | screens (axe-core), journey (keyboard) | No screen reader test | PARTIALLY IMPLEMENTED |
| R6.2 | Tests with real people | P1 | | | Nobody was asked | NOT IMPLEMENTED |

## People, projects, provenance

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| G4.1 | Five roles, organizations | P1 | `services/access` | `test_roles`, `test_organization_membership` | | VERIFIED COMPLETE |
| G4.2 | Checked in the backend for each operation | P0 | `services/access` | `test_every_project_route_hides_other_peoples_projects`, `test_nobody_can_raise_their_own_or_anyone_elses_role_above_theirs` | | VERIFIED COMPLETE |
| G4.3 | Invitations, members, assignments, comments, reviews, activity | P1 | `api/routes_projects` | `test_reviews_and_comments`, `test_invitations_belong_to_their_address` | No email is sent | VERIFIED COMPLETE |
| G10.1, R7.3 | Origin of each value, from paper to report | P0 | `db/models`, `services/audit` | `test_from_paper_to_report` | | VERIFIED COMPLETE |
| G10.2, R7.4 | Finished records cannot be changed, changes are versions | P0 | `db/models` | `test_history_cannot_be_rewritten`, `test_changing_a_setting_is_a_new_experiment_with_a_visible_origin` | A database administrator can. The audit chain shows it. | VERIFIED COMPLETE |
| G10.3 | Machine-readable manifest | P1 | `services/reports` | `test_from_paper_to_report` | | VERIFIED COMPLETE |
| R7.1, R7.2 | Classes, retention, export, deletion | P1 | `services/operations` | `test_purge_keeps_live_projects_and_shared_files`, `test_delete_account` | | VERIFIED COMPLETE |

## Platform

| ID | Requirement | P | Module, depends on | Test evidence | Limit | Status |
|---|---|---|---|---|---|---|
| M8.S | Next.js, React, TypeScript, Tailwind, FastAPI, Pydantic, SQLAlchemy, PostgreSQL | P0 | all | CI build | | VERIFIED COMPLETE |
| M8.Q | Redis, Celery or a suitable queue | P0 | `services/jobs` | `test_two_workers_never_get_the_same_job` | Database queue on purpose | VERIFIED COMPLETE |
| M8.R | Retrieval, embeddings, pgvector, graph framework | P1 | | | Left out on purpose, see [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) | NOT IMPLEMENTED |
| M8.O | Object storage | P1 | `core/storage` | `test_purge_keeps_live_projects_and_shared_files` | Folder addressed by checksum. No S3 adapter. | PARTIALLY IMPLEMENTED |
| M8.T | OpenTelemetry compatible monitoring | P1 | `core/observability` | `test_health_and_metrics` | Metrics in Prometheus format and trace numbers in logs. No span export. | PARTIALLY IMPLEMENTED |
| M9 | Normalised, indexed schema with constraints | P0 | `db/models` | `test_models_and_migrations_agree` | | VERIFIED COMPLETE |
| M10 | Versioned API, schemas, errors, pages, OpenAPI | P0 | `api/` | `test_errors_share_one_shape`, `test_published_api_description_is_current` | | VERIFIED COMPLETE |
| R4.1 | Frontend types from the API description | P0 | web `schema.d.ts` | `test_published_api_description_is_current`, type check | | VERIFIED COMPLETE |
| R4.3 | Transactions, nothing half-written | P0 | services | `test_failed_transactions_leave_nothing_behind` | | VERIFIED COMPLETE |
| M11 | Sessions, uploads, outside addresses, limits, secrets | P0 | `api/`, `providers/net` | `test_cross_site_requests_are_refused`, `test_unsafe_addresses_are_refused_before_any_connection`, `test_logs_hide_secrets` | Limits per process | VERIFIED COMPLETE |
| R10 | Attacks by a repository | P0 | `execution/sandbox` | `test_hostile_code_reaches_nothing` | No outside test | VERIFIED COMPLETE |
| R8 | Failure analysis with recovery | P0 | all | [REPLICALAB_FAILURE_MODE_ANALYSIS.md](REPLICALAB_FAILURE_MODE_ANALYSIS.md) | Database and storage outage not forced | PARTIALLY IMPLEMENTED |
| G8.1 | Four environments | P1 | `core/config` | `test_production_settings_are_strict` | | VERIFIED COMPLETE |
| G8.2 | CI for all listed checks | P1 | `.github/workflows` | All four jobs passed on GitHub on 25 December 2026 | Does not deploy | VERIFIED COMPLETE |
| G8.3a | Vulnerabilities, lock files, component list | P1 | `Makefile` | `make audit`, `make sbom` | One accepted finding | VERIFIED COMPLETE |
| G8.3b | Scan of container images | P1 | | | | NOT IMPLEMENTED |
| G8.4 | Health, times, errors, queue, workers, storage, providers | P1 | `core/observability` | `test_health_and_metrics` | No alerts of its own | VERIFIED COMPLETE |
| G8.5 | Backup that was restored | P1 | `services/operations` | `test_a_backup_can_be_restored_elsewhere`, `make restore-drill` | No point-in-time recovery | VERIFIED COMPLETE |
| G8.6 | Deployment guide and containers | P1 | `docker-compose.yml` | Browser journeys against the compose installation | One machine, never a server | VERIFIED COMPLETE |
| G9.1 | Tokens, model, cost estimated and reported apart | P1 | `services/usage` | `test_language_model_usage_is_recorded_without_inventing_a_price` | | VERIFIED COMPLETE |
| G9.3 | Limits per person, project and organization, warning at 80% | P1 | `services/usage` | `test_quotas_and_cost_confirmation`, `test_language_model_budget` | The model budget is per organization | VERIFIED COMPLETE |
| R9 | Load and time measurements, limits | P1 | `scripts/` | `make load`, `make measure` | One small machine | VERIFIED COMPLETE |
| R11 | Runbook | P1 | docs | [REPLICALAB_OPERATIONAL_RUNBOOK.md](REPLICALAB_OPERATIONAL_RUNBOOK.md) | Only the restore was practised | IMPLEMENTED, NOT VERIFIED |
| M14 | Demonstration that is really executed | P0 | `demo/` | `test_the_numbers_printed_in_the_demo_paper_were_measured`, `test_from_paper_to_report` | Synthetic and labelled | VERIFIED COMPLETE |
