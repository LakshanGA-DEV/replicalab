"""Extraction measured on published papers.

The synthetic corpus shows that the rules work as intended. This benchmark shows how far they get
on papers nobody wrote for them. Files are fetched from the publisher and compared by checksum.
"""

from __future__ import annotations

import hashlib
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from replicalab.core.config import get_settings
from replicalab.core.enums import EvidenceState as S
from replicalab.core.errors import Invalid, Unavailable
from replicalab.extraction import rules
from replicalab.ingestion import pdf
from replicalab.providers.net import Endpoint
from replicalab.providers.research import ARXIV

HERE = Path(__file__).parent
SOURCE = Endpoint("PMLR", ("raw.githubusercontent.com",))
SPLITS = ("held-out", "fresh", "landmark", "fresh-2", "fresh-3")
SETTINGS = ("optimizer", "learning_rate", "batch_size", "epochs", "train_fraction",
            "validation_fraction", "test_fraction", "cross_validation", "run_count", "framework")  # fmt: skip

LIMITATIONS = [
    "Only the first run is a fair estimate for papers nobody has looked at. The errors it showed were then used to improve the rules.",
    "47 machine learning papers: 44 drawn at random, with one or more results tables each, and 3 well-known ones with all results tables. Papers of other fields and journals can look very different.",
    "The expected values were written down once and not checked by a second person.",
    "Tables with merged headings or an unusual layout can still be missed, and values shown only in figures always are.",
]  # fmt: skip


def load() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((HERE / "papers.yaml").read_text())
    return data


def compare_table(
    wanted: dict[str, list[float]], got: list[tuple[str, float]]
) -> tuple[int, int, int]:
    """Correct, extracted and expected values. Each printed value counts once."""
    gold = Counter((m, round(v, 6)) for m, values in wanted.items() for v in values)
    found = Counter((m, round(v, 6)) for m, v in got)
    return sum((gold & found).values()), sum(found.values()), sum(gold.values())


def compare_setting(wanted: list[Any], field: rules.ExtractedField | None) -> str:
    """`right`, `offered` (one of several values to choose from), `missing` or `wrong`."""
    allowed = {str(v).lower() for v in wanted}
    if field is None or field.state == S.MISSING:
        return "missing" if wanted else "right"
    if field.value is not None:
        return "right" if str(field.value).lower() in allowed else "wrong"
    return "offered" if allowed & {str(a.value).lower() for a in field.alternatives} else "wrong"


def _plain(text: str) -> str:
    return re.sub(r"[\s*†‡∗]+", "", text).lower()


def label_right(wanted: list[Any], results: list[rules.ExtractedResult]) -> bool:
    """Whether a value carries the names of its method and dataset."""
    metric, value, *words = wanted
    return any(
        r.metric == metric
        and round(r.value, 6) == round(value, 6)
        and all(_plain(w) in _plain(f"{r.model} {r.dataset}") for w in words)
        for r in results
    )


def read(paper: dict[str, Any], folder: Path) -> rules.Extraction:
    file = folder / f"{paper['id']}.pdf"
    if not file.exists():
        source = ARXIV if paper["url"].startswith("https://arxiv.org/") else SOURCE
        file.write_bytes(source.get(paper["url"], max_bytes=get_settings().max_paper_bytes).body)
    if hashlib.sha256(file.read_bytes()).hexdigest() != paper["sha256"]:
        raise Invalid(f"{paper['id']}: the published file has changed.", code="paper_changed")
    s = get_settings()
    parsed = pdf.parse(file, max_pages=s.max_paper_pages, timeout=s.pdf_timeout_seconds,
                       memory_mb=s.pdf_memory_mb)  # fmt: skip
    return rules.extract(parsed)


def _rates(right: int, extracted: int, expected: int) -> dict[str, Any]:
    return {
        "precision": round(right / extracted, 4) if extracted else None,
        "recall": round(right / expected, 4) if expected else None,
        "f1": round(2 * right / (extracted + expected), 4) if extracted + expected else None,
        "found": extracted, "right": right, "expected": expected,
    }  # fmt: skip


