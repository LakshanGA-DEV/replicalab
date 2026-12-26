"""Paper ingestion and storage of the extracted methodology."""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from replicalab.core.config import get_settings
from replicalab.core.enums import EvidenceState as S
from replicalab.core.enums import PaperState
from replicalab.core.errors import AppError, Conflict, Invalid, NotFound, Unavailable
from replicalab.core.storage import Storage
from replicalab.db.models import (
    EvidenceReference,
    Methodology,
    MethodologyField,
    Paper,
    PaperSection,
    Project,
    PublishedResult,
    ResearchClaim,
    User,
    new_id,
    utcnow,
)
from replicalab.extraction import assisted, rules
from replicalab.extraction.catalogue import FIELDS, affects_run, spec_for
from replicalab.ingestion import pdf
from replicalab.providers import research
from replicalab.providers.llm import ChatCompletions, LanguageModel
from replicalab.providers.net import default_fetcher
from replicalab.services import audit, jobs, usage

log = logging.getLogger("replicalab.papers")


def classify_reference(text: str) -> tuple[str, str]:
    """What the user pasted: a DOI, an arXiv identifier or a web address."""
    text = text.strip()
    if not text:
        raise Invalid("Enter a DOI, an arXiv identifier or a web address.")
    if arxiv_id := research.parse_arxiv_id(text):
        return "arxiv", arxiv_id
    host = (urlsplit(text).hostname or "") if "//" in text else ""
    if re.match(r"^(?:doi:\s*)?10\.\d{4,9}/", text, re.I) or host.endswith("doi.org"):
        return "doi", research.normalize_doi(text)
    if text.startswith(("http://", "https://")):
        return "url", text
    raise Invalid("This is not a DOI, an arXiv identifier or a web address.")


def start(
    db: Session, project: Project, user: User, *, source_type: str, source_ref: str,
    digest: str = "", size: int = 0,
) -> Paper:  # fmt: skip
    if digest:
        same = db.scalar(
            select(Paper).where(Paper.project_id == project.id, Paper.file_digest == digest)
        )
        if same and same.state != PaperState.FAILED:
            raise Conflict(
                "This exact file is already in the project.", code="duplicate_paper",
                details={"paper_id": same.id},
            )  # fmt: skip
    elif source_ref:
        same = db.scalar(
            select(Paper).where(
                Paper.project_id == project.id, Paper.source_ref == source_ref,
                Paper.source_type == source_type, Paper.state != PaperState.FAILED,
            )
        )  # fmt: skip
        if same:
            raise Conflict("This paper is already in the project.", code="duplicate_paper",
                           details={"paper_id": same.id})  # fmt: skip
    paper = Paper(project_id=project.id, source_type=source_type, source_ref=source_ref,
                  file_digest=digest, file_size=size, is_synthetic=project.is_demo)  # fmt: skip
    db.add(paper)
    db.flush()
    submit(db, paper, 1)
    audit.record(db, project.id, "paper.added", f"Added a paper by {source_type}.", actor=user,
                 subject=("paper", paper.id), data={"source": source_ref, "sha256": digest})  # fmt: skip
    return paper


def submit(db: Session, paper: Paper, attempt: int) -> None:
    jobs.enqueue(db, queue=jobs.PROCESSING, kind="paper.ingest", subject_id=paper.id,
                 project_id=paper.project_id, dedupe_key=f"paper:{paper.id}:{attempt}")  # fmt: skip


