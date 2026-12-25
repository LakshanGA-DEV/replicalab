"""HTML and PDF renderers."""

from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from jinja2 import Environment, FileSystemLoader

HERE = Path(__file__).parent
COLORS = {"REPRODUCED": "#047857", "PARTIALLY_REPRODUCED": "#a14d06", "NOT_REPRODUCED": "#b91c1c",
          "BLOCKED": "#57536a", "INCONCLUSIVE": "#57536a"}  # fmt: skip
STATES = {"PASSED": ("Passed", "#047857"), "FAILED": ("Failed", "#b91c1c"),
          "NOT_EVALUABLE": ("Not evaluable", "#57536a")}  # fmt: skip


def _panels(r: dict[str, Any]) -> list[dict[str, Any]]:
    """One small axis per metric. Every axis covers its data and is labelled with its limits."""
    out = []
    for c in r["comparisons"]:
        raw = c["raw"]
        if raw["reproduced"] is None:
            continue
        points = [raw["published"], raw["reproduced"], *raw["values"], *(raw["ci"] or [])]
        points += [raw["published"] - raw["margin"], raw["published"] + raw["margin"]]
        low, high = min(points), max(points)
        pad = (high - low) * 0.08 or abs(high) * 0.05 or 0.01
        out.append({"label": c["label"], "low": low - pad, "high": high + pad, **raw})
    return out


def _tick(value: float, is_fraction: bool) -> str:
    return f"{value * 100:.1f}%" if is_fraction else f"{value:.4g}"


def chart_svg(r: dict[str, Any]) -> str:
    panels = _panels(r)
    if not panels:
        return ""
    left, width, row = 150, 560, 62
    height = row * len(panels) + 10
    parts = [
        f'<figure><svg viewBox="0 0 760 {height}" role="img" aria-label="Published and reproduced '
        'values with tolerance bands" font-family="Inter,Arial,sans-serif" font-size="12">'
    ]
    for i, p in enumerate(panels):
        y = i * row + 26

        def x(v: float, p: dict[str, Any] = p) -> float:
            return round(left + (v - p["low"]) / (p["high"] - p["low"]) * width, 1)

        a, b = x(p["published"] - p["margin"]), x(p["published"] + p["margin"])
        parts.append(
            f'<text x="0" y="{y + 4}" fill="#1c1830" font-weight="600">{escape(p["label"])}</text>'
        )
        parts.append(f'<rect x="{a}" y="{y - 13}" width="{b - a:.1f}" height="26" fill="#ece7f8"/>')
        parts.append(
            f'<line x1="{left}" x2="{left + width}" y1="{y + 16}" y2="{y + 16}" stroke="#b9b3cc"/>'
        )
        for v, anchor in ((p["low"], "start"), (p["high"], "end")):
            parts.append(f'<text x="{x(v)}" y="{y + 30}" fill="#5b5672" font-size="11" '
                         f'text-anchor="{anchor}">{_tick(v, p["is_fraction"])}</text>')  # fmt: skip
        for v in p["values"]:
            parts.append(
                f'<circle cx="{x(v)}" cy="{y}" r="3" fill="none" stroke="#0b69a8" opacity="0.6"/>'
            )
        if p["ci"]:
            parts.append(f'<line x1="{x(p["ci"][0])}" x2="{x(p["ci"][1])}" y1="{y}" y2="{y}" '
                         'stroke="#0b69a8" stroke-width="2"/>')  # fmt: skip
        parts.append(f'<circle cx="{x(p["reproduced"])}" cy="{y}" r="5" fill="#0b69a8"/>')
        parts.append(f'<line x1="{x(p["published"])}" x2="{x(p["published"])}" y1="{y - 13}" y2="{y + 13}" '
                     'stroke="#c2410c" stroke-width="2.5"/>')  # fmt: skip
    parts.append(
        "</svg><figcaption>Orange line: published value. Filled dot and bar: mean of the runs with "
        "its confidence interval. Open dots: single runs. Shaded: tolerance. Each metric has its "
        "own axis, which does not start at zero.</figcaption></figure>"
    )
    return "".join(parts)


@lru_cache
def _environment() -> Environment:
    return Environment(loader=FileSystemLoader(HERE), autoescape=True, trim_blocks=True)


def html(r: dict[str, Any]) -> bytes:
    page = _environment().get_template("template.html").render(r=r, chart=chart_svg(r))
    return page.encode()