def first_run(split: str) -> dict[str, Any]:
    """The only fair score of a set: before its errors had been used to improve the rules."""
    r = load()["first_runs"][split]
    return _rates(r["right"], r["extracted"], r["values"])


def _tables(paper: dict[str, Any]) -> dict[str, dict[str, list[float]]]:
    many: dict[str, dict[str, list[float]]] | None = paper.get("tables")
    return many or {paper["table"]: paper["results"]}


def score(papers: list[dict[str, Any]], folder: Path) -> dict[str, Any]:
    settings, by_paper, errors = Counter[str](), {}, []
    right = extracted = expected = labels = labels_right = 0
    for paper in papers:
        x = read(paper, folder)
        table: list[rules.ExtractedResult] = []
        sums = [0, 0, 0]
        for number, wanted_values in _tables(paper).items():
            title = re.compile(rf"^(?:Table|Tab\.)\s*{number}\b", re.I)
            mine = [r for r in x.results if title.match(r.evidence.location)]
            a, b, c = compare_table(wanted_values, [(r.metric, r.value) for r in mine])
            table, sums = table + mine, [sums[0] + a, sums[1] + b, sums[2] + c]
            if a < max(b, c):
                errors.append({"document": paper["id"], "field": f"Table {number}",
                               "kind": "values", "expected": f"{c} values",
                               "found": f"{b} values, {a} right"})  # fmt: skip
        right, extracted, expected = right + sums[0], extracted + sums[1], expected + sums[2]
        by_paper[paper["id"]] = _rates(sums[0], sums[1], sums[2])
        for wanted in paper.get("labels", []):
            ok = label_right(wanted, table)
            labels, labels_right = labels + 1, labels_right + ok
            if not ok:
                errors.append({"document": paper["id"], "field": f"{wanted[0]} {wanted[1]}",
                               "kind": "label", "expected": ", ".join(wanted[2:]),
                               "found": None})  # fmt: skip
        if "settings" not in paper:
            continue
        fields = {f.key: f for f in x.fields}
        for key in SETTINGS:
            stated = paper["settings"].get(key, [])
            verdict = compare_setting(stated, fields.get(key))
            settings[f"{'stated' if stated else 'not stated'}, {verdict}"] += 1
            if verdict in {"wrong", "missing"}:
                f = fields.get(key)
                errors.append({"document": paper["id"], "field": key, "kind": verdict,
                               "expected": stated or None, "found": f.value if f else None})  # fmt: skip
    return {
        "examples": len(papers), "errors": errors,
        "results": {
            "overall": _rates(right, extracted, expected), "groups": by_paper,
            "labels_right": f"{labels_right} of {labels}", "settings": dict(sorted(settings.items())),
        },
    }  # fmt: skip


def run(split: str, folder: Path | None = None) -> dict[str, Any]:
    papers = [p for p in load()["papers"] if p["split"] == split]
    if folder is not None:
        found = score(papers, folder)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            found = score(papers, Path(tmp))
    found["results"]["first_run"] = first_run(split)
    return found


def run_all(folder: Path | None = None, save: bool = True) -> dict[str, Any]:
    found, first = {}, None
    for split in SPLITS:
        try:
            found[split] = run(split, folder)
        except (Invalid, Unavailable) as exc:
            # The sets have different publishers. One of them can be out of reach.
            first = first or exc
            print(f"Skipped the set {split}: {exc.message}", file=sys.stderr)
    if first and not found:
        raise first
    if save:
        from replicalab.db.models import BenchmarkRun
        from replicalab.db.session import session_scope

        with session_scope() as db:
            for split, r in found.items():
                db.add(BenchmarkRun(benchmark="Published papers", benchmark_version=load()["version"], split=split,
                                    subject="Rule-based extractor", subject_version=rules.VERSION, examples=r["examples"],
                                    results=r["results"], errors=r["errors"], limitations=LIMITATIONS))  # fmt: skip
    return found
