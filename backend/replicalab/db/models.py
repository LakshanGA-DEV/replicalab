"""Database schema.

Every reproduced number is reachable from its run, experiment, configuration, dataset
version, repository snapshot, environment and protocol through foreign keys.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    event,
    inspect,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Always hands back timezone-aware UTC values, including on SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Naive datetimes are not accepted.")
        return value.astimezone(UTC) if value else None

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: UTCDateTime, dict[str, Any]: JSON, list[Any]: JSON}

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


def fk(target: str, *, cascade: bool = True, index: bool = True, **kw: Any) -> Any:
    rule = "CASCADE" if cascade else "RESTRICT"
    return mapped_column(ForeignKey(target, ondelete=rule), index=index, **kw)


# --- Accounts -------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    theme: Mapped[str] = mapped_column(String(10), default="dark")


class UserSession(Base):
    __tablename__ = "user_sessions"
    user_id: Mapped[str] = fk("users.id")
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    user: Mapped[User] = relationship()


class Organization(Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(120))
    max_concurrent_runs: Mapped[int]
    monthly_cpu_seconds: Mapped[int]
    # Limit for each person. 0 means that only the limits above apply.
    member_cpu_seconds: Mapped[int] = mapped_column(default=0, server_default="0")
    monthly_llm_tokens: Mapped[int]


class OrganizationMember(Base):
    __tablename__ = "organization_members"
    __table_args__ = (UniqueConstraint("organization_id", "user_id"),)
    organization_id: Mapped[str] = fk("organizations.id")
    user_id: Mapped[str] = fk("users.id")
    role: Mapped[str] = mapped_column(String(20))
    user: Mapped[User] = relationship()


# --- Projects -------------------------------------------------------------------------


class Project(Base):
    __tablename__ = "projects"
    organization_id: Mapped[str] = fk("organizations.id", cascade=False)
    name: Mapped[str] = mapped_column(String(160))
    domain: Mapped[str] = mapped_column(String(80), default="")
    objective: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    is_demo: Mapped[bool] = mapped_column(default=False)
    monthly_cpu_seconds: Mapped[int | None]
    approval_cpu_seconds: Mapped[int] = mapped_column(default=1800)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(index=True)


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id"),)
    project_id: Mapped[str] = fk("projects.id")
    user_id: Mapped[str] = fk("users.id")
    role: Mapped[str] = mapped_column(String(20))
    user: Mapped[User] = relationship()


class Invitation(Base):
    __tablename__ = "invitations"
    project_id: Mapped[str] = fk("projects.id")
    email: Mapped[str] = mapped_column(String(254), index=True)
    role: Mapped[str] = mapped_column(String(20))
    invited_by: Mapped[str] = fk("users.id")
    status: Mapped[str] = mapped_column(String(12), default="PENDING")
    project: Mapped[Project] = relationship()


class Comment(Base):
    __tablename__ = "comments"
    project_id: Mapped[str] = fk("projects.id")
    author_id: Mapped[str] = fk("users.id")
    subject_type: Mapped[str] = mapped_column(String(20))
    subject_id: Mapped[str] = mapped_column(String(64), index=True)
    body: Mapped[str] = mapped_column(Text)
    author: Mapped[User] = relationship()


class ReviewAssignment(Base):
    __tablename__ = "review_assignments"
    project_id: Mapped[str] = fk("projects.id")
    reviewer_id: Mapped[str] = fk("users.id")
    assigned_by: Mapped[str] = mapped_column(String(32))
    subject_type: Mapped[str] = mapped_column(String(20))
    subject_id: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(20), default="PENDING")
    feedback: Mapped[str] = mapped_column(Text, default="")
    decided_at: Mapped[datetime | None]
    reviewer: Mapped[User] = relationship()


# --- Papers and evidence --------------------------------------------------------------


class Paper(Base):
    __tablename__ = "papers"
    project_id: Mapped[str] = fk("projects.id")
    state: Mapped[str] = mapped_column(String(20), default="CREATED")
    source_type: Mapped[str] = mapped_column(String(12))
    source_ref: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(Text, default="")
    authors: Mapped[list[Any]] = mapped_column(default=list)
    year: Mapped[int | None]
    venue: Mapped[str] = mapped_column(Text, default="")
    abstract: Mapped[str] = mapped_column(Text, default="")
    doi: Mapped[str] = mapped_column(String(200), default="")
    arxiv_id: Mapped[str] = mapped_column(String(60), default="")
    version_label: Mapped[str] = mapped_column(String(60), default="")
    open_access: Mapped[str] = mapped_column(String(20), default="unknown")
    license: Mapped[str] = mapped_column(String(120), default="")
    file_digest: Mapped[str] = mapped_column(String(64), default="", index=True)
    file_size: Mapped[int] = mapped_column(default=0)
    page_count: Mapped[int] = mapped_column(default=0)
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    provider_metadata: Mapped[dict[str, Any]] = mapped_column(default=dict)
    warnings: Mapped[list[Any]] = mapped_column(default=list)
    error: Mapped[str] = mapped_column(Text, default="")
    extractor_version: Mapped[str] = mapped_column(String(40), default="")
    sections: Mapped[list[PaperSection]] = relationship(
        order_by="PaperSection.position", cascade="all, delete-orphan"
    )


class PaperSection(Base):
    """A heading, a table or a figure caption, with the page it was read from."""

    __tablename__ = "paper_sections"
    paper_id: Mapped[str] = fk("papers.id")
    position: Mapped[int]
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(Text)
    page_start: Mapped[int]
    page_end: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    rows: Mapped[list[Any]] = mapped_column(default=list)


class EvidenceReference(Base):
    __tablename__ = "evidence_references"
    project_id: Mapped[str] = fk("projects.id")
    paper_id: Mapped[str | None] = fk("papers.id")
    section_id: Mapped[str | None] = mapped_column(
        ForeignKey("paper_sections.id", ondelete="SET NULL")
    )
    page: Mapped[int | None]
    location: Mapped[str] = mapped_column(Text, default="")
    quote: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(20))
    verified: Mapped[bool]


class ResearchClaim(Base):
    __tablename__ = "research_claims"
    paper_id: Mapped[str] = fk("papers.id")
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    evidence_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_references.id", ondelete="SET NULL")
    )
    evidence: Mapped[EvidenceReference | None] = relationship()


class Methodology(Base):
    """One immutable version of the extracted methodology. Edits create the next version."""

    __tablename__ = "methodologies"
    __table_args__ = (UniqueConstraint("project_id", "version"),)
    project_id: Mapped[str] = fk("projects.id")
    paper_id: Mapped[str | None] = fk("papers.id")
    version: Mapped[int]
    parent_id: Mapped[str | None] = mapped_column(String(32))
    created_by: Mapped[str] = mapped_column(String(32), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    approved_at: Mapped[datetime | None]
    approved_by: Mapped[str] = mapped_column(String(32), default="")
    fields: Mapped[list[MethodologyField]] = relationship(
        order_by="MethodologyField.position", cascade="all, delete-orphan"
    )
    results: Mapped[list[PublishedResult]] = relationship(
        order_by="PublishedResult.position", cascade="all, delete-orphan"
    )


class MethodologyField(Base):
    __tablename__ = "methodology_fields"
    __table_args__ = (UniqueConstraint("methodology_id", "key"),)
    methodology_id: Mapped[str] = fk("methodologies.id")
    position: Mapped[int]
    group: Mapped[str] = mapped_column(String(30))
    key: Mapped[str] = mapped_column(String(80))
    label: Mapped[str] = mapped_column(String(120))
    value: Mapped[Any] = mapped_column(JSON, nullable=True)
    state: Mapped[str] = mapped_column(String(16))
    explanation: Mapped[str] = mapped_column(Text, default="")
    alternatives: Mapped[list[Any]] = mapped_column(default=list)
    paper_value: Mapped[Any] = mapped_column(JSON, nullable=True)
    evidence_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_references.id", ondelete="SET NULL")
    )
    evidence: Mapped[EvidenceReference | None] = relationship(lazy="selectin")


class PublishedResult(Base):
    """A metric the paper reports. `value` is on the metric's natural scale."""

    __tablename__ = "published_results"
    methodology_id: Mapped[str] = fk("methodologies.id")
    position: Mapped[int]
    metric: Mapped[str] = mapped_column(String(40))
    value: Mapped[float]
    reported_text: Mapped[str] = mapped_column(String(80))
    spread: Mapped[float | None]
    spread_kind: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(Text, default="")
    dataset: Mapped[str] = mapped_column(Text, default="")
    split: Mapped[str] = mapped_column(String(30), default="")
    is_primary: Mapped[bool] = mapped_column(default=False)
    state: Mapped[str] = mapped_column(String(16))
    ambiguity: Mapped[str] = mapped_column(Text, default="")
    evidence_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_references.id", ondelete="SET NULL")
    )
    evidence: Mapped[EvidenceReference | None] = relationship(lazy="selectin")


