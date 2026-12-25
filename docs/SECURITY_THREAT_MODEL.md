# Security and threat model

ReplicaLab accepts documents, data and code from strangers and runs that code. This page says what is
protected, against whom, how it was tested, and what remains.

## What is protected

Private papers, data and results of each project. Accounts and sessions. The host, its credentials and
its network. The truth of stored results.

## Boundaries

| Boundary | Untrusted side | Protection |
|---|---|---|
| Browser → API | Every request | Session cookie, required header, origin check, schema validation, size and rate limits |
| Project → project | Members of other projects | Each route resolves the project and capability. Strangers get 404. |
| Paper → extraction | PDF content | Child process with time, memory and page limits. Text is data, never instructions. |
| Repository → inspection | Archive content | Checks for traversal, links and size bombs. Code is parsed, not run. |
| Code → host | Everything a script does | Docker sandbox, described below |
| Server → internet | Addresses typed by users | Only http(s) on ports 80 and 443, only public addresses, checked again on each redirect. The connection goes to the address that was checked, so changing DNS answers has no effect. |
| Language model → database | Model output | Schema, quote and number checks. The model has no tools. |

## Sandbox

One container per run: no network, read-only system, no capabilities, `no-new-privileges`, user 65534,
limits for CPU, memory, swap, processes, file size, open files, output folder and time. It gets one
read-only folder with the data and script and one output folder. It gets no environment variable of
the application, no database address and no Docker socket. Images are never pulled during a run.

Packages come from the image. A run cannot install anything, so a script with other needs is blocked
with the names of the missing packages.

## Attacks that were tried

These tests ran in a real Docker engine (`test_docker_sandbox.py`) or over HTTP.

| Attack | Result | Test |
|---|---|---|
| Script reads environment, credentials, Docker socket, host files, metadata address, other containers | Nothing reachable | `test_hostile_code_reaches_nothing` |
| Fork bomb, memory, disk, endless loop, log flood | Stopped at the limit with a clear reason | `test_process_limit`, `test_memory_limit`, `test_disk_limit`, `test_time_limit`, `test_flooding_the_log` |
| Links in the output that point outside | Ignored | `test_links_in_the_output_are_not_followed` |
| Zip with `../`, links or a bomb | Refused | `test_archives_cannot_leave_their_folder`, `test_links_bombs_and_garbage_are_refused` |
| Stranger calls every project route | 404 on each, 401 without a session | `test_every_project_route_hides_other_peoples_projects` |
| Files and reports by a guessed identifier | 404 | `test_files_reports_and_artifacts_of_another_project_are_not_served` |
| Raising one's own role | Refused | `test_nobody_can_raise_their_own_or_anyone_elses_role_above_theirs` |
| Request from another site | Refused | `test_cross_site_requests_are_refused` |
| Password guessing | Limited per address and account. Same answer for an unknown account. | `test_login_attempts_are_limited`, `test_same_answer_for_unknown_and_wrong_password` |
| Internal, numeric, IPv6-mapped and rebinding addresses | Refused | `test_net_and_providers.py` |
| "Ignore your instructions" inside a paper | No effect | `test_injected_instructions_change_nothing` |
| Forged result or changed audit entry in the database | Found by the auditor and the chain check | `test_audit_challenges_a_forged_result`, `test_tampering_with_the_audit_trail_is_found` |
| Repository code in the development sandbox | Refused | `test_repository_code_never_runs_in_the_process_sandbox` |

## Other controls

- Passwords are hashed with Argon2. Sessions are random tokens, stored as digests, and end after 72 h.
  A password change ends all other sessions.
- Secrets come from the environment and are masked in logs (`test_logs_hide_secrets`).
- Production settings refuse to start with SQLite, an insecure cookie or the process sandbox.
- Reports are shown in a frame without scripts.

## What remains

1. **Containers share the kernel.** A kernel flaw could break the isolation. For code from unknown
   people, run the execution worker on its own machine, or use gVisor or a microVM as the Docker runtime.
2. **The execution worker controls Docker**, which equals root on its host. It has no port and no
   route to the internet in the compose file. Rootless Docker reduces this further.
3. **Rate limits are kept in memory.** Each API process counts for itself, and a restart forgets.
4. **The content policy allows inline scripts**, because Next.js needs them without a nonce setup.
   React escapes all text and no user HTML is rendered, except in the script-free report frame.
5. **There is no second factor, no email confirmation and no password reset by mail.** An operator
   has to help a person who lost the password.
6. **Files are not encrypted by the application.** Use an encrypted disk.
7. **No outside penetration test and no container image scan was done.**

ReplicaLab is therefore not described as secure in general. The table above is what was tested.
