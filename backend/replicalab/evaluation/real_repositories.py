"""The repository inspector measured on public training scripts. Their code is read, never run."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path
from typing import Any

import yaml

from replicalab.artifacts import repository
from replicalab.core.errors import Invalid
from replicalab.evaluation.real_papers import SOURCE, _rates
from replicalab.extraction.catalogue import HYPERPARAMETER_PREFIX

SPLITS = ("code-chosen", "code-random")
LIMITATIONS = [
    "Only the first run on the randomly drawn set is a fair estimate. The errors were then used to improve the inspector.",
    "36 training scripts, mostly examples and tutorials. Large projects that spread their settings over many files are harder.",
    "Values that only exist while a program runs, such as a size read from the data, can never be found by reading code.",
]  # fmt: skip


def load() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((Path(__file__).parent / "repositories.yaml").read_text())
    return data


def archive(source: dict[str, Any], folder: Path | None) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for path, digest in source["files"].items():
            name = f"{source['repository']}/{path}".replace("/", "__")
            kept = folder / name if folder else None
            if kept and kept.exists():
                data = kept.read_bytes()
            else:
                url = f"https://raw.githubusercontent.com/{source['repository']}/{source['commit']}/{path}"
                data = SOURCE.get(url, max_bytes=2 * 1024 * 1024).body
                if kept:
                    kept.write_bytes(data)
            if hashlib.sha256(data).hexdigest() != digest:
                raise Invalid(f"{name}: the published file has changed.", code="file_changed")
            z.writestr(path, data)
    return out.getvalue()


def _listed(value: Any, values: list[Any]) -> bool:
    if isinstance(value, bool | list) or any(isinstance(v, bool | list) for v in values):
        return value in values
    return any(repository._same(value, v) for v in values)


def found_in(inspection: dict[str, Any]) -> dict[str, list[Any]]:
    """Each setting with its different values, named as in the answers."""
    out: dict[str, list[Any]] = {}
    pairs = [
        (v["key"].removeprefix(HYPERPARAMETER_PREFIX), v["value"]) for v in inspection["values"]
    ]
    pairs += [("model", m["model"]) for m in inspection["models"] if m["model"] != "custom_network"]
    for key, value in pairs:
        if not _listed(value, out.setdefault(key, [])):
            out[key].append(value)
    return out


def score(sources: list[dict[str, Any]], folder: Path | None = None) -> dict[str, Any]:
    skipped = set(load()["not_scored"])
    right = extracted = expected = 0
    groups, errors = {}, []
    for source in sources:
        found = found_in(repository.inspect(archive(source, folder)))
        uses, also = source["uses"], source.get("also", {})
        sums = [0, 0, 0]
        for key, wanted in uses.items():
            for value in wanted:
                ok = _listed(value, found.get(key, []))
                sums = [sums[0] + ok, sums[1] + ok, sums[2] + 1]
                if not ok:
                    errors.append({"document": source["repository"], "field": key, "kind": "missing",
                                   "expected": value, "found": None})  # fmt: skip
        for key, values in found.items():
            for value in values if key not in skipped else []:
                if not _listed(value, uses.get(key, [])) and not _listed(value, also.get(key, [])):
                    sums[1] += 1
                    errors.append({"document": source["repository"], "field": key, "kind": "wrong",
                                   "expected": None, "found": value})  # fmt: skip
        groups[f"{source['repository']}: {next(iter(source['files']))}"] = _rates(*sums)
        right, extracted, expected = right + sums[0], extracted + sums[1], expected + sums[2]
    return {
        "examples": len(sources), "errors": errors,
        "results": {"overall": _rates(right, extracted, expected), "groups": groups},
    }  # fmt: skip


def first_run(split: str) -> dict[str, Any]:
    r = load()["first_runs"][split]
    return _rates(r["right"], r["extracted"], r["values"])


def run_all(folder: Path | None = None, save: bool = True) -> dict[str, Any]:
    data, found = load(), {}
    for split in SPLITS:
        found[split] = score([s for s in data["sources"] if s["split"] == split], folder)
        found[split]["results"]["first_run"] = first_run(split)
    if save:
        from replicalab.db.models import BenchmarkRun
        from replicalab.db.session import session_scope

        with session_scope() as db:
            for split, r in found.items():
                db.add(BenchmarkRun(benchmark="Public repositories", benchmark_version=data["version"], split=split,
                                    subject="Repository inspector", subject_version=repository.INSPECTOR,
                                    examples=r["examples"], results=r["results"], errors=r["errors"],
                                    limitations=LIMITATIONS))  # fmt: skip
    return found
