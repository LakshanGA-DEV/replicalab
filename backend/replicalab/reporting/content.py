"""Collects everything a report shows. Both renderers use exactly this structure."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from replicalab import __version__
from replicalab.core.enums import EvidenceState as S
from replicalab.db.models import (
    DatasetVersion,
    Experiment,
    Methodology,
    Paper,
    Project,
    Protocol,
    RepositorySnapshot,
    ResearchClaim,
    VerificationResult,
)
from replicalab.planning.planner import flatten
from replicalab.services import artifacts, verification
from replicalab.services.graph import show

STATE_LABELS = {
    S.EXTRACTED: "Stated in the paper", S.INFERRED: "Inferred", S.USER_SUPPLIED: "Entered by hand",
    S.MISSING: "Not stated", S.AMBIGUOUS: "Ambiguous", S.CONFLICTING: "Conflicting",
}  # fmt: skip
OUTCOMES = {
    "REPRODUCED": "Reproduced", "PARTIALLY_REPRODUCED": "Partially reproduced",
    "NOT_REPRODUCED": "Not reproduced", "BLOCKED": "Blocked", "INCONCLUSIVE": "Inconclusive",
}  # fmt: skip


def number(value: float | None, is_fraction: bool) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.2f}%" if is_fraction else f"{value:.4g}"


def p_value(p: float | None) -> str:
    if p is None:
        return "—"
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def _tolerance(margin: float, is_fraction: bool, mode: str) -> str:
    size = f"{margin * 100:.2f} pp" if is_fraction else f"{margin:.4g}"
    return f"{size} worse at most" if mode == "non_inferior" else f"±{size}"


def build(db: Session, v: VerificationResult, version: int) -> dict[str, Any]:
    from sqlalchemy import select

    exp = db.get(Experiment, v.experiment_id)
    assert exp is not None
    project, m = db.get(Project, v.project_id), db.get(Methodology, exp.methodology_id)
    data, protocol = db.get(DatasetVersion, exp.dataset_version_id), db.get(Protocol, v.protocol_id)
    assert project is not None and m is not None and data is not None and protocol is not None
    paper = db.get(Paper, m.paper_id) if m.paper_id else None
    snapshot = db.get(RepositorySnapshot, exp.snapshot_id) if exp.snapshot_id else None
    env = exp.environment
    claims = (
        db.scalars(select(ResearchClaim).where(
            ResearchClaim.paper_id == paper.id,
            ResearchClaim.kind.in_(["performance", "finding"])).limit(8)).all()
        if paper else []
    )  # fmt: skip
    comparisons = []
    for c in v.comparisons:
        f, s, t = c["is_fraction"], c.get("summary") or {}, c.get("difference_test") or {}
        eq = c.get("equivalence") or {}
        ci = s.get("ci")
        comparisons.append({
            "label": c["label"], "required": c["required"], "state": c["state"],
            # Which row of the paper the published number is taken from.
            "row": ", ".join(x for x in (c.get("published_model"), c.get("published_dataset")) if x),
            "reason": c["reason"], "published": number(c["published"], f),
            "reproduced": number(c.get("reproduced"), f), "runs": s.get("n", 0),
            "std": number(s.get("std"), f) if s.get("std") is not None else "—",
            "ci": f"{number(ci[0], f)} to {number(ci[1], f)}" if ci else "—",
            "difference": (f"{c['difference'] * 100:+.2f} pp" if f else f"{c['difference']:+.4g}")
            if c.get("difference") is not None else "—",
            "relative": f"{c['relative_difference_percent']:.2f}%"
            if c.get("relative_difference_percent") is not None else "—",
            "tolerance": _tolerance(c["margin"], f, c["mode"])
            if c.get("margin") is not None else "—",
            "p": p_value(t.get("p_adjusted", t.get("p_value"))),
            "test_note": t.get("reason", ""), "tost": p_value(eq.get("p_value")),
            "tost_note": eq.get("reason", ""),
            "effect": f"{c['effect_size']:.2f}" if c.get("effect_size") is not None else "—",
            "raw": {"published": c["published"], "reproduced": c.get("reproduced"), "ci": ci,
                    "margin": c.get("margin"), "is_fraction": f,
                    "values": [r["value"] for r in c["runs"] if r["value"] is not None]},
        })  # fmt: skip
    chain = verification.lineage(db, v)
    fields = [
        {"label": f.label, "group": f.group, "value": show(f.value), "state": STATE_LABELS[S(f.state)],
         "source": f"p. {f.evidence.page}, {f.evidence.location}" if f.evidence else ""}
        for f in m.fields if f.value is not None or f.state in {S.CONFLICTING, S.AMBIGUOUS}
    ]  # fmt: skip
    missing = [f.label for f in m.fields if f.state == S.MISSING]
    license_ = artifacts.license_note(data.dataset.license)
    return {
        "app_version": __version__, "report_version": version,
        "generated_at": datetime.now(UTC).strftime("%d %B %Y, %H:%M UTC"),
        "synthetic": project.is_demo, "project": project.name, "objective": project.objective,
        "outcome": v.outcome, "outcome_label": OUTCOMES[v.outcome], "rationale": v.rationale,
        "audit_verdict": v.audit_verdict, "audit_findings": v.audit_findings,
        "paper": {
            "title": paper.title or "Untitled", "authors": ", ".join(paper.authors),
            "year": paper.year, "venue": paper.venue, "doi": paper.doi, "arxiv": paper.arxiv_id,
            "version": paper.version_label, "sha256": paper.file_digest,
            "abstract": paper.abstract,
        } if paper else None,
        "claims": [{"text": c.text, "source": f"p. {c.evidence.page}, {c.evidence.location}"
                    if c.evidence else ""} for c in claims],
        "methodology_version": m.version, "fields": fields, "missing": missing,
        "dataset": {
            "name": data.dataset.name, "version": data.version, "rows": data.rows,
            "columns": data.columns, "target": data.target, "sha256": data.digest,
            "source": data.dataset.source_url or "uploaded file",
            "license": data.dataset.license or "not recorded", "license_note": license_["text"],
            "attribution": data.dataset.attribution,
            "checks": [c for c in data.analysis["checks"] if c["state"] in {"WARNING", "DETECTED"}],
        },
        "repository": {
            "name": snapshot.repository.name, "url": snapshot.repository.url,
            "commit": snapshot.commit_sha or "uploaded archive", "sha256": snapshot.archive_digest,
            "license": snapshot.repository.license or "not recorded",
            "mismatches": [r for r in snapshot.comparison.get("rows", []) if r["state"] == "MISMATCH"],
        } if snapshot else None,
        "experiment": {
            "number": exp.number, "name": exp.name, "state": exp.state, "reason": exp.state_reason,
            "config": [(k, show(x)) for k, x in flatten(exp.config).items() if x not in ("", None, [])],
            "sha256": exp.config_digest, "steps": exp.plan["steps"],
            "reconstructed": exp.plan["reconstructed"],
        },
        "environment": {
            "isolation": env.isolation, "image": env.image, "digest": env.image_digest,
            "python": env.python_version, "packages": env.packages, "hardware": env.hardware,
            "limits": exp.limits,
        } if env else None,
        "protocol": {
            "version": protocol.version, "sha256": protocol.digest,
            "locked_at": protocol.locked_at.strftime("%d %B %Y, %H:%M:%S UTC")
            if protocol.locked_at else "not locked",
            "after_results": protocol.results_seen, "definition": protocol.definition,
        },
        "runs": [
            {"seed": r.seed, "state": r.state.replace("_", " ").lower(), "failure": r.failure,
             "wall": f"{r.usage.get('wall_seconds', 0):.1f} s" if r.usage else "—",
             "artifacts": len(r.artifacts),
             "log": "\n".join((r.stderr or r.stdout or "").splitlines()[-12:])}
            for r in exp.runs
        ],
        "comparisons": comparisons,
        "criteria": [{"label": c.label, "state": c.state, "level": c.level,
                      "explanation": c.explanation} for c in v.criteria],
        "deviations": v.deviations, "limitations": v.limitations, "lineage": chain,
        "lineage_complete": all(x["present"] or x["optional"] for x in chain),
        "engine": v.engine_version,
    }  # fmt: skip
