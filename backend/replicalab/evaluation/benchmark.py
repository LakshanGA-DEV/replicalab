"""Runs the benchmarks and stores what was measured."""

from __future__ import annotations

import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from replicalab.artifacts.datasets import ANALYZER
from replicalab.core.config import get_settings
from replicalab.core.enums import EvidenceState as S
from replicalab.demo.pdf_builder import build
from replicalab.evaluation import dataset_problems, scenarios
from replicalab.evaluation.corpus import DOCUMENTS, VERSION, Document
from replicalab.extraction import rules
from replicalab.ingestion import pdf

GROUPS = {
    "dataset": {"dataset_name", "sample_count", "feature_count", "missing_values", "encoding", "normalization"},
    "splits": {"train_fraction", "validation_fraction", "test_fraction", "stratified", "cross_validation"},
    "model": {"model"},
    "training": {"epochs", "optimizer", "learning_rate", "batch_size", "loss", "seeds", "run_count"},
    "other": {"task", "code_url"},
}  # fmt: skip
LIMITATIONS = [
    "The documents are synthetic and short. Their truth is known by construction.",
    "The same person wrote the documents and the rules, so the held-out set is not independent.",
    "Published papers are measured on their own, because they are much harder to read.",
    "Values shown only inside figures are not covered.",
]


def group_of(key: str) -> str:
    if key.startswith("hp."):
        return "hyperparameters"
    return next((g for g, keys in GROUPS.items() if key in keys), "text fields")


def same(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= 1e-9 * max(1.0, abs(b))
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    return bool(a == b)


def _rate(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def _prf(c: dict[str, int]) -> dict[str, Any]:
    p, r = _rate(c["tp"], c["tp"] + c["fp"]), _rate(c["tp"], c["tp"] + c["fn"])
    f1 = _rate(2 * c["tp"], 2 * c["tp"] + c["fp"] + c["fn"])
    return {
        "precision": p,
        "recall": r,
        "f1": f1,
        "expected": c["tp"] + c["fn"],
        "found": c["tp"] + c["fp"],
    }


def extract(doc: Document) -> rules.Extraction:
    s = get_settings()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "document.pdf"
        path.write_bytes(build(doc.spec()))
        return rules.extract(pdf.parse(path, max_pages=20, timeout=60, memory_mb=s.pdf_memory_mb))


def extraction(split: str) -> dict[str, Any]:
    """Field-level scores. A wrong value counts as one false positive and one miss."""
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    errors: list[dict[str, Any]] = []
    quotes = located = grounded = numeric = numeric_ok = conflicts = conflicts_ok = titles = 0
    documents = [d for d in DOCUMENTS if d.split == split]
    scored = set().union(*(set(d.truth) for d in DOCUMENTS))
    for doc in documents:
        e = extract(doc)
        titles += same(e.title, doc.title)
        texts = [
            " ".join(rules.clean_text(s).split())
            + " ".join(" | ".join(c for c in r if c) for r in s.rows)
            for s in e.sections
        ]
        fields = {f.key: f for f in e.fields}
        for key in sorted(scored | {k for k in fields if k.startswith("hp.")}):
            truth, f = doc.truth.get(key), fields.get(key)
            if key in doc.conflicts:
                conflicts += 1
                ok = f is not None and f.state in {S.CONFLICTING, S.AMBIGUOUS}
                conflicts_ok += ok
                if not ok:
                    errors.append(
                        {
                            "document": doc.key,
                            "field": key,
                            "kind": "conflict missed",
                            "found": f.value if f else None,
                        }
                    )
                continue
            value = f.value if f else None
            c = counts[group_of(key)]
            if value is not None:
                assert f is not None and f.evidence is not None
                quotes += 1
                grounded += " ".join(f.evidence.quote.split()) in texts[f.evidence.section]
            if isinstance(truth, int | float) and not isinstance(truth, bool):
                numeric += 1
                numeric_ok += value is not None and same(value, truth)
            if truth is not None and value is not None and same(value, truth):
                c["tp"] += 1
                if key in doc.where:
                    assert f is not None and f.evidence is not None
                    located += f.evidence.location == doc.where[key]
                continue
            if value is not None:
                c["fp"] += 1
            if truth is not None:
                c["fn"] += 1
            if truth is not None or value is not None:
                errors.append({"document": doc.key, "field": key, "kind": "wrong" if truth is not None and value is not None else "missed" if value is None else "invented",
                               "expected": truth, "found": value})  # fmt: skip
        main = {r.metric: r for r in e.results if r.is_primary}
        c = counts["published results"]
        for key in set(main) | set(doc.results):
            truth, got = doc.results.get(key), main[key].value if key in main else None
            if truth is not None:
                numeric += 1
                numeric_ok += got is not None and same(got, truth)
            if truth is not None and got is not None and same(got, truth):
                c["tp"] += 1
                continue
            c["fp"] += got is not None
            c["fn"] += truth is not None
            errors.append(
                {
                    "document": doc.key,
                    "field": f"result:{key}",
                    "kind": "result",
                    "expected": truth,
                    "found": got,
                }
            )
    total = {k: sum(c[k] for c in counts.values()) for k in ("tp", "fp", "fn")}
    return {
        "examples": len(documents), "errors": errors,
        "results": {
            "overall": _prf(total), "groups": {g: _prf(c) for g, c in sorted(counts.items())},
            "numeric_accuracy": _rate(numeric_ok, numeric), "numeric_values": numeric,
            "quotes_in_document": _rate(grounded, quotes), "quotes": quotes,
            "conflicts_recognised": f"{conflicts_ok} of {conflicts}", "titles_correct": f"{titles} of {len(documents)}",
            "domains": sorted({d.domain for d in documents}),
        },
    }  # fmt: skip


def run_all(split: str, save: bool = True) -> dict[str, Any]:
    found = extraction(split)
    decided = scenarios.run()
    checked = dataset_problems.run()
    if save:
        from replicalab.db.models import BenchmarkRun
        from replicalab.db.session import session_scope
        from replicalab.verification.engine import ENGINE_VERSION

        with session_scope() as db:
            db.add(BenchmarkRun(benchmark="Methodology extraction", benchmark_version=VERSION, split=split, subject="Rule-based extractor",
                                subject_version=rules.VERSION, examples=found["examples"], results=found["results"], errors=found["errors"],
                                limitations=LIMITATIONS))  # fmt: skip
            db.add(BenchmarkRun(benchmark="Reproduction decisions", benchmark_version=scenarios.VERSION, split="controlled", subject="Verification engine",
                                subject_version=ENGINE_VERSION, examples=decided["examples"], results=decided["results"], errors=decided["errors"],
                                limitations=scenarios.LIMITATIONS))  # fmt: skip
            db.add(BenchmarkRun(benchmark="Dataset problems", benchmark_version=dataset_problems.VERSION, split="injected", subject="Dataset checks",
                                subject_version=ANALYZER, examples=checked["examples"], results=checked["results"], errors=checked["errors"],
                                limitations=dataset_problems.LIMITATIONS))  # fmt: skip
    return {"extraction": found, "decisions": decided, "datasets": checked}
