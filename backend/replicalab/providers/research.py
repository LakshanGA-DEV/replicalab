"""Paper metadata from arXiv, Crossref and OpenAlex, normalised to one record."""

from __future__ import annotations

import html
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import defusedxml.ElementTree as ET

from replicalab.core.config import get_settings
from replicalab.core.errors import AppError, Invalid, NotFound, Unavailable
from replicalab.providers.net import Endpoint

ARXIV = Endpoint("arXiv", ("export.arxiv.org", "arxiv.org", "www.arxiv.org"), min_interval=3.0)
CROSSREF = Endpoint("Crossref", ("api.crossref.org",), min_interval=0.2)
OPENALEX = Endpoint("OpenAlex", ("api.openalex.org",), min_interval=0.2)

_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.I)
_ARXIV_ID = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?")


@dataclass
class PaperRecord:
    provider: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    published: str = ""
    venue: str = ""
    abstract: str = ""
    doi: str = ""
    arxiv_id: str = ""
    version_label: str = ""
    url: str = ""
    pdf_url: str = ""
    open_access: str = "unknown"
    license: str = ""
    kind: str = ""
    related: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_doi(text: str) -> str:
    match = _DOI.search(unquote(text))
    if not match:
        raise Invalid("This does not look like a DOI.", code="invalid_doi")
    doi = match.group(0).rstrip(".,;")
    # A closing bracket belongs to the DOI only when the DOI opened it.
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1]
    return doi.lower()


def parse_arxiv_id(text: str) -> str | None:
    text = text.strip()
    if "arxiv.org" in text.lower():
        path = urlsplit(text if "//" in text else f"https://{text}").path
        found = re.search(rf"/(?:abs|pdf|html)/({_ARXIV_ID.pattern})", path)
        return found.group(1) if found else None
    text = re.sub(r"^arxiv:\s*", "", text, flags=re.I)
    if datacite := re.match(r"10\.48550/arxiv\.(.+)", text, re.I):
        text = datacite.group(1)
    return text if re.fullmatch(_ARXIV_ID, text) else None