# --- Artifacts ------------------------------------------------------------------------


class Dataset(Base):
    __tablename__ = "datasets"
    project_id: Mapped[str] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(200))
    provider: Mapped[str] = mapped_column(String(20))
    source_url: Mapped[str] = mapped_column(Text, default="")
    license: Mapped[str] = mapped_column(String(160), default="")
    attribution: Mapped[str] = mapped_column(Text, default="")
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    provider_metadata: Mapped[dict[str, Any]] = mapped_column(default=dict)
    versions: Mapped[list[DatasetVersion]] = relationship(
        order_by="DatasetVersion.version", back_populates="dataset", cascade="all, delete-orphan"
    )


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "version"),)
    dataset_id: Mapped[str] = fk("datasets.id")
    version: Mapped[int]
    label: Mapped[str] = mapped_column(String(80), default="")
    filename: Mapped[str] = mapped_column(String(200))
    digest: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int]
    rows: Mapped[int]
    columns: Mapped[int]
    target: Mapped[str] = mapped_column(String(200), default="")
    profile: Mapped[dict[str, Any]] = mapped_column(default=dict)
    analysis: Mapped[dict[str, Any]] = mapped_column(default=dict)
    dataset: Mapped[Dataset] = relationship(back_populates="versions")


class Repository(Base):
    __tablename__ = "repositories"
    project_id: Mapped[str] = fk("projects.id")
    provider: Mapped[str] = mapped_column(String(20))
    url: Mapped[str] = mapped_column(Text, default="")
    name: Mapped[str] = mapped_column(String(200))
    default_branch: Mapped[str] = mapped_column(String(200), default="")
    license: Mapped[str] = mapped_column(String(160), default="")
    provider_metadata: Mapped[dict[str, Any]] = mapped_column(default=dict)
    snapshots: Mapped[list[RepositorySnapshot]] = relationship(
        order_by="RepositorySnapshot.created_at",
        back_populates="repository",
        cascade="all, delete-orphan",
    )


