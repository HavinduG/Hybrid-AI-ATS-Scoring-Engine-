"""Generate the parsing-v2 evaluation dataset (Phase 2.1).

Usage (from the project root)::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\generate_parsing_dataset_v2.py --splits development validation
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\generate_parsing_dataset_v2.py --splits test     # only after the code freeze
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\generate_parsing_dataset_v2.py --splits ocr

What is new compared with parsing-v1:

* **Drawing order is independent of reading order.** The reportlab layout engine records
  every text draw as a deferred operation. The ground truth is written in logical order
  when the content is laid out; the operations are then emitted in a chosen *drawing
  order* (logical, reverse, seeded random, right column first, row by row across
  columns, headings last, dates last, running header/footer at other stages, tables
  column-major). Variants of one document differ only in drawing order and are checked
  to render pixel-identical pages.
* **Several PDF producers:** reportlab (canvas), Microsoft Edge / Chromium (HTML + CSS
  printed to PDF; DOM order can differ from visual order through CSS grid/flex ``order``),
  and Microsoft Word (DOCX exported to PDF). Native DOCX documents are produced with
  python-docx. Scanned documents are rasterised from native pages (pypdfium2 + Pillow).
* **New fictional candidates for every document** (``personas_v2.make_persona``), so a
  candidate never appears in two splits.

The ground truth is built from each template's specification, never from parser
output. Every record is ``review_status = "unreviewed"`` until a person reviews it.
Automatic checks (content presence via pypdf, page count, pixel equality of drawing-order
variants) are recorded separately and do **not** verify reading order.

Reading-order conventions (same as parsing-v1): full-width content above/below columns in
vertical order; columns left first, top to bottom; items on one row (title | date,
date | title, organisation | location) left to right; tables and unruled grids row by
row; a running header first and a footer last on each page; DOCX text boxes after the
paragraph they are anchored to.

Producers other than reportlab need Windows tools that are present on the development
machine: Microsoft Edge (HTML to PDF) and Microsoft Word (DOCX to PDF, via COM). Their
outputs are committed; Edge and Word PDFs embed creation dates, so regenerating them is
content-identical but not byte-identical. reportlab, python-docx and raster outputs are
byte-identical on regeneration.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import random
import shutil
import subprocess
import sys
import tempfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from docx.enum.section import WD_SECTION
from generate_parsing_dataset import (
    BUL,
    DASH,
    FONT_DIR,
    GroundTruth,
    H,
    W,
    add_field_hyperlink,
    add_hyperlink,
    add_text_box,
    date_range,
    logo_png,
    new_docx,
    save_docx,
    set_columns,
)
from personas import Persona
from personas_v2 import make_persona
from reportlab.lib import colors
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evaluation" / "datasets" / "parsing_v2"
DATASET_VERSION = "parsing-v2.0.0"
GENERATOR_VERSION = "2.0.0"
GROUND_TRUTH_VERSION = "2.0.0"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

for _name, _file in (("Georgia-Italic", "georgiai.ttf"),):
    pdfmetrics.registerFont(TTFont(_name, str(FONT_DIR / _file)))

# =========================================================================== reportlab engine


@dataclass
class TextOp:
    seq: int
    page: int
    x: float
    y: float
    text: str
    font: str
    size: float
    align: str
    color: colors.Color
    role: str
    region: float
    cell: tuple[int, int] | None = None


ORDERS = (
    "logical",
    "reverse",
    "random",
    "right_first",
    "rows_across",
    "headings_last",
    "dates_last",
    "running_first_last",
    "table_column_major",
)


class Doc:
    """reportlab canvas whose text draws are deferred and emitted in a chosen order.

    Graphics (rules, fills, images, link annotations) are drawn immediately; text is
    emitted at the end of each page, so text always sits above graphics and every
    drawing order renders the same page.
    """

    def __init__(
        self,
        path: Path,
        gt: GroundTruth,
        *,
        order: str = "logical",
        seed: int = 0,
        running: tuple[str, int] | None = None,
        first_page_header: bool = True,
    ) -> None:
        self.c = rl_canvas.Canvas(str(path), pagesize=(W, H), invariant=1)
        self.c.setTitle("Synthetic CV")
        self.c.setAuthor("ATS engine dataset generator v2")
        self.gt = gt
        self.order = order
        self.rnd = random.Random(seed)
        self.ops: list[TextOp] = []
        self.seq = 0
        self.page = 1
        self.region = 0.0
        self.running = running  # (name, total pages)
        if running and first_page_header:
            self._running_header()

    # ---- primitives -----------------------------------------------------------------
    def text(
        self,
        x: float,
        y: float,
        text: str,
        font: str,
        size: float,
        *,
        align: str = "left",
        color: colors.Color = colors.black,
        role: str = "body",
        record: bool = True,
        cell: tuple[int, int] | None = None,
    ) -> None:
        self.ops.append(
            TextOp(
                self.seq, self.page, x, y, text, font, size, align, color, role, self.region, cell
            )
        )
        self.seq += 1
        if record:
            self.gt.seg(text)

    def width(self, text: str, font: str, size: float) -> float:
        return pdfmetrics.stringWidth(text, font, size)

    def link(
        self, x: float, y: float, text: str, url: str, font: str, size: float, align: str = "left"
    ) -> None:
        w = self.width(text, font, size)
        x0 = x - w if align == "right" else (x - w / 2 if align == "center" else x)
        self.text(
            x, y, text, font, size, align=align, color=colors.HexColor("#1a4f9c"), role="link"
        )
        self.c.linkURL(url, (x0, H - y - 2, x0 + w, H - y + size), relative=0)
        self.gt.links.append(url)
        self.gt.labels.add("hyperlinks")

    def rule(
        self, x0: float, x1: float, y: float, color: str = "#888888", width: float = 0.6
    ) -> None:
        self.c.setStrokeColor(colors.HexColor(color))
        self.c.setLineWidth(width)
        self.c.line(x0, H - y, x1, H - y)

    def rect(self, x: float, top: float, w: float, h: float, fill: str) -> None:
        self.c.setFillColor(colors.HexColor(fill))
        self.c.rect(x, H - top - h, w, h, stroke=0, fill=1)
        self.c.setFillColor(colors.black)

    def image(self, data: bytes, x: float, top: float, w: float, h: float) -> None:
        self.c.drawImage(ImageReader(io.BytesIO(data)), x, H - top - h, w, h)

    # ---- pages ------------------------------------------------------------------------
    def _running_header(self) -> None:
        assert self.running
        self.region = 0.0
        self.text(
            48, 26, f"{self.running[0]} {DASH} Curriculum Vitae", "Arial-Italic", 8, role="header"
        )

    def _running_footer(self) -> None:
        assert self.running
        self.region = 0.0
        self.text(
            W / 2,
            H - 22,
            f"Page {self.page} of {self.running[1]}",
            "Arial",
            8,
            align="center",
            role="footer",
        )

    def new_page(self) -> None:
        if self.running:
            self._running_footer()
        self._emit()
        self.c.showPage()
        self.page += 1
        if self.running:
            self._running_header()

    def save(self) -> None:
        if self.running:
            self._running_footer()
        self._emit()
        self.c.showPage()
        self.c.save()

    def _ordered(self) -> list[TextOp]:
        ops = sorted(self.ops, key=lambda o: o.seq)
        o = self.order
        if o == "logical":
            return ops
        if o == "reverse":
            return ops[::-1]
        if o == "random":
            ops = ops[:]
            self.rnd.shuffle(ops)
            return ops
        if o == "right_first":
            return sorted(ops, key=lambda t: (-t.region, t.seq))
        if o == "rows_across":
            return sorted(ops, key=lambda t: (round(t.y), t.x))
        if o == "headings_last":
            return [t for t in ops if t.role != "heading"] + [t for t in ops if t.role == "heading"]
        if o == "dates_last":
            return [t for t in ops if t.role != "date"] + [t for t in ops if t.role == "date"]
        if o == "running_first_last":
            # footer drawn first, header drawn last
            return (
                [t for t in ops if t.role == "footer"]
                + [t for t in ops if t.role not in ("header", "footer")]
                + [t for t in ops if t.role == "header"]
            )
        if o == "table_column_major":
            cells = sorted((t for t in ops if t.cell), key=lambda t: (t.cell[1], t.cell[0]))  # type: ignore[index]
            return cells + [t for t in ops if not t.cell]
        raise ValueError(o)

    def _emit(self) -> None:
        for op in self._ordered():
            self.c.setFont(op.font, op.size)
            self.c.setFillColor(op.color)
            if op.align == "right":
                self.c.drawRightString(op.x, H - op.y, op.text)
            elif op.align == "center":
                self.c.drawCentredString(op.x, H - op.y, op.text)
            else:
                self.c.drawString(op.x, H - op.y, op.text)
        self.c.setFillColor(colors.black)
        self.ops = []


@dataclass(frozen=True)
class Spec:
    header: str = "left"  # left | centered | split | banner
    body: str = "single"  # single | sidebar_left | sidebar_right | two_equal | banded | three_band
    entry: str = "title_date_right"  # title_date_right | date_left_col | stacked | inline
    skills: str = "comma"  # comma | bullets | grid | ruled
    font: str = "Arial"  # Arial | Times | Calibri | Georgia
    size: float = 9.5
    margin: float = 50.0
    heading_style: str = "caps_rule"  # caps_rule | title_bold | color_caps
    location_row: bool = True
    decor: bool = False
    multipage: bool = False
    sidebar_width: float = 165.0
    edu_date_right: bool = True


class Layout:
    """Lays out a persona according to a Spec, recording ground truth in logical order."""

    def __init__(self, doc: Doc, p: Persona, spec: Spec, gt: GroundTruth) -> None:
        self.d, self.p, self.s, self.gt = doc, p, spec, gt
        self.f = spec.font
        self.b = f"{spec.font}-Bold"
        self.i = f"{spec.font}-Italic"
        self.size = spec.size
        self.lead = spec.size * 1.34

    # ---- building blocks ---------------------------------------------------------------
    def heading(self, x: float, w: float, y: float, text: str) -> float:
        s = self.s.heading_style
        y += 13 + self.size
        if s == "caps_rule":
            self.d.text(x, y, text.upper(), self.b, self.size + 1.5, role="heading")
            self.d.rule(x, x + w, y + 4)
            return y + 6
        if s == "color_caps":
            self.d.text(
                x,
                y,
                text.upper(),
                self.b,
                self.size + 1,
                color=colors.HexColor("#1f4e79"),
                role="heading",
            )
            return y + 3
        self.d.text(x, y, text, self.b, self.size + 3, role="heading")
        return y + 3

    def para(
        self,
        x: float,
        w: float,
        y: float,
        text: str,
        *,
        bullet: bool = False,
        font: str | None = None,
    ) -> float:
        font = font or self.f
        indent = 10.0 if bullet else 0.0
        for k, ln in enumerate(simpleSplit(text, font, self.size, w - indent)):
            y += self.lead
            if bullet and k == 0:
                self.d.text(x, y, BUL, font, self.size, record=False)
            self.d.text(x + indent, y, ln, font, self.size, record=False)
        self.gt.seg(f"{BUL} {text}" if bullet else text)
        return y

    def fit(
        self, x: float, w: float, y: float, text: str, font: str, size: float, **kw: object
    ) -> float:
        """One line of text if it fits the column, otherwise a wrapped paragraph (one GT
        segment either way). Returns the new baseline."""
        if self.d.width(text, font, size) <= w:
            self.d.text(x, y, text, font, size, **kw)  # type: ignore[arg-type]
            return y
        lines = simpleSplit(text, font, size, w)
        for k, ln in enumerate(lines):
            self.d.text(x, y + k * self.lead, ln, font, size, record=False)
        self.gt.seg(text)
        return y + (len(lines) - 1) * self.lead

    def row(
        self,
        x: float,
        w: float,
        y: float,
        left: str,
        lfont: str,
        lsize: float,
        right: str,
        rsize: float,
        rrole: str = "date",
    ) -> None:
        need = self.d.width(left, lfont, lsize) + self.d.width(right, self.f, rsize) + 10
        if need > w:
            raise RuntimeError(f"row does not fit ({need:.0f} > {w:.0f}pt): {left!r} | {right!r}")
        self.d.text(x, y, left, lfont, lsize, role="title")
        self.d.text(x + w, y, right, self.f, rsize, align="right", role=rrole)

    def entry(self, x: float, w: float, y: float, job: object) -> float:
        d, s = self.d, self.s
        dr = date_range(job.start, job.end)  # type: ignore[attr-defined]
        title, org, loc = job.title, job.org, job.location  # type: ignore[attr-defined]
        self.gt.crit("job_title", title)
        self.gt.crit("organisation", org)
        self.gt.crit("date_range", dr)
        small = self.size - 0.5
        if s.entry == "title_date_right":
            y += self.lead + 3
            self.row(x, w, y, title, self.b, self.size + 0.5, dr, small)
            y += self.lead
            if s.location_row:
                self.row(x, w, y, org, self.i, small, loc, small)
            else:
                y = self.fit(x, w, y, f"{org}, {loc}", self.i, small)
        elif s.entry == "date_left_col":
            dw = 108.0
            y += self.lead + 3
            d.text(x, y, dr, self.f, self.size - 1, role="date")
            y = self.fit(x + dw, w - dw, y, title, self.b, self.size + 0.5, role="title")
            y += self.lead
            y = self.fit(x + dw, w - dw, y, f"{org}, {loc}", self.i, small)
            x, w = x + dw, w - dw
        elif s.entry == "stacked":
            y += self.lead + 3
            y = self.fit(x, w, y, title, self.b, self.size + 0.5, role="title")
            y += self.lead
            y = self.fit(x, w, y, f"{org} {BUL} {loc}", self.i, small)
            y += self.lead
            d.text(x, y, dr, self.f, small, role="date")
        else:  # inline
            y += self.lead + 3
            y = self.fit(x, w, y, f"{title}, {org}", self.b, self.size, role="title")
            y += self.lead
            y = self.fit(x, w, y, f"{loc} | {dr}", self.f, small, role="date")
        for bl in job.bullets:  # type: ignore[attr-defined]
            y = self.para(x + 4, w - 4, y, bl, bullet=True)
        return y

    def education(self, x: float, w: float, y: float) -> float:
        y = self.heading(x, w, y, "Education")
        for e in self.p.education:
            self.gt.crit("degree", e.degree)
            self.gt.crit("institution", e.institution)
            years = f"{e.start} {DASH} {e.end}"
            if self.s.edu_date_right and w > 260:
                y += self.lead + 2
                self.row(x, w, y, e.degree, self.b, self.size, years, self.size - 0.5)
                y += self.lead
                y = self.fit(x, w, y, e.institution, self.i, self.size - 0.5)
            else:
                y = self.para(x, w, y + 2, e.degree, font=self.b)
                y = self.para(x, w, y, f"{e.institution}, {years}")
        return y

    def skills(self, x: float, w: float, y: float) -> float:
        y = self.heading(x, w, y, "Skills")
        items = list(self.p.skills)
        for sk in items:
            self.gt.crit("skill", sk)
        style = self.s.skills
        if style == "comma":
            return self.para(x, w, y, ", ".join(items))
        if style == "bullets":
            for sk in items:
                y = self.para(x, w, y, sk, bullet=True)
            return y
        ncols = 3 if w > 300 else 2
        widest = max(self.d.width(item, self.f, self.size) for item in items)
        while ncols > 1 and widest > w / ncols - 8:
            ncols -= 1  # fewer grid columns when the longest item does not fit
        colw = w / ncols
        rows = [items[i : i + ncols] for i in range(0, len(items), ncols)]
        if style == "grid":
            self.gt.labels.add("unruled_table")
            for row in rows:
                y += self.lead + 1
                for c, item in enumerate(row):
                    if self.d.width(item, self.f, self.size) > colw - 8:
                        raise RuntimeError(f"grid item too wide: {item!r}")
                    self.d.text(x + c * colw, y, item, self.f, self.size, cell=None, role="grid")
            return y
        # ruled table: own drawing so that cell text can be drawn in any order
        self.gt.labels.add("tables")
        rh = self.lead + 7
        top = y + 6
        for r, row in enumerate(rows):
            for c, item in enumerate(row):
                self.d.text(
                    x + c * colw + 4,
                    top + r * rh + rh - 5,
                    item,
                    self.f,
                    self.size,
                    cell=(r, c),
                    role="cell",
                )
        bottom = top + len(rows) * rh
        for r in range(len(rows) + 1):
            self.d.rule(x, x + w, top + r * rh, "#444444", 0.7)
        for c in range(ncols + 1):
            self.d.c.setStrokeColor(colors.HexColor("#444444"))
            self.d.c.line(x + c * colw, H - top, x + c * colw, H - bottom)
        return bottom + 2

    def certifications(self, x: float, w: float, y: float) -> float:
        y = self.heading(x, w, y, "Certifications")
        for cert in self.p.certifications:
            self.gt.crit("certification", cert)
            y = self.para(x, w, y, cert, bullet=True)
        return y

    def languages(self, x: float, w: float, y: float) -> float:
        y = self.heading(x, w, y, "Languages")
        return self.para(x, w, y, ", ".join(self.p.languages))

    def summary(self, x: float, w: float, y: float) -> float:
        y = self.heading(x, w, y, "Profile" if self.s.heading_style == "title_bold" else "Summary")
        return self.para(x, w, y, self.p.summary)

    def experience(self, x: float, w: float, y: float) -> float:
        y = self.heading(x, w, y, "Experience")
        for job in self.p.jobs:
            y = self.entry(x, w, y, job)
        return y

    # ---- header ----------------------------------------------------------------------
    def header(self, x: float, w: float, y: float) -> float:
        p, d, s = self.p, self.d, self.s
        self.gt.crit("name", p.name)
        self.gt.crit("email", p.email)
        self.gt.crit("phone", p.phone)
        contact = f"{p.email}  {BUL}  {p.phone}  {BUL}  {p.location}"
        if s.header in ("left", "centered"):
            align = "left" if s.header == "left" else "center"
            ax = x if align == "left" else x + w / 2
            y += 24
            d.text(ax, y, p.name, self.b, 21, align=align, role="heading")
            y += 17
            d.text(ax, y, p.title, self.f, 12, align=align)
            y += 15
            d.text(ax, y, contact, self.f, self.size - 0.5, align=align)
            for label, url in p.links:
                y += 12
                d.link(ax, y, label, url, self.f, self.size - 0.5, align=align)
            return y + 4
        if s.header == "split":
            d.text(x, y + 26, p.name, self.b, 21, role="heading")
            d.text(x, y + 44, p.title, self.f, 12)
            ry = y + 12
            for item in (p.email, p.phone, p.location):
                d.text(x + w, ry, item, self.f, self.size - 0.5, align="right")
                ry += 12.5
            for label, url in p.links:
                d.link(x + w, ry, label, url, self.f, self.size - 0.5, align="right")
                ry += 12.5
            return max(y + 50, ry) + 2
        # banner
        d.rect(0, 0, W, 92, "#243b55")
        d.text(x, 46, p.name, self.b, 22, color=colors.white, role="heading")
        d.text(x, 68, p.title, self.f, 12, color=colors.HexColor("#dfe7f0"))
        y = 92 + 18
        d.text(x, y, contact, self.f, self.size - 0.5)
        for label, url in p.links:
            y += 12
            d.link(x, y, label, url, self.f, self.size - 0.5)
        return y + 2

    # ---- pages -----------------------------------------------------------------------
    def render(self) -> None:
        s, d = self.s, self.d
        m = s.margin
        X0, X1 = m, W - m
        full = X1 - X0
        d.region = X0
        y = self.header(X0, full, 34 if s.header != "banner" else 0)
        if s.decor:
            d.image(logo_png(zlib.crc32(self.p.key.encode()) % 997, 60), X1 - 22, 14, 18, 18)
        gap = 24.0
        if s.body == "single":
            y = self.summary(X0, full, y)
            y = self.experience(X0, full, y)
            if s.multipage:
                d.new_page()
                y = 40
            y = self.education(X0, full, y)
            y = self.skills(X0, full, y)
            y = self.certifications(X0, full, y)
            y = self.languages(X0, full, y)
            self.gt.labels.add("single_column")
        elif s.body in ("sidebar_left", "sidebar_right"):
            sw = s.sidebar_width
            mw = full - sw - gap
            side_x = X0 if s.body == "sidebar_left" else X1 - sw
            main_x = X0 + sw + gap if s.body == "sidebar_left" else X0
            top = y + 4
            if s.decor:
                d.rect(side_x - 8, top, sw + 16, H - top - 30, "#eef2f6")

            def side() -> float:
                d.region = side_x
                yy = self.skills(side_x, sw, top)
                yy = self.certifications(side_x, sw, yy)
                yy = self.languages(side_x, sw, yy)
                if not s.multipage:
                    yy = self.education(side_x, sw, yy)
                return yy

            def main() -> float:
                d.region = main_x
                yy = self.summary(main_x, mw, top)
                return self.experience(main_x, mw, yy)

            parts = (side, main) if s.body == "sidebar_left" else (main, side)
            ends = [fn() for fn in parts]
            y = max(ends)
            self.gt.labels.add("multi_column")
            if s.multipage:
                d.new_page()
                d.region = X0
                self.education(X0, full, 40)
        elif s.body == "two_equal":
            cw = (full - gap) / 2
            top = y + 4
            d.region = X0
            ly = self.experience(X0, cw, self.summary(X0, cw, top))
            d.region = X0 + cw + gap
            rx = X0 + cw + gap
            ry = self.languages(
                rx,
                cw,
                self.certifications(rx, cw, self.skills(rx, cw, self.education(rx, cw, top))),
            )
            y = max(ly, ry)
            self.gt.labels.add("multi_column")
        elif s.body == "banded":
            cw = (full - gap) / 2
            y = self.summary(X0, full, y)
            top = y + 2
            d.region = X0
            a = self.skills(X0, cw, top)
            d.region = X0 + cw + gap
            b = self.certifications(X0 + cw + gap, cw, top)
            d.region = X0
            y = self.experience(X0, full, max(a, b))
            top = y + 2
            a = self.education(X0, cw, top)
            d.region = X0 + cw + gap
            b = self.languages(X0 + cw + gap, cw, top)
            y = max(a, b)
            self.gt.labels.add("multi_column")
        elif s.body == "three_band":
            cw = (full - 2 * gap) / 3
            y = self.summary(X0, full, y)
            top = y + 2
            ends = []
            for k, fn in enumerate((self.skills, self.certifications, self.languages)):
                d.region = X0 + k * (cw + gap)
                ends.append(fn(X0 + k * (cw + gap), cw, top))
            d.region = X0
            y = self.experience(X0, full, max(ends))
            y = self.education(X0, full, y)
            self.gt.labels.add("multi_column")
        else:
            raise ValueError(s.body)
        if y > H - 34:
            raise RuntimeError(f"content overflows the page ({y:.0f}pt) for {self.p.key} {s}")
        if s.multipage:
            self.gt.labels.add("header_footer_text")
        if s.decor:
            self.gt.labels.add("images")


def render_reportlab(
    path: Path, p: Persona, gt: GroundTruth, spec: Spec, order: str, seed: int
) -> None:
    pages = 2 if spec.multipage else 1
    doc = Doc(
        path,
        gt,
        order=order,
        seed=seed,
        running=(p.name, pages) if spec.multipage else None,
        first_page_header=spec.header != "banner",
    )
    Layout(doc, p, spec, gt).render()
    doc.save()
    gt.page_classes = {n: "text" for n in range(1, pages + 1)}


# =========================================================================== Chromium (Edge)


@dataclass(frozen=True)
class HtmlSpec:
    body: str = "single"  # single | sidebar_left | sidebar_right | two_equal
    header: str = "left"  # left | centered
    entry: str = "title_date_right"  # title_date_right | date_left_col | stacked
    font: str = "Arial"
    size: float = 9.5


CSS = """
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; font-family: '%(font)s', sans-serif; font-size: %(size)spt; line-height: 1.32; color: #111; }
.page { padding: 36pt 46pt; }
h1 { font-size: 21pt; margin: 0 0 2pt 0; }
.title { font-size: 12pt; margin: 0 0 4pt 0; }
.contact, .links { font-size: %(small)spt; margin: 0 0 2pt 0; }
.centered { text-align: center; }
a { color: #1a4f9c; text-decoration: none; }
.grid { display: grid; column-gap: 24pt; margin-top: 6pt; }
.g-sidebar_left { grid-template-columns: 160pt 1fr; grid-template-areas: "side main"; }
.g-sidebar_right { grid-template-columns: 1fr 160pt; grid-template-areas: "main side"; }
.g-two_equal { grid-template-columns: 1fr 1fr; grid-template-areas: "main side"; }
.side { grid-area: side; } .main { grid-area: main; }
section { display: flex; flex-direction: column; margin-top: 9pt; }
section h2 { order: -1; font-size: %(h2)spt; margin: 0 0 3pt 0; text-transform: uppercase; border-bottom: 0.6pt solid #888; }
.row { display: flex; justify-content: space-between; column-gap: 12pt; margin-top: 5pt; }
.row .l { order: 1; font-weight: bold; } .row .r { order: 2; white-space: nowrap; font-size: %(small)spt; }
.datecol { display: grid; grid-template-columns: 104pt 1fr; margin-top: 5pt; }
.datecol .d { grid-column: 1; grid-row: 1; font-size: %(small)spt; } .datecol .t { grid-column: 2; grid-row: 1; }
.org { font-style: italic; font-size: %(small)spt; }
.b { padding-left: 10pt; text-indent: -10pt; margin: 1pt 0; }
p { margin: 0; }
"""


class HtmlBuilder:
    def __init__(self, p: Persona, spec: HtmlSpec, gt: GroundTruth, shuffled: bool) -> None:
        self.p, self.s, self.gt, self.shuffled = p, spec, gt, shuffled

    def seg(self, text: str) -> str:
        self.gt.seg(text)
        return html.escape(text)

    def section(self, title: str, inner: Callable[[], str]) -> str:
        h = f"<h2>{self.seg(title.upper())}</h2>"
        body = inner()
        return f"<section>{body}{h}</section>" if self.shuffled else f"<section>{h}{body}</section>"

    def row(self, left: str, right: str, lcls: str = "l", rcls: str = "r") -> str:
        a = f'<span class="{lcls}">{self.seg(left)}</span>'
        b = f'<span class="{rcls}">{self.seg(right)}</span>'
        return (
            f'<div class="row">{b}{a}</div>' if self.shuffled else f'<div class="row">{a}{b}</div>'
        )

    def bullets(self, items: tuple[str, ...] | list[str]) -> str:
        return "".join(f'<p class="b">{self.seg(f"{BUL} {t}")}</p>' for t in items)

    def jobs(self) -> str:
        out = []
        for job in self.p.jobs:
            dr = date_range(job.start, job.end)
            self.gt.crit("job_title", job.title)
            self.gt.crit("organisation", job.org)
            self.gt.crit("date_range", dr)
            if self.s.entry == "title_date_right":
                out.append(self.row(job.title, dr))
                out.append(f'<p class="org">{self.seg(f"{job.org}, {job.location}")}</p>')
                out.append(self.bullets(job.bullets))
            elif self.s.entry == "date_left_col":
                d = f'<div class="d">{self.seg(dr)}</div>'
                t_title = self.seg(job.title)
                t_org = self.seg(f"{job.org}, {job.location}")
                t = f'<div class="t"><p><b>{t_title}</b></p><p class="org">{t_org}</p>{self.bullets(job.bullets)}</div>'
                out.append(
                    f'<div class="datecol">{t}{d}</div>'
                    if self.shuffled
                    else f'<div class="datecol">{d}{t}</div>'
                )
            else:
                out.append(f"<p><b>{self.seg(job.title)}</b></p>")
                out.append(f'<p class="org">{self.seg(f"{job.org} {BUL} {job.location}")}</p>')
                out.append(f"<p>{self.seg(dr)}</p>")
                out.append(self.bullets(job.bullets))
        return "".join(out)

    def edu(self) -> str:
        out = []
        for e in self.p.education:
            self.gt.crit("degree", e.degree)
            self.gt.crit("institution", e.institution)
            out.append(f"<p><b>{self.seg(e.degree)}</b></p>")
            out.append(f"<p>{self.seg(f'{e.institution}, {e.start} {DASH} {e.end}')}</p>")
        return "".join(out)

    def build(self) -> str:
        p, s = self.p, self.s
        self.gt.crit("name", p.name)
        self.gt.crit("email", p.email)
        self.gt.crit("phone", p.phone)
        cls = ' class="centered"' if s.header == "centered" else ""
        head = [
            f"<h1{cls}>{self.seg(p.name)}</h1>",
            f'<p class="title{" centered" if cls else ""}">{self.seg(p.title)}</p>',
            f'<p class="contact{" centered" if cls else ""}">{self.seg(f"{p.email}  {BUL}  {p.phone}  {BUL}  {p.location}")}</p>',
        ]
        links = []
        for label, url in p.links:
            links.append(f'<a href="{html.escape(url)}">{self.seg(label)}</a>')
            self.gt.links.append(url)
            self.gt.labels.add("hyperlinks")
        head.append(f'<p class="links{" centered" if cls else ""}">{" &nbsp; ".join(links)}</p>')
        for sk in p.skills:
            self.gt.crit("skill", sk)
        for c in p.certifications:
            self.gt.crit("certification", c)

        def summary() -> str:
            return self.section("Summary", lambda: f"<p>{self.seg(p.summary)}</p>")

        def experience() -> str:
            return self.section("Experience", self.jobs)

        def side_parts() -> str:
            return (
                self.section("Skills", lambda: self.bullets(list(p.skills)))
                + self.section("Certifications", lambda: self.bullets(list(p.certifications)))
                + self.section("Languages", lambda: f"<p>{self.seg(', '.join(p.languages))}</p>")
                + self.section("Education", self.edu)
            )

        if s.body == "single":
            self.gt.labels.add("single_column")
            body = summary() + experience() + side_parts()
        else:
            self.gt.labels.add("multi_column")
            if s.body == "sidebar_left":
                side_html = side_parts()
                main_html = summary() + experience()
            else:
                main_html = summary() + experience()
                side_html = side_parts()
            divs = [f'<div class="main">{main_html}</div>', f'<div class="side">{side_html}</div>']
            # Logical DOM follows the reading order; the shuffled DOM reverses it.
            logical = divs[::-1] if s.body == "sidebar_left" else divs
            ordered = logical[::-1] if self.shuffled else logical
            body = f'<div class="grid g-{s.body}">{"".join(ordered)}</div>'
        css = CSS % {"font": s.font, "size": s.size, "small": s.size - 0.5, "h2": s.size + 1.5}
        return (
            f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Synthetic CV</title>'
            f'<style>{css}</style></head><body><div class="page">{"".join(head)}{body}</div></body></html>'
        )


def print_with_edge(html_text: str, out: Path) -> None:
    if not EDGE.exists():
        raise RuntimeError("Microsoft Edge is required to regenerate Chromium-produced PDFs")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "cv.html"
        src.write_text(html_text, encoding="utf-8")
        profile = Path(tmp) / "profile"
        cmd = [
            str(EDGE),
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            "--no-first-run",
            "--disable-extensions",
            "--disable-sync",
            "--disable-background-networking",
            "--disable-component-update",
            f"--user-data-dir={profile}",
            f"--print-to-pdf={out}",
            src.as_uri(),
        ]
        subprocess.run(cmd, check=True, timeout=120, capture_output=True)
    if not out.exists():
        raise RuntimeError("Edge did not produce a PDF")


def render_chromium(
    path: Path, p: Persona, gt: GroundTruth, spec: HtmlSpec, shuffled: bool
) -> None:
    print_with_edge(HtmlBuilder(p, spec, gt, shuffled).build(), path)
    gt.page_classes = {1: "text"}


# =========================================================================== DOCX (+ Word export)


def docx_para(
    d: object,
    text: str,
    gt: GroundTruth,
    style: str | None = None,
    *,
    bold: bool = False,
    marker: str | None = None,
) -> object:
    p = d.add_paragraph(style=style)  # type: ignore[attr-defined]
    p.add_run(text).bold = bold
    gt.seg(f"{marker} {text}" if marker else text)
    return p


def docx_cv(p: Persona, gt: GroundTruth, variant: str, seed: int) -> object:
    """DOCX CVs for python-docx (native) and Word export. Variants:

    * ``table_rows``: header/footer, experience as a 2-column table (date | role);
    * ``two_col_section``: continuous section with two newspaper columns;
    * ``textbox_side``: anchored text box with skills, field-code e-mail link;
    * ``plain``: single column, bullet lists, hyperlinks.
    """
    from docx.shared import Inches, Pt

    d = new_docx()
    d.styles["Normal"].font.size = Pt(9.5)
    sec = d.sections[0]
    sec.page_height, sec.page_width = Inches(11.69), Inches(8.27)  # A4
    for side in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
        setattr(sec, side, Inches(0.6))
    gt.crit("name", p.name)
    gt.crit("email", p.email)
    gt.crit("phone", p.phone)
    if variant in ("table_rows", "textbox_side"):
        sec.header.paragraphs[0].text = f"{p.name} {DASH} Curriculum Vitae"
        gt.seg(f"{p.name} {DASH} Curriculum Vitae")
        gt.labels.add("header_footer_text")
    docx_para(d, p.name, gt, "Title")
    docx_para(d, p.title, gt, "Subtitle")
    cp = d.add_paragraph()
    text = f"{p.email} | {p.phone} | {p.location}"
    if variant == "textbox_side":
        cp.add_run(f"{p.phone} | {p.location} | ")
        add_field_hyperlink(cp, p.email, f"mailto:{p.email}", gt)
        text = f"{p.phone} | {p.location} | {p.email}"
    else:
        cp.add_run(text)
        for label, url in p.links:
            cp.add_run(" | ")
            text += " | " + label
            add_hyperlink(cp, label, url, gt)
    gt.seg(text)
    if variant == "two_col_section":
        new = d.add_section(WD_SECTION.CONTINUOUS)
        set_columns(new, 2)
        gt.labels.add("multi_column")
    anchor = docx_para(d, "Profile", gt, "Heading 1")
    summary = docx_para(d, p.summary, gt)
    if variant == "textbox_side":
        box = [("Core skills", True)] + [(s, False) for s in p.skills]
        add_text_box(summary, box, 3, fallback=True)
        for t, _ in box:
            gt.seg(t)
        gt.labels.add("text_boxes")
    del anchor
    docx_para(d, "Experience", gt, "Heading 1")
    if variant == "table_rows":
        table = d.add_table(rows=0, cols=2)
        table.style = "Table Grid"
        gt.labels.add("tables")
    for job in p.jobs:
        dr = date_range(job.start, job.end)
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        gt.crit("date_range", dr)
        if variant == "table_rows":
            cells = table.add_row().cells
            cells[0].paragraphs[0].add_run(dr)
            gt.seg(dr)
            cells[1].paragraphs[0].add_run(job.title).bold = True
            gt.seg(job.title)
            cells[1].add_paragraph(f"{job.org}, {job.location}")
            gt.seg(f"{job.org}, {job.location}")
            for b in job.bullets:
                cells[1].add_paragraph(b, style="List Bullet")
                gt.seg(f"{BUL} {b}")
        else:
            docx_para(d, f"{job.title} {DASH} {job.org}", gt, bold=True)
            docx_para(d, f"{job.location} | {dr}", gt)
            for b in job.bullets:
                docx_para(d, b, gt, "List Bullet", marker=BUL)
    docx_para(d, "Education", gt, "Heading 1")
    for e in p.education:
        docx_para(d, f"{e.degree}, {e.institution} ({e.start}{DASH}{e.end})", gt)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    if variant != "textbox_side":
        docx_para(d, "Skills", gt, "Heading 1")
        docx_para(d, ", ".join(p.skills), gt)
    for s in p.skills:
        gt.crit("skill", s)
    docx_para(d, "Certifications", gt, "Heading 1")
    for cert in p.certifications:
        docx_para(d, cert, gt, "List Bullet", marker=BUL)
        gt.crit("certification", cert)
    docx_para(d, "Languages", gt, "Heading 1")
    docx_para(d, ", ".join(p.languages), gt)
    if variant in ("table_rows", "textbox_side"):
        sec.footer.paragraphs[0].text = "References available on request"
        gt.seg("References available on request")
    if variant == "plain":
        gt.labels.add("single_column")
    del seed
    return d


WORD_EXPORT_PS = r"""
param([string]$Src, [string]$Out)
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
  $doc = $word.Documents.Open($Src, $false, $true, $false)
  $doc.ExportAsFixedFormat($Out, 17)
  $doc.Close(0)
} finally {
  $word.Quit()
  [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}
"""


def export_with_word(docx_path: Path, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "export.ps1"
        script.write_text(WORD_EXPORT_PS, encoding="utf-8")
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-Src",
                str(docx_path.resolve()),
                "-Out",
                str(out.resolve()),
            ],
            check=True,
            timeout=180,
            capture_output=True,
        )
    if not out.exists():
        raise RuntimeError("Word did not export a PDF")


def render_docx(path: Path, p: Persona, gt: GroundTruth, variant: str, seed: int) -> None:
    save_docx(docx_cv(p, gt, variant, seed), path)


def render_word_pdf(path: Path, p: Persona, gt: GroundTruth, variant: str, seed: int) -> None:
    sources = OUT / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    src = sources / (path.stem + ".docx")
    save_docx(docx_cv(p, gt, variant, seed), src)
    export_with_word(src, path)
    from pypdf import PdfReader

    pages = len(PdfReader(str(path)).pages)
    if pages != 1 and variant != "two_col_section":
        raise RuntimeError(f"{path.name}: Word export has {pages} pages; ground truth assumes 1")
    # A running header/footer repeats on every page; the ground truth assumes one page.
    if pages != 1 and "header_footer_text" in gt.labels:
        raise RuntimeError(f"{path.name}: multi-page Word export with running header")
    gt.page_classes = {n: "text" for n in range(1, pages + 1)}


# =========================================================================== raster (scanned)


def rasterize_pdf(
    src: Path,
    out: Path,
    *,
    dpi: int,
    rotate: float = 0.0,
    noise: int = 0,
    blur: float = 0.0,
    seed: int = 0,
    pages: tuple[int, ...] | None = None,
) -> None:
    """Image-only PDF made from rendered native pages (simulated scan). ``pages`` lists
    the 1-based pages to rasterise; other pages are copied unchanged (mixed documents)."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter
    from pypdf import PdfReader, PdfWriter

    pdf = pdfium.PdfDocument(str(src))
    n = len(pdf)
    which = set(pages or range(1, n + 1))
    images: dict[int, bytes] = {}
    rnd = random.Random(seed)
    for i in range(n):
        if i + 1 not in which:
            continue
        img = pdf[i].render(scale=dpi / 72).to_pil().convert("L")
        if rotate:
            img = img.rotate(rotate, resample=Image.Resampling.BICUBIC, fillcolor=250, expand=False)
        if noise:
            px = img.load()
            for _ in range(noise):
                x, y = rnd.randrange(img.width), rnd.randrange(img.height)
                px[x, y] = rnd.randint(90, 200)
        if blur:
            img = img.filter(ImageFilter.GaussianBlur(blur))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82)
        images[i + 1] = buf.getvalue()
    pdf.close()
    tmp_pages: list[Path] = []
    writer = PdfWriter()
    reader = PdfReader(str(src))
    with tempfile.TemporaryDirectory() as tmp:
        for k in range(1, n + 1):
            if k in images:
                tp = Path(tmp) / f"p{k}.pdf"
                c = rl_canvas.Canvas(str(tp), pagesize=(W, H), invariant=1)
                c.drawImage(ImageReader(io.BytesIO(images[k])), 0, 0, W, H)
                c.showPage()
                c.save()
                writer.add_page(PdfReader(str(tp)).pages[0])
                tmp_pages.append(tp)
            else:
                writer.add_page(reader.pages[k - 1])
        writer.add_metadata(
            {"/Title": "Synthetic CV (scanned)", "/Producer": "ATS engine dataset generator v2"}
        )
        with out.open("wb") as fh:
            writer.write(fh)


# =========================================================================== registry


@dataclass(frozen=True)
class Template:
    name: str
    split: str  # development | validation | test | ocr
    producer: str  # reportlab | chromium | word | python-docx | raster
    categories: tuple[str, ...]
    profiles: tuple[str, ...]
    spec: object = None
    variants: tuple[str, ...] = ()  # drawing-order (reportlab) or "dom_shuffled" (chromium)
    raster: dict = field(default_factory=dict)  # raster options; source spec in ``spec``


T = Template
TEMPLATES: tuple[Template, ...] = (
    # ------------------------------------------------------------------ development (tuning)
    T(
        "rl_centered_rows",
        "development",
        "reportlab",
        ("clean", "single_column", "row_layout"),
        ("pharm", "elec"),
        Spec(header="centered", body="single", entry="title_date_right"),
        ("random", "dates_last"),
    ),
    T(
        "rl_split_sidebar_left_datecol",
        "development",
        "reportlab",
        ("clean", "multi_column", "sidebar", "row_layout"),
        ("chef", "sales"),
        Spec(
            header="split", body="sidebar_left", entry="date_left_col", decor=True, skills="bullets"
        ),
        ("right_first", "reverse"),
    ),
    T(
        "rl_banded_rows",
        "development",
        "reportlab",
        ("clean", "multi_column", "mixed_row_column", "row_layout"),
        ("pm", "fin"),
        Spec(header="left", body="banded", entry="title_date_right", heading_style="color_caps"),
        ("rows_across", "headings_last"),
    ),
    T(
        "rl_banner_two_equal",
        "development",
        "reportlab",
        ("clean", "multi_column", "stacked_entries"),
        ("social", "arch"),
        Spec(header="banner", body="two_equal", entry="stacked", font="Calibri", size=9.5),
        ("random", "reverse"),
    ),
    T(
        "rl_grid_and_ruled",
        "development",
        "reportlab",
        ("clean", "single_column", "table", "unruled_table"),
        ("research", "design"),
        Spec(header="left", body="single", entry="inline", skills="grid", font="Georgia", size=9),
        ("random", "rows_across"),
    ),
    T(
        "rl_ruled_single",
        "development",
        "reportlab",
        ("clean", "single_column", "table", "row_layout"),
        ("support", "sec"),
        Spec(
            header="centered",
            body="single",
            entry="title_date_right",
            skills="ruled",
            font="Times",
            size=10,
            heading_style="title_bold",
        ),
        ("table_column_major", "random"),
    ),
    T(
        "rl_multipage_running",
        "development",
        "reportlab",
        ("clean", "single_column", "multi_page", "header_footer", "row_layout"),
        ("pharm", "sales"),
        Spec(header="left", body="single", entry="title_date_right", multipage=True, size=10.5),
        ("running_first_last", "random"),
    ),
    T(
        "html_sidebar_right_rows",
        "development",
        "chromium",
        ("clean", "multi_column", "sidebar", "row_layout"),
        ("elec", "chef"),
        HtmlSpec(body="sidebar_right", header="left", entry="title_date_right"),
        ("dom_shuffled",),
    ),
    T(
        "html_single_centered",
        "development",
        "chromium",
        ("clean", "single_column", "row_layout"),
        ("pm", "social"),
        HtmlSpec(body="single", header="centered", entry="title_date_right", font="Georgia"),
        ("dom_shuffled",),
    ),
    T(
        "word_table_rows",
        "development",
        "word",
        ("clean", "table", "header_footer", "word_export"),
        ("fin", "arch"),
        "table_rows",
    ),
    T(
        "docx_textbox_side",
        "development",
        "python-docx",
        ("clean", "docx", "text_box", "header_footer"),
        ("research", "support"),
        "textbox_side",
    ),
    T(
        "raster_scanned_single",
        "development",
        "raster",
        ("scanned",),
        ("design",),
        Spec(header="left", body="single", entry="title_date_right"),
        (),
        {"dpi": 200, "rotate": 0.3, "noise": 1500},
    ),
    T(
        "raster_mixed_multipage",
        "development",
        "raster",
        ("mixed_scanned", "multi_page"),
        ("sec",),
        Spec(header="left", body="single", entry="stacked", multipage=True),
        (),
        {"dpi": 200, "pages": (2,), "noise": 800},
    ),
    # ------------------------------------------------------------------ validation (checks, no tuning)
    T(
        "rl_split_sidebar_right",
        "validation",
        "reportlab",
        ("clean", "multi_column", "sidebar", "row_layout"),
        ("arch", "pharm"),
        Spec(
            header="split",
            body="sidebar_right",
            entry="title_date_right",
            font="Calibri",
            sidebar_width=170,
        ),
        ("random", "right_first"),
    ),
    T(
        "rl_centered_three_band",
        "validation",
        "reportlab",
        ("clean", "multi_column", "mixed_row_column"),
        ("sales", "research"),
        Spec(header="centered", body="three_band", entry="inline", heading_style="title_bold"),
        ("random", "headings_last"),
    ),
    T(
        "rl_two_equal_datecol",
        "validation",
        "reportlab",
        ("clean", "multi_column", "row_layout"),
        ("elec", "fin"),
        Spec(header="left", body="two_equal", entry="date_left_col", font="Georgia", size=8.8),
        ("rows_across", "reverse"),
    ),
    T(
        "rl_multipage_sidebar",
        "validation",
        "reportlab",
        ("clean", "multi_column", "sidebar", "multi_page", "header_footer"),
        ("chef", "social"),
        Spec(header="banner", body="sidebar_left", entry="stacked", multipage=True, decor=True),
        ("running_first_last", "random"),
    ),
    T(
        "html_two_equal_datecol",
        "validation",
        "chromium",
        ("clean", "multi_column", "row_layout"),
        ("design", "pm"),
        HtmlSpec(body="two_equal", header="left", entry="date_left_col", font="Calibri"),
        ("dom_shuffled",),
    ),
    T(
        "word_two_col_section",
        "validation",
        "word",
        ("clean", "multi_column", "word_export"),
        ("sec", "support"),
        "two_col_section",
    ),
    T(
        "docx_table_rows",
        "validation",
        "python-docx",
        ("clean", "docx", "table", "header_footer"),
        ("pharm", "arch"),
        "table_rows",
    ),
    T(
        "raster_scanned_sidebar",
        "validation",
        "raster",
        ("scanned", "multi_column"),
        ("sales",),
        Spec(header="left", body="sidebar_left", entry="stacked"),
        (),
        {"dpi": 150, "noise": 2500, "blur": 0.4},
    ),
    T(
        "raster_mixed_page2",
        "validation",
        "raster",
        ("mixed_scanned", "multi_page"),
        ("fin",),
        Spec(header="centered", body="single", entry="title_date_right", multipage=True),
        (),
        {"dpi": 200, "pages": (2,)},
    ),
    # ------------------------------------------------------------------ test (held out; generated after the code freeze)
    T(
        "rl_banner_sidebar_right_datecol",
        "test",
        "reportlab",
        ("clean", "multi_column", "sidebar", "row_layout"),
        ("research", "elec"),
        Spec(
            header="banner",
            body="sidebar_right",
            entry="date_left_col",
            font="Georgia",
            size=9,
            decor=True,
        ),
        ("random", "right_first"),
    ),
    T(
        "rl_split_banded_stacked",
        "test",
        "reportlab",
        ("clean", "multi_column", "mixed_row_column"),
        ("social", "pm"),
        Spec(header="split", body="banded", entry="stacked", font="Times", size=10),
        ("reverse", "headings_last"),
    ),
    T(
        "rl_centered_two_equal_rows",
        "test",
        "reportlab",
        ("clean", "multi_column", "row_layout"),
        ("design", "chef"),
        Spec(
            header="centered",
            body="two_equal",
            entry="title_date_right",
            font="Calibri",
            location_row=False,
        ),
        ("random", "dates_last"),
    ),
    T(
        "rl_left_three_band_rows",
        "test",
        "reportlab",
        ("clean", "multi_column", "mixed_row_column", "row_layout"),
        ("sec", "pharm"),
        Spec(
            header="left",
            body="three_band",
            entry="title_date_right",
            font="Times",
            size=10,
            heading_style="caps_rule",
        ),
        ("rows_across", "random"),
    ),
    T(
        "rl_multipage_datecol_ruled",
        "test",
        "reportlab",
        ("clean", "single_column", "multi_page", "header_footer", "table", "row_layout"),
        ("arch", "support"),
        Spec(
            header="split",
            body="single",
            entry="date_left_col",
            skills="ruled",
            multipage=True,
            heading_style="color_caps",
        ),
        ("running_first_last", "table_column_major"),
    ),
    T(
        "rl_sidebar_left_grid",
        "test",
        "reportlab",
        ("clean", "multi_column", "sidebar", "unruled_table"),
        ("sales", "fin"),
        Spec(
            header="left",
            body="sidebar_left",
            entry="inline",
            skills="grid",
            sidebar_width=180,
            decor=True,
        ),
        ("random", "reverse"),
    ),
    T(
        "html_sidebar_left_datecol",
        "test",
        "chromium",
        ("clean", "multi_column", "sidebar", "row_layout"),
        ("research", "social"),
        HtmlSpec(body="sidebar_left", header="left", entry="date_left_col", font="Segoe UI"),
        ("dom_shuffled",),
    ),
    T(
        "html_single_stacked",
        "test",
        "chromium",
        ("clean", "single_column"),
        ("elec", "arch"),
        HtmlSpec(
            body="single", header="centered", entry="stacked", font="Times New Roman", size=10.5
        ),
        ("dom_shuffled",),
    ),
    T(
        "word_plain",
        "test",
        "word",
        ("clean", "single_column", "word_export"),
        ("chef", "pm"),
        "plain",
    ),
    T(
        "docx_two_col_section",
        "test",
        "python-docx",
        ("clean", "docx", "multi_column"),
        ("design", "sec"),
        "two_col_section",
    ),
    T(
        "raster_scanned_three_band",
        "test",
        "raster",
        ("scanned", "multi_column"),
        ("support",),
        Spec(header="centered", body="three_band", entry="title_date_right"),
        (),
        {"dpi": 200, "noise": 1500, "rotate": -0.4},
    ),
    T(
        "raster_mixed_sidebar",
        "test",
        "raster",
        ("mixed_scanned", "multi_page", "multi_column"),
        ("pharm",),
        Spec(header="banner", body="sidebar_left", entry="stacked", multipage=True),
        (),
        {"dpi": 200, "pages": (2,)},
    ),
    # ------------------------------------------------------------------ OCR evaluation set (needs Tesseract)
    T(
        "ocr_clean_300",
        "ocr",
        "raster",
        ("scanned", "ocr_clean"),
        ("pm",),
        Spec(header="left", body="single"),
        (),
        {"dpi": 300},
    ),
    T(
        "ocr_low_res_100",
        "ocr",
        "raster",
        ("scanned", "ocr_low_resolution"),
        ("fin",),
        Spec(header="left", body="single"),
        (),
        {"dpi": 100},
    ),
    T(
        "ocr_rotated_2deg",
        "ocr",
        "raster",
        ("scanned", "ocr_rotated"),
        ("social",),
        Spec(header="left", body="single"),
        (),
        {"dpi": 300, "rotate": 2.0},
    ),
    T(
        "ocr_noisy",
        "ocr",
        "raster",
        ("scanned", "ocr_noise"),
        ("research",),
        Spec(header="left", body="single"),
        (),
        {"dpi": 200, "noise": 30000, "blur": 0.8},
    ),
    T(
        "ocr_technical_terms",
        "ocr",
        "raster",
        ("scanned", "ocr_technical"),
        ("sec",),
        Spec(header="left", body="single", skills="bullets"),
        (),
        {"dpi": 300},
    ),
    T(
        "ocr_multicolumn",
        "ocr",
        "raster",
        ("scanned", "ocr_multi_column", "multi_column"),
        ("arch",),
        Spec(header="left", body="sidebar_left", entry="stacked"),
        (),
        {"dpi": 300},
    ),
    T(
        "ocr_mixed",
        "ocr",
        "raster",
        ("mixed_scanned", "ocr_mixed", "multi_page"),
        ("elec",),
        Spec(header="left", body="single", multipage=True),
        (),
        {"dpi": 300, "pages": (2,)},
    ),
)

PREFIX = {"development": "dev", "validation": "val2", "test": "test2", "ocr": "ocr"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _render_png(path: Path, page: int = 0, scale: float = 1.0) -> bytes:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        img = pdf[page].render(scale=scale).to_pil().convert("L")
        return img.tobytes()
    finally:
        pdf.close()


def _pages(path: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(path)).pages)


def _text_presence(path: Path, segments: list[str]) -> float | None:
    """Share of ground-truth words present in pypdf's text (bag of words). Checks that
    the expected content is in the text layer; it says nothing about reading order."""
    if path.suffix != ".pdf":
        return None
    from pypdf import PdfReader

    text = " ".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages)
    bag: dict[str, int] = {}
    for w in text.split():
        bag[w] = bag.get(w, 0) + 1
    words = " ".join(segments).split()
    hit = 0
    for w in words:
        if bag.get(w, 0) > 0:
            bag[w] -= 1
            hit += 1
    return hit / max(1, len(words))


