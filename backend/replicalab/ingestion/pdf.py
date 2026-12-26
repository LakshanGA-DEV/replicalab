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
from replicalab.ingestion import tables

# Smallest gap between two columns. LaTeX uses 10 points, which becomes 9.96 in the file. The space
# between words stays below 5.
GUTTER = 6.0
_SIGNS = {"±", "×", "−", "·", "∼", "≈", "≤", "≥", "→"}
_NUMBERED = re.compile(r"(?:Table|TABLE|Tab\.)\s*[A-Z]?\.?(?:\d+|[IVX]+)")
_FIGURE = re.compile(r"^(?:Figure|Fig\.)\s*[A-Z]?\d+", re.I)


def _attach_small(words: list[dict[str, Any]]) -> None:
    """Bring raised and lowered characters to the line they belong to, and keep exponents.

    Without this "5 × 10⁻⁴" reads as "5", which looks like a value and is a wrong one.
    """
    large = max((w["size"] for w in words), default=0.0)
    for w in words:
        if w["size"] > 0.85 * large and w["size"] > 7.5:
            continue
        base = next(
            (
                b for b in words
                if b is not w and b["size"] > 1.18 * w["size"] and -1.0 <= w["x0"] - b["x1"] <= 2.0
                and b["top"] - 0.6 * b["size"] < w["top"] and w["bottom"] < b["bottom"] + 0.6 * b["size"]
            ),
            None,
        )  # fmt: skip
        if base is None:
            continue
        raised = w["bottom"] < base["bottom"] - 0.12 * base["size"]
        small = w["text"].replace("−", "-").replace("–", "-")
        started = base["text"].endswith("^-") and re.fullmatch(r"\d+", small)
        if (raised or started) and (
            started
            or (
                re.fullmatch(r"-?\d+|-", small)
                and re.search(r"(?:^|[^\d.])(?:10|2)$|^[Rr]$", base["text"])
            )
        ):
            base["text"] += small if started else "^" + small
            base["x1"] = w["x1"]
            w["text"] = ""
        w["bottom"], w["top"] = base["bottom"], base["top"]
    words[:] = [w for w in words if w["text"]]