class RepositorySnapshot(Base):
    __tablename__ = "repository_snapshots"
    repository_id: Mapped[str] = fk("repositories.id")
    commit_sha: Mapped[str] = mapped_column(String(64), default="")
    requested_ref: Mapped[str] = mapped_column(String(200), default="")
    archive_digest: Mapped[str] = mapped_column(String(64))
    size: Mapped[int]
    file_count: Mapped[int]
    inspection: Mapped[dict[str, Any]] = mapped_column(default=dict)
    comparison: Mapped[dict[str, Any]] = mapped_column(default=dict)
    repository: Mapped[Repository] = relationship(back_populates="snapshots")


# --- Experiments ----------------------------------------------------------------------


class Experiment(Base):
    """One version of an experiment plan and its execution. Changes make a new version."""

    __tablename__ = "experiments"
    __table_args__ = (
        UniqueConstraint("project_id", "number"),
        UniqueConstraint("project_id", "idempotency_key", name="uq_experiments_idempotency"),
        Index("ix_experiments_state_created", "state", "created_at"),
    )
    project_id: Mapped[str] = fk("projects.id")
    number: Mapped[int]
    name: Mapped[str] = mapped_column(String(160))
    parent_id: Mapped[str | None] = mapped_column(String(32))
    change_note: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(20), default="CREATED")
    state_reason: Mapped[str] = mapped_column(Text, default="")
    methodology_id: Mapped[str] = fk("methodologies.id", cascade=False)
    dataset_version_id: Mapped[str] = fk("dataset_versions.id", cascade=False)
    snapshot_id: Mapped[str | None] = fk("repository_snapshots.id", cascade=False)
    protocol_id: Mapped[str | None] = fk("protocols.id", cascade=False)
    config: Mapped[dict[str, Any]]
    config_digest: Mapped[str] = mapped_column(String(64))
    plan: Mapped[dict[str, Any]] = mapped_column(default=dict)
    preflight: Mapped[list[Any]] = mapped_column(default=list)
    estimate: Mapped[dict[str, Any]] = mapped_column(default=dict)
    limits: Mapped[dict[str, Any]] = mapped_column(default=dict)
    priority: Mapped[int] = mapped_column(default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(80))
    created_by: Mapped[str] = mapped_column(String(32))
    approved_by: Mapped[str] = mapped_column(String(32), default="")
    approved_at: Mapped[datetime | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    environment_id: Mapped[str | None] = mapped_column(ForeignKey("execution_environments.id"))
    manifest: Mapped[dict[str, Any]] = mapped_column(default=dict)
    runs: Mapped[list[ExperimentRun]] = relationship(
        order_by="ExperimentRun.position", cascade="all, delete-orphan"
    )
    environment: Mapped[ExecutionEnvironment | None] = relationship()


class Protocol(Base):
    """Success criteria. Locked, hashed and time-stamped before any run starts."""

    __tablename__ = "protocols"
    __table_args__ = (UniqueConstraint("project_id", "version"),)
    project_id: Mapped[str] = fk("projects.id")
    version: Mapped[int]
    parent_id: Mapped[str | None] = mapped_column(String(32))
    revision_note: Mapped[str] = mapped_column(Text, default="")
    results_seen: Mapped[bool] = mapped_column(default=False)
    definition: Mapped[dict[str, Any]]
    digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(32))
    locked_at: Mapped[datetime | None]
    locked_by: Mapped[str] = mapped_column(String(32), default="")


