# System architecture

ReplicaLab is a modular monolith with separate workers. One Python package contains the API, the
research processing, the science and the workers. Processes differ only in the command that starts them.

```mermaid
flowchart LR
  B[Browser] -->|HTTPS| W[Web: Next.js]
  W -->|/api only| A[API: FastAPI]
  A --> D[(PostgreSQL)]
  A --> S[(Files by checksum)]
  D -->|lease a job| P[Paper worker]
  D -->|lease a job| R[Execution worker]
  P --> S
  P -->|checked addresses| X[arXiv, Crossref, OpenAlex]
  A -->|checked addresses| Y[GitHub, Hugging Face]
  R -->|starts| C[Sandbox container, no network]
  C -->|predictions, logs| R
  R --> V[Verification engine] --> U[Independent auditor]
  R --> S
```

## Parts

| Part | Folder in `backend/replicalab` | Responsibility |
|---|---|---|
| API | `api/` | Routes, schemas, sessions, limits, errors. No business rules. |
| Services | `services/` | Permissions, transactions, state changes, audit trail, queue, quotas, backup |
| Ingestion | `ingestion/` | Reads PDFs in a child process with time and memory limits |
| Extraction | `extraction/` | Finds methodology values with their evidence |
| Artifacts | `artifacts/` | Profiles data, checks leakage, inspects code without running it |
| Planning | `planning/` | Turns a methodology into a checked configuration |
| Execution | `execution/` | Sandbox, worker, collection of outputs |
| Verification | `verification/` | Metrics, statistics, decision rules, second check |
| Agents | `agents/` | Contracts, tool permissions, retries and logs for the eight roles |
| Reporting | `reporting/` | HTML and PDF from stored records |
| Providers | `providers/` | Network access and one adapter per external service |

The frontend (`frontend/src`) has one shared component file, one chart file and one route folder per
screen. Its types are generated from the API description.

## Decisions

| Decision | Reason |
|---|---|
| One package, not microservices | One team, one database. The workers are separate because they need other rights. |
| The queue is a database table instead of Redis and Celery | An experiment and its job are written in one transaction, so neither can exist without the other. PostgreSQL's `SKIP LOCKED` gives safe parallel workers. One service less to run and back up. The limit is polling: a job starts up to one second after it was queued. |
| Agents are ordinary typed functions, not a graph framework | The order of steps is fixed and needs approvals by people in between. State machines in the database already describe it. |
| Fixed extraction rules first, a language model as an option | Results are repeatable and free. The model only fills gaps, and only with a quote that exists in the text. |
| No vector search | Every value needs an exact quote and page. Exact search serves that better than similarity. |
| Metrics are computed from predictions | A number printed by the code under test is a claim, not evidence. |
| Files are stored in a folder named by checksum | Simple to back up and verify. A shared volume is needed when workers run on several hosts. |

## Following one request

Each request gets an identifier (`X-Request-Id`). It is stored with the job, the agent runs and the
audit entries it causes, and it is on every log line. One identifier therefore connects browser, API,
queue, worker and verification.

## State machines

Papers: `CREATED → PROCESSING → EXTRACTING → REVIEW_REQUIRED → COMPLETED`, or `FAILED` with a retry.

Experiments: `CREATED → VALIDATING → APPROVAL_REQUIRED → QUEUED → PROVISIONING → PREPARING → RUNNING
→ COLLECTING → EVALUATING → COMPLETED`. Other ends are `FAILED`, `CANCELLED` and `TIMED_OUT`. `BLOCKED`
can be checked again. An active experiment returns to `QUEUED` when its worker dies.

The allowed transitions are a table in `core/enums.py`. Every other transition is refused, and each
one is stored with time, reason and actor.