def _record(
    doc_id: str,
    tpl: Template,
    persona: Persona,
    path: Path,
    gt: GroundTruth,
    *,
    order: str,
    variant_of: str | None,
) -> dict:
    full = " ".join(gt.segments)
    tech = [t for t in persona.technical_terms if t in full]
    labels = sorted(gt.labels - {"single_column", "unruled_table"})
    ocr_pages = sorted(n for n, c in gt.page_classes.items() if c == "scanned")
    fmt = path.suffix.lstrip(".")
    status = (
        "insufficient_extraction"
        if ocr_pages and len(gt.page_classes) == len(ocr_pages)
        else "partial"
        if ocr_pages
        else "success"
    )
    return {
        "doc_id": doc_id,
        "dataset_version": DATASET_VERSION,
        "ground_truth_version": GROUND_TRUTH_VERSION,
        "file": f"docs/{path.name}",
        "sha256": _sha(path),
        "format": fmt,
        "template": tpl.name,
        "split": tpl.split,
        "producer": tpl.producer,
        "drawing_order": order,
        "variant_of": variant_of,
        "candidate_id": persona.key,
        "domain": persona.domain,
        "categories": sorted({fmt, *tpl.categories} | ({"out_of_order"} if variant_of else set())),
        "ground_truth_origin": "generated_from_spec",
        "review_status": "unreviewed",
        "automatic_checks": {},
        "expected_segments": gt.segments,
        "critical_fields": gt.critical,
        "technical_terms": tech,
        "expected_hyperlinks": gt.links,
        "expected_layout_labels": labels,
        "expected_page_classes": {str(k): v for k, v in gt.page_classes.items()},
        "ocr_required_pages": ocr_pages,
        "expected_status_without_ocr": status,
    }