def _fetch(paper: Paper, storage: Storage) -> None:
    """Resolve metadata and download the open-access PDF when there is one."""
    record: research.PaperRecord | None = None
    if paper.source_type == "arxiv":
        record = research.arxiv(paper.source_ref)
    elif paper.source_type == "doi":
        record = research.resolve_doi(paper.source_ref)
    pdf_url = record.pdf_url if record else paper.source_ref
    if record:
        paper.title, paper.authors, paper.year = record.title, record.authors, record.year
        paper.venue, paper.abstract, paper.doi = record.venue, record.abstract, record.doi
        paper.arxiv_id, paper.version_label = record.arxiv_id, record.version_label
        paper.open_access, paper.license = record.open_access, record.license
        paper.provider_metadata = record.as_dict()
        paper.warnings = [*paper.warnings, *record.warnings]
    if not pdf_url:
        raise Unavailable(
            "The metadata was found, but no open-access PDF is listed. Upload the PDF yourself.",
            code="no_open_pdf",
        )
    r = default_fetcher().get(pdf_url, max_bytes=get_settings().max_paper_bytes)
    if r.status >= 400:
        raise Unavailable(f"The PDF could not be downloaded (HTTP {r.status}).", code="refused")
    if not r.body.startswith(b"%PDF-"):
        raise Invalid(
            "The address does not lead to a PDF. Publisher pages often need a sign-in. "
            "Download the PDF and upload it.",
            code="not_a_pdf",
        )
    paper.file_digest, paper.file_size = storage.put_bytes(r.body)


def ingest(db: Session, paper_id: str, llm: LanguageModel | None = None) -> None:
    """Background job. Commits between stages so that the interface shows real progress."""
    paper = db.get(Paper, paper_id)
    if paper is None:
        return
    s, storage = get_settings(), Storage()
    if paper.state in {PaperState.PROCESSING, PaperState.EXTRACTING}:
        # A worker died in the middle. Nothing was stored yet, so start again.
        paper.state = PaperState.FAILED
    audit.transition(db, paper, PaperState.PROCESSING, reason="Reading the document")
    paper.error = ""
    db.commit()
    try:
        if not paper.file_digest:
            _fetch(paper, storage)
            db.commit()
        parsed = pdf.parse(storage.path(paper.file_digest), max_pages=s.max_paper_pages,
                           timeout=s.pdf_timeout_seconds, memory_mb=s.pdf_memory_mb)  # fmt: skip
        audit.transition(db, paper, PaperState.EXTRACTING, reason="Extracting the methodology")
        db.commit()
        found = rules.extract(parsed)
        if llm is None and s.llm_configured:
            llm = ChatCompletions()
        if llm is not None:
            _assist(db, paper, found, llm)
        store(db, paper, found, len(parsed["pages"]))
        audit.transition(db, paper, PaperState.REVIEW_REQUIRED, reason="Ready for review")
        audit.record(db, paper.project_id, "paper.extracted",
                     f"Extracted a methodology from “{paper.title or 'untitled'}”.",
                     subject=("paper", paper.id),
                     data={"extractor": rules.VERSION, "sha256": paper.file_digest})  # fmt: skip
        db.commit()
    except AppError as exc:
        db.rollback()
        fail(db, paper_id, exc.message, exc.code)


def fail(db: Session, paper_id: str, message: str, code: str = "error") -> None:
    paper = db.get(Paper, paper_id)
    assert paper is not None
    db.refresh(paper)
    paper.error = message
    audit.transition(db, paper, PaperState.FAILED, reason=message)
    audit.record(db, paper.project_id, "paper.failed", message, subject=("paper", paper.id),
                 data={"code": code})  # fmt: skip
    db.commit()


def _assist(db: Session, paper: Paper, found: rules.Extraction, llm: LanguageModel) -> None:
    project = db.get(Project, paper.project_id)
    assert project is not None
    if usage.llm_budget_left(db, project.organization_id) < 20_000:
        found.warnings.append(
            "The language-model budget for this month is used up, so only rules were applied."
        )
        return
    try:
        done = assisted.assist(found, llm)
    except Unavailable as exc:
        found.warnings.append(f"{exc.message} Only rules were applied.")
        return
    cost, currency = usage.estimate_llm_cost(done.model, done.input_tokens, done.output_tokens)
    usage.record_usage(
        db, organization_id=project.organization_id, project_id=project.id, kind="llm",
        subject_id=paper.id, provider=done.provider, model=done.model,
        input_tokens=done.input_tokens, output_tokens=done.output_tokens,
        cached_tokens=done.cached_tokens, requests=1, estimated_cost=cost,
        reported_cost=done.reported_cost, currency=currency,
    )  # fmt: skip


