"""Typesets a small paper as a real PDF, for the demonstration and the extraction benchmark."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape


@dataclass
class PaperSpec:
    title: str
    authors: list[str]
    note: str
    abstract: str
    sections: list[tuple[str, list[Any]]] = field(default_factory=list)


@dataclass
class TableSpec:
    caption: str
    rows: list[list[str]]
    ruled: bool = False


def build(spec: PaperSpec) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    body = ParagraphStyle("b", fontName="Times-Roman", fontSize=10.5, leading=14, spaceAfter=7)
    title = ParagraphStyle(
        "t", fontName="Times-Bold", fontSize=17, leading=21, spaceAfter=8, alignment=1
    )
    center = ParagraphStyle("c", parent=body, alignment=1)
    small = ParagraphStyle("s", parent=center, fontSize=9, leading=12)
    heading = ParagraphStyle(
        "h", fontName="Times-Bold", fontSize=12.5, leading=16, spaceBefore=10, spaceAfter=5
    )
    flow: list[Any] = [
        Paragraph(escape(spec.title), title),
        Paragraph(escape(", ".join(spec.authors)), center),
        Paragraph(escape(spec.note), small),
        Paragraph("Abstract", heading),
        Paragraph(escape(spec.abstract), body),
    ]
    for name, blocks in spec.sections:
        flow.append(Paragraph(escape(name), heading))
        for b in blocks:
            if isinstance(b, TableSpec):
                t = Table(b.rows, hAlign="LEFT", colWidths=None)
                rules = [("FONT", (0, 0), (-1, -1), "Times-Roman", 9.5), ("FONT", (0, 0), (-1, 0), "Times-Bold", 9.5),
                         ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 14)]  # fmt: skip
                if b.ruled:
                    rules.append(("GRID", (0, 0), (-1, -1), 0.5, colors.black))
                else:
                    rules += [("LINEABOVE", (0, 0), (-1, 0), 0.9, colors.black),
                              ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                              ("LINEBELOW", (0, -1), (-1, -1), 0.9, colors.black)]  # fmt: skip
                t.setStyle(TableStyle(rules))
                flow += [Paragraph(escape(b.caption), body), t, Spacer(1, 10)]
            else:
                flow.append(Paragraph(escape(b), body))
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=25 * mm, rightMargin=25 * mm, topMargin=22 * mm,
                            bottomMargin=22 * mm, title=spec.title, author=", ".join(spec.authors), invariant=1)  # fmt: skip
    doc.build(flow)
    return out.getvalue()
