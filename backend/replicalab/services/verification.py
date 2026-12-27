"""Gathers stored evidence, runs the engine and the auditor, and keeps both results."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from replicalab.agents import runtime, team
from replicalab.artifacts import repository as rp
from replicalab.artifacts.datasets import ANALYZER
from replicalab.core.enums import TERMINAL_EXPERIMENT_STATES, ExperimentState, Outcome
from replicalab.core.errors import Conflict, Invalid, NotFound
from replicalab.core.storage import Storage
from replicalab.db.models import (
    DatasetVersion,
    Experiment,
    Methodology,
    Paper,
    Project,
    Protocol,
    RepositorySnapshot,
    VerificationCriterion,
    VerificationResult,
    utcnow,
)
from replicalab.planning.config import ProtocolDefinition
from replicalab.services import audit, notify, papers
from replicalab.verification import auditor, engine, stats
from replicalab.verification.metrics import METRICS, describe


def gather(db: Session, exp: Experiment) -> engine.Evidence:
    storage = Storage()
    protocol = db.get(Protocol, exp.protocol_id) if exp.protocol_id else None
    if protocol is None:
        raise Conflict("The experiment has no protocol.", code="no_protocol")
    m, v = db.get(Methodology, exp.methodology_id), db.get(DatasetVersion, exp.dataset_version_id)
    snapshot = db.get(RepositorySnapshot, exp.snapshot_id) if exp.snapshot_id else None
    project = db.get(Project, exp.project_id)
    assert m is not None and v is not None and project is not None
    runs = []
    for r in exp.runs:
        runs.append(
            engine.RunEvidence(
                seed=r.seed, state=r.state, started_at=r.started_at, failure=r.failure,
                metrics={x.metric: {"value": x.value, "note": x.note, "source": x.source,
                                    "agrees": x.agrees, "n": x.n} for x in r.metrics},
                has_predictions=any(a.kind == "predictions" for a in r.artifacts),
                artifacts_intact=all(storage.verify(a.digest) for a in r.artifacts),
                split_overlap=r.details.get("split_overlap"),
            )
        )  # fmt: skip
    dropped = len(exp.config["drop_columns"])
    return engine.Evidence(
        experiment_state=exp.state, state_reason=exp.state_reason,
        protocol=ProtocolDefinition.model_validate(protocol.definition),
        protocol_intact=audit.digest_of(protocol.definition) == protocol.digest,
        protocol_locked_at=protocol.locked_at,
        protocol_revised_after_results=protocol.results_seen, runs=runs,
        fields=papers.fields_of(m), published=papers.published_of(m), config=exp.config,
        dataset={
            "rows": v.rows, "features": v.columns - 1 - dropped, "intact": storage.verify(v.digest),
            "has_categorical": any(c["kind"] != "numeric" for c in v.profile["columns"]
                                   if c["name"] != v.target),
        },
        comparison=rp.compare(snapshot.inspection, papers.fields_of(m)) if snapshot else None,
        deviations=exp.plan.get("deviations", []), synthetic=project.is_demo,
    )  # fmt: skip


def compute(db: Session, experiment_id: str) -> dict[str, Any]:
    exp = db.get(Experiment, experiment_id)
    if exp is None:
        raise NotFound("Experiment not found.")
    if exp.state not in TERMINAL_EXPERIMENT_STATES | {ExperimentState.BLOCKED}:
        raise Conflict("The experiment has not finished yet.", code="not_finished")
    verdict = engine.verify(gather(db, exp))
    protocol = db.get(Protocol, exp.protocol_id)
    assert protocol is not None
    row = VerificationResult(
        project_id=exp.project_id, experiment_id=exp.id, protocol_id=protocol.id,
        protocol_digest=protocol.digest, engine_version=engine.ENGINE_VERSION,
        outcome=verdict.outcome, rationale=verdict.rationale, comparisons=verdict.comparisons,
        limitations=verdict.limitations, deviations=verdict.deviations,
    )  # fmt: skip
    db.add(row)
    db.flush()
    for i, c in enumerate(verdict.criteria):
        db.add(VerificationCriterion(verification_id=row.id, position=i, **vars(c)))
    db.flush()
    audit.record(db, exp.project_id, "verification.decided",
                 f"Experiment #{exp.number}: {verdict.outcome.replace('_', ' ').lower()}.",
                 subject=("verification", row.id),
                 data={"outcome": verdict.outcome, "protocol_sha256": protocol.digest,
                       "engine": engine.ENGINE_VERSION})  # fmt: skip
    states = [c["state"] for c in verdict.comparisons]
    return {
        "verification_id": row.id, "outcome": row.outcome,
        "metrics_within": states.count("PASSED"), "metrics_outside": states.count("FAILED"),
        "metrics_open": states.count("NOT_EVALUABLE"), "deviations": len(verdict.deviations),
    }  # fmt: skip


def quote_checks(db: Session, m: Methodology) -> list[dict[str, Any]]:
    """Does every stored quote still occur in the stored text of the paper?"""
    paper = db.get(Paper, m.paper_id) if m.paper_id else None
    if paper is None:
        return []
    squash = lambda t: "".join(t.split()).lower()
    texts = {s.id: squash(s.text) + "".join(squash(" | ".join(c for c in r if c)) + "\n" for r in s.rows)
             for s in paper.sections}  # fmt: skip
    everything = "\n".join(texts.values())
    out = []
    for key, e in [(f.key, f.evidence) for f in m.fields] + [
        (r.metric, r.evidence) for r in m.results
    ]:
        if e is None or e.method != "extracted":
            continue
        # Long quotes are stored shortened, so compare what was kept.
        wanted = squash(e.quote)
        out.append({"key": key, "found": wanted in texts.get(e.section_id or "", "")
                    or wanted in everything})  # fmt: skip
    return out


def run_audit(db: Session, verification_id: str) -> dict[str, Any]:
    v = db.get(VerificationResult, verification_id)
    if v is None:
        raise NotFound("Verification not found.")
    exp = db.get(Experiment, v.experiment_id)
    protocol, storage = db.get(Protocol, v.protocol_id), Storage()
    assert exp is not None and protocol is not None
    m = db.get(Methodology, exp.methodology_id)
    assert m is not None
    runs = []
    for r in exp.runs:
        a = next((a for a in r.artifacts if a.kind == "predictions"), None)
        ok = a is not None and storage.verify(a.digest)
        runs.append({"seed": r.seed, "state": r.state, "classes": r.details.get("classes"),
                     "predictions": storage.read(a.digest) if a and ok else None,
                     "metrics": {x.metric: {"value": x.value} for x in r.metrics}})  # fmt: skip
    first = min((r.started_at for r in exp.runs if r.started_at), default=None)
    report = auditor.audit(
        auditor.AuditInput(
            outcome=v.outcome, protocol=protocol.definition, protocol_digest_stored=v.protocol_digest,
            protocol_digest_actual=audit.digest_of(protocol.definition),
            protocol_locked_before_runs=bool(protocol.locked_at)
            and (first is None or (protocol.locked_at is not None and protocol.locked_at <= first)),
            config_digest_matches=audit.digest_of(exp.config) == exp.config_digest,
            chain_intact=audit.verify_chain(db, v.project_id)["intact"], runs=runs,
            positive_label=exp.config["positive_label"], comparisons=v.comparisons,
            criteria=[{"key": c.key, "state": c.state} for c in v.criteria],
            limitations=v.limitations, published=papers.published_of(m),
            evidence_checks=quote_checks(db, m), task=exp.config["task"],
        )
    )  # fmt: skip
    v.audit_verdict, v.audit_findings, v.audited_at = report.verdict, report.findings, utcnow()
    audit.record(db, v.project_id, "verification.audited",
                 f"The independent audit {report.verdict.lower()} the result of experiment "
                 f"#{exp.number}.", subject=("verification", v.id),
                 data={"verdict": report.verdict, "recomputed": report.recomputed})  # fmt: skip
    return {"verdict": report.verdict, "findings": report.findings,
            "problems": sum(f["level"] == "problem" for f in report.findings)}  # fmt: skip


def verify_and_audit(db: Session, experiment_id: str) -> VerificationResult:
    exp = db.get(Experiment, experiment_id)
    if exp is None:
        raise NotFound("Experiment not found.")
    analysis = runtime.execute(
        db, team.VERIFICATION_ANALYST, team.VerificationTask(experiment_id=exp.id),
        project_id=exp.project_id, subject_id=exp.id,
        tools={"compute_verification": lambda i: compute(db, i)},
    )  # fmt: skip
    runtime.execute(
        db, team.INDEPENDENT_AUDITOR, team.AuditTask(verification_id=analysis.verification_id),
        project_id=exp.project_id, subject_id=analysis.verification_id,
        tools={"audit_from_stored_files": lambda i: run_audit(db, i)},
    )  # fmt: skip
    v = db.get(VerificationResult, analysis.verification_id)
    assert v is not None
    notify.notify_project(
        db, exp.project_id, f"Verification: {v.outcome.replace('_', ' ').lower()}",
        body=v.rationale, link=f"/app/projects/{exp.project_id}/verification",
        level="success" if v.outcome == Outcome.REPRODUCED else "info",
    )  # fmt: skip
    return v


def audit_methodology(db: Session, m: Methodology) -> team.MethodologyAudit:
    def read(_: str) -> dict[str, Any]:
        return {"fields": papers.fields_of(m), "results": papers.published_of(m),
                "quotes": quote_checks(db, m)}  # fmt: skip

    def bounds(metric: str) -> tuple[float | None, float | None] | None:
        spec = describe(metric) or describe(f"{metric}_macro")
        return (spec.lower, spec.upper) if spec else None

    return runtime.execute(
        db, team.METHODOLOGY_AUDITOR, team.MethodologyTask(methodology_id=m.id),
        project_id=m.project_id, subject_id=m.id,
        tools={"read_methodology": read, "metric_range": bounds},
    )  # fmt: skip


# --- Lineage and manifest -----------------------------------------------------------------


def lineage(db: Session, v: VerificationResult) -> list[dict[str, Any]]:
    """The chain from paper to decision. A missing link is listed, never skipped."""
    exp = db.get(Experiment, v.experiment_id)
    assert exp is not None
    m = db.get(Methodology, exp.methodology_id)
    data = db.get(DatasetVersion, exp.dataset_version_id)
    protocol = db.get(Protocol, v.protocol_id)
    paper = db.get(Paper, m.paper_id) if m and m.paper_id else None
    snapshot = db.get(RepositorySnapshot, exp.snapshot_id) if exp.snapshot_id else None
    env = exp.environment
    done = [r for r in exp.runs if r.state == "COMPLETED"]
    quoted = sum(1 for f in m.fields if f.evidence_id) if m else 0
    links: list[dict[str, Any]] = []

    def link(step: str, ok: bool, detail: str, digest: str = "", optional: bool = False) -> None:
        links.append({"step": step, "present": ok, "detail": detail, "digest": digest,
                      "optional": optional})  # fmt: skip

    link("Research paper", paper is not None,
         f"{paper.title or 'Untitled'} ({paper.doi or paper.arxiv_id or paper.source_type})"
         if paper else "The methodology was entered by hand.", paper.file_digest if paper else "")  # fmt: skip
    link("Evidence", quoted > 0, f"{quoted} values carry a quote from the paper.")
    link("Methodology", m is not None, f"Version {m.version}" if m else "Missing")
    link("Repository", snapshot is not None,
         (snapshot.commit_sha or "uploaded archive") if snapshot
         else "None. The experiment was reconstructed from the paper.",
         snapshot.archive_digest if snapshot else "", optional=True)  # fmt: skip
    link("Dataset", data is not None, f"{data.dataset.name}, version {data.version}"
         if data else "Missing", data.digest if data else "")  # fmt: skip
    link("Configuration", True, f"Experiment #{exp.number}", exp.config_digest)
    link("Protocol", bool(protocol and protocol.locked_at),
         f"Version {protocol.version}, locked {protocol.locked_at:%Y-%m-%d %H:%M} UTC"
         if protocol and protocol.locked_at else "Not locked", protocol.digest if protocol else "")  # fmt: skip
    link("Environment", bool(env and env.packages),
         f"{env.image or 'process sandbox'}, Python {env.python_version}" if env and env.packages
         else "No environment was recorded.", env.image_digest if env else "")  # fmt: skip
    link("Execution", bool(done), f"{len(done)} of {len(exp.runs)} runs completed")
    link("Metrics", any(r.metrics for r in done),
         f"{sum(len(r.metrics) for r in done)} values stored")  # fmt: skip
    link("Verification", True, v.outcome.replace("_", " ").lower())
    link("Independent audit", bool(v.audit_verdict), v.audit_verdict.lower() or "Not audited yet")
    return links


def build_manifest(db: Session, v: VerificationResult) -> dict[str, Any]:
    exp = db.get(Experiment, v.experiment_id)
    assert exp is not None
    m = db.get(Methodology, exp.methodology_id)
    data = db.get(DatasetVersion, exp.dataset_version_id)
    protocol = db.get(Protocol, v.protocol_id)
    assert m is not None and data is not None and protocol is not None
    paper = db.get(Paper, m.paper_id) if m.paper_id else None
    snap = db.get(RepositorySnapshot, exp.snapshot_id) if exp.snapshot_id else None
    env = exp.environment
    when = lambda t: t.isoformat() if t else None
    return {
        "schema": "replicalab.manifest/1",
        "paper": {
            "title": paper.title, "doi": paper.doi or None, "arxiv_id": paper.arxiv_id or None,
            "version": paper.version_label or None, "sha256": paper.file_digest,
            "synthetic": paper.is_synthetic, "extractor": paper.extractor_version,
        } if paper else None,
        "methodology": {"id": m.id, "version": m.version, "approved_at": when(m.approved_at)},
        "repository": {
            "url": snap.repository.url or None, "commit": snap.commit_sha or None,
            "archive_sha256": snap.archive_digest, "license": snap.repository.license or None,
        } if snap else None,
        "dataset": {
            "name": data.dataset.name, "version": data.version, "label": data.label or None,
            "source": data.dataset.source_url or None, "license": data.dataset.license or None,
            "attribution": data.dataset.attribution or None, "sha256": data.digest,
            "rows": data.rows, "columns": data.columns, "target": data.target,
            "synthetic": data.dataset.is_synthetic, "analyzer": ANALYZER,
        },
        "experiment": {
            "id": exp.id, "number": exp.number, "parent": exp.parent_id,
            "config": exp.config, "config_sha256": exp.config_digest, "limits": exp.limits,
            "seeds": exp.config["seeds"], "approved_at": when(exp.approved_at),
            "started_at": when(exp.started_at), "finished_at": when(exp.finished_at),
            "state": exp.state,
        },
        "environment": {
            "isolation": env.isolation, "image": env.image or None,
            "image_digest": env.image_digest or None, "python": env.python_version or None,
            "packages": env.packages, "hardware": env.hardware, "restrictions": env.restrictions,
        } if env else None,
        "protocol": {"id": protocol.id, "version": protocol.version, "sha256": protocol.digest,
                     "locked_at": when(protocol.locked_at), "definition": protocol.definition},
        "runs": [
            {"id": r.id, "seed": r.seed, "state": r.state, "attempt": r.attempt,
             "exit_code": r.exit_code, "failure": r.failure or None,
             "started_at": when(r.started_at), "finished_at": when(r.finished_at),
             "usage": r.usage,
             "metrics": {x.metric: {"value": x.value, "source": x.source,
                                    "implementation": x.implementation} for x in r.metrics},
             "artifacts": [{"name": a.name, "sha256": a.digest, "bytes": a.size}
                           for a in r.artifacts]}
            for r in exp.runs
        ],
        "deviations": v.deviations,
        "verification": {
            "id": v.id, "outcome": v.outcome, "engine": v.engine_version, "audit": v.audit_verdict,
            "decided_at": when(v.created_at), "limitations": v.limitations,
        },
    }  # fmt: skip


# --- Comparing experiments -----------------------------------------------------------------


def _same_test_rows(a: Experiment, b: Experiment) -> bool:
    """True when equal seeds give both experiments the same test rows, so runs form pairs.

    The authors' code makes its own split. The split in our configuration says nothing about it.
    """
    x, y = a.config, b.config
    if "repository" in {x["framework"], y["framework"]}:
        same = ("framework", "entrypoint", "arguments")
        return a.snapshot_id == b.snapshot_id and all(x[k] == y[k] for k in same)
    drops = [
        c["preprocessing"]["missing"] == "drop" and sorted(c.get("drop_columns") or [])
        for c in (x, y)
    ]
    return x["split"] == y["split"] and x["target"] == y["target"] and drops[0] == drops[1]


def compare_experiments(db: Session, project_id: str, ids: list[str]) -> dict[str, Any]:
    exps = [e for i in ids if (e := db.get(Experiment, i)) and e.project_id == project_id]
    if len(exps) != len(ids):
        raise NotFound("Experiment not found.")
    if not 2 <= len(exps) <= 6 or len({e.id for e in exps}) != len(exps):
        raise Invalid("Choose two to six different experiments.")
    if any(e.state != "COMPLETED" for e in exps):
        raise Conflict("Only completed experiments can be compared.", code="not_finished")

    def values(e: Experiment) -> dict[str, dict[int, float]]:
        out: dict[str, dict[int, float]] = {}
        for r in e.runs:
            if r.state == "COMPLETED":
                for x in r.metrics:
                    if x.value is not None:
                        out.setdefault(x.metric, {})[r.seed] = x.value
        return out

    from replicalab.planning.planner import flatten

    table = {e.id: values(e) for e in exps}
    shared = set.intersection(*(set(t) for t in table.values()))
    base, notes = exps[0], []
    same_data = len({e.dataset_version_id for e in exps}) == 1
    if not same_data:
        notes.append(
            "The experiments use different data, so their scores are shown but not tested."
        )
    if len({e.config["framework"] == "repository" for e in exps}) > 1:
        notes.append(
            "One of the experiments runs the authors' code, which splits the data itself. Its runs "
            "are compared as independent samples."
        )
    metrics_ = []
    for key in [k for k in METRICS if k in shared]:
        entry: dict[str, Any] = {"metric": key, "label": METRICS[key].name,
                                 "direction": METRICS[key].direction,
                                 "is_fraction": METRICS[key].is_fraction, "experiments": []}  # fmt: skip
        for e in exps:
            by_seed = table[e.id][key]
            test = None
            if e is not base and same_data:
                common = sorted(set(by_seed) & set(table[base.id][key]))
                paired = _same_test_rows(base, e) and (
                    len(common) == len(by_seed) == len(table[base.id][key])
                )
                test = (
                    stats.paired([by_seed[s] for s in common], [table[base.id][key][s] for s in common])
                    if paired
                    else stats.independent(list(by_seed.values()), list(table[base.id][key].values()))
                )  # fmt: skip
            entry["experiments"].append({"id": e.id, "summary": stats.describe(list(by_seed.values())),
                                         "values": by_seed, "test": test})  # fmt: skip
        metrics_.append(entry)
    flat = {e.id: flatten(e.config) for e in exps}
    keys = sorted({k for f in flat.values() for k in f})
    differences = [{"path": k, "values": {i: f.get(k) for i, f in flat.items()}} for k in keys
                   if len({str(f.get(k)) for f in flat.values()}) > 1]  # fmt: skip
    if len(shared) > 3:
        notes.append("Many metrics are tested at once. Expect some small p values by chance.")
    return {
        "experiments": [{"id": e.id, "number": e.number, "name": e.name} for e in exps],
        "baseline": base.id, "metrics": metrics_, "differences": differences, "notes": notes,
    }  # fmt: skip


def latest_for_project(db: Session, project_id: str) -> VerificationResult | None:
    return db.scalars(
        select(VerificationResult).where(VerificationResult.project_id == project_id)
        .order_by(VerificationResult.created_at.desc()).limit(1)
    ).first()  # fmt: skip