def store(db: Session, paper: Paper, found: rules.Extraction, pages: int) -> Methodology:
    paper.sections.clear()
    db.flush()
    rows = [
        PaperSection(paper_id=paper.id, position=i, kind=s.kind, title=s.title,
                     page_start=s.page_start, page_end=s.page_end,
                     text=rules.clean_text(s) if s.kind == "section" else s.text, rows=s.rows)
        for i, s in enumerate(found.sections)
    ]  # fmt: skip
    db.add_all(rows)
    db.flush()
    paper.title = paper.title or found.title
    paper.authors = paper.authors or found.authors
    paper.year = paper.year or found.year
    paper.abstract = paper.abstract or found.abstract
    paper.page_count, paper.extractor_version = pages, rules.VERSION
    extra = [f"Rejected an unsupported value for {u.get('key', 'a field')}: {u['reason']}"
             for u in found.unsupported]  # fmt: skip
    paper.warnings = [*paper.warnings, *found.warnings, *extra]

    def evidence(c: rules.Candidate | None) -> str | None:
        if c is None:
            return None
        ref = EvidenceReference(
            id=new_id(), project_id=paper.project_id, paper_id=paper.id,
            section_id=rows[c.section].id, page=c.page, location=c.location, quote=c.quote,
            method="extracted", verified=True,
        )  # fmt: skip
        db.add(ref)
        return ref.id

    for kind, c in found.claims:
        db.add(ResearchClaim(paper_id=paper.id, kind=kind, text=c.value, evidence_id=evidence(c)))
    m = Methodology(
        project_id=paper.project_id, paper_id=paper.id, note="Extracted from the paper.",
        version=audit.next_number(db, Methodology.version,
                                  Methodology.project_id == paper.project_id),
    )  # fmt: skip
    db.add(m)
    db.flush()
    for i, f in enumerate(found.fields):
        spec = spec_for(f.key)
        db.add(
            MethodologyField(
                methodology_id=m.id, position=i, group=spec.group, key=f.key, label=spec.label,
                value=f.value, paper_value=f.value if f.state == S.EXTRACTED else None,
                state=f.state, explanation=f.explanation, evidence_id=evidence(f.evidence),
                alternatives=[{"value": a.value, "quote": a.quote, "page": a.page,
                               "location": a.location} for a in f.alternatives],
            )
        )  # fmt: skip
    for i, r in enumerate(found.results):
        db.add(
            PublishedResult(
                methodology_id=m.id, position=i, metric=r.metric, value=r.value,
                reported_text=r.reported_text, spread=r.spread, spread_kind=r.spread_kind,
                model=r.model, dataset=r.dataset, split=r.split, is_primary=r.is_primary,
                state=S.AMBIGUOUS if r.ambiguity else S.EXTRACTED, ambiguity=r.ambiguity,
                evidence_id=evidence(r.evidence),
            )
        )  # fmt: skip
    db.flush()
    return m


# --- Methodology versions ---------------------------------------------------------------


def latest(db: Session, project_id: str) -> Methodology | None:
    return db.scalars(
        select(Methodology).where(Methodology.project_id == project_id)
        .order_by(Methodology.version.desc()).limit(1)
    ).first()  # fmt: skip


def fields_of(m: Methodology) -> dict[str, dict[str, Any]]:
    out = {}
    values = {f.key: f.value for f in m.fields}
    for f in m.fields:
        out[f.key] = {
            "value": f.value, "state": f.state, "label": f.label, "explanation": f.explanation,
            "paper_value": f.paper_value, "affects_run": affects_run(f.key, values),
        }  # fmt: skip
    return out


def published_of(m: Methodology) -> list[dict[str, Any]]:
    return [
        {"metric": r.metric, "value": r.value, "reported_text": r.reported_text,
         "spread": r.spread, "spread_kind": r.spread_kind, "model": r.model,
         "dataset": r.dataset, "split": r.split, "state": r.state,
         "is_primary": r.is_primary, "ambiguity": r.ambiguity,
         "evidence": {"page": r.evidence.page, "location": r.evidence.location,
                      "quote": r.evidence.quote} if r.evidence else None}
        for r in m.results
    ]  # fmt: skip