class ExecutionEnvironment(Base):
    __tablename__ = "execution_environments"
    isolation: Mapped[str] = mapped_column(String(20))
    image: Mapped[str] = mapped_column(String(200), default="")
    image_digest: Mapped[str] = mapped_column(String(100), default="")
    python_version: Mapped[str] = mapped_column(String(40), default="")
    packages: Mapped[dict[str, Any]] = mapped_column(default=dict)
    hardware: Mapped[dict[str, Any]] = mapped_column(default=dict)
    restrictions: Mapped[dict[str, Any]] = mapped_column(default=dict)


class ExperimentRun(Base):
    __tablename__ = "experiment_runs"
    __table_args__ = (UniqueConstraint("experiment_id", "seed"),)
    experiment_id: Mapped[str] = fk("experiments.id")
    position: Mapped[int]
    seed: Mapped[int]
    state: Mapped[str] = mapped_column(String(12), default="PENDING")
    attempt: Mapped[int] = mapped_column(default=0)
    exit_code: Mapped[int | None]
    failure: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    stdout: Mapped[str] = mapped_column(Text, default="")
    stderr: Mapped[str] = mapped_column(Text, default="")
    usage: Mapped[dict[str, Any]] = mapped_column(default=dict)
    reported_metrics: Mapped[dict[str, Any]] = mapped_column(default=dict)
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    metrics: Mapped[list[EvaluationResult]] = relationship(cascade="all, delete-orphan")
    artifacts: Mapped[list[Artifact]] = relationship(cascade="all, delete-orphan")


class TrainingMetric(Base):
    __tablename__ = "training_metrics"
    run_id: Mapped[str] = fk("experiment_runs.id")
    step: Mapped[int]
    name: Mapped[str] = mapped_column(String(40))
    value: Mapped[float]


class EvaluationResult(Base):
    """A metric recomputed by the platform from the run's saved predictions."""

    __tablename__ = "evaluation_results"
    __table_args__ = (UniqueConstraint("run_id", "metric"),)
    run_id: Mapped[str] = fk("experiment_runs.id")
    metric: Mapped[str] = mapped_column(String(40))
    value: Mapped[float | None]
    n: Mapped[int]
    source: Mapped[str] = mapped_column(String(20))
    implementation: Mapped[str] = mapped_column(String(80))
    reported_value: Mapped[float | None]
    agrees: Mapped[bool | None]
    note: Mapped[str] = mapped_column(Text, default="")


class Artifact(Base):
    __tablename__ = "artifacts"
    run_id: Mapped[str] = fk("experiment_runs.id")
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))
    digest: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int]