def _rows(page: Any) -> list[list[dict[str, Any]]]:
    """Words of the page, grouped into visual rows from top to bottom."""
    # LaTeX files store no spaces, only gaps, so the word gap has to scale with the type size.
    words = [
        w for w in page.extract_words(extra_attrs=["size", "fontname", "upright"], x_tolerance_ratio=0.15)
        # The stamp in the margin of arXiv papers would run into the sentences.
        if w["upright"] or w["x1"] >= 0.12 * page.width
    ]  # fmt: skip
    _attach_small(words)
    rows: list[list[dict[str, Any]]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        # Labels of a figure in the other column can lie between two halves of one row.
        near = [
            (abs(row[0]["bottom"] - w["bottom"]), -i) for i, row in enumerate(rows[-9:])
            if abs(row[0]["bottom"] - w["bottom"]) <= 0.4 * max(w["size"], 1)
        ]  # fmt: skip
        if near:
            rows[-9:][-min(near)[1]].append(w)
        else:
            rows.append([w])
    # Signs come from another font, whose characters can sit on another line than the numbers.
    # Its box starts lower, so of two rows that it touches the upper one is right.
    for lone in [r for r in rows if all(w["text"] in _SIGNS for w in r)]:
        top, bottom = lone[0]["top"], lone[0]["bottom"]
        touching = [
            r for r in rows
            if r is not lone and len(r) > 1 and r[0]["top"] < bottom - 1 and r[0]["bottom"] > top + 1
        ]  # fmt: skip
        if touching:
            min(touching, key=lambda r: r[0]["top"]).extend(lone)
            rows.remove(lone)
    return [_glue(sorted(row, key=lambda w: w["x0"])) for row in rows]


def _margin(page: Any) -> str:
    """Text printed upwards along the left edge, where arXiv puts its number and date."""
    side = [c for c in page.chars if not c["upright"] and c["x1"] < 0.12 * page.width]
    side.sort(key=lambda c: -c["bottom"])
    out, last = "", None
    for c in side:
        if last is not None and last - c["bottom"] > 0.2 * c["size"]:
            out += " "
        out, last = out + c["text"], c["top"]
    return " ".join(out.split())[:200]


def _glue(row: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join pieces of one word or number that were split only because the font changes."""
    out = [row[0]]
    for w in row[1:]:
        prev = out[-1]
        if (
            w["x0"] - prev["x1"] < 0.1 * w["size"]
            and abs(w["size"] - prev["size"]) < 0.6
            and re.search(r"[\w.,%]$", prev["text"])
            and re.match(r"[\w.,%]", w["text"])
        ):
            prev["text"] += w["text"]
            prev["x1"] = max(prev["x1"], w["x1"])
        elif (  # "0.736 4": some journals write a thin space after three decimals.
            re.fullmatch(r"\d*\.\d{3}", prev["text"])
            and re.fullmatch(r"\d{1,3}", w["text"])
            and w["x0"] - prev["x1"] < 0.45 * w["size"]
        ):
            prev["text"] += w["text"]
            prev["x1"] = w["x1"]
        else:
            out.append(w)
    return out


def _lines(rows: list[list[dict[str, Any]]], width: float) -> tuple[list[dict[str, Any]], bool]:
    """Text lines in reading order. A line with a gap over the page's middle is two columns."""
    middle = width / 2
    parsed = []
    for row in rows:
        left = [w for w in row if w["x1"] <= middle + 2]
        right = [w for w in row if w["x0"] >= middle - 2]
        split = len(left) + len(right) == len(row) and (
            not left or not right or right[0]["x0"] - left[-1]["x1"] >= GUTTER
        )
        parsed.append((row, left if split else None, right if split else None))
    # Two columns need enough lines on each side of the gap. The lines of the two sides often
    # have different heights on the page, so they are counted separately.
    beside_left = sum(1 for _, a, _ in parsed if a)
    beside_right = sum(1 for _, _, b in parsed if b)
    crossing = sum(1 for _, a, b in parsed if a is None and b is None)
    two_columns = min(beside_left, beside_right) >= 8 and crossing < 0.8 * max(
        beside_left, beside_right
    )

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
            "in_table": sum(bool(w.get("table")) for w in ws) > 0.5 * len(ws),
            "top": round(ws[0]["top"], 1),
            "bottom": round(max(w["bottom"] for w in ws), 1),
        }

    if not two_columns:
        return [line(row) for row, _, _ in parsed], False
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
    return out + [line(r) for r in block[0]] + [line(r) for r in block[1]], True


def _clean(cell: str | None) -> str:
    return " ".join((cell or "").split())


def _ruled(page: Any) -> list[dict[str, Any]]:
    """Tables with a full grid of lines."""
    out = []
    for found in page.find_tables():
        rows = [[_clean(c) for c in r] for r in found.extract()]
        rows = [r for r in rows if any(r)]
        if len(rows) < 2 or max(len(r) for r in rows) < 2:
            continue
        cells = [c for r in rows for c in r]
        if sum(map(bool, cells)) < 0.5 * len(cells):
            continue
        out.append({"rows": rows, "box": found.bbox})
    return out


def _tables(
    page: Any, rows: list[list[dict[str, Any]]], two_columns: bool, figures: bool
) -> list[dict[str, Any]]:
    rules = [
        (float(e["x0"]), float(e["x1"]), float(e["top"]))
        for e in page.edges
        if e["orientation"] == "h" and e["x1"] - e["x0"] > 10
    ][:3000]
    captioned = tables.read(rows, float(page.width), two_columns, rules)
    values = lambda t: sum(tables.is_value(c) for r in t["rows"] for c in r)
    out = []
    grids = _ruled(page)
    for t in captioned:
        near = [
            (min(abs(t["top"] - g["box"][3]), abs(g["box"][1] - t["top"])), i)
            for i, g in enumerate(grids)
        ]
        if near and min(near)[0] < 70:
            i = min(near)[1]
            if not t["rows"] or values(grids[i]) >= values(t):
                t = {"caption": t["caption"], "rows": grids.pop(i)["rows"], "method": "ruled"}
            else:
                grids.pop(i)
        if t["rows"]:
            out.append({k: t[k] for k in ("caption", "rows", "method")})
        if "box" in t:
            low, high = t["box"]
            grids = [g for g in grids if g["box"][3] < low or g["box"][1] > high]
    # A grid without a caption is kept only where no chart could have drawn it.
    if not figures:
        out += [
            {"caption": "", "rows": g["rows"], "method": "ruled"} for g in grids if values(g) >= 2
        ]
    return out


def read(path: Path, max_pages: int) -> dict[str, Any]:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        if len(pdf.pages) > max_pages:
            raise ValueError(f"too_long:{len(pdf.pages)}")
        pages: list[dict[str, Any]] = []
        for n, page in enumerate(pdf.pages, 1):
            rows = _rows(page)
            _, two_columns = _lines(rows, float(page.width))
            charts = any(_FIGURE.match(tables.text_of(r)) for r in rows)
            found = _tables(page, rows, two_columns, charts)
            lines, _ = _lines(rows, float(page.width))  # Now without the words of the tables.
            figures = [ln["text"] for ln in lines if _FIGURE.match(ln["text"])]
            pages.append(
                {
                    "number": n,
                    "lines": lines,
                    "tables": found,
                    "figures": figures,
                    "images": len(page.images),
                    "margin": _margin(page) if n == 1 else "",
                }
            )
            page.close()
        # A line of text can begin with "Table 3." too. The real caption also has a title.
        titled = {m[0] for p in pages for t in p["tables"] if (m := _NUMBERED.match(t["caption"]))
                  and len(t["caption"]) > m.end() + 3}  # fmt: skip
        for p in pages:
            p["tables"] = [
                t for t in p["tables"]
                if t["caption"].rstrip(" .:") not in titled
            ]  # fmt: skip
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