def _checked(key: str, value: Any) -> Any:
    try:
        kind = spec_for(key).kind
    except KeyError as exc:
        raise Invalid(f"Unknown field {key}.") from exc
    if value is None or value == "":
        return None
    try:
        if kind == "integer":
            if isinstance(value, bool) or float(value) != int(float(value)):
                raise ValueError
            return int(float(value))
        if kind in {"number", "fraction"}:
            number = float(value)
            if kind == "fraction" and not 0 < number < 1:
                raise ValueError
            return number
        if kind == "boolean":
            if not isinstance(value, bool):
                raise ValueError
            return value
        if kind == "list":
            if not isinstance(value, list) or len(value) > 50:
                raise ValueError
            return [int(v) for v in value]
        if kind == "text":
            return str(value)[:4000]
    except (TypeError, ValueError) as exc:
        shape = {"integer": "a whole number", "number": "a number", "boolean": "yes or no",
                 "fraction": "a share between 0 and 1", "list": "a list of whole numbers"}[kind]  # fmt: skip
        raise Invalid(f"{spec_for(key).label} must be {shape}.", details={"field": key}) from exc
    return value if isinstance(value, int | float | bool | list) else str(value)[:400]


def revise(
    db: Session, base: Methodology, user: User, *, changes: list[dict[str, Any]],
    results: list[dict[str, Any]] | None, note: str, targets: list[str] | None = None,
) -> Methodology:  # fmt: skip
    """Write the next version. The base version stays exactly as it was."""
    newest = latest(db, base.project_id)
    if newest is None or newest.id != base.id:
        raise Conflict(
            "Someone saved a newer version of this methodology. Reload it and apply your change "
            "again.",
            code="stale_version",
        )
    edits = {c["key"]: c for c in changes}
    m = Methodology(project_id=base.project_id, paper_id=base.paper_id, version=base.version + 1,
                    parent_id=base.id, created_by=user.id, note=note)  # fmt: skip
    db.add(m)
    db.flush()
    changed: list[str] = []
    existing = {f.key: f for f in base.fields}
    order = [f.key for f in base.fields] + [k for k in edits if k not in existing]
    for i, key in enumerate(order):
        old, edit = existing.get(key), edits.get(key)
        spec = spec_for(key) if (old or edit) else None
        assert spec is not None
        if edit is None:
            assert old is not None
            db.add(MethodologyField(methodology_id=m.id, position=i, group=old.group, key=key,
                                    label=old.label, value=old.value, paper_value=old.paper_value,
                                    state=old.state, explanation=old.explanation,
                                    alternatives=old.alternatives, evidence_id=old.evidence_id))  # fmt: skip
            continue
        value = _checked(key, edit.get("value"))
        state, text, evidence_id = S.USER_SUPPLIED, edit.get("explanation") or "", None
        chosen = None
        if old and value is not None:
            chosen = next((a for a in old.alternatives if a["value"] == value), None)
        if value is None:
            state, text = S.MISSING, text or "Cleared by a researcher."
        elif chosen:
            state = S.EXTRACTED
            text = text or "Chosen by a researcher from the values the paper gives."
            ref = EvidenceReference(project_id=base.project_id, paper_id=base.paper_id,
                                    page=chosen["page"], location=chosen["location"],
                                    quote=chosen["quote"], method="extracted", verified=True)  # fmt: skip
            db.add(ref)
            db.flush()
            evidence_id = ref.id
        else:
            text = text or f"Entered by {user.name}."
        db.add(MethodologyField(
            methodology_id=m.id, position=i, group=spec.group, key=key, label=spec.label,
            value=value, state=state, explanation=text, evidence_id=evidence_id,
            alternatives=old.alternatives if old else [],
            paper_value=value if chosen else (old.paper_value if old else None),
        ))  # fmt: skip
        changed.append(key)
    if results is None:
        chosen_ids = (
            set(targets) if targets is not None else {r.id for r in base.results if r.is_primary}
        )
        if targets is not None:
            if chosen_ids - {r.id for r in base.results}:
                raise Invalid(
                    "A chosen result does not belong to this version.", code="unknown_result"
                )
            _one_target_each([r.metric for r in base.results if r.id in chosen_ids])
            changed.append("targets")
        for r in base.results:
            copied = {c: getattr(r, c) for c in _RESULT_COLUMNS}
            copied["is_primary"] = r.id in chosen_ids
            db.add(PublishedResult(**copied, methodology_id=m.id))
    else:
        _write_results(db, base, m, user, results)
        changed.append("published results")
    db.flush()
    db.refresh(m)
    audit.record(db, m.project_id, "methodology.revised",
                 f"Saved methodology version {m.version}.", actor=user,
                 subject=("methodology", m.id), data={"changed": changed, "note": note})  # fmt: skip
    return m


