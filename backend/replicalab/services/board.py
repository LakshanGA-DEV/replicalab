"""What the project overview shows beside the decision: one compact record instead of ten requests.

Everything here is read from stored rows. A stage without a recorded time has none.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from replicalab.db.models import (
    AuditEvent,
    DatasetVersion,
    Experiment,
    Methodology,
    Paper,
    PaperSection,
    RepositorySnapshot,
    StateTransition,
)

Stage = dict[str, Any]
_STOPPED = {"FAILED", "TIMED_OUT", "BLOCKED", "CANCELLED"}
# The stages of a run and the recorded states each of them covers.
_STAGES = (
    ("Provisioned", {"PROVISIONING", "PREPARING"}),
    ("Running", {"RUNNING"}),
    ("Evaluating", {"COLLECTING", "EVALUATING"}),
)


def _moves(db: Session, entity_id: str) -> list[tuple[str, datetime]]:
    rows = db.scalars(select(StateTransition).where(StateTransition.entity_id == entity_id)
                      .order_by(StateTransition.created_at))  # fmt: skip
    return [(r.to_state, r.created_at) for r in rows]


def seconds_in(moves: list[tuple[str, datetime]], states: set[str]) -> float | None:
    """Time spent in some states. None when they were never entered or are not over yet."""
    total, seen = 0.0, False
    for (state, start), (_, end) in zip(moves, moves[1:], strict=False):
        if state in states:
            total, seen = total + (end - start).total_seconds(), True
    return round(total, 3) if seen else None


def workflow(
    db: Session, root: str, paper: Paper | None, m: Methodology | None, e: Experiment | None
) -> list[Stage]:
    stages: list[Stage] = []

    def stage(
        label: str, state: str, link: str, seconds: float | None = None, note: str = ""
    ) -> None:
        stages.append({"label": label, "state": state, "seconds": seconds, "note": note, "link": f"{root}/{link}"})  # fmt: skip

    if paper is None:
        stage("Ingested", "done" if m else "current", "paper", note="By hand" if m else "")
    else:
        read = paper.state in {"REVIEW_REQUIRED", "COMPLETED"}
        state = "done" if read else "problem" if paper.state == "FAILED" else "current"
        stage("Ingested", state, "paper", seconds_in(_moves(db, paper.id), {"PROCESSING", "EXTRACTING"}),
              f"{paper.page_count} pages" if read else "")  # fmt: skip
    approved = bool(m and m.approved_at)
    stage("Analysed", "done" if approved else "current" if m else "todo", "methodology",
          note=f"Version {m.version}" if m else "")  # fmt: skip
    if e is None:
        stage("Configured", "current" if approved else "todo", "experiments")
        for label in ("Provisioned", "Running", "Evaluating", "Completed"):
            stage(label, "todo", "experiments")
        return stages
    link, moves = f"experiments/{e.id}", _moves(db, e.id)
    waiting = e.state in {"CREATED", "VALIDATING", "APPROVAL_REQUIRED", "BLOCKED"}
    broken = e.state == "BLOCKED" or (e.state in _STOPPED and e.approved_at is None)
    stage("Configured", "problem" if broken else "current" if waiting else "done", link,
          note="Needs approval" if e.state == "APPROVAL_REQUIRED" else f"{len(e.config['seeds'])} runs")  # fmt: skip
    entered = {state for state, _ in moves}
    last = max((i for i, (_, states) in enumerate(_STAGES) if states & entered), default=-1)
    for i, (label, states) in enumerate(_STAGES):
        if e.state == "COMPLETED" or i < last:
            state = "done"
        elif i == last:
            state = "problem" if e.state in _STOPPED else "current"
        else:
            state = "todo"
        stage(label, state, link, seconds_in(moves, states))
    if e.state == "QUEUED":
        stages[3] |= {"state": "current", "note": "In the queue"}
    stage("Completed", "done" if e.state == "COMPLETED" else "todo", link,
          note=e.finished_at.isoformat() if e.state == "COMPLETED" and e.finished_at else "")  # fmt: skip
    return stages


def specification(m: Methodology) -> dict[str, Any]:
    return {
        "id": m.id, "version": m.version, "approved": m.approved_at is not None,
        "fields": [
            {"key": f.key, "label": f.label, "group": f.group, "value": f.value, "state": f.state,
             "page": f.evidence.page if f.evidence else None,
             "location": f.evidence.location if f.evidence else "",
             "quote": f.evidence.quote[:300] if f.evidence else ""}
            for f in m.fields if f.value is not None
        ],
        "open": sum(f.value is None for f in m.fields),
        "metrics": list(dict.fromkeys(r.metric for r in m.results if r.is_primary)),
        "results": len(m.results),
    }  # fmt: skip


def paper_parts(db: Session, paper: Paper) -> dict[str, list[dict[str, Any]]]:
    """Captions of the tables and figures, for the tabs beside the methodology."""
    rows = db.scalars(select(PaperSection).where(
        PaperSection.paper_id == paper.id, PaperSection.kind.in_(["table", "figure"]))
        .order_by(PaperSection.position))  # fmt: skip
    out: dict[str, list[dict[str, Any]]] = {"tables": [], "figures": []}
    for r in rows:
        size = f"{max(0, len(r.rows) - 1)} rows" if r.kind == "table" else ""
        out[f"{r.kind}s"].append({"title": r.title[:200], "page": r.page_start, "note": size})
    return out


def source_of(paper: Paper) -> dict[str, str]:
    if paper.doi:
        return {"label": f"doi.org/{paper.doi}", "url": f"https://doi.org/{paper.doi}"}
    if paper.arxiv_id:
        return {"label": f"arXiv:{paper.arxiv_id}", "url": f"https://arxiv.org/abs/{paper.arxiv_id}"}  # fmt: skip
    return {"label": "Uploaded PDF" if paper.file_digest else paper.source_ref[:120], "url": ""}


def dataset_of(v: DatasetVersion) -> dict[str, Any]:
    d = v.dataset
    return {
        "name": d.name, "version": v.version, "label": v.label, "provider": d.provider, "url": d.source_url,
        "rows": v.rows, "features": max(0, v.columns - 1), "license": d.license, "digest": v.digest,
        "checks": [{"label": c.get("label", c.get("key", "")), "state": c["state"]} for c in v.analysis["checks"]],
    }  # fmt: skip


_LANGUAGES = {".py": "Python", ".ipynb": "Jupyter Notebook", ".r": "R", ".jl": "Julia", ".m": "MATLAB",
              ".cpp": "C++", ".cc": "C++", ".c": "C", ".java": "Java", ".lua": "Lua", ".scala": "Scala"}  # fmt: skip


def _language(files: list[dict[str, Any]]) -> str:
    """The language with the most source code."""
    sizes: dict[str, int] = {}
    for f in files:
        name = _LANGUAGES.get(PurePosixPath(f["path"]).suffix.lower())
        if name:
            sizes[name] = sizes.get(name, 0) + f["size"]
    return max(sizes, key=lambda k: sizes[k]) if sizes else ""


def repository_of(s: RepositorySnapshot) -> dict[str, Any]:
    r = s.repository
    return {
        "name": r.name, "url": r.url, "commit": s.commit_sha, "branch": s.requested_ref or r.default_branch,
        "language": _language(s.inspection.get("files", [])), "files": s.file_count, "digest": s.archive_digest, "added": s.created_at.isoformat(),
        "mismatches": s.comparison.get("mismatches", 0), "compared": bool(s.comparison),
    }  # fmt: skip


def events(db: Session, project_id: str, limit: int = 5) -> list[dict[str, Any]]:
    rows = db.scalars(select(AuditEvent).where(AuditEvent.project_id == project_id)
                      .order_by(AuditEvent.sequence.desc()).limit(limit))  # fmt: skip
    return [{"id": r.id, "summary": r.summary, "action": r.action, "actor": r.actor_name,
             "at": r.created_at.isoformat()} for r in rows]  # fmt: skip
