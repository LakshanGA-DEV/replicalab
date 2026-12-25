"""PDF reading.

`parse` runs pdfplumber in a separate process with memory, CPU and time limits, because a
PDF is untrusted input. `python -I -m replicalab.ingestion.pdf` is that process.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from replicalab.core.errors import Invalid

_CAPTION = re.compile(r"^(Table|Figure|Fig\.)\s*(\d+|[IVX]+)\s*[.:|\-–—]?\s*(.*)", re.I)


def _lines(page: Any) -> list[dict[str, Any]]:
    """Text lines in reading order. A line with a gap over the page's middle is two columns."""
    # LaTeX files store no spaces, only gaps, so the word gap has to scale with the type size.
    words = page.extract_words(extra_attrs=["size", "fontname"], x_tolerance_ratio=0.15)
    rows: list[list[dict[str, Any]]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        for row in reversed(rows[-3:]):
            if abs(row[0]["bottom"] - w["bottom"]) <= 0.4 * max(w["size"], 1):
                row.append(w)
                break
        else:
            rows.append([w])
    middle = float(page.width) / 2
    parsed = []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        left = [w for w in row if w["x1"] <= middle + 2]
        right = [w for w in row if w["x0"] >= middle - 2]
        split = len(left) + len(right) == len(row) and (
            not left or not right or right[0]["x0"] - left[-1]["x1"] >= 10
        )
        parsed.append((row, left if split else None, right if split else None))
    # Treat the page as two columns only when most lines have text on both sides of the gap.
    both = sum(1 for _, a, b in parsed if a and b)
    crossing = sum(1 for _, a, b in parsed if a is None and b is None)
    two_columns = both >= 8 and both > crossing

    def line(ws: list[dict[str, Any]]) -> dict[str, Any]:
        cells, current = [], [ws[0]]
        for prev, w in zip(ws, ws[1:], strict=False):
            if w["x0"] - prev["x1"] > max(7.0, 0.9 * w["size"]):
                cells.append(" ".join(x["text"] for x in current))
                current = []
            current.append(w)
        cells.append(" ".join(x["text"] for x in current))
        sizes = Counter(round(w["size"], 1) for w in ws for _ in w["text"])
        return {
            "text": " ".join(w["text"] for w in ws),
            "cells": cells,
            "size": sizes.most_common(1)[0][0],
            "bold": all("bold" in w["fontname"].lower() for w in ws),
            "top": round(ws[0]["top"], 1),
            "bottom": round(max(w["bottom"] for w in ws), 1),
        }

    if not two_columns:
        return [line(row) for row, _, _ in parsed]
    out: list[dict[str, Any]] = []
    block: tuple[list[Any], list[Any]] = ([], [])
    for row, a, b in parsed:
        if a is None and b is None:
            out += [line(r) for r in block[0]] + [line(r) for r in block[1]]
            block = ([], [])
            out.append(line(row))
        else:
            if a:
                block[0].append(a)
            if b:
                block[1].append(b)
    return out + [line(r) for r in block[0]] + [line(r) for r in block[1]]


def _clean(cell: str | None) -> str:
    return " ".join((cell or "").split())


def _tables(page: Any, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    captions = [(i, ln, m) for i, ln in enumerate(lines) if (m := _CAPTION.match(ln["text"]))]
    captions = [c for c in captions if c[2].group(1).lower() == "table"]
    tables, used = [], set()
    for found in page.find_tables():
        rows = [[_clean(c) for c in r] for r in found.extract()]
        rows = [r for r in rows if any(r)]
        if len(rows) < 2 or max(len(r) for r in rows) < 2:
            continue
        top, bottom = found.bbox[1], found.bbox[3]
        near = [
            (min(abs(ln["bottom"] - top), abs(ln["top"] - bottom)), i, ln)
            for i, ln, _ in captions
            if i not in used
        ]
        caption = ""
        if near and min(near)[0] < 60:
            _, i, ln = min(near, key=lambda x: x[0])
            used.add(i)
            caption = ln["text"]
        tables.append({"caption": caption, "rows": rows, "method": "ruled"})
    # Tables without ruling lines: read the aligned rows that follow the caption.
    for i, ln, _ in captions:
        if i in used:
            continue
        rows = []
        for following in lines[i + 1 : i + 45]:
            if len(following["cells"]) >= 2:
                rows.append(following["cells"])
            elif rows or _CAPTION.match(following["text"]):
                break
        width = Counter(len(r) for r in rows).most_common(1)[0][0] if rows else 0
        rows = [r for r in rows if len(r) == width]
        if len(rows) >= 2:
            tables.append({"caption": ln["text"], "rows": rows, "method": "aligned"})
    return tables


def read(path: Path, max_pages: int) -> dict[str, Any]:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        if len(pdf.pages) > max_pages:
            raise ValueError(f"too_long:{len(pdf.pages)}")
        pages = []
        for n, page in enumerate(pdf.pages, 1):
            lines = _lines(page)
            figures = [
                ln["text"]
                for ln in lines
                if (m := _CAPTION.match(ln["text"])) and m.group(1).lower().startswith("fig")
            ]
            pages.append(
                {
                    "number": n,
                    "lines": lines,
                    "tables": _tables(page, lines),
                    "figures": figures,
                    "images": len(page.images),
                }
            )
            page.close()
        meta = {k: str(v)[:500] for k, v in (pdf.metadata or {}).items() if v}
    return {"pages": pages, "metadata": meta}


def parse(path: Path, *, max_pages: int, timeout: int, memory_mb: int) -> dict[str, Any]:
    with path.open("rb") as f:
        if b"%PDF-" not in f.read(1024):
            raise Invalid("This file is not a PDF.", code="not_a_pdf")
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-m", "replicalab.ingestion.pdf", str(path), str(max_pages),
             str(memory_mb), str(timeout)],
            capture_output=True,
            timeout=timeout,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
            check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired as exc:
        raise Invalid("Reading this PDF took too long.", code="pdf_timeout") from exc
    if done.returncode != 0:
        reason = done.stderr.decode(errors="replace").strip().splitlines()[-1:] or [""]
        if "too_long" in reason[0]:
            raise Invalid(f"This PDF has more than {max_pages} pages.", code="pdf_too_long")
        if "MemoryError" in reason[0] or done.returncode < 0:
            raise Invalid("Reading this PDF needs too much memory.", code="pdf_memory")
        raise Invalid("This PDF is damaged or encrypted.", code="pdf_unreadable")
    result: dict[str, Any] = json.loads(done.stdout)
    if sum(len(ln["text"]) for p in result["pages"] for ln in p["lines"]) < 200:
        raise Invalid(
            "This PDF has no text layer, so it is probably a scan. Run it through OCR first.",
            code="pdf_no_text",
        )
    return result


def _limit(memory_mb: int, seconds: int) -> None:
    try:
        import resource

        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ImportError, ValueError, OSError):
        pass  # macOS rejects RLIMIT_AS; the parent's timeout still applies


if __name__ == "__main__":
    _limit(int(sys.argv[3]), int(sys.argv[4]))
    json.dump(read(Path(sys.argv[1]), int(sys.argv[2])), sys.stdout)