def _render(
    tpl: Template, path: Path, persona: Persona, gt: GroundTruth, *, order: str, seed: int
) -> None:
    if tpl.producer == "reportlab":
        render_reportlab(path, persona, gt, tpl.spec, order, seed)  # type: ignore[arg-type]
    elif tpl.producer == "chromium":
        render_chromium(path, persona, gt, tpl.spec, order == "dom_shuffled")  # type: ignore[arg-type]
    elif tpl.producer == "word":
        render_word_pdf(path, persona, gt, tpl.spec, seed)  # type: ignore[arg-type]
    elif tpl.producer == "python-docx":
        render_docx(path, persona, gt, tpl.spec, seed)  # type: ignore[arg-type]
    elif tpl.producer == "raster":
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp) / "native.pdf"
            render_reportlab(native, persona, gt, tpl.spec, "logical", seed)  # type: ignore[arg-type]
            opts = dict(tpl.raster)
            rasterize_pdf(native, path, seed=seed, **opts)
        pages = opts.get("pages")
        for n in list(gt.page_classes):
            if pages is None or n in pages:
                gt.page_classes[n] = "scanned"
        gt.labels.add("scanned_pages")
        gt.labels.add("images")
        gt.labels.discard("hyperlinks")  # annotations are lost when a page is rasterised
        if pages is not None:
            gt.labels.add("mixed_content")
            # links on native pages survive; keep only if the native page had them
        gt.links = [] if pages is None else gt.links
        if pages is not None and gt.links:
            gt.labels.add("hyperlinks")
    else:
        raise ValueError(tpl.producer)