class VerificationResult(Base):
    __tablename__ = "verification_results"
    project_id: Mapped[str] = fk("projects.id")
    experiment_id: Mapped[str] = fk("experiments.id")
    protocol_id: Mapped[str] = fk("protocols.id", cascade=False)
    protocol_digest: Mapped[str] = mapped_column(String(64))
    engine_version: Mapped[str] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(24))
    rationale: Mapped[str] = mapped_column(Text)
    comparisons: Mapped[list[Any]]
    limitations: Mapped[list[Any]]
    deviations: Mapped[list[Any]]
    audit_verdict: Mapped[str] = mapped_column(String(12), default="")
    audit_findings: Mapped[list[Any]] = mapped_column(default=list)
    audited_at: Mapped[datetime | None]
    criteria: Mapped[list[VerificationCriterion]] = relationship(
        order_by="VerificationCriterion.position", cascade="all, delete-orphan"
    )


class VerificationCriterion(Base):
    __tablename__ = "verification_criteria"
    verification_id: Mapped[str] = fk("verification_results.id")
    position: Mapped[int]
    key: Mapped[str] = mapped_column(String(80))
    label: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(12))
    state: Mapped[str] = mapped_column(String(16))
    explanation: Mapped[str] = mapped_column(Text)
    expected: Mapped[str] = mapped_column(Text, default="")
    observed: Mapped[str] = mapped_column(Text, default="")


class GeneratedReport(Base):
    __tablename__ = "generated_reports"
    __table_args__ = (UniqueConstraint("project_id", "version"),)
    project_id: Mapped[str] = fk("projects.id")
    verification_id: Mapped[str] = fk("verification_results.id")
    version: Mapped[int]
    html_digest: Mapped[str] = mapped_column(String(64))
    pdf_digest: Mapped[str] = mapped_column(String(64))
    lineage: Mapped[list[Any]] = mapped_column(default=list)
    lineage_complete: Mapped[bool]
    created_by: Mapped[str] = mapped_column(String(32))


# --- Operations -----------------------------------------------------------------------


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_pick", "state", "queue", "priority", "created_at"),
        UniqueConstraint("dedupe_key"),
    )
    queue: Mapped[str] = mapped_column(String(12))
    kind: Mapped[str] = mapped_column(String(30))
    subject_id: Mapped[str] = mapped_column(String(32), index=True)
    project_id: Mapped[str] = fk("projects.id")
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(120))
    trace_id: Mapped[str] = mapped_column(String(64), default="")
    state: Mapped[str] = mapped_column(String(12), default="QUEUED")
    priority: Mapped[int] = mapped_column(default=0)
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=2)
    not_before: Mapped[datetime] = mapped_column(default=utcnow)
    lease_until: Mapped[datetime | None]
    worker_id: Mapped[str] = mapped_column(String(80), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    needs: Mapped[dict[str, Any]] = mapped_column(default=dict)
    finished_at: Mapped[datetime | None]


class Worker(Base):
    __tablename__ = "workers"
    name: Mapped[str] = mapped_column(String(80), unique=True)
    state: Mapped[str] = mapped_column(String(12))
    capacity: Mapped[dict[str, Any]] = mapped_column(default=dict)
    sandbox: Mapped[dict[str, Any]] = mapped_column(default=dict)
    current_jobs: Mapped[int] = mapped_column(default=0)
    heartbeat_at: Mapped[datetime] = mapped_column(default=utcnow)


class StateTransition(Base):
    __tablename__ = "state_transitions"
    entity_type: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[str] = mapped_column(String(32), index=True)
    from_state: Mapped[str] = mapped_column(String(20))
    to_state: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(80), default="")


class AgentExecution(Base):
    __tablename__ = "agent_executions"
    project_id: Mapped[str] = fk("projects.id")
    agent: Mapped[str] = mapped_column(String(40), index=True)
    agent_version: Mapped[str] = mapped_column(String(20))
    subject_id: Mapped[str] = mapped_column(String(32), default="")
    trace_id: Mapped[str] = mapped_column(String(64), default="")
    state: Mapped[str] = mapped_column(String(12))
    mode: Mapped[str] = mapped_column(String(16), default="deterministic")
    attempts: Mapped[int] = mapped_column(default=0)
    input: Mapped[dict[str, Any]] = mapped_column(default=dict)
    output: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(default=0)


