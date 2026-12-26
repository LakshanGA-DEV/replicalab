"""The eight agents. Each has one job, its own contract and its own tools."""

from __future__ import annotations

from typing import Any

from replicalab.agents.runtime import Agent, Contract, Tools

J = dict[str, Any]


class PaperTask(Contract):
    paper_id: str


class ResearchSpecification(Contract):
    methodology_id: str
    fields_found: int
    fields_missing: int
    fields_unclear: int
    published_results: int
    claims: int
    warnings: list[str]


def _analyse(task: PaperTask, tools: Tools) -> ResearchSpecification:
    return ResearchSpecification.model_validate(tools("extract_paper", task.paper_id))


class MethodologyTask(Contract):
    methodology_id: str


class MethodologyAudit(Contract):
    issues: list[dict[str, str]]
    quotes_checked: int
    quotes_missing: int
    ready_to_plan: bool


def _audit_methodology(task: MethodologyTask, tools: Tools) -> MethodologyAudit:
    m = tools("read_methodology", task.methodology_id)
    issues: list[dict[str, str]] = []

    def issue(level: str, field: str, detail: str) -> None:
        issues.append({"level": level, "field": field, "detail": detail})

    f = m["fields"]
    value = lambda k: (f.get(k) or {}).get("value")
    parts = [value(k) for k in ("train_fraction", "validation_fraction", "test_fraction")]
    total = sum(p for p in parts if p)
    if parts[0] and parts[2] and abs(total - 1) > 0.011:
        issue("error", "test_fraction", f"The split shares add up to {total:.0%}, not 100%.")
    if value("cross_validation") and value("test_fraction"):
        issue("warning", "cross_validation",
              "The paper mentions both cross-validation and a held-out test set. Check which one "
              "the reported numbers come from.")  # fmt: skip
    for key, x in f.items():
        if x["state"] in {"CONFLICTING", "AMBIGUOUS"}:
            issue(
                "error" if x["affects_run"] else "warning", key, f"{x['label']}: {x['explanation']}"
            )
        elif x["state"] == "INFERRED":
            issue("info", key, f"Inferred, not stated: {x['explanation']}")
        elif x["state"] == "MISSING" and x["affects_run"]:
            issue("warning", key, f"{x['label']} is missing and affects the experiment.")
    by_metric: dict[str, set[float]] = {}
    remarked: set[tuple[str, str]] = set()
    for r in m["results"]:
        spec = tools("metric_range", r["metric"])
        if (spec and not (spec[0] is None or r["value"] >= spec[0])) or (
            spec and not (spec[1] is None or r["value"] <= spec[1])
        ):  # fmt: skip
            issue("error", r["metric"], f"{r['value']} is outside the possible range.")
        # One remark for a metric, not one for each of its many rows.
        if r["ambiguity"] and (r["metric"], r["ambiguity"]) not in remarked:
            remarked.add((r["metric"], r["ambiguity"]))
            issue("warning", r["metric"], r["ambiguity"])
        if r["is_primary"]:
            by_metric.setdefault(r["metric"], set()).add(r["value"])
    for metric, values in by_metric.items():
        if len(values) > 1:
            issue("warning", metric, f"Several main values are reported: {sorted(values)}.")
    if m["results"] and not by_metric:
        issue(
            "warning",
            "results",
            "Choose the published results that the experiment should reproduce.",
        )
    if not m["results"]:
        issue("error", "results", "Without a published value there is nothing to verify against.")
    quotes = m["quotes"]
    missing = [q for q in quotes if not q["found"]]
    for q in missing:
        issue("error", q["key"], "The stored quote does not occur in the paper text.")
    return MethodologyAudit(
        issues=issues, quotes_checked=len(quotes), quotes_missing=len(missing),
        ready_to_plan=not any(i["level"] == "error" for i in issues),
    )  # fmt: skip


class SnapshotTask(Contract):
    snapshot_id: str


class RepositoryReport(Contract):
    files: int
    entrypoints: list[str]
    models: list[str]
    matches: int
    mismatches: int
    missing_components: list[str]
    leaks: int


def _inspect_repository(task: SnapshotTask, tools: Tools) -> RepositoryReport:
    return RepositoryReport.model_validate(tools("inspect_snapshot", task.snapshot_id))


class DatasetTask(Contract):
    dataset_version_id: str


class DatasetReport(Contract):
    rows: int
    columns: int
    target: str
    warnings: list[str]
    compatible: bool | None
    compatibility: str


def _analyse_dataset(task: DatasetTask, tools: Tools) -> DatasetReport:
    return DatasetReport.model_validate(tools("read_dataset", task.dataset_version_id))


class PlanTask(Contract):
    methodology_id: str
    dataset_version_id: str
    snapshot_id: str | None = None