@lru_cache
def _fonts() -> None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for name, file in (("Body", "DejaVuSansCondensed"), ("Bold", "DejaVuSansCondensed-Bold"),
                       ("Mono", "DejaVuSansMono")):  # fmt: skip
        pdfmetrics.registerFont(TTFont(name, str(HERE / "fonts" / f"{file}.ttf")))
    pdfmetrics.registerFontFamily(
        "Body", normal="Body", bold="Bold", italic="Body", boldItalic="Bold"
    )


def pdf(r: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
        Paragraph,
        Preformatted,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    _fonts()
    ink, soft, line = "#1c1830", "#5b5672", colors.HexColor("#dcd8e8")
    base = ParagraphStyle("base", fontName="Body", fontSize=9.2, leading=13.2, textColor=ink,
                          spaceAfter=5, splitLongWords=1)  # fmt: skip
    small = ParagraphStyle("small", parent=base, fontSize=7.8, leading=10.6, textColor=soft)
    cell = ParagraphStyle("cell", parent=base, fontSize=7.8, leading=10.2, spaceAfter=0)
    head = ParagraphStyle("head", parent=cell, fontName="Bold", textColor=soft)
    title = ParagraphStyle(
        "title", parent=base, fontName="Bold", fontSize=17, leading=21, spaceAfter=4
    )
    h2 = ParagraphStyle("h2", parent=base, fontName="Bold", fontSize=12.5, leading=16, spaceBefore=13,
                        spaceAfter=5, keepWithNext=1)  # fmt: skip
    h3 = ParagraphStyle("h3", parent=base, fontName="Bold", fontSize=9.6, spaceBefore=7, spaceAfter=3,
                        keepWithNext=1)  # fmt: skip
    mono = ParagraphStyle("mono", parent=base, fontName="Mono", fontSize=6.6, leading=8.6)
    width = A4[0] - 40 * mm

    def P(text: Any, style: ParagraphStyle = base) -> Paragraph:
        return Paragraph(escape(str(text)), style)

    def digest(text: str) -> Paragraph:
        return Paragraph(f'<font name="Mono" size="6.4">{escape(text)}</font>', cell)

    def table(header: list[str], rows: list[list[Any]], widths: list[float]) -> Table:
        body = [[c if isinstance(c, Paragraph) else P(c, cell) for c in row] for row in rows]
        grid = ([[P(h, head) for h in header]] if header else []) + body
        t = Table(grid, colWidths=[w * width for w in widths], repeatRows=1 if header else 0)
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, line), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                               ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6)]))  # fmt: skip
        return t

    def state(key: str) -> Paragraph:
        text, color = STATES[key]
        return Paragraph(f'<font color="{color}" name="Bold">{text}</font>', cell)

    def bullets(items: list[str], empty: str) -> list[Paragraph]:
        return [P(f"•  {i}") for i in items] or [P(empty)]

    s: list[Any] = []
    if r["synthetic"]:
        note = Table([[P("Synthetic demonstration. The paper and the dataset were made for this demonstration. "
                         "The runs and the calculated metrics are real, but they say nothing about any "
                         "published study.", cell)]], colWidths=[width])  # fmt: skip
        note.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#fdba74")),
                                  ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fff7ed"))]))  # fmt: skip
        s += [note, Spacer(1, 8)]
    s.append(P(f"Reproducibility report, version {r['report_version']}. Generated {r['generated_at']} by "
               f"ReplicaLab {r['app_version']}.", small))  # fmt: skip
    paper = r["paper"]
    s.append(P(paper["title"] if paper else r["project"], title))
    if paper:
        bits = [
            paper["authors"],
            str(paper["year"] or ""),
            paper["venue"],
            paper["doi"] and f"DOI {paper['doi']}",
        ]
        s.append(P(". ".join(b for b in bits if b), small))
    color = COLORS[r["outcome"]]
    verdict = Table(
        [[Paragraph(f'<font name="Bold" size="13" color="{color}">{escape(r["outcome_label"])}</font>', base)],
         [P(r["rationale"])]], colWidths=[width],
    )  # fmt: skip
    verdict.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, -1), 4, colors.HexColor(color)),
                                 ("BOX", (0, 0), (-1, -1), 0.5, line), ("LEFTPADDING", (0, 0), (-1, -1), 12)]))  # fmt: skip
    audit = {"CONFIRMED": "confirmed", "CHALLENGED": "challenged"}.get(
        r["audit_verdict"], "not done"
    )
    s += [Spacer(1, 6), verdict, Spacer(1, 6),
          P(f"Independent audit: {audit}. This report documents one reproduction attempt. It is not a "
            "certification.")]  # fmt: skip

    s.append(P("Published and reproduced results", h2))
    if drawing := _chart_pdf(r, width):
        s += [drawing, P("Orange line: published value. Filled dot and bar: mean of the runs with its confidence "
                         "interval. Open dots: single runs. Shaded: tolerance. Each metric has its own axis, which "
                         "does not start at zero.", small)]  # fmt: skip
    s.append(table(["Metric", "Published", "Reproduced", "Difference", "Relative", "Tolerance", "SD", "Interval", "Decision"],
                   [[f"{c['label']} ({c['row']})" if c["row"] else c["label"], c["published"], c["reproduced"], c["difference"], c["relative"], c["tolerance"],
                     c["std"], c["ci"], state(c["state"])] for c in r["comparisons"]],
                   [0.13, 0.1, 0.11, 0.11, 0.09, 0.11, 0.08, 0.15, 0.12]))  # fmt: skip
    s += [Spacer(1, 4), P("Difference is reproduced minus published, in percentage points (pp) for shares. Relative is "
                          "|reproduced − published| ÷ |published| × 100.", small)]  # fmt: skip
    s.append(P("Statistical tests", h3))
    s.append(table(["Metric", "Runs", "p, difference", "p, equivalence", "Gap in SD", "Note"],
                   [[c["label"], c["runs"], c["p"], c["tost"], c["effect"], f"{c['reason']} {c['test_note']}"]
                    for c in r["comparisons"]], [0.14, 0.07, 0.12, 0.13, 0.1, 0.44]))  # fmt: skip
    s += [Spacer(1, 4), P("A large p value in the difference test does not show that two results are equal. "
                          "Equivalence is tested on its own, with two one-sided tests.", small)]  # fmt: skip
    s.append(P("Why this decision", h2))
    s.append(table(["Criterion", "Result", "Weight", "Explanation"],
                   [[c["label"], state(c["state"]), c["level"], c["explanation"]] for c in r["criteria"]],
                   [0.24, 0.13, 0.12, 0.51]))  # fmt: skip
    p = r["protocol"]
    s.append(P("Protocol", h3))
    s.append(P(f"Version {p['version']}, locked {p['locked_at']}."
               + (" It was written after earlier results were visible, so read the outcome as exploratory."
                  if p["after_results"] else "")))  # fmt: skip
    s.append(digest(p["sha256"]))
    s.append(P("Audit findings", h3))
    s += bullets(
        [f"{f['title']}. {f['detail']}" for f in r["audit_findings"]], "No audit was recorded."
    )
    s.append(P("Claims in the paper", h2))
    s += bullets(
        [f"“{c['text']}” ({c['source']})" for c in r["claims"]],
        "No performance claim was extracted.",
    )
    s.append(P(f"Methodology, version {r['methodology_version']}", h2))
    s.append(table(["Item", "Value", "Origin", "Source"],
                   [[f["label"], f["value"], f["state"], f["source"]] for f in r["fields"]], [0.2, 0.4, 0.18, 0.22]))  # fmt: skip
    if r["missing"]:
        s += [P("Not stated in the paper", h3), P(", ".join(r["missing"]) + ".")]
    d = r["dataset"]
    s.append(P("Artifacts", h2))
    repo = r["repository"]
    s.append(table([], [
        ["Dataset", f"{d['name']}, version {d['version']}: {d['rows']} rows, {d['columns']} columns, target {d['target']}"],
        ["Source", d["source"]], ["License", f"{d['license']}. {d['license_note']}"], ["SHA-256", digest(d["sha256"])],
        ["Repository", f"{repo['name']} at {repo['commit']}. License: {repo['license']}" if repo
         else "None. The implementation was reconstructed from the paper."],
    ], [0.18, 0.82]))  # fmt: skip
    if d["checks"]:
        s.append(P("Data warnings", h3))
        s += bullets([f"{c['label']}. {c['explanation']}" for c in d["checks"]], "")
    e = r["experiment"]
    s += [P("Experiment", h2), P(f"Experiment #{e['number']}, {e['name']}. {e['reason']}")]
    s += [P(f"{i}. {x['title']}. {x['detail']}") for i, x in enumerate(e["steps"], 1)]
    s.append(table(["Seed", "State", "Wall time", "Files", "Failure"],
                   [[x["seed"], x["state"], x["wall"], x["artifacts"], x["failure"]] for x in r["runs"]],
                   [0.1, 0.16, 0.14, 0.1, 0.5]))  # fmt: skip
    s += [P("Configuration", h3), table([], [[k, v] for k, v in e["config"]], [0.4, 0.6])]
    env = r["environment"]
    s.append(P("Environment", h3))
    if env:
        packages = ", ".join(f"{k} {v}" for k, v in env["packages"].items())
        lim = env["limits"]
        s.append(table([], [
            ["Isolation", f"{env['isolation']} {env['image']}".strip()], ["Image digest", digest(env["digest"] or "—")],
            ["Python", env["python"] or "not recorded"], ["Packages", packages or "not recorded"],
            ["Hardware", env["hardware"].get("cpu") or "not recorded"],
            ["Limits per run", f"{lim['cpus']} CPU, {lim['memory_mb']} MB memory, {lim['timeout_seconds']} s, no network"],
        ], [0.18, 0.82]))  # fmt: skip
    else:
        s.append(P("No environment was created."))
    logs = [x for x in r["runs"][:3] if x["log"]]
    if logs:
        s.append(P("Last lines of the logs", h3))
        for x in logs:
            wrapped = "\n".join(
                ln[i : i + 118]
                for ln in x["log"].splitlines()
                for i in range(0, max(len(ln), 1), 118)
            )
            s.append(KeepTogether([P(f"Seed {x['seed']}", small), Preformatted(wrapped, mono)]))
    s.append(P("Deviations from the paper", h2))
    if r["deviations"]:
        shown = lambda v, none: none if v is None else str(v)
        s.append(table(["Setting", "Paper", "Used", "Reason"],
                       [[x["path"], shown(x["paper_value"], "not stated"), shown(x["value"], "library default"), x["note"]]
                        for x in r["deviations"]], [0.25, 0.15, 0.2, 0.4]))  # fmt: skip
    else:
        s.append(P("None were recorded."))
    s.append(P("Limitations", h2))
    s += bullets(r["limitations"], "None were recorded.")
    s.append(P("Traceability", h2))
    if not r["lineage_complete"]:
        s.append(P("This chain has a gap. At least one required link is missing."))
    s.append(table(["Step", "Present", "Record", "SHA-256"],
                   [[x["step"], "yes" if x["present"] else "not used" if x["optional"] else "missing", x["detail"],
                     digest(x["digest"])] for x in r["lineage"]], [0.17, 0.1, 0.36, 0.37]))  # fmt: skip

    def footer(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Body", 7.5)
        canvas.setFillColor(colors.HexColor(soft))
        label = "Synthetic demonstration. " if r["synthetic"] else ""
        canvas.drawString(20 * mm, 11 * mm, f"{label}{r['project'][:80]}")
        canvas.drawRightString(A4[0] - 20 * mm, 11 * mm, f"Page {doc.page}")
        canvas.restoreState()

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                            bottomMargin=20 * mm, title=f"Reproducibility report: {r['project']}", author="ReplicaLab")  # fmt: skip
    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def _chart_pdf(r: dict[str, Any], width: float) -> Any:
    from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
    from reportlab.lib.colors import HexColor

    panels = _panels(r)
    if not panels:
        return None
    row, left = 40, 92
    d = Drawing(width, row * len(panels) + 6)
    blue, orange = HexColor("#0b69a8"), HexColor("#c2410c")
    for i, p in enumerate(panels):
        y = row * (len(panels) - i) - 14

        def x(v: float, p: dict[str, Any] = p) -> float:
            return float(left + (v - p["low"]) / (p["high"] - p["low"]) * (width - left - 4))

        d.add(
            String(0, y - 3, p["label"], fontName="Bold", fontSize=8, fillColor=HexColor("#1c1830"))
        )
        a, b = x(p["published"] - p["margin"]), x(p["published"] + p["margin"])
        d.add(Rect(a, y - 8, b - a, 16, fillColor=HexColor("#ece7f8"), strokeColor=None))
        d.add(
            Line(left, y - 10, width - 4, y - 10, strokeColor=HexColor("#b9b3cc"), strokeWidth=0.6)
        )
        for v, anchor in ((p["low"], "start"), (p["high"], "end")):
            d.add(String(x(v), y - 19, _tick(v, p["is_fraction"]), fontName="Body", fontSize=6.8,
                         textAnchor=anchor, fillColor=HexColor("#5b5672")))  # fmt: skip
        for v in p["values"]:
            d.add(Circle(x(v), y, 2, fillColor=None, strokeColor=blue, strokeWidth=0.6))
        if p["ci"]:
            d.add(Line(x(p["ci"][0]), y, x(p["ci"][1]), y, strokeColor=blue, strokeWidth=1.4))
        d.add(Circle(x(p["reproduced"]), y, 3.2, fillColor=blue, strokeColor=None))
        d.add(
            Line(
                x(p["published"]),
                y - 8,
                x(p["published"]),
                y + 8,
                strokeColor=orange,
                strokeWidth=1.8,
            )
        )
    return d
