# Database design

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


### agent_executions

Columns: `project_id`, `agent`, `agent_version`, `subject_id`, `trace_id`, `state`, `mode`, `attempts`, `input`, `output`, `error`, `duration_ms`, `id`, `created_at`.

References: `project_id` → `projects`.

Indexes: agent; created_at; project_id.

### artifacts

Columns: `run_id`, `name`, `kind`, `digest`, `size`, `id`, `created_at`.

References: `run_id` → `experiment_runs`.

Indexes: created_at; digest; run_id.

### audit_events

Columns: `project_id`, `sequence`, `actor_id`, `actor_name`, `action`, `subject_type`, `subject_id`, `summary`, `data`, `trace_id`, `previous_digest`, `digest`, `id`, `created_at`.

References: `project_id` → `projects`.

Unique: project_id, sequence.

Indexes: action; created_at; project_id.

### benchmark_runs

Columns: `benchmark`, `benchmark_version`, `split`, `subject`, `subject_version`, `examples`, `results`, `errors`, `limitations`, `id`, `created_at`.

Indexes: benchmark; created_at.

### comments

Columns: `project_id`, `author_id`, `subject_type`, `subject_id`, `body`, `id`, `created_at`.

References: `author_id` → `users`, `project_id` → `projects`.

Indexes: author_id; created_at; project_id; subject_id.

### dataset_versions

Columns: `dataset_id`, `version`, `label`, `filename`, `digest`, `size`, `rows`, `columns`, `target`, `profile`, `analysis`, `id`, `created_at`.

References: `dataset_id` → `datasets`.

Unique: dataset_id, version.

Indexes: created_at; dataset_id; digest.

### datasets

Columns: `project_id`, `name`, `provider`, `source_url`, `license`, `attribution`, `is_synthetic`, `provider_metadata`, `id`, `created_at`.

References: `project_id` → `projects`.

Indexes: created_at; project_id.

### evaluation_results

Columns: `run_id`, `metric`, `value`, `n`, `source`, `implementation`, `reported_value`, `agrees`, `note`, `id`, `created_at`.

References: `run_id` → `experiment_runs`.

Unique: run_id, metric.

Indexes: created_at; run_id.

### evidence_references

Columns: `project_id`, `paper_id`, `section_id`, `page`, `location`, `quote`, `method`, `verified`, `id`, `created_at`.

References: `paper_id` → `papers`, `project_id` → `projects`, `section_id` → `paper_sections`.

Indexes: created_at; paper_id; project_id.

### execution_environments

Columns: `isolation`, `image`, `image_digest`, `python_version`, `packages`, `hardware`, `restrictions`, `id`, `created_at`.

Indexes: created_at.

### experiment_runs

Columns: `experiment_id`, `position`, `seed`, `state`, `attempt`, `exit_code`, `failure`, `started_at`, `finished_at`, `stdout`, `stderr`, `usage`, `reported_metrics`, `details`, `id`, `created_at`.

References: `experiment_id` → `experiments`.

Unique: experiment_id, seed.

Indexes: created_at; experiment_id.

### experiments

Columns: `project_id`, `number`, `name`, `parent_id`, `change_note`, `state`, `state_reason`, `methodology_id`, `dataset_version_id`, `snapshot_id`, `protocol_id`, `config`, `config_digest`, `plan`, `preflight`, `estimate`, `limits`, `priority`, `idempotency_key`, `created_by`, `approved_by`, `approved_at`, `started_at`, `finished_at`, `cancel_requested`, `environment_id`, `manifest`, `id`, `created_at`.

References: `dataset_version_id` → `dataset_versions`, `environment_id` → `execution_environments`, `methodology_id` → `methodologies`, `project_id` → `projects`, `protocol_id` → `protocols`, `snapshot_id` → `repository_snapshots`.

Unique: project_id, idempotency_key; project_id, number.

Indexes: created_at; dataset_version_id; methodology_id; project_id; protocol_id; snapshot_id; state, created_at.

### generated_reports

Columns: `project_id`, `verification_id`, `version`, `html_digest`, `pdf_digest`, `lineage`, `lineage_complete`, `created_by`, `id`, `created_at`.

References: `project_id` → `projects`, `verification_id` → `verification_results`.

Unique: project_id, version.

Indexes: created_at; project_id; verification_id.

### invitations

Columns: `project_id`, `email`, `role`, `invited_by`, `status`, `id`, `created_at`.

References: `invited_by` → `users`, `project_id` → `projects`.

Indexes: created_at; email; invited_by; project_id.

### jobs

Columns: `queue`, `kind`, `subject_id`, `project_id`, `payload`, `dedupe_key`, `trace_id`, `state`, `priority`, `attempts`, `max_attempts`, `not_before`, `lease_until`, `worker_id`, `error`, `needs`, `finished_at`, `id`, `created_at`.

References: `project_id` → `projects`.

Unique: dedupe_key.

Indexes: created_at; project_id; state, queue, priority, created_at; subject_id.

### methodologies

Columns: `project_id`, `paper_id`, `version`, `parent_id`, `created_by`, `note`, `approved_at`, `approved_by`, `id`, `created_at`.

References: `paper_id` → `papers`, `project_id` → `projects`.

Unique: project_id, version.

Indexes: created_at; paper_id; project_id.

### methodology_fields

Columns: `methodology_id`, `position`, `group`, `key`, `label`, `value`, `state`, `explanation`, `alternatives`, `paper_value`, `evidence_id`, `id`, `created_at`.

References: `evidence_id` → `evidence_references`, `methodology_id` → `methodologies`.

Unique: methodology_id, key.

Indexes: created_at; methodology_id.

### notifications

Columns: `user_id`, `project_id`, `level`, `title`, `body`, `link`, `read_at`, `id`, `created_at`.