def _strip_markup(text: str) -> str:
    text = re.sub(r"<jats:title>\s*Abstract\s*</jats:title>", "", text, flags=re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def _json(body: bytes, provider: str) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise Unavailable(f"{provider} sent an unreadable answer.", code="bad_response") from exc
    if not isinstance(data, dict):
        raise Unavailable(f"{provider} sent an unreadable answer.", code="bad_response")
    return data


def arxiv(arxiv_id: str, endpoint: Endpoint = ARXIV) -> PaperRecord:
    r = endpoint.get(f"https://export.arxiv.org/api/query?id_list={quote(arxiv_id)}")
    ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
    try:
        entry = ET.fromstring(r.body).find("a:entry", ns)
    except ET.ParseError as exc:
        raise Unavailable("arXiv sent an unreadable answer.", code="bad_response") from exc
    if entry is None or "/api/errors" in (entry.findtext("a:id", "", ns)):
        raise NotFound("arXiv has no paper with this identifier.", code="not_in_source")

    def text(path: str) -> str:
        return " ".join((entry.findtext(path, "", ns) or "").split())

    abs_id = text("a:id").rsplit("/abs/", 1)[-1]
    base, _, version = abs_id.rpartition("v") if re.search(r"v\d+$", abs_id) else (abs_id, "", "")
    published, updated = text("a:published"), text("a:updated")
    links = {
        (e.get("title") or e.get("rel") or ""): e.get("href", "")
        for e in entry.findall("a:link", ns)
    }
    rec = PaperRecord(
        provider="arxiv",
        title=text("a:title"),
        authors=[" ".join((e.text or "").split()) for e in entry.findall("a:author/a:name", ns)],
        year=int(published[:4]) if published[:4].isdigit() else None,
        published=published[:10],
        venue=text("x:journal_ref"),
        abstract=text("a:summary"),
        doi=text("x:doi").lower(),
        arxiv_id=base,
        version_label=f"arXiv v{version}" if version else "arXiv",
        url=f"https://arxiv.org/abs/{abs_id}",
        pdf_url=links.get("pdf") or f"https://arxiv.org/pdf/{abs_id}",
        open_access="open",
        kind="preprint",
    )
    if version and int(version) > 1:
        rec.warnings.append(
            f"This is version {version}, updated {updated[:10]}. Earlier versions may describe "
            "a different methodology."
        )
    if rec.doi or rec.venue:
        rec.warnings.append(
            "A published version exists. Its methodology may differ from this preprint."
        )
    return rec


def crossref(doi: str, endpoint: Endpoint = CROSSREF) -> PaperRecord:
    contact = get_settings().contact_email
    query = f"?mailto={quote(contact)}" if contact else ""
    r = endpoint.get(f"https://api.crossref.org/works/{quote(doi, safe='')}{query}")
    m = _json(r.body, "Crossref").get("message") or {}
    first = lambda v: (v or [""])[0] if isinstance(v, list) else (v or "")
    issued = ((m.get("issued") or {}).get("date-parts") or [[None]])[0]
    parts = [p for p in issued if p]
    related = [
        {"relation": kind, "id": str(item.get("id", ""))}
        for kind, items in (m.get("relation") or {}).items()
        for item in items
        if kind in {"has-preprint", "is-preprint-of", "is-version-of", "has-version"}
    ]
    rec = PaperRecord(
        provider="crossref",
        title=_strip_markup(first(m.get("title"))),
        authors=[
            " ".join(p for p in (a.get("given"), a.get("family")) if p) or a.get("name", "")
            for a in m.get("author") or []
        ],
        year=parts[0] if parts else None,
        published="-".join(f"{p:02d}" for p in parts),
        venue=_strip_markup(first(m.get("container-title"))),
        abstract=_strip_markup(m.get("abstract") or ""),
        doi=str(m.get("DOI") or doi).lower(),
        version_label="version of record" if m.get("type") != "posted-content" else "preprint",
        url=m.get("URL") or f"https://doi.org/{doi}",
        license=next((x.get("URL", "") for x in m.get("license") or []), ""),
        kind=str(m.get("type") or ""),
        related=related,
    )
    if not rec.title:
        rec.warnings.append("Crossref has no title for this DOI.")
    if related:
        rec.warnings.append(
            "Other versions of this paper are registered. Their methodology may differ."
        )
    return rec


def openalex(doi: str, endpoint: Endpoint = OPENALEX) -> PaperRecord:
    contact = get_settings().contact_email
    query = f"?mailto={quote(contact)}" if contact else ""
    r = endpoint.get(f"https://api.openalex.org/works/doi:{quote(doi, safe='/')}{query}")
    m = _json(r.body, "OpenAlex")
    words: dict[int, str] = {}
    for word, places in (m.get("abstract_inverted_index") or {}).items():
        for i in places:
            words[i] = word
    best = m.get("best_oa_location") or {}
    source = (m.get("primary_location") or {}).get("source") or {}
    access = m.get("open_access") or {}
    rec = PaperRecord(
        provider="openalex",
        title=_strip_markup(m.get("title") or ""),
        authors=[(a.get("author") or {}).get("display_name", "") for a in m.get("authorships", [])],
        year=m.get("publication_year"),
        published=m.get("publication_date") or "",
        venue=source.get("display_name") or "",
        abstract=" ".join(words[i] for i in sorted(words)),
        doi=doi,
        version_label=str(best.get("version") or ""),
        url=m.get("doi") or f"https://doi.org/{doi}",
        pdf_url=best.get("pdf_url") or "",
        open_access="open" if access.get("is_oa") else "closed",
        license=best.get("license") or "",
        kind=str(m.get("type") or ""),
    )
    if m.get("is_retracted"):
        rec.warnings.append("OpenAlex marks this paper as RETRACTED.")
    return rec


def merge(primary: PaperRecord, other: PaperRecord) -> PaperRecord:
    """Fill gaps in the first record from the second, and point out disagreements."""
    for name in ("title", "venue", "abstract", "pdf_url", "license", "published", "arxiv_id"):
        if not getattr(primary, name):
            setattr(primary, name, getattr(other, name))
    primary.authors = primary.authors or other.authors
    if primary.open_access == "unknown":
        primary.open_access = other.open_access
    if primary.year and other.year and primary.year != other.year:
        primary.warnings.append(
            f"{primary.provider} gives the year {primary.year}, {other.provider} gives {other.year}."
        )
    primary.year = primary.year or other.year
    primary.warnings += other.warnings
    return primary


def resolve_doi(doi: str) -> PaperRecord:
    """Crossref first, OpenAlex for open-access details. One outage does not stop the other."""
    doi = normalize_doi(doi)
    if arxiv_id := parse_arxiv_id(doi):
        return arxiv(arxiv_id)
    records: list[PaperRecord] = []
    problems: list[AppError] = []
    for lookup in (crossref, openalex):
        try:
            records.append(lookup(doi))
        except AppError as exc:
            problems.append(exc)
    if not records:
        missing = [p for p in problems if isinstance(p, NotFound)]
        if len(missing) == len(problems):
            raise NotFound("No provider knows this DOI. Check it for typos.", code="doi_not_found")
        raise problems[0]
    record = records[0] if len(records) == 1 else merge(records[0], records[1])
    record.warnings += [f"Partial metadata: {p.message}" for p in problems]
    return record


def provider_status() -> dict[str, dict[str, Any]]:
    return {e.name: e.status() for e in (ARXIV, CROSSREF, OPENALEX)}
