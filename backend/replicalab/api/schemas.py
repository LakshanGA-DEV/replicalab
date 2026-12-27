"""Request and response models. The frontend types are generated from these."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from replicalab.planning.config import MetricTarget

J = dict[str, Any]
ProjectRole = Literal["OWNER", "ADMINISTRATOR", "RESEARCHER", "REVIEWER", "VIEWER"]


class Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Write(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any = None
    trace_id: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


# Accounts
class RegisterIn(Write):
    email: str = Field(max_length=254)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=200)


class LoginIn(Write):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class OrganizationOut(Read):
    id: str
    name: str
    role: str
    max_concurrent_runs: int
    monthly_cpu_seconds: int
    member_cpu_seconds: int
    monthly_llm_tokens: int


class UserOut(Read):
    id: str
    email: str
    name: str
    theme: str


class MeOut(BaseModel):
    user: UserOut
    organizations: list[OrganizationOut]
    unread_notifications: int


class ProfileIn(Write):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    theme: Literal["dark", "light"] | None = None


class PasswordIn(Write):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


class OrganizationIn(Write):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    max_concurrent_runs: int | None = Field(default=None, ge=1, le=100)
    monthly_cpu_seconds: int | None = Field(default=None, ge=0, le=10**9)
    monthly_llm_tokens: int | None = Field(default=None, ge=0, le=10**10)
    member_cpu_seconds: int | None = Field(default=None, ge=0, le=10**9)


class MemberIn(Write):
    email: str = Field(max_length=254)
    role: ProjectRole


class RoleIn(Write):
    role: ProjectRole


class MemberOut(BaseModel):
    user_id: str
    name: str
    email: str
    role: str
    joined_at: datetime


class InvitationOut(BaseModel):
    id: str
    project_id: str
    project_name: str
    email: str
    role: str
    status: str
    created_at: datetime


# Projects
class ProjectIn(Write):
    name: str = Field(min_length=1, max_length=160)
    domain: str = Field(default="", max_length=80)
    objective: str = Field(default="", max_length=4000)
    description: str = Field(default="", max_length=8000)
    organization_id: str | None = None


class ProjectPatch(Write):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    domain: str | None = Field(default=None, max_length=80)
    objective: str | None = Field(default=None, max_length=4000)
    description: str | None = Field(default=None, max_length=8000)
    monthly_cpu_seconds: int | None = Field(default=None, ge=0, le=10**9)
    approval_cpu_seconds: int | None = Field(default=None, ge=0, le=10**9)


class ProjectOut(Read):
    id: str
    organization_id: str
    name: str
    domain: str
    objective: str
    description: str
    is_demo: bool
    monthly_cpu_seconds: int | None
    approval_cpu_seconds: int
    created_at: datetime
    updated_at: datetime
    role: str = ""
    capabilities: list[str] = []


class ProjectCard(BaseModel):
    id: str
    name: str
    domain: str
    is_demo: bool
    role: str
    updated_at: datetime
    paper_title: str
    paper_state: str | None
    methodology_version: int | None
    methodology_approved: bool
    experiments: int
    active_experiments: int
    outcome: str | None
    next_step: str


class StepOut(BaseModel):
    key: str
    label: str
    state: Literal["done", "current", "todo", "problem"]
    detail: str
    link: str


class OverviewOut(BaseModel):
    project: ProjectOut
    steps: list[StepOut]
    paper: J | None
    dataset: J | None
    repository: J | None
    latest_experiment: J | None
    latest_verification: J | None
    counts: dict[str, int]
    workflow: list[J] = []
    board: J = {}


class DashboardOut(BaseModel):
    projects: list[ProjectCard]
    active_experiments: list[J]
    outcomes: dict[str, int]
    activity: list[J]
    workers: list[J]
    counts: dict[str, int]


class CommentIn(Write):
    subject_type: Literal["project", "methodology", "experiment", "verification"]
    subject_id: str = Field(max_length=64)
    body: str = Field(min_length=1, max_length=4000)


class CommentOut(BaseModel):
    id: str
    subject_type: str
    subject_id: str
    body: str
    author: str
    author_id: str
    created_at: datetime


class ReviewIn(Write):
    reviewer_id: str
    subject_type: Literal["methodology", "experiment"]
    subject_id: str


class ReviewDecisionIn(Write):
    decision: Literal["APPROVED", "CHANGES_REQUESTED"]
    feedback: str = Field(default="", max_length=4000)


class ReviewOut(BaseModel):
    id: str
    reviewer_id: str
    reviewer: str
    subject_type: str
    subject_id: str
    decision: str
    feedback: str
    created_at: datetime
    decided_at: datetime | None


class AuditEventOut(Read):
    id: str
    sequence: int
    created_at: datetime
    actor_name: str
    action: str
    subject_type: str
    subject_id: str
    summary: str
    data: J
    trace_id: str
    digest: str


class ChainOut(BaseModel):
    intact: bool
    events: int
    broken_at: int | None


# Papers
class ReferenceIn(Write):
    reference: str = Field(min_length=3, max_length=2000)


class EvidenceOut(Read):
    id: str
    page: int | None
    location: str
    quote: str
    method: str
    verified: bool
    section_id: str | None


class SectionOut(Read):
    id: str
    position: int
    kind: str
    title: str
    page_start: int
    page_end: int
    text: str
    rows: list[Any]


class ClaimOut(Read):
    id: str
    kind: str
    text: str
    evidence: EvidenceOut | None


class TransitionOut(Read):
    from_state: str
    to_state: str
    reason: str
    actor: str
    created_at: datetime


class PaperOut(Read):
    id: str
    state: str
    source_type: str
    source_ref: str
    title: str
    authors: list[Any]
    year: int | None
    venue: str
    abstract: str
    doi: str
    arxiv_id: str
    version_label: str
    open_access: str
    license: str
    file_digest: str
    file_size: int
    page_count: int
    is_synthetic: bool
    warnings: list[Any]
    error: str
    extractor_version: str
    created_at: datetime


class PaperDetail(PaperOut):
    sections: list[SectionOut]
    claims: list[ClaimOut]
    history: list[TransitionOut]


# Methodology
class FieldOut(Read):
    id: str
    group: str
    key: str
    label: str
    value: Any
    paper_value: Any
    state: str
    explanation: str
    alternatives: list[Any]
    evidence: EvidenceOut | None
    kind: str = "text"
    affects_run: bool = False


class ResultOut(Read):
    id: str
    metric: str
    value: float
    reported_text: str
    spread: float | None
    spread_kind: str
    model: str
    dataset: str
    split: str
    is_primary: bool
    state: str
    ambiguity: str
    evidence: EvidenceOut | None


class MethodologyOut(BaseModel):
    id: str
    version: int
    parent_id: str | None
    note: str
    created_at: datetime
    approved_at: datetime | None
    is_latest: bool
    fields: list[FieldOut]
    results: list[ResultOut]
    audit: J | None


class MethodologyVersionOut(BaseModel):
    id: str
    version: int
    note: str
    created_at: datetime
    approved_at: datetime | None
    author: str


class FieldChange(Write):
    key: str = Field(max_length=80, pattern=r"^[A-Za-z][\w.]*$")
    value: Any = None
    explanation: str = Field(default="", max_length=2000)


class RunsIn(Write):
    """Targets of a protocol that is still being written."""

    metrics: list[MetricTarget] = Field(min_length=1, max_length=50)


class ResultIn(Write):
    id: str | None = None
    metric: str = Field(max_length=40)
    value: float = Field(allow_inf_nan=False)
    spread: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    spread_kind: str = Field(default="", max_length=40)
    model: str = Field(default="", max_length=200)
    dataset: str = Field(default="", max_length=200)
    split: str = Field(default="", max_length=30)
    is_primary: bool = False


class MethodologyRevision(Write):
    base_id: str
    changes: list[FieldChange] = Field(default=[], max_length=100)
    results: list[ResultIn] | None = Field(default=None, max_length=1000)
    # The results to reproduce, by their ids. Everything else about the results stays as it is.
    targets: list[str] | None = Field(default=None, max_length=50)
    note: str = Field(default="", max_length=2000)


class MetricOut(BaseModel):
    key: str
    name: str
    definition: str
    formula: str
    direction: str
    unit: str
    aggregation: str
    task: str
    needs: str
    lower: float | None
    upper: float | None
    computable: bool
    implementation: str


# Artifacts
class DatasetReferenceIn(Write):
    provider: Literal["huggingface", "kaggle", "url"]
    reference: str = Field(min_length=3, max_length=2000)
    file: str = Field(default="", max_length=400)
    target: str = Field(default="", max_length=200)
    license: str = Field(default="", max_length=160)


class TargetIn(Write):
    target: str = Field(min_length=1, max_length=200)


class DatasetVersionOut(BaseModel):
    id: str
    dataset_id: str
    name: str
    provider: str
    source_url: str
    license: str
    license_note: dict[str, str]
    attribution: str
    is_synthetic: bool
    version: int
    label: str
    filename: str
    digest: str
    size: int
    rows: int
    columns: int
    target: str
    created_at: datetime
    compatible: bool | None
    compatibility: str
    profile: J
    analysis: J


class LibraryItem(BaseModel):
    id: str
    project_id: str
    project_name: str
    name: str
    provider: str
    license: str
    license_state: str
    detail: str
    revision: str
    digest: str
    size: int
    warnings: int
    created_at: datetime


class RepositoryIn(Write):
    url: str = Field(min_length=5, max_length=500)


class AdoptIn(Write):
    keys: list[str] = Field(min_length=1, max_length=50)


class SnapshotOut(BaseModel):
    id: str
    repository_id: str
    name: str
    provider: str
    url: str
    license: str
    license_note: dict[str, str]
    default_branch: str
    commit_sha: str
    requested_ref: str
    archive_digest: str
    size: int
    file_count: int
    created_at: datetime
    metadata: J
    inspection: J
    comparison: J


class FileOut(BaseModel):
    path: str
    text: str


# Experiments
class DraftIn(Write):
    dataset_version_id: str


class DraftOut(BaseModel):
    config: J
    origins: dict[str, J]
    gaps: list[str]
    estimate: J
    models: dict[str, dict[str, J]]


class ExperimentIn(Write):
    name: str = Field(default="", max_length=160)
    config: J
    limits: J = {}
    dataset_version_id: str
    snapshot_id: str | None = None
    parent_id: str | None = None
    change_note: str = Field(default="", max_length=2000)
    idempotency_key: str | None = Field(default=None, max_length=80)
    priority: int = Field(default=0, ge=-10, le=10)


class ApproveIn(Write):
    protocol_id: str
    accept_cost: bool = False


class EvaluationOut(Read):
    metric: str
    value: float | None
    n: int
    source: str
    implementation: str
    reported_value: float | None
    agrees: bool | None
    note: str


class ArtifactOut(Read):
    id: str
    name: str
    kind: str
    digest: str
    size: int


class RunOut(Read):
    id: str
    position: int
    seed: int
    state: str
    attempt: int
    exit_code: int | None
    failure: str
    started_at: datetime | None
    finished_at: datetime | None
    usage: J
    details: J
    metrics: list[EvaluationOut]
    artifacts: list[ArtifactOut]


class EnvironmentOut(Read):
    isolation: str
    image: str
    image_digest: str
    python_version: str
    packages: J
    hardware: J
    restrictions: J


class ExperimentCard(BaseModel):
    id: str
    project_id: str
    project_name: str
    number: int
    name: str
    state: str
    state_reason: str
    parent_id: str | None
    change_note: str
    model: str
    framework: str
    runs_total: int
    runs_completed: int
    primary_metric: str | None
    primary_label: str
    primary_is_fraction: bool
    primary_value: float | None
    outcome: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ExperimentOut(Read):
    id: str
    project_id: str
    number: int
    name: str
    parent_id: str | None
    change_note: str
    state: str
    state_reason: str
    methodology_id: str
    dataset_version_id: str
    snapshot_id: str | None
    protocol_id: str | None
    config: J
    config_digest: str
    plan: J
    preflight: list[Any]
    estimate: J
    limits: J
    cancel_requested: bool
    created_at: datetime
    approved_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    environment: EnvironmentOut | None
    runs: list[RunOut]
    history: list[TransitionOut] = []
    queue_position: int | None = None
    outcome: str | None = None


class LogOut(BaseModel):
    stdout: str
    stderr: str
    state: str


class CurvePoint(BaseModel):
    seed: int
    step: int
    name: str
    value: float


class CompareIn(Write):
    experiment_ids: list[str] = Field(min_length=2, max_length=6)


class ProtocolIn(Write):
    definition: J
    note: str = Field(default="", max_length=2000)
    parent_id: str | None = None
    lock: bool = False


class ProtocolOut(Read):
    id: str
    version: int
    parent_id: str | None
    revision_note: str
    results_seen: bool
    definition: J
    digest: str
    created_at: datetime
    locked_at: datetime | None


# Verification
class CriterionOut(Read):
    key: str
    label: str
    category: str
    level: str
    state: str
    explanation: str
    expected: str
    observed: str


class VerificationOut(Read):
    id: str
    experiment_id: str
    experiment_number: int = 0
    protocol_id: str
    protocol_digest: str
    engine_version: str
    outcome: str
    rationale: str
    comparisons: list[Any]
    limitations: list[Any]
    deviations: list[Any]
    audit_verdict: str
    audit_findings: list[Any]
    audited_at: datetime | None
    created_at: datetime
    criteria: list[CriterionOut]
    lineage: list[J] = []


class ReportOut(BaseModel):
    id: str
    version: int
    verification_id: str
    experiment_number: int
    outcome: str
    lineage_complete: bool
    html_digest: str
    pdf_digest: str
    created_at: datetime
    project_id: str
    project_name: str


class ReportIn(Write):
    verification_id: str


class GraphOut(BaseModel):
    nodes: list[J]
    edges: list[J]
    issues: list[J]


class AgentRunOut(Read):
    id: str
    project_id: str
    agent: str
    agent_version: str
    subject_id: str
    trace_id: str
    state: str
    mode: str
    attempts: int
    input: J
    output: J
    error: str
    duration_ms: int
    created_at: datetime


class NotificationOut(Read):
    id: str
    title: str
    body: str
    link: str
    level: str
    created_at: datetime
    read_at: datetime | None


class UsageOut(BaseModel):
    quotas: J
    by_project: list[J]
    llm: list[J]
    recent: list[J]
    storage_bytes: int


class BenchmarkOut(Read):
    id: str
    benchmark: str
    benchmark_version: str
    split: str
    subject: str
    subject_version: str
    examples: int
    results: J
    errors: list[Any]
    limitations: list[Any]
    created_at: datetime


class LabOut(BaseModel):
    benchmarks: list[BenchmarkOut]
    agents: list[J]
    llm: J


class SystemOut(BaseModel):
    version: str
    environment: str
    workers: list[J]
    queue: dict[str, int]
    providers: J
    llm_configured: bool
    sandbox: str
    limits: dict[str, int]