References: `project_id` → `projects`, `user_id` → `users`.

Indexes: created_at; project_id; user_id.

### organization_members

Columns: `organization_id`, `user_id`, `role`, `id`, `created_at`.

References: `organization_id` → `organizations`, `user_id` → `users`.

Unique: organization_id, user_id.

Indexes: created_at; organization_id; user_id.

### organizations

Columns: `name`, `max_concurrent_runs`, `monthly_cpu_seconds`, `member_cpu_seconds`, `monthly_llm_tokens`, `id`, `created_at`.

Indexes: created_at.

### paper_sections

Columns: `paper_id`, `position`, `kind`, `title`, `page_start`, `page_end`, `text`, `rows`, `id`, `created_at`.

References: `paper_id` → `papers`.

Indexes: created_at; paper_id.

### papers

Columns: `project_id`, `state`, `source_type`, `source_ref`, `title`, `authors`, `year`, `venue`, `abstract`, `doi`, `arxiv_id`, `version_label`, `open_access`, `license`, `file_digest`, `file_size`, `page_count`, `is_synthetic`, `provider_metadata`, `warnings`, `error`, `extractor_version`, `id`, `created_at`.

References: `project_id` → `projects`.

Indexes: created_at; file_digest; project_id.

### project_members

Columns: `project_id`, `user_id`, `role`, `id`, `created_at`.

References: `project_id` → `projects`, `user_id` → `users`.

Unique: project_id, user_id.

Indexes: created_at; project_id; user_id.

### projects

Columns: `organization_id`, `name`, `domain`, `objective`, `description`, `is_demo`, `monthly_cpu_seconds`, `approval_cpu_seconds`, `updated_at`, `deleted_at`, `id`, `created_at`.

References: `organization_id` → `organizations`.

Indexes: created_at; deleted_at; organization_id.

### protocols

Columns: `project_id`, `version`, `parent_id`, `revision_note`, `results_seen`, `definition`, `digest`, `created_by`, `locked_at`, `locked_by`, `id`, `created_at`.

References: `project_id` → `projects`.

Unique: project_id, version.

Indexes: created_at; project_id.

### published_results

Columns: `methodology_id`, `position`, `metric`, `value`, `reported_text`, `spread`, `spread_kind`, `model`, `dataset`, `split`, `is_primary`, `state`, `ambiguity`, `evidence_id`, `id`, `created_at`.

References: `evidence_id` → `evidence_references`, `methodology_id` → `methodologies`.

Indexes: created_at; methodology_id.

### repositories

Columns: `project_id`, `provider`, `url`, `name`, `default_branch`, `license`, `provider_metadata`, `id`, `created_at`.

References: `project_id` → `projects`.

Indexes: created_at; project_id.

### repository_snapshots

Columns: `repository_id`, `commit_sha`, `requested_ref`, `archive_digest`, `size`, `file_count`, `inspection`, `comparison`, `id`, `created_at`.

References: `repository_id` → `repositories`.

Indexes: created_at; repository_id.

### research_claims

Columns: `paper_id`, `kind`, `text`, `evidence_id`, `id`, `created_at`.

References: `evidence_id` → `evidence_references`, `paper_id` → `papers`.

Indexes: created_at; paper_id.

### review_assignments

Columns: `project_id`, `reviewer_id`, `assigned_by`, `subject_type`, `subject_id`, `decision`, `feedback`, `decided_at`, `id`, `created_at`.

References: `project_id` → `projects`, `reviewer_id` → `users`.

Indexes: created_at; project_id; reviewer_id.

### state_transitions

Columns: `entity_type`, `entity_id`, `from_state`, `to_state`, `reason`, `actor`, `id`, `created_at`.

Indexes: created_at; entity_id.

### training_metrics

Columns: `run_id`, `step`, `name`, `value`, `id`, `created_at`.

References: `run_id` → `experiment_runs`.

Indexes: created_at; run_id.

### usage_records

Columns: `organization_id`, `project_id`, `user_id`, `kind`, `subject_id`, `provider`, `model`, `input_tokens`, `output_tokens`, `cached_tokens`, `requests`, `cpu_seconds`, `gpu_seconds`, `wall_seconds`, `peak_memory_mb`, `storage_bytes`, `estimated_cost`, `reported_cost`, `currency`, `id`, `created_at`.

References: `organization_id` → `organizations`, `project_id` → `projects`.

Indexes: created_at; kind; organization_id; project_id.

### user_sessions

Columns: `user_id`, `token_digest`, `expires_at`, `id`, `created_at`.

References: `user_id` → `users`.

Unique: token_digest.

Indexes: created_at; user_id.

### users

Columns: `email`, `name`, `password_hash`, `is_active`, `theme`, `id`, `created_at`.

Unique: email.

Indexes: created_at.

### verification_criteria

Columns: `verification_id`, `position`, `key`, `label`, `category`, `level`, `state`, `explanation`, `expected`, `observed`, `id`, `created_at`.

References: `verification_id` → `verification_results`.

Indexes: created_at; verification_id.

### verification_results

Columns: `project_id`, `experiment_id`, `protocol_id`, `protocol_digest`, `engine_version`, `outcome`, `rationale`, `comparisons`, `limitations`, `deviations`, `audit_verdict`, `audit_findings`, `audited_at`, `id`, `created_at`.

References: `experiment_id` → `experiments`, `project_id` → `projects`, `protocol_id` → `protocols`.

Indexes: created_at; experiment_id; project_id; protocol_id.

### workers

Columns: `name`, `state`, `capacity`, `sandbox`, `current_jobs`, `heartbeat_at`, `id`, `created_at`.

Unique: name.

Indexes: created_at.
