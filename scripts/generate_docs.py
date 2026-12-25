"""Writes docs/API_REFERENCE.md and docs/DATABASE_DESIGN.md from the code. Run with `make docs`."""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

from replicalab.api.app import create_app
from replicalab.db.models import Base

DOCS = Path(__file__).resolve().parents[1] / "docs"

API = """# API reference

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
"""

DATABASE = """# Database design

The table list is generated from the models with `make docs`. A test compares the models with the
migrations, so the schema and this file describe the same database.

PostgreSQL is the production database. SQLite is supported for development and tests. The schema is
managed by Alembic (`backend/migrations`), and `replicalab serve` applies migrations on start.

## Rules that hold everywhere

- **Ownership.** Every research record leads to exactly one project. Access is decided from the project.
- **Traceability.** A metric value points to its run, the run to its experiment, and the experiment to
  the methodology version, dataset version, repository snapshot, protocol and environment it used.
- **History does not change.** Methodology versions, dataset versions, snapshots, locked protocols,
  finished experiments, runs, metric values, decisions, reports and audit events cannot be changed
  through the application. A listener refuses the write before it reaches the database
  (`test_history_cannot_be_rewritten`). A correction makes a new version. Erasing a deleted project
  after the retention period is the only way records disappear.
- **Files are named by content.** Records store a SHA-256. The same file is stored once.
- **Audit chain.** Each audit event contains the digest of the one before it.
- **Time.** All timestamps are UTC with a time zone.

## How the main records connect

```mermaid
erDiagram
  ORGANIZATIONS ||--o{ PROJECTS : owns
  PROJECTS ||--o{ PAPERS : contains
  PAPERS ||--o{ EVIDENCE_REFERENCES : quotes
  PROJECTS ||--o{ METHODOLOGIES : versions
  METHODOLOGIES ||--o{ METHODOLOGY_FIELDS : has
  METHODOLOGY_FIELDS }o--o| EVIDENCE_REFERENCES : "rests on"
  METHODOLOGIES ||--o{ PUBLISHED_RESULTS : reports
  DATASETS ||--o{ DATASET_VERSIONS : versions
  REPOSITORIES ||--o{ REPOSITORY_SNAPSHOTS : pins
  PROJECTS ||--o{ PROTOCOLS : locks
  EXPERIMENTS }o--|| METHODOLOGIES : "is based on"
  EXPERIMENTS }o--|| DATASET_VERSIONS : uses
  EXPERIMENTS }o--o| REPOSITORY_SNAPSHOTS : runs
  EXPERIMENTS }o--o| PROTOCOLS : "is judged by"
  EXPERIMENTS ||--o{ EXPERIMENT_RUNS : repeats
  EXPERIMENTS ||--o| EXECUTION_ENVIRONMENTS : "ran in"
  EXPERIMENT_RUNS ||--o{ EVALUATION_RESULTS : measures
  EXPERIMENT_RUNS ||--o{ ARTIFACTS : writes
  EXPERIMENTS ||--o{ VERIFICATION_RESULTS : decides
  VERIFICATION_RESULTS ||--o{ VERIFICATION_CRITERIA : lists
  VERIFICATION_RESULTS ||--o{ GENERATED_REPORTS : documents
```

Embeddings are not stored. Evidence is found by position and exact quote, so there is no vector index.

## Tables
"""


def api() -> str:
    spec = create_app().openapi()
    groups: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            about = (op.get("description") or op["summary"]).split("\n")[0]
            groups[op.get("tags", ["Other"])[0]].append((path, method.upper(), about))
    out = [API]
    for tag in sorted(groups):
        out.append(f"\n### {tag}\n\n| Method | Path | Purpose |\n|---|---|---|")
        out += [f"| {m} | `{p.removeprefix('/api/v1')}` | {d} |" for p, m, d in sorted(groups[tag])]
    return "\n".join(out) + "\n"


def database() -> str:
    out = [DATABASE]
    for t in sorted(Base.metadata.tables.values(), key=lambda t: t.name):
        refs = sorted(f"`{c.name}` → `{f.column.table.name}`" for c in t.columns for f in c.foreign_keys)  # fmt: skip
        unique = [", ".join(c.name for c in k.columns) for k in t.constraints if type(k).__name__ == "UniqueConstraint"]  # fmt: skip
        indexes = sorted(", ".join(c.name for c in i.columns) for i in t.indexes)
        out.append(f"\n### {t.name}\n")
        out.append("Columns: " + ", ".join(f"`{c.name}`" for c in t.columns) + ".")
        if refs:
            out.append("\nReferences: " + ", ".join(refs) + ".")
        if unique:
            out.append("\nUnique: " + "; ".join(sorted(unique)) + ".")
        if indexes:
            out.append("\nIndexes: " + "; ".join(indexes) + ".")
    return "\n".join(out) + "\n"


for name, text in (("API_REFERENCE.md", api()), ("DATABASE_DESIGN.md", database())):
    if "--check" in sys.argv:
        if (DOCS / name).read_text() != text:
            raise SystemExit(f"docs/{name} is out of date. Run: make docs")
    else:
        (DOCS / name).write_text(text)
