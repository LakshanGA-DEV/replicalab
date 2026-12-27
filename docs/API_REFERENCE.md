# API reference

This file is generated from the application with `make docs`. A test fails when the published API
description (`frontend/openapi.json`) and the application differ, so the frontend types cannot drift.

While the application runs, the interactive description is at `/api/docs` on the API port (8000) and
the machine-readable one at `/api/openapi.json`.

## Conventions

| Topic | Rule |
|---|---|
| Version | Every path starts with `/api/v1`. Health and metrics paths have no prefix. |
| Sign-in | `POST /auth/login` sets an `HttpOnly`, `SameSite=Lax` session cookie. There are no tokens in the browser. |
| Changes | `POST`, `PATCH` and `DELETE` need the header `X-Requested-With: replicalab`. A foreign `Origin` is refused. |
| Errors | `{"error": {"code", "message", "details", "trace_id"}}` for every status. |
| Status codes | 401 not signed in, 403 role too low, 404 missing or not yours, 409 state conflict, 413 too large, 422 invalid input, 429 too many requests, 503 a service is unavailable. |
| Hidden projects | A project you may not see answers 404, not 403, so its existence is not revealed. |
| Lists over all projects | `limit` (at most 200) and `offset`, answered with `items`, `total`, `limit`, `offset`. |
| Repeated requests | Creating an experiment accepts an `idempotency_key`. Approving twice changes nothing. |
| Tracing | Every answer has an `X-Request-Id`. The same identifier is on log lines, jobs, audit entries and agent runs. |

## Paths


### Account

| Method | Path | Purpose |
|---|---|---|
| DELETE | `/me` | Closes the account and removes personal data. Audit events keep the user's id only. |
| GET | `/me` | Me |
| PATCH | `/me` | Update Me |
| POST | `/me/password` | Change Password |

### Agents

| Method | Path | Purpose |
|---|---|---|
| GET | `/agents` | Agents |
| GET | `/agents/runs` | Agent Runs |

### Audit

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects/{project_id}/audit` | Audit Events |
| GET | `/projects/{project_id}/audit/verify` | Verify Audit |

### Authentication

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/login` | Login |
| POST | `/auth/logout` | Logout |
| POST | `/auth/register` | Register |

### Collaboration

| Method | Path | Purpose |
|---|---|---|
| GET | `/invitations` | My Invitations |
| POST | `/invitations/{invitation_id}/{answer}` | Answer Invitation |
| GET | `/projects/{project_id}/comments` | Comments |
| POST | `/projects/{project_id}/comments` | Add Comment |
| GET | `/projects/{project_id}/invitations` | Project Invitations |
| POST | `/projects/{project_id}/invitations` | Invite |
| DELETE | `/projects/{project_id}/invitations/{invitation_id}` | Withdraw |
| GET | `/projects/{project_id}/members` | Members |
| DELETE | `/projects/{project_id}/members/{user_id}` | Remove Member |
| PATCH | `/projects/{project_id}/members/{user_id}` | Change Role |
| GET | `/projects/{project_id}/reviews` | Reviews |
| POST | `/projects/{project_id}/reviews` | Assign Review |
| POST | `/projects/{project_id}/reviews/{review_id}` | Decide Review |

### Datasets

| Method | Path | Purpose |
|---|---|---|
| GET | `/datasets` | All Datasets |
| GET | `/projects/{project_id}/datasets` | List Datasets |
| POST | `/projects/{project_id}/datasets/import` | Import Dataset |
| POST | `/projects/{project_id}/datasets/upload` | Upload Dataset |
| GET | `/projects/{project_id}/datasets/{version_id}/preview` | Preview Dataset |
| POST | `/projects/{project_id}/datasets/{version_id}/target` | Choose Target |

### Evaluation

| Method | Path | Purpose |
|---|---|---|
| GET | `/evaluation` | Measured results only. An empty list means that no evaluation has been run. |

### Evidence

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects/{project_id}/evidence` | Every value of the newest methodology with the passage it rests on. |

### Execution

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects/{project_id}/artifacts/{artifact_id}` | Download |
| POST | `/projects/{project_id}/experiments/{experiment_id}/approve` | Approve |
| POST | `/projects/{project_id}/experiments/{experiment_id}/cancel` | Cancel |
| GET | `/projects/{project_id}/experiments/{experiment_id}/runs/{run_id}/logs` | Logs |

### Experiments

| Method | Path | Purpose |
|---|---|---|
| GET | `/experiments` | Experiment history over every project the user can see. |
| GET | `/projects/{project_id}/experiments` | Project Experiments |
| POST | `/projects/{project_id}/experiments` | Create |
| POST | `/projects/{project_id}/experiments/compare` | Compare |
| POST | `/projects/{project_id}/experiments/draft` | Draft |
| GET | `/projects/{project_id}/experiments/{experiment_id}` | Get Experiment |
| POST | `/projects/{project_id}/experiments/{experiment_id}/validate` | Validate |

