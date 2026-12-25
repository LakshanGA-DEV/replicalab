# System integration audit

Question: do the parts work together, not only alone? Every connection below was followed in the code
and is used by a test that crosses it.

## Dependencies between services

```mermaid
flowchart TD
  UI[Web pages] --> API
  API --> ACC[accounts, access]
  API --> PAP[papers]
  API --> ART[artifacts]
  API --> EXP[experiments]
  API --> VER[verification]
  API --> GRA[graph]
  API --> REP[reports]
  API --> USE[usage]
  PAP --> ING[ingestion] --> EXT[extraction]
  PAP --> PROV[providers]
  ART --> PROV
  EXP --> PLAN[planning]
  EXP --> USE
  EXP --> JOB[jobs]
  PAP --> JOB
  JOB --> WORK[worker] --> SAND[sandbox]
  WORK --> VER --> ENG[engine]
  VER --> AUDITOR[auditor]
  REP --> VER
  PAP & ART & EXP & VER & REP --> AUD[audit trail]
  PAP & EXP & VER --> NOT[notifications]
```

Services depend on the scientific modules, never the other way round. The engine and the auditor do not
import each other.

## Connections

Errors always travel in the same shape: `{"error": {"code", "message", "details", "trace_id"}}`.

| Connection | In → out | Owner | On failure | Test | Works |
|---|---|---|---|---|---|
| Web → API | JSON or files → typed answers. Types are generated from `openapi.json`. | API | Message at the place of the action, retry button | `journey.spec.ts`, `test_published_api_description_is_current` | Yes |
| API → database | Checked values → rows, one transaction per request | Services | Rollback | `test_failed_transactions_leave_nothing_behind` | Yes |
| Database → files | Checksum → file | `core/storage` | Run blocked or audit objection | `test_lost_dataset_file`, `test_installation_check_finds_damaged_files` | Yes |
| Sign-in → permissions | Session → role per project | `services/access` | 401, 403 or 404 | `test_every_project_route_hides_other_peoples_projects`, `test_roles` | Yes |
| Paper → methodology | PDF → sections, tables, fields | `services/papers` | Paper `FAILED` with reason, retry | `test_from_paper_to_report`, `test_unreadable_paper_can_be_replaced` | Yes |
| Methodology → evidence | Field → quote, page, section | `services/papers` | Field stays missing | `test_every_extracted_value_quotes_the_document` | Yes |
| Claims → graph | Records → nodes and edges | `services/graph` | Missing parts are shown as missing | `test_from_paper_to_report` | Yes |
| Repository → comparison | Settings from code ↔ methodology | `artifacts/repository` | Difference is listed | `test_demo_repository_against_the_paper` | Yes |
| Dataset → plan | Profile → target, features, warnings | `planning/planner` | Plan cannot be approved | `test_invalid_configurations_are_not_stored` | Yes |
| Plan → worker | Locked configuration → job | `services/experiments` | Same transaction, repeated request gives the same job | `test_repeated_requests_do_not_repeat_work` | Yes |
| Worker → files | Outputs → checked artifacts with checksum | `execution/executor` | Run fails, reason is stored | `test_links_in_the_output_are_not_followed` | Yes |
| Metrics → statistics | Predictions → metrics → intervals, tests | `verification/` | Criterion `NOT_EVALUABLE` | `test_from_paper_to_report`, `test_nan_and_missing_metrics_are_not_evaluable` | Yes |
| Verification → second check | Stored evidence → recalculated numbers | `verification/auditor` | Decision is marked `CHALLENGED` | `test_audit_challenges_a_forged_result` | Yes |
| Agents → services | Typed input → typed output | `agents/runtime` | Failed agent run is recorded | `test_agents_log_failures_and_cannot_use_other_tools` | Yes |
| Verification → report | Stored records → HTML and PDF | `reporting/` | No report record | `test_from_paper_to_report` | Yes |
| Usage → quotas | Measured time, tokens → totals | `services/usage` | New experiment refused, running ones continue | `test_quotas_and_cost_confirmation` | Yes |
| Job state → notification | State change → message to members | `services/notify` | Written in the same transaction | `journey.spec.ts` | Yes |
| Web state → real state | Polling every one to four seconds while something runs | API | Old data stays with a warning | `journey.spec.ts` | Yes |

## Defects found by connecting the parts, now fixed

| Defect | Consequence | Fix |
|---|---|---|
| Two runs were compared as pairs although they had different test rows | Wrong test | Pairs only when the rows are identical, otherwise an independent test with a note |
| Paper workers looked for Docker and stopped without it | No paper was processed in containers | Only workers for experiments need Docker |
| The demonstration ended early when another worker took its jobs | Incomplete result | It waits for all jobs of its project |
| Settings that the template cannot use disappeared from the plan | Hidden deviation | The plan names them |
| A worker that got two stop signals at once waited for ever | Stopping hung | The signal only sets a flag, the loop does the rest |
| The experiment page stopped refreshing at the decision, a moment before the second check was stored | The second check was missing until a reload | It refreshes until the second check is there |
| A class called "None" was read as a missing value | All its rows were dropped without a word | Profile, sandbox, metrics and second check read files alike, `test_a_class_called_none_in_a_semicolon_file_survives_the_whole_way` |
| The second check calculated accuracy for a regression | It objected to a correct decision | It knows the task, and the plan names such a target early, `test_a_target_of_another_task_is_named_early_and_judged_fairly` |
| "95% confidence interval" was longer than its database column | Import failed on PostgreSQL only | Migration 0003. The tests now enforce every length on SQLite too |
| The methodology page read the shortened log of the check | Empty remarks for papers with many of them | The full result is kept, and a remark is made once per metric |
| Words split at a line end were joined in the value but not in the text | A true quote was reported as missing | Both use the same function, `test_words_split_at_a_line_end_still_match_their_quote` |
| Editing results dropped the dataset of every row | Lost information | The dataset is part of the form and the request, `test_editing_a_result_keeps_its_dataset` |
| A second target for one metric was ignored | Hidden decision | It is refused, `test_one_target_for_each_metric` |
| The browser tests could run against an older installation on the same port | Misleading results | The script stops when a port is in use |
| Projects did not move up in the list after activity | Misleading dashboard | Each audit entry updates the project |

## Duplicates

One implementation exists for each of these: permission check, audit entry, state change, metric,
outside request, chart, table and form field. The auditor recalculates metrics with its own code on
purpose. That is the only intended duplicate.