class AuditEvent(Base):
    """Append-only. Each event stores the digest of the one before it in the project."""

    __tablename__ = "audit_events"
    __table_args__ = (UniqueConstraint("project_id", "sequence"),)
    project_id: Mapped[str] = fk("projects.id")
    sequence: Mapped[int]
    actor_id: Mapped[str] = mapped_column(String(80), default="")
    actor_name: Mapped[str] = mapped_column(String(120), default="")
    action: Mapped[str] = mapped_column(String(60), index=True)
    subject_type: Mapped[str] = mapped_column(String(30), default="")
    subject_id: Mapped[str] = mapped_column(String(64), default="")
    summary: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    trace_id: Mapped[str] = mapped_column(String(64), default="")
    previous_digest: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))


class Notification(Base):
    __tablename__ = "notifications"
    user_id: Mapped[str] = fk("users.id")
    project_id: Mapped[str | None] = fk("projects.id")
    level: Mapped[str] = mapped_column(String(10), default="info")
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(300), default="")
    read_at: Mapped[datetime | None]


class UsageRecord(Base):
    __tablename__ = "usage_records"
    organization_id: Mapped[str] = fk("organizations.id")
    project_id: Mapped[str | None] = fk("projects.id")
    user_id: Mapped[str] = mapped_column(String(32), default="")
    kind: Mapped[str] = mapped_column(String(12), index=True)
    subject_id: Mapped[str] = mapped_column(String(32), default="")
    provider: Mapped[str] = mapped_column(String(60), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cached_tokens: Mapped[int] = mapped_column(default=0)
    requests: Mapped[int] = mapped_column(default=0)
    cpu_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    gpu_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    wall_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    peak_memory_mb: Mapped[float] = mapped_column(Float, default=0.0)
    storage_bytes: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost: Mapped[float | None]
    reported_cost: Mapped[float | None]
    currency: Mapped[str] = mapped_column(String(3), default="")


class BenchmarkRun(Base):
    __tablename__ = "benchmark_runs"
    benchmark: Mapped[str] = mapped_column(String(60), index=True)
    benchmark_version: Mapped[str] = mapped_column(String(40))
    split: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(60))
    subject_version: Mapped[str] = mapped_column(String(80))
    examples: Mapped[int]
    results: Mapped[dict[str, Any]]
    errors: Mapped[list[Any]] = mapped_column(default=list)
    limitations: Mapped[list[Any]] = mapped_column(default=list)


# --- Immutability ---------------------------------------------------------------------

# Columns that may still change after a row is written. Everything else is history.
_APPEND_ONLY: dict[type[Base], set[str]] = {
    AuditEvent: set(),
    StateTransition: set(),
    EvaluationResult: set(),
    Artifact: set(),
    GeneratedReport: set(),
    MethodologyField: set(),
    PublishedResult: set(),
    VerificationCriterion: set(),
    DatasetVersion: set(),
    VerificationResult: {"audit_verdict", "audit_findings", "audited_at", "criteria"},
    Methodology: {"approved_at", "approved_by", "fields", "results"},
    RepositorySnapshot: {"comparison"},
}


class ImmutableRecordError(RuntimeError):
    pass


@event.listens_for(Session, "before_flush")
def _protect_history(session: Session, _context: Any, _instances: Any) -> None:
    for row in session.dirty:
        state = inspect(row)
        changed = {a.key for a in state.attrs if a.history.has_changes()}
        if not changed:
            continue
        if type(row) in _APPEND_ONLY:
            illegal = changed - _APPEND_ONLY[type(row)] - {"dataset", "repository", "evidence"}
        elif isinstance(row, Protocol):
            was = state.attrs.locked_at.history
            locked_before = bool(was.unchanged and was.unchanged[0]) or bool(
                was.deleted and was.deleted[0]
            )
            illegal = changed if locked_before else set()
        elif isinstance(row, ExperimentRun):
            was = state.attrs.state.history
            before = (was.deleted or was.unchanged or [None])[0]
            illegal = changed if before == "COMPLETED" else set()
        elif isinstance(row, Experiment):
            was = state.attrs.state.history
            before = (was.deleted or was.unchanged or [None])[0]
            illegal = (
                changed - {"manifest"}
                if before in {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}
                else set()
            )
        else:
            illegal = set()
        if illegal:
            raise ImmutableRecordError(
                f"{type(row).__name__} {row.id} is a historical record; "
                f"refusing to change {sorted(illegal)}."
            )
