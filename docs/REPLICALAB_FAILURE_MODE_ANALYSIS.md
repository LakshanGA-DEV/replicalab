# Failure mode analysis

Each row was checked in the code. "Tested" names the automated test. "Not tested" means that the
behaviour follows from the code but no test forces it.

| Failure | Detection | What the person sees | Recovery | Data stays consistent because | Evidence |
|---|---|---|---|---|---|
| Paper provider down | Timeout, status 5xx | "… is not available right now", upload stays possible | Up to 3 attempts, then a pause for that provider. Retry button. | The paper is marked `FAILED`, nothing half-stored | `test_provider_problems_reach_the_user`, `test_retries_outages_and_honours_retry_after`, `test_circuit_opens_after_repeated_failures` |
| DOI not found | 404 | Says so | Correct the DOI | Same | `test_provider_problems_reach_the_user` |
| No open PDF | Metadata without a PDF link | Record is kept, asks for the file | Upload | | `test_metadata_without_an_open_pdf` |
| PDF cannot be read, scan, password, too long | Checks and exit code of the child process | The reason | Another file | | `test_bad_files_are_refused`, `test_scans_long_and_encrypted_files_are_refused` |
| PDF parser hangs | 120 s limit | Time limit message | Retry | The child process is killed | `test_parser_time_limit` |
| Wrong file type or size | First bytes, counted size | 422 or 413 with the limit | Another file | Nothing is stored | `test_unreadable_paper_can_be_replaced`, `test_large_requests_and_headers` |
| Language model slow, down, wrong format, invented quote | Timeout, schema, quote check | Warning on the paper | None needed | Rules' result is used | `test_language_model_problems_never_stop_ingestion`, `test_model_answers_need_a_real_quote` |
| Agent error | Any exception | Failed agent run with the error | Depends on the agent | The run is recorded as failed | `test_agents_log_failures_and_cannot_use_other_tools` |
| Repository missing or private | Status of GitHub | "not found or private" | Upload an archive | | `test_github_addresses`, not tested live |
| Dataset file lost or changed | Checksum before each run | Experiment `BLOCKED` with the reason | Upload again | No decision about the paper | `test_lost_dataset_file` |
| Package missing in the sandbox | Imports compared with the image | `BLOCKED`, names the packages | Other image | | Scenario "needs a package the sandbox lacks" |
| Docker or image missing | Probe by the worker | Warning in the plan, `BLOCKED` at start | `make images`, check again | | `test_sandbox_missing`, `test_a_worker_that_is_not_ready_blocks_planning`, `test_workers_start_without_docker` |
| GPU asked for | Preflight | `BLOCKED` | CPU plan | | Scenario "asks for a GPU" |
| Memory, time, disk, processes | Limits of the container | Reason and limit | New version with other limits | Finished seeds stay | `test_docker_sandbox.py` |
| Worker dies during a run | Lease ends | State goes back to the queue | Automatic, only open seeds | Attempts are counted, configuration checksum is compared | `test_a_dead_worker_loses_only_the_run_it_was_doing` |
| Worker is told to stop, also several times | Signal | Nothing, or the experiment takes longer | Finishes its current job, keeps its lease, then goes offline | No job is cut off | `test_a_worker_stops_cleanly_even_when_told_many_times` |
| Request fails halfway | Exception | Error with trace number | Repeat | Transaction is rolled back | `test_failed_transactions_leave_nothing_behind` |
| Database down | Error, `/health/ready` | "Something went wrong on our side" or "not ready" | Reconnects by itself | Work is in the database | Not tested |
| Storage not writable | `/health/ready` | "A required service is not ready" | Free space, fix rights | A record is written only after its file | Not tested |
| Stored file damaged | Checksum | Decision `INCONCLUSIVE` or audit objection | Restore | | `test_changed_files_protocol_or_numbers_invalidate_the_result`, `test_installation_check_finds_damaged_files` |
| Report cannot be made | Exception | Error, no report record | Repeat | Report record is written last | Not tested |
| Browser loses the server | Failed request | "The server cannot be reached". Old data stays visible. | Retry button and automatic refresh | | Not tested automatically |

Redis does not appear, because ReplicaLab does not use it. The queue fails only together with the
database.

One failed integration does not affect the others: providers have separate states, and papers,
planning and execution do not call them after the first step.