### Methodology

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects/{project_id}/graph` | Knowledge Graph |
| GET | `/projects/{project_id}/methodologies` | List Methodologies |
| POST | `/projects/{project_id}/methodologies` | Start By Hand |
| POST | `/projects/{project_id}/methodologies/revise` | Revise |
| GET | `/projects/{project_id}/methodologies/{methodology_id}` | Get Methodology |
| POST | `/projects/{project_id}/methodologies/{methodology_id}/approve` | Approve Methodology |

### Metrics

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects/{project_id}/experiments/{experiment_id}/curves` | Curves |
| GET | `/projects/{project_id}/experiments/{experiment_id}/diagnostics` | Confusion matrix, ROC and precision-recall points, from the run's saved predictions. |
| GET | `/projects/{project_id}/metrics` | Metric Catalogue |

### Notifications

| Method | Path | Purpose |
|---|---|---|
| GET | `/notifications` | Notifications |
| POST | `/notifications/read` | Read Notifications |

### Organizations

| Method | Path | Purpose |
|---|---|---|
| PATCH | `/organizations/{organization_id}` | Update Organization |
| GET | `/organizations/{organization_id}/members` | Organization Members |
| POST | `/organizations/{organization_id}/members` | Add Organization Member |
| DELETE | `/organizations/{organization_id}/members/{user_id}` | Remove Organization Member |
| PATCH | `/organizations/{organization_id}/members/{user_id}` | Change Organization Role |

### Papers

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects/{project_id}/papers` | List Papers |
| POST | `/projects/{project_id}/papers/reference` | Add Reference |
| POST | `/projects/{project_id}/papers/upload` | Upload Paper |
| GET | `/projects/{project_id}/papers/{paper_id}` | Get Paper |
| POST | `/projects/{project_id}/papers/{paper_id}/retry` | Retry Paper |

### Projects

| Method | Path | Purpose |
|---|---|---|
| GET | `/dashboard` | Dashboard |
| GET | `/projects` | List Projects |
| POST | `/projects` | Create Project |
| POST | `/projects/demo` | A project with the synthetic paper, dataset and code. Nothing is approved or run yet. |
| DELETE | `/projects/{project_id}` | Hides the project at once. `replicalab purge` erases it after the retention period. |
| GET | `/projects/{project_id}` | Get Project |
| PATCH | `/projects/{project_id}` | Update Project |
| GET | `/projects/{project_id}/export` | Every record of the project as JSON, with one manifest per verification. |
| GET | `/projects/{project_id}/overview` | Overview |

### Reports

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects/{project_id}/reports` | Project Reports |
| POST | `/projects/{project_id}/reports` | Generate Report |
| GET | `/projects/{project_id}/reports/{report_id}/{kind}` | Download Report |
| GET | `/reports` | All Reports |

### Repositories

| Method | Path | Purpose |
|---|---|---|
| GET | `/projects/{project_id}/repositories` | List Repositories |
| POST | `/projects/{project_id}/repositories/github` | Add Github |
| POST | `/projects/{project_id}/repositories/upload` | Upload Repository |
| POST | `/projects/{project_id}/repositories/{snapshot_id}/adopt` | Adopt Settings |
| GET | `/projects/{project_id}/repositories/{snapshot_id}/file` | Read File |
| GET | `/repositories` | All Repositories |

### System

| Method | Path | Purpose |
|---|---|---|
| GET | `/system` | System |
| GET | `/health/live` | Live |
| GET | `/health/ready` | Ready means the database answers and the storage folder can be written. |

### Usage

| Method | Path | Purpose |
|---|---|---|
| GET | `/organizations/{organization_id}/usage` | Organization Usage |

### Verification

| Method | Path | Purpose |
|---|---|---|
| POST | `/projects/{project_id}/experiments/{experiment_id}/verify` | Recomputes from stored evidence. The earlier decision stays in the history. |
| GET | `/projects/{project_id}/protocols` | List Protocols |
| POST | `/projects/{project_id}/protocols` | Create Protocol |
| POST | `/projects/{project_id}/protocols/runs` | How many runs it takes to notice a gap as large as each tolerance. |
| GET | `/projects/{project_id}/protocols/suggestion` | Suggest Protocol |
| POST | `/projects/{project_id}/protocols/{protocol_id}/lock` | Lock Protocol |
| GET | `/projects/{project_id}/verifications` | List Verifications |
| GET | `/projects/{project_id}/verifications/{verification_id}/manifest` | Manifest |