def generate(splits: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {"documents": []}
    )
    manifest.update(
        {
            "dataset_version": DATASET_VERSION,
            "generator_version": GENERATOR_VERSION,
            "ground_truth_version": GROUND_TRUTH_VERSION,
            "ground_truth_origin": "generated_from_spec",
            "review_status": "unreviewed",
            "notes": (
                "Synthetic documents; every candidate, organisation and contact detail is "
                "fictional. Ground truth comes from the rendering specification, never from "
                "parser output. Drawing-order variants share the ground truth of their base "
                "document and are not independent samples. No document has been reviewed by a "
                "person yet."
            ),
        }
    )
    docs = [d for d in manifest["documents"] if d["split"] not in splits]
    counters: dict[str, int] = {}
    persona_index: dict[str, int] = {}
    for tpl in TEMPLATES:
        # candidate numbering is global (all splits), so it is stable whichever splits run
        for prof in tpl.profiles:
            persona_index[prof] = persona_index.get(prof, 0) + 1
            idx = persona_index[prof]
            counters[tpl.split] = counters.get(tpl.split, 0) + 1
            if tpl.split not in splits:
                continue
            persona = make_persona(prof, idx)
            doc_id = f"{PREFIX[tpl.split]}-{counters[tpl.split]:03d}"
            folder = OUT / tpl.split
            (folder / "docs").mkdir(parents=True, exist_ok=True)
            (folder / "ground_truth").mkdir(parents=True, exist_ok=True)
            ext = "docx" if tpl.producer == "python-docx" else "pdf"
            seed = zlib.crc32(doc_id.encode())
            path = folder / "docs" / f"{doc_id}.{ext}"
            gt = GroundTruth()
            base_order = "logical"
            _render(tpl, path, persona, gt, order=base_order, seed=seed)
            rec = _record(doc_id, tpl, persona, path, gt, order=base_order, variant_of=None)
            presence = _text_presence(path, gt.segments)
            checks: dict[str, object] = {}
            if (
                presence is not None
                and "scanned" not in tpl.categories
                and "mixed_scanned" not in tpl.categories
            ):
                checks["text_presence_pypdf"] = round(presence, 4)
            if ext == "pdf":
                checks["page_count_matches"] = _pages(path) == len(gt.page_classes)
            rec["automatic_checks"] = checks
            _write(folder, rec)
            docs.append(_manifest_entry(rec))
            print(f"{doc_id:14s} {tpl.name:34s} {persona.key:10s} {tpl.producer}", file=sys.stderr)
            base_pixels = _render_png(path) if tpl.variants and ext == "pdf" else None
            for k, order in enumerate(tpl.variants, 1):
                vid = f"{doc_id}-v{k}"
                vpath = folder / "docs" / f"{vid}.pdf"
                vgt = GroundTruth()
                _render(tpl, vpath, persona, vgt, order=order, seed=seed + k)
                if vgt.segments != gt.segments:
                    raise RuntimeError(f"{vid}: variant ground truth differs from its base")
                vrec = _record(vid, tpl, persona, vpath, vgt, order=order, variant_of=doc_id)
                vchecks = dict(checks)
                vchecks["pixel_identical_to_base_page1"] = _render_png(vpath) == base_pixels
                vrec["automatic_checks"] = vchecks
                _write(folder, vrec)
                docs.append(_manifest_entry(vrec))
                print(
                    f"{vid:14s}   variant {order:24s} identical={vchecks['pixel_identical_to_base_page1']}",
                    file=sys.stderr,
                )
    manifest["documents"] = sorted(docs, key=lambda d: (d["split"], d["doc_id"]))
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def _manifest_entry(rec: dict) -> dict:
    keys = (
        "doc_id",
        "split",
        "file",
        "format",
        "template",
        "producer",
        "drawing_order",
        "variant_of",
        "candidate_id",
        "domain",
        "categories",
        "sha256",
        "review_status",
        "ground_truth_version",
    )
    return {k: rec[k] for k in keys}


def _write(folder: Path, rec: dict) -> None:
    (folder / "ground_truth" / f"{rec['doc_id']}.json").write_text(
        json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--splits", nargs="+", default=["development", "validation"], choices=list(PREFIX)
    )
    args = ap.parse_args()
    for split in args.splits:
        target = OUT / split
        if target.exists():
            shutil.rmtree(target)
    generate(args.splits)


if __name__ == "__main__":
    main()