class ExperimentDraft(Contract):
    config: J
    origins: dict[str, J]
    gaps: list[str]
    estimate: J


def _plan(task: PlanTask, tools: Tools) -> ExperimentDraft:
    return ExperimentDraft.model_validate(
        tools("draft_experiment", task.methodology_id, task.dataset_version_id)
    )


class ExecutionTask(Contract):
    experiment_id: str


class ExecutionReport(Contract):
    state: str
    runs_completed: int
    runs_failed: int
    reason: str


def _execute(task: ExecutionTask, tools: Tools) -> ExecutionReport:
    return ExecutionReport.model_validate(tools("run_approved_experiment", task.experiment_id))


class VerificationTask(Contract):
    experiment_id: str


class VerificationAnalysis(Contract):
    verification_id: str
    outcome: str
    metrics_within: int
    metrics_outside: int
    metrics_open: int
    deviations: int


def _verify(task: VerificationTask, tools: Tools) -> VerificationAnalysis:
    return VerificationAnalysis.model_validate(tools("compute_verification", task.experiment_id))


class AuditTask(Contract):
    verification_id: str


class AuditConclusion(Contract):
    verdict: str
    problems: int
    findings: list[dict[str, str]]


def _audit(task: AuditTask, tools: Tools) -> AuditConclusion:
    return AuditConclusion.model_validate(tools("audit_from_stored_files", task.verification_id))


RESEARCH_ANALYST = Agent(
    "research_analyst", "Research Analyst",
    "Reads the paper and writes a structured specification with evidence for every value.",
    "1.2.0", PaperTask, ResearchSpecification, frozenset({"extract_paper"}), _analyse,
    ("The PDF cannot be read.", "The source is unavailable."), max_attempts=2,
)  # fmt: skip
METHODOLOGY_AUDITOR = Agent(
    "methodology_auditor", "Methodology Auditor",
    "Checks the specification for contradictions, gaps and quotes that are not in the paper.",
    "1.1.0", MethodologyTask, MethodologyAudit, frozenset({"read_methodology", "metric_range"}),
    _audit_methodology, ("The methodology does not exist.",),
)  # fmt: skip
REPOSITORY_INSPECTOR = Agent(
    "repository_inspector", "Repository Inspector",
    "Reads source code without running it and compares it with the specification.",
    "1.0.0", SnapshotTask, RepositoryReport, frozenset({"inspect_snapshot"}), _inspect_repository,
    ("The archive is unsafe or damaged.",),
)  # fmt: skip
DATASET_ANALYST = Agent(
    "dataset_analyst", "Dataset Analyst",
    "Profiles the data, looks for leakage and checks that it fits the paper.",
    "1.1.0", DatasetTask, DatasetReport, frozenset({"read_dataset"}), _analyse_dataset,
    ("The table cannot be read.",),
)  # fmt: skip
EXPERIMENT_PLANNER = Agent(
    "experiment_planner", "Experiment Planner",
    "Turns the specification into a runnable configuration. It cannot approve or start it.",
    "1.2.0", PlanTask, ExperimentDraft, frozenset({"draft_experiment"}), _plan,
    ("The configuration is not valid.",),
)  # fmt: skip
EXECUTION_CONTROLLER = Agent(
    "execution_controller", "Execution Controller",
    "Runs experiments a person approved, through the sandbox service only.",
    "1.0.0", ExecutionTask, ExecutionReport, frozenset({"run_approved_experiment"}), _execute,
    ("The experiment is not approved.", "The sandbox is unavailable."), budget_seconds=86_400,
)  # fmt: skip
VERIFICATION_ANALYST = Agent(
    "verification_analyst", "Verification Analyst",
    "Compares published and reproduced metrics under the locked protocol.",
    "1.2.0", VerificationTask, VerificationAnalysis, frozenset({"compute_verification"}), _verify,
    ("The experiment has not finished.", "The protocol is not locked."),
)  # fmt: skip
INDEPENDENT_AUDITOR = Agent(
    "independent_auditor", "Independent Auditor",
    "Recomputes everything from stored files with other code and challenges weak conclusions.",
    "1.2.0", AuditTask, AuditConclusion, frozenset({"audit_from_stored_files"}), _audit,
    ("Stored files are missing.",),
)  # fmt: skip
TEAM: list[Agent[Any, Any]] = [
    RESEARCH_ANALYST, METHODOLOGY_AUDITOR, REPOSITORY_INSPECTOR, DATASET_ANALYST,
    EXPERIMENT_PLANNER, EXECUTION_CONTROLLER, VERIFICATION_ANALYST, INDEPENDENT_AUDITOR,
]  # fmt: skip