_RESULT_COLUMNS = ("position", "metric", "value", "reported_text", "spread", "spread_kind",
                   "model", "dataset", "split", "is_primary", "state", "ambiguity",
                   "evidence_id")  # fmt: skip


def _one_target_each(metrics: list[str]) -> None:
    """A plan compares each metric with one published value, so a second one would be ignored."""
    twice = next((m for m in metrics if metrics.count(m) > 1), None)
    if twice:
        raise Invalid(
            f"Choose one target for {twice.replace('_', ' ')}. A plan compares each metric with "
            "one published value.", code="duplicate_target",
        )  # fmt: skip


def _write_results(
    db: Session, base: Methodology, m: Methodology, user: User, results: list[dict[str, Any]]
) -> None:
    from replicalab.verification.metrics import UNSPECIFIED, describe

    old = {r.id: r for r in base.results}
    _one_target_each([r["metric"] for r in results if r.get("is_primary")])
    for i, r in enumerate(results):
        if describe(r["metric"]) is None and r["metric"] not in UNSPECIFIED:
            raise Invalid(f"Unknown metric {r['metric']}.")
        source = old.get(r.get("id") or "")
        same_value = source is not None and source.value == r["value"]
        clarified = source is not None and source.metric != r["metric"]
        note = ""
        if clarified and source:
            note = f"{user.name} set the metric to {r['metric']} (extracted as {source.metric})."
        elif r["metric"] in UNSPECIFIED:
            note = "The averaging of this metric is not stated."
        state = (
            S.AMBIGUOUS if r["metric"] in UNSPECIFIED
            else source.state if source and same_value and not clarified
            else S.USER_SUPPLIED
        )  # fmt: skip
        db.add(PublishedResult(
            methodology_id=m.id, position=i, metric=r["metric"], value=r["value"],
            reported_text=source.reported_text if source and same_value else str(r["value"]),
            spread=r.get("spread"), spread_kind=r.get("spread_kind") or "",
            model=r.get("model") or "", dataset=r.get("dataset") or "", split=r.get("split") or "",
            is_primary=bool(r.get("is_primary")), state=state, ambiguity=note,
            evidence_id=source.evidence_id if source and same_value else None,
        ))  # fmt: skip


def approve(db: Session, m: Methodology, user: User) -> None:
    newest = latest(db, m.project_id)
    if newest is None or newest.id != m.id:
        raise Conflict("Only the newest version can be approved.", code="stale_version")
    if m.approved_at:
        return
    m.approved_at, m.approved_by = utcnow(), user.id
    paper = db.get(Paper, m.paper_id) if m.paper_id else None
    if paper and paper.state == PaperState.REVIEW_REQUIRED:
        audit.transition(db, paper, PaperState.COMPLETED, reason="Methodology approved",
                         actor=user.name)  # fmt: skip
    audit.record(db, m.project_id, "methodology.approved",
                 f"Approved methodology version {m.version}.", actor=user,
                 subject=("methodology", m.id))  # fmt: skip


def blank(db: Session, project: Project, user: User) -> Methodology:
    """A specification filled in by hand, for studies without a readable PDF."""
    if latest(db, project.id):
        raise Conflict("This project already has a methodology.")
    m = Methodology(project_id=project.id, version=1, created_by=user.id, note="Started by hand.")
    db.add(m)
    db.flush()
    for i, spec in enumerate(FIELDS):
        db.add(MethodologyField(methodology_id=m.id, position=i, group=spec.group, key=spec.key,
                                label=spec.label, value=None, state=S.MISSING,
                                explanation="Not filled in yet."))  # fmt: skip
    db.flush()
    return m


def get_paper(db: Session, project_id: str, paper_id: str) -> Paper:
    paper = db.get(Paper, paper_id)
    if paper is None or paper.project_id != project_id:
        raise NotFound("Paper not found.")
    return paper
