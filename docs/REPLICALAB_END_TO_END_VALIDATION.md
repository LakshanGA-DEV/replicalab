# End-to-end validation

Three independent passes go through the whole product:

1. `test_from_paper_to_report` over HTTP with a worker (SQLite and PostgreSQL).
2. `replicalab demo` with real containers.
3. `journey.spec.ts` in a browser, using only visible controls.

## Result of the demonstration

The paper and its data are synthetic and labelled so everywhere. The runs are real.

| Experiment | Paper | Reproduced, mean of 5 seeds | Decision | Second check |
|---|---|---|---|---|
| 1, reconstructed from the text (80/20 split) | Accuracy 0.8972, macro F1 0.8922, ROC-AUC 0.9637 | 0.8865, 0.8808, 0.9574 | `REPRODUCED`, 10 of 10 criteria | `CONFIRMED` |
| 2, the authors' script (75/25 split) | The same | 0.8882, 0.8825, the script gives no scores for ROC-AUC | `PARTIALLY_REPRODUCED`, because the split differs from the paper | `CONFIRMED` |

The second experiment shows the point of the product: the numbers are close, but the method was not the
one that the paper describes, and the decision says so.

## Workflows

| Step | Status | Evidence |
|---|---|---|
| **A Ingestion** | | |
| PDF upload, metadata, sections, tables, sources | Passed | `test_demo_paper_is_read_completely`, journey |
| DOI and arXiv | Passed with recorded answers | `test_arxiv_record_from_a_recorded_answer`, `test_crossref_and_openalex_records_from_recorded_answers` |
| Duplicates, versions, recovery | Passed | `test_duplicate_files_are_recognised`, `test_unreadable_paper_can_be_replaced` |
| Figures | Partly. Captions are read as text. Pictures and equations are not interpreted. | |
| **B Methodology** | | |
| Values with evidence, missing, ambiguous, conflicting | Passed | `test_missing_values_stay_missing`, `test_conflicting_values_are_reported_not_chosen`, `test_unstated_averaging_is_ambiguous` |
| Corrections are versions | Passed | `test_corrections_make_versions_and_keep_the_paper_value` |
| **C Artifacts** | | |
| Archive, commit, source, dependencies | Passed. The GitHub download only with constructed answers. | `test_inspection_reads_code_without_running_it`, `test_github_pins_the_commit` |
| Data, compatibility, license | Passed | `test_target_leakage`, `test_huggingface_from_a_recorded_answer`, journey |
| **D Plan** | | |
| Configuration, checks, approval | Passed | `test_invalid_configurations_are_not_stored`, `test_nothing_runs_without_approval_and_a_locked_protocol` |
| **E Execution** | | |
| Isolation, limits, logs, artifacts, cancel, timeout, recovery | Passed | `test_docker_sandbox.py`, `test_failures.py` |
| **F Verification** | | |
| Metrics, compatibility, statistics, tolerance, missing values, decision | Passed | `test_engine.py`, `test_every_controlled_scenario_gets_the_right_decision` |
| **G Report** | | |
| Evidence, configuration, environment, metrics, deviations, limits, audit, HTML, PDF | Passed | `test_from_paper_to_report`, journey |

## Limits of this validation

- One study was reproduced from start to end, and it is synthetic. **No published paper was reproduced
  with ReplicaLab yet.**
- Outside services were not called by the tests.
- The compose installation was tested with PostgreSQL 16 and base images that were built locally,
  because the image registry was not reachable from the development machine. The CI also
  built and started it with the official images and PostgreSQL 17 on GitHub, but runs no experiment there.
