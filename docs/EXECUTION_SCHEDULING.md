# Execution scheduling

The queue is the table `jobs`. There are two queues: `processing` (papers, verification) and
`execution` (experiments). A worker serves one or both.

| Topic | Behaviour | Test |
|---|---|---|
| Choice of the next job | Highest priority, then oldest, that fits into the free CPU and memory of the worker | `test_priority_order`, `test_big_jobs_wait_for_a_big_worker` |
| One worker per job | `FOR UPDATE SKIP LOCKED` on PostgreSQL | `test_two_workers_never_get_the_same_job` |
| Lease | 60 s, renewed by a heartbeat | |
| Dead worker | The lease ends, the job is queued again, finished seeds are kept and only the open ones run | `test_a_dead_worker_loses_only_the_run_it_was_doing` |
| A job that kills workers | Failed after three attempts | `test_a_job_that_kills_every_worker_is_given_up` |
| Double click, repeated request | One job per experiment (`dedupe_key`) | `test_repeated_requests_do_not_repeat_work` |
| Cancel | At once while waiting. A running container is killed. | `test_cancel_while_waiting_and_while_running` |
| Time limit | The container is killed, the experiment ends as `TIMED_OUT` | `test_time_limit` |
| Shutdown | The worker takes no new job and finishes the current one | |
| Restart | Containers left by a worker of the same name are removed | `test_leftover_containers_are_removed_on_start` |
| Limits | Parallel experiments and CPU seconds per month for each organization, CPU seconds for each project | `test_quotas_and_cost_confirmation` |

A retry never changes the configuration. Its checksum is compared before each start.

## Limits of this design

- Workers ask for jobs once per second.
- GPUs are not scheduled. A plan that asks for one is blocked with that reason.
- Checkpoints inside one run are not supported. The unit of recovery is a seed.
- Workers on several hosts need a shared folder for files.
