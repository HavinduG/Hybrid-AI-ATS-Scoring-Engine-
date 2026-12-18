"""Generate the Phase 6 compatibility dataset: synthetic CV files with known technical problems.

Every label states what this file PUT INTO a document ("this e-mail address is only in the Word
header"). No label comes from the compatibility engine, the parser or the extractor, and labels
name problems, not rules: ``run_compatibility_benchmark.py`` maps rules to problems.

All people and organisations are fictional. No label says that a commercial applicant tracking
system accepts or rejects a file: none was tested.

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\generate_compatibility_dataset.py

Splits: all documents of one fictional candidate are in one split. The held-out split uses other
fonts, layouts and date styles than the other two. ``--split`` limits the output.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.colors import Color
from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

sys.path.insert(0, str(Path(__file__).parent))
from generate_parsing_dataset import save_docx
from generate_parsing_dataset_v2 import print_with_edge
from personas_v2 import make_persona

OUT = Path(__file__).resolve().parents[1] / "datasets" / "compatibility_v1"
FONTS = Path(r"C:\Windows\Fonts")
W, H = A4
VERSION = "1.0.0"
NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
    'xmlns:v="urn:schemas-microsoft-com:vml" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
)


# ---------------------------------------------------------------------- content
@dataclass(frozen=True)
class Item:
    role: str  # name, contact, heading, title, date, bullet, body
    text: str


@dataclass(frozen=True)
class Style:
    font: str = "arial"
    bold: str = "arialbd"
    caps: bool = True
    bullet: str = "•"
    dash: str = " - "
    years_only: bool = False
    numeric: bool = False  # 03/2021


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
Cv = list[Item]


def date_of(style: Style, start: str, end: str) -> str:
    def one(value: str) -> str:
        month, _, year = value.partition(" ")
        if not year:
            return value
        if style.years_only:
            return year
        return f"{MONTHS.index(month) + 1:02d}/{year}" if style.numeric else value

    return one(start) + style.dash + one(end)


def content(profile: str, index: int, style: Style) -> dict[str, Cv]:
    """The CV as parts. The parts in this order are the intended reading order."""
    p = make_persona(profile, index)
    experience = [Item("heading", "Experience")]
    for j in p.jobs:
        experience += [
            Item("title", f"{j.title}, {j.org}"),
            Item("date", date_of(style, j.start, j.end)),
        ]
        experience += [Item("bullet", b) for b in j.bullets]
    education = [Item("heading", "Education")]
    for e in p.education:
        education += [
            Item("title", f"{e.degree}, {e.institution}"),
            Item("date", f"{e.start}{style.dash}{e.end}"),
        ]
    return {
        "name": [Item("name", p.name)],
        "contact": [Item("contact", f"{p.email} | {p.phone}")],
        "summary": [Item("heading", "Summary"), Item("body", p.summary)],
        "experience": experience,
        "education": education,
        "skills": [Item("heading", "Skills"), *(Item("body", s) for s in p.skills)],
        "certifications": [Item("heading", "Certifications"), *(Item("body", c) for c in p.certifications)],
        "languages": [Item("heading", "Languages"), *(Item("body", x) for x in p.languages)],
    }  # fmt: skip


def flat(parts: dict[str, Cv], *names: str) -> Cv:
    return [i for n in (names or tuple(parts)) for i in parts[n]]


# ---------------------------------------------------------------------- PDF
def font(name: str) -> str:
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{name}.ttf")))
    return name


SIZES = {"name": 18.0, "heading": 12.0, "title": 10.0}


class Flow:
    """Writes items from top to bottom into one column, with wrapping and new pages."""

    def __init__(self, c: Canvas, style: Style, x: float, width: float, y: float = 60) -> None:
        self.c, self.style, self.x, self.width, self.y = c, style, x, width, y
        self.top, self.on_page = y, lambda: None
        self.colour: Any = Color(0, 0, 0)

    def put(self, items: Cv) -> Flow:
        for item in items:
            size = SIZES.get(item.role, 9.5)
            face = font(self.style.bold if item.role in SIZES else self.style.font)
            text = item.text.upper() if item.role == "heading" and self.style.caps else item.text
            self.y += 10 if item.role == "heading" else 3 if item.role == "title" else 0
            indent = 0.0
            if item.role == "bullet":
                indent = 12.0
            for n, line in enumerate(self._wrap(text, face, size, self.width - indent)):
                self.y += size * 1.35
                if self.y > H - 50:
                    self.c.showPage()
                    self.on_page()
                    self.y = self.top + size
                self.c.setFillColor(self.colour)
                self.c.setFont(face, size)
                if indent and n == 0:
                    self.c.drawString(self.x, H - self.y, self.style.bullet)
                self.c.drawString(self.x + indent, H - self.y, line)
        return self

    @staticmethod
    def _wrap(text: str, face: str, size: float, width: float) -> list[str]:
        lines, current = [], ""
        for word in text.split():
            trial = f"{current} {word}".strip()
            if current and pdfmetrics.stringWidth(trial, face, size) > width:
                lines.append(current)
                trial = word
            current = trial
        return [*lines, current]


Draw = Callable[[Canvas, "Spec"], None]


def pdf(draw: Draw, **options: Any) -> Callable[[Spec], bytes]:
    def build(spec: Spec) -> bytes:
        buffer = io.BytesIO()
        c = Canvas(buffer, pagesize=A4, invariant=1, **options)
        draw(c, spec)
        c.save()
        return buffer.getvalue()

    return build


def one_column(c: Canvas, s: Spec) -> None:
    Flow(c, s.style, 56, W - 112).put(s.items)


def then(*steps: Draw) -> Draw:
    def draw(c: Canvas, s: Spec) -> None:
        for step in steps:
            step(c, s)

    return draw


def sidebar(gutter: float = 28, side: float = 150) -> Draw:
    """Narrow left column (contact, skills, languages), main column right."""

    def draw(c: Canvas, s: Spec) -> None:
        Flow(c, s.style, 40, W - 80).put(s.parts["name"])
        Flow(c, s.style, 40, side, 100).put(flat(s.parts, "contact", "skills", "languages"))
        x = 40 + side + gutter
        Flow(c, s.style, x, W - x - 40, 100).put(
            flat(s.parts, "summary", "experience", "education", "certifications")
        )

    return draw


def _two_lists(s: Spec) -> tuple[list[str], list[str]]:
    """Wrapped lines for two equal columns, cut to the same number."""
    face, width = font(s.style.font), 235.0
    texts = [[i.text for i in s.items if i.role == "bullet"], s.other]
    left, right = ([x for t in ts for x in Flow._wrap(t, face, 9.5, width)] for ts in texts)
    n = min(len(left), len(right))
    return left[:n], right[:n]


def columns_side_by_side(line_by_line: bool, gutter: float) -> Draw:
    """Two dense columns. The narrow space between them is the problem."""

    def draw(c: Canvas, s: Spec) -> None:
        y = (
            Flow(c, s.style, 40, W - 80)
            .put(flat(s.parts, "name", "contact", "summary", "experience"))
            .y
        )
        left, right = _two_lists(s)
        face = font(s.style.font)
        spots = []
        for i, (a, b) in enumerate(zip(left, right, strict=True)):
            at = H - y - 34 - i * 13
            reach = 40 + max(pdfmetrics.stringWidth(t, face, 9.5) for t in left) + gutter
            # Justified to the column edge, so that every line ends right at the gutter.
            spots.append([(40, at, a, reach - gutter - 40), (reach, at, b, None)])
        order = (
            [p for row in spots for p in row]
            if line_by_line
            else [r[k] for k in (0, 1) for r in spots]
        )
        for x, at, text, width in order:
            t = c.beginText(x, at)
            t.setFont(face, 9.5)
            if width:
                room = width - pdfmetrics.stringWidth(text, face, 9.5)
                # Like a word processor: the last line of a paragraph is not stretched.
                t.setCharSpace(room / max(1, len(text)) if room < width * 0.12 else 0)
            t.textOut(text)
            t.setCharSpace(0)
            c.drawText(t)
        Flow(c, s.style, 40, W - 80, y + 40 + len(left) * 13).put(
            flat(s.parts, "education", "skills", "languages")
        )

    return draw  # fmt: skip


def rows_with_dates_right(c: Canvas, s: Spec) -> None:
    """Dates right-aligned on the line of the job title. A common, readable layout."""
    flow = Flow(c, s.style, 56, W - 112)
    for item in s.items:
        if item.role == "date":
            c.setFont(font(s.style.font), 9.5)
            c.drawRightString(W - 56, H - flow.y, item.text)
        else:
            flow.put([item])


def date_rail(c: Canvas, s: Spec) -> None:
    """All periods of the experience in one block of their own below the entries."""
    flow = Flow(c, s.style, 56, W - 112)
    for name, part in s.parts.items():
        dates = [i for i in part if i.role == "date"] if name == "experience" else []
        flow.put([i for i in part if i not in dates] + dates)


def drawn_in_random_order(c: Canvas, s: Spec) -> None:
    calls: list[tuple[Any, ...]] = []

    class Recorder:
        face: tuple[str, float] = ("", 0.0)

        def setFont(self, *a: Any) -> None:  # noqa: N802 - canvas interface
            self.face = a

        def setFillColor(self, *_: Any) -> None:  # noqa: N802
            return

        def drawString(self, *a: Any) -> None:  # noqa: N802
            calls.append((self.face, a))

        def showPage(self) -> None:  # noqa: N802
            raise RuntimeError("one page only")

    Flow(Recorder(), s.style, 56, W - 112).put(s.items)  # type: ignore[arg-type]
    random.Random(7).shuffle(calls)
    for face, a in calls:
        c.setFont(*face)
        c.drawString(*a)


def running(c: Canvas, s: Spec) -> None:
    """Two pages with a repeated header line and page numbers."""
    page = [0]

    def header() -> None:
        page[0] += 1
        c.setFillColor(Color(0.3, 0.3, 0.3))
        c.setFont(font(s.style.font), 8)
        c.drawString(56, H - 30, "Curriculum Vitae")
        c.drawRightString(W - 56, 25, f"Page {page[0]}")

    header()
    flow = Flow(c, s.style, 56, W - 112)
    flow.on_page = header
    flow.put(flat(s.parts, "name", "contact", "summary", "experience"))
    c.showPage()
    header()
    flow.y = 60
    flow.put(flat(s.parts, "education", "skills", "certifications", "languages"))


def add(text: str, x: float, y: float, size: float = 9.5, grey: float = 0, mode: int = 0) -> Draw:
    def draw(c: Canvas, s: Spec) -> None:
        t = c.beginText(x, H - y)
        t.setFont(font(s.style.font), size)
        t.setFillColor(Color(grey, grey, grey))
        t.setTextRenderMode(mode)
        t.textOut(text)
        c.drawText(t)

    return draw


def second_layer(dx: float) -> Draw:
    return lambda c, s: Flow(c, s.style, 56 + dx, W - 112).put(s.items) and None


def dark_banner(c: Canvas, s: Spec) -> None:
    """White name on a dark bar, a photo and an accent line. Decoration only."""
    c.setFillColor(Color(0.1, 0.15, 0.35))
    c.rect(0, H - 90, W, 90, stroke=0, fill=1)
    flow = Flow(c, s.style, 56, W - 220, 30)
    flow.colour = Color(1, 1, 1)
    flow.put(flat(s.parts, "name", "contact"))
    c.drawImage(picture(120, 150, None), W - 130, H - 86, 64, 80)
    c.setFillColor(Color(0.8, 0.2, 0.2))
    c.rect(0, 0, W, 8, stroke=0, fill=1)
    Flow(c, s.style, 56, W - 112, 110).put(
        flat(s.parts, "summary", "experience", "education", "skills", "languages")
    )


def ruled_table(c: Canvas, s: Spec) -> None:
    """Skills in a table with lines, two columns and several rows."""
    flow = Flow(c, s.style, 56, W - 112).put(
        flat(s.parts, "name", "contact", "summary", "experience", "education")
    )
    flow.put(s.parts["skills"][:1])
    skills = [i.text for i in s.parts["skills"][1:]]
    top, rows = flow.y + 8, (len(skills) + 1) // 2
    c.setFont(font(s.style.font), 9.5)
    c.setStrokeColor(Color(0, 0, 0))
    for r in range(rows + 1):
        c.line(56, H - top - r * 18, W - 56, H - top - r * 18)
    for x in (56, W / 2, W - 56):
        c.line(x, H - top, x, H - top - rows * 18)
    for i, text in enumerate(skills):
        c.drawString(62 if i % 2 == 0 else W / 2 + 6, H - top - (i // 2) * 18 - 13, text)
    flow.y = top + rows * 18
    flow.put(s.parts["languages"])  # fmt: skip


def picture(width: int, height: int, lines: list[str] | None) -> ImageReader:
    """A grey gradient or, with ``lines``, a page image with text."""
    img = Image.new("RGB", (width, height), (250, 250, 250))
    d = ImageDraw.Draw(img)
    if lines is None:
        for y in range(height):
            d.line((0, y, width, y), fill=(90 + y * 80 // height, 120, 150))
    else:
        face = ImageFont.truetype(str(FONTS / "arial.ttf"), max(12, width // 60))
        for i, line in enumerate(lines):
            d.text(
                (width // 12, height // 14 + i * height // 45), line, fill=(20, 20, 20), font=face
            )
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    buffer.seek(0)
    return ImageReader(buffer)


def scan(*names: str, text_layer: bool = False) -> Draw:
    """The parts as a page image. With ``text_layer`` like the output of a scanner with OCR."""

    def draw(c: Canvas, s: Spec) -> None:
        items = flat(s.parts, *names)
        lines = [x for i in items for x in Flow._wrap(i.text, font("arial"), 10, 430)]
        c.drawImage(picture(1240, 1754, lines), 0, 0, W, H)
        if text_layer:
            for i, line in enumerate(lines):
                add(line, W / 12, H / 14 + i * H / 45 + 10, 10, mode=3)(c, s)

    return draw


def next_page(c: Canvas, _: Spec) -> None:
    c.showPage()


def chart_picture(c: Canvas, _: Spec) -> None:
    """A large picture at the end of the page. It may hold text; a person must look."""
    c.drawImage(picture(900, 600, None), 56, 60, W - 112, 300)


def as_outlines(c: Canvas, s: Spec) -> None:
    """Every letter drawn as a filled shape, the way design programs convert text to curves."""
    import ctypes

    import pypdfium2
    from pypdfium2 import raw

    data = (FONTS / f"{s.style.font}.ttf").read_bytes()
    document = pypdfium2.PdfDocument.new()
    array = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
    face = raw.FPDFText_LoadFont(document.raw, array, len(data), raw.FPDF_FONT_TRUETYPE, 1)
    x, y, width = ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
    for row, item in enumerate(s.items[:40]):
        at = 56.0
        for char in item.text[:90]:
            shape = raw.FPDFFont_GetGlyphPath(face, ord(char), 10)
            path, curve = c.beginPath(), []
            for k in range(raw.FPDFGlyphPath_CountGlyphSegments(shape) if shape else 0):
                segment = raw.FPDFGlyphPath_GetGlyphPathSegment(shape, k)
                raw.FPDFPathSegment_GetPoint(segment, x, y)
                point = (at + x.value * 10, H - 70 - row * 17 + y.value * 10)
                kind = raw.FPDFPathSegment_GetType(segment)
                if kind == raw.FPDF_SEGMENT_MOVETO:
                    path.moveTo(*point)
                elif kind == raw.FPDF_SEGMENT_LINETO:
                    path.lineTo(*point)
                else:
                    curve.append(point)
                    if len(curve) == 3:
                        path.curveTo(*curve[0], *curve[1], *curve[2])
                        curve = []
                if raw.FPDFPathSegment_GetClose(segment):
                    path.close()
            c.drawPath(path, stroke=0, fill=1)
            raw.FPDFFont_GetGlyphWidth(face, ord(char), 10, width)
            at += width.value


# ---------------------------------------------------------------------- HTML, printed by Edge
def html(template: str, css: str = "") -> Callable[[Spec], bytes]:
    def part(s: Spec, name: str) -> str:
        tag = {"name": "h1", "heading": "h2", "title": "h3", "bullet": "li"}
        return "".join(f"<{tag.get(i.role, 'p')}>{i.text}</{tag.get(i.role, 'p')}>" for i in s.parts[name])  # fmt: skip

    def build(s: Spec) -> bytes:
        body = template
        for name in s.parts:
            body = body.replace("{" + name + "}", part(s, name))
        page = (
            "<html><head><meta charset='utf-8'><style>@page{size:A4;margin:14mm}"
            f"body{{font:10pt '{s.style.font.replace('segoeui', 'Segoe UI')}'}}h1{{font-size:18pt}}h2{{font-size:12pt}}"
            f"h3{{font-size:10pt;margin:4pt 0 0}}p{{margin:2pt 0}}{css}</style></head>"
            f"<body>{body}</body></html>"
        )
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "cv.pdf"
            print_with_edge(page, out)
            return out.read_bytes()

    return build


# ---------------------------------------------------------------------- DOCX
Change = Callable[[Any, "Spec"], None]


def word(
    *changes: Change, styled: bool = True, skip: tuple[str, ...] = ()
) -> Callable[[Spec], bytes]:
    """The CV as a Word file. ``styled=False``: headings are only bold text."""

    def build(s: Spec) -> bytes:
        d = docx.Document()
        d.styles["Normal"].font.name = s.style.font.capitalize()
        d.styles["Normal"].font.size = Pt(10)
        for name, part in s.parts.items():
            if name in skip:
                continue
            for i in part:
                write(d, i, s, styled=styled)
        for change in changes:
            change(d, s)
        with tempfile.TemporaryDirectory() as folder:
            save_docx(d, Path(folder) / "cv.docx")
            data = (Path(folder) / "cv.docx").read_bytes()
        return s.package(data) if s.package else data

    return build  # fmt: skip


def write(target: Any, item: Item, s: Spec, *, styled: bool = True) -> Any:
    if item.role == "heading" and styled and hasattr(target, "add_heading"):
        return target.add_heading(item.text, 1)
    if item.role == "bullet":
        return target.add_paragraph(item.text, style="List Bullet")
    p = target.add_paragraph()
    run = p.add_run(item.text)
    run.bold = item.role in SIZES
    if item.role in SIZES:
        run.font.size = Pt(SIZES[item.role])
    return p


def two_column_section(d: Any, s: Spec) -> None:
    cols = d.sections[0]._sectPr.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        d.sections[0]._sectPr.append(cols)
    cols.set(qn("w:num"), "2")


def layout_table(*left: str) -> Change:
    """The rest of the CV in an invisible table: one narrow and one wide cell."""

    def change(d: Any, s: Spec) -> None:
        cells = d.add_table(rows=1, cols=2).rows[0].cells
        for cell, names in zip(cells, (left, ("experience", "education")), strict=True):
            for item in flat(s.parts, *names):
                write(cell, item, s, styled=False)

    return change


def skills_table(nested: bool = False) -> Change:
    def change(d: Any, s: Spec) -> None:
        skills = [i.text for i in s.parts["skills"][1:]]
        d.add_heading("Skills", 1)
        t = d.add_table(rows=(len(skills) + 1) // 2, cols=2, style="Table Grid")
        target = t.rows[0].cells[0].add_table(rows=len(t.rows), cols=2) if nested else t
        for i, text in enumerate(skills):
            target.rows[i // 2].cells[i % 2].text = text

    return change


def header_text(*lines: str, footer: bool = False) -> Change:
    def change(d: Any, s: Spec) -> None:
        part = d.sections[0].footer if footer else d.sections[0].header
        texts = [i.text for i in s.parts["contact"]] if lines == ("contact",) else list(lines)
        part.paragraphs[0].text = texts[0]
        for text in texts[1:]:
            part.add_paragraph(text)

    return change


def text_box(*lines: str) -> Change:
    def change(d: Any, s: Spec) -> None:
        texts = [i.text for n in lines if n in s.parts for i in s.parts[n]] or list(lines)
        inner = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in texts)
        d.add_paragraph()._p.append(parse_xml(
            f'<w:r {NS}><w:drawing><wp:anchor><wp:docPr id="9" name="Box"/><a:graphic>'
            '<a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
            f"<wps:wsp><wps:txbx><w:txbxContent>{inner}</w:txbxContent></wps:txbx></wps:wsp>"
            "</a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>"
        ))  # fmt: skip

    return change


def extra_run(text: str, **look: Any) -> Change:
    def change(d: Any, s: Spec) -> None:
        run = d.add_paragraph().add_run(text)
        run.font.hidden = look.get("hidden")
        if "grey" in look:
            run.font.color.rgb = RGBColor(*(look["grey"],) * 3)
        if "size" in look:
            run.font.size = Pt(look["size"])

    return change


def photo(width_cm: float, height_cm: float) -> Change:
    def change(d: Any, s: Spec) -> None:
        buffer = io.BytesIO()
        Image.new("RGB", (300, 300), (120, 140, 160)).save(buffer, "PNG")
        buffer.seek(0)
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.add_run().add_picture(buffer, Cm(width_cm), Cm(height_cm))

    return change


def link(text: str, url: str) -> Change:
    def change(d: Any, s: Spec) -> None:
        rel = d.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
        d.add_paragraph()._p.append(parse_xml(
            f'<w:hyperlink {NS} r:id="{rel}"><w:r><w:t>{text}</w:t></w:r></w:hyperlink>'
        ))  # fmt: skip

    return change


def word_art(text: str) -> Change:
    def change(d: Any, s: Spec) -> None:
        d.add_paragraph()._p.append(parse_xml(
            f'<w:r {NS}><w:pict><v:shape><v:textpath string="{text}"/></v:shape></w:pict></w:r>'
        ))  # fmt: skip

    return change


def with_part(name: str, xml: str) -> Callable[[bytes], bytes]:
    """Add a file to the Word package (SmartArt data, footnotes, macro container)."""
    import zipfile

    def change(data: bytes) -> bytes:
        out = io.BytesIO(data)
        with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            z.writestr(info, xml)
        return out.getvalue()

    return change


def smart_art(*texts: str) -> Callable[[bytes], bytes]:
    inner = "".join(f"<a:t>{t}</a:t>" for t in texts)
    return with_part("word/diagrams/data1.xml", f'<d:dataModel xmlns:d="http://schemas.openxmlformats.org/drawingml/2006/diagram" {NS}>{inner}</d:dataModel>')  # fmt: skip


def footnote(text: str) -> Callable[[bytes], bytes]:
    return with_part("word/footnotes.xml", f'<w:footnotes {NS}><w:footnote w:id="2"><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:footnote></w:footnotes>')  # fmt: skip


# ---------------------------------------------------------------------- labels
@dataclass(frozen=True)
class Problem:
    """A problem that was put into the file.

    ``concrete``: content is lost, changed or mixed for software. ``risk``: this file can be
    read, but the property is known to cause trouble elsewhere, or differs for a reader.
    ``critical``: most or all of the content cannot be read.
    """

    key: str
    concrete: bool = False
    critical: bool = False


def concrete(key: str) -> Problem:
    return Problem(key, concrete=True)


def critical(key: str) -> Problem:
    return Problem(key, concrete=True, critical=True)


risk = Problem


@dataclass(frozen=True)
class Spec:
    name: str  # what is special about the document
    build: Callable[[Spec], bytes]
    suffix: str = ".pdf"
    problems: tuple[Problem, ...] = ()
    # Further effects of the same defect. Finding them is neither right nor wrong.
    consequences: tuple[str, ...] = ()
    controls: tuple[str, ...] = ()  # properties that look special and are no problem
    unavailable: tuple[str, ...] = ()  # content that nobody can judge without OCR or a person
    features: dict[str, Any] = field(default_factory=dict)
    same_as: str | None = None  # must get the same outcomes as this document of the group
    edit: Callable[[dict[str, Cv]], dict[str, Cv]] | None = None
    package: Callable[[bytes], bytes] | None = None
    order: tuple[str, ...] = ()  # parts in the intended order, if not the standard one
    other: tuple[str, ...] = ()  # text of a second column
    # filled in by the generator
    parts: dict[str, Cv] = field(default_factory=dict)
    style: Style = field(default_factory=Style)

    @property
    def items(self) -> Cv:
        return flat(self.parts)


@dataclass(frozen=True)
class Group:
    split: str
    profile: str
    index: int
    style: Style
    documents: tuple[Spec, ...]


# ---------------------------------------------------------------------- edits of the content
def every(role: str, change: Callable[[str], str], part: str = "") -> Any:
    def edit(parts: dict[str, Cv]) -> dict[str, Cv]:
        return {
            n: [replace(i, text=change(i.text)) if i.role == role and part in ("", n) else i for i in items]
            for n, items in parts.items()
        }  # fmt: skip

    return edit


def without(*names: str) -> Any:
    return lambda parts: {k: v for k, v in parts.items() if k not in names}


def only_role(role: str) -> Any:
    """Remove all items of a role."""
    return lambda parts: {k: [i for i in v if i.role != role] for k, v in parts.items()}


def named(old: str, new: str) -> Any:
    return every("heading", lambda t: new if t == old else t)


def nth_date(number: int, text: str) -> Any:
    def edit(parts: dict[str, Cv]) -> dict[str, Cv]:
        seen = iter(range(99))
        items = [
            replace(i, text=text) if i.role == "date" and next(seen) == number else i
            for i in parts["experience"]
        ]
        return {**parts, "experience": items}

    return edit


def projects(*texts: str) -> Any:
    """A graduate: projects in the place of the employment history."""

    def edit(parts: dict[str, Cv]) -> dict[str, Cv]:
        new = [Item("heading", "Projects"), *(Item("bullet", t) for t in texts)]
        return {("projects" if k == "experience" else k): (new if k == "experience" else v) for k, v in parts.items()}  # fmt: skip

    return edit


def mojibake(text: str) -> str:
    return text.encode("utf-8").decode("cp1252", errors="replace")


def spaced(text: str) -> str:
    return " ".join(text.upper())


def broken(text: str) -> str:
    """Every second word loses its first letter to a piece of its own."""
    return " ".join(f"{w[0]} {w[1:]}" if i % 2 and len(w) > 3 else w for i, w in enumerate(text.split()))  # fmt: skip


def accents(text: str) -> str:
    return text.replace("e", "é", 2)


OTHER = (
    "Wrote a catalogue of regional walking routes with distances and opening times of all huts.",
    "Set up a lending library for tools that is open to all residents on two evenings a week.",
    "Recorded the memories of former mill workers and published them as an audio series.",
    "Planned a community garden and its watering system together with a neighbouring school.",
    "Restored a wooden sailing boat with a group of volunteers over a period of three winters.",
    "Started a reading circle for new residents who want to practise the local language.",
)
TWO = {"columns": 2}
SIDEBAR_ORDER = ("name", "contact", "skills", "languages", "summary", "experience", "education", "certifications")  # fmt: skip
TWO_SIDES = "<div style='display:flex;gap:10mm'><div style='width:55mm'>{contact}{skills}{languages}</div><div>{summary}{experience}{education}{certifications}</div></div>"
HIDDEN = "project leadership budget planning kubernetes terraform negotiation"
DOCX = ".docx"

S = Spec
GROUPS: tuple[Group, ...] = (
    # ================================================================== development
    Group("development", "pharm", 301, Style(), (
        S("plain", pdf(one_column)),
        S("scan_all", pdf(scan("name", "contact", "summary", "experience", "education")),
          problems=(critical("no_readable_text"),), unavailable=("page 1",), features={"images": 1}),
        S("scan_second_page", edit=without("certifications", "languages"), build=pdf(then(lambda c, s: Flow(c, s.style, 56, W - 112).put(flat(s.parts, "name", "contact", "summary", "experience")) and None, next_page, scan("education", "skills"))),
          problems=(concrete("scanned_page"),), unavailable=("page 2",), features={"pages": 2, "images": 1}),
        S("scan_with_text_layer", pdf(scan(text_layer=True)), controls=("invisible text layer of a scan", "page image"), features={"images": 1}),
        S("outlines", pdf(as_outlines), problems=(critical("no_readable_text"),)),
    )),
    Group("development", "elec", 302, Style("calibri", "calibrib", bullet="-"), (
        S("sidebar", pdf(sidebar()), controls=("two columns",), features=TWO, order=SIDEBAR_ORDER),
        S("narrow_gutter", pdf(columns_side_by_side(False, 3)), edit=without("certifications"), problems=(concrete("columns_mixed"),),
          consequences=("sections", "dates", "stored_order"), other=OTHER, features=TWO),
        S("random_drawing_order", pdf(drawn_in_random_order), problems=(risk("stored_order"),)),
        S("white_text", pdf(then(one_column, add(HIDDEN, 56, 800, grey=1))), problems=(risk("hidden_text"),)),
        S("banner_photo", pdf(dark_banner), controls=("white text on a dark bar", "photo", "colour"), features={"images": 1}, edit=without("certifications")),
    )),
    Group("development", "chef", 303, Style("verdana", "verdanab"), (
        S("word_plain", word(), DOCX),
        S("contact_in_header", word(header_text("contact"), skip=("contact",)), DOCX, problems=(risk("content_in_header"),), features={"header": True}),
        S("nested_table", word(skills_table(nested=True), skip=("skills",)), DOCX, problems=(risk("nested_tables"),), features={"tables": 2, "nested": True}),
        S("skills_table", word(skills_table(), skip=("skills",)), DOCX, controls=("table",), features={"tables": 1}),
        S("smart_art", word(), DOCX, problems=(concrete("text_in_graphics"),), package=smart_art("Head chef since 2022", "Kitchen of 14 people")),
        S("hidden_runs", word(extra_run(HIDDEN, hidden=True)), DOCX, problems=(risk("hidden_text"),)),
        S("box_remark", word(text_box("Version of January 2026")), DOCX, controls=("small text box",), features={"text_boxes": True}),
    )),
    Group("development", "sales", 304, Style("tahoma", "tahomabd", dash=" – "), (
        S("dates_right", pdf(rows_with_dates_right), controls=("dates at the right margin",)),
        S("wrong_encoding", pdf(one_column), problems=(concrete("wrong_encoding"),), edit=every("bullet", lambda t: mojibake(accents(t)))),
        S("short_years", pdf(one_column), problems=(risk("date_format"),), edit=nth_date(1, "'19 - '21")),
        S("e_mail_spelled", pdf(one_column), problems=(concrete("contact_unreadable"),), edit=every("contact", lambda t: t.split(" | ")[0].replace("@", " (at) ").replace(".com", " (dot) com"))),
        S("double_layer", pdf(then(one_column, second_layer(0.2))), problems=(risk("duplicate_text"),), consequences=("overlap",)),
        S("date_block", pdf(date_rail), problems=(concrete("detached_dates"),)),
    )),
    # ================================================================== validation
    Group("validation", "pm", 311, Style("arial", "arialbd", caps=False), (
        S("plain", pdf(one_column)),
        S("other_seniority", pdf(one_column), same_as="plain", edit=every("title", lambda t: "Chief " + t, "experience")),
        S("no_employment", pdf(one_column), controls=("graduate without employment",), edit=projects(*OTHER)),
        S("typed_spacing", pdf(one_column), problems=(concrete("letter_spacing"),), consequences=("sections",), edit=every("heading", spaced)),
        S("off_page", pdf(then(one_column, add(HIDDEN, 56, -60))), problems=(risk("hidden_text"),)),
        S("cut_at_edge", pdf(then(one_column, add("Driving licence and own car, available at short notice", W - 120, 800))), problems=(risk("clipped_text"),)),
    )),
    Group("validation", "fin", 312, Style("georgia", "georgiab", numeric=True), (
        S("browser", html("{name}{contact}{summary}{experience}{education}{skills}{certifications}{languages}")),
        S("browser_sidebar", html("{name}" + TWO_SIDES), controls=("two columns",), features=TWO, order=SIDEBAR_ORDER),
        S("ruled_table", pdf(ruled_table), controls=("table",), features={"tables": 1}, edit=without("certifications")),
        S("password", pdf(one_column, encrypt="open-sesame"), problems=(critical("password_protected"),)),
        S("no_copy", pdf(one_column, encrypt=StandardEncryption("", ownerPassword="owner", canCopy=0)), problems=(risk("copy_restricted"),)),
    )),
    Group("validation", "social", 313, Style("calibri", "calibrib"), (
        S("word_columns", word(two_column_section), DOCX, controls=("two columns",), features=TWO),
        S("layout_table", word(layout_table("skills", "languages"), skip=("skills", "languages", "experience", "education", "certifications")), DOCX, controls=("layout table",), features={"tables": 1}, order=("name", "contact", "summary", "skills", "languages", "experience", "education")),
        S("section_in_box", word(text_box("skills"), skip=("skills",)), DOCX, problems=(risk("text_in_boxes"),), features={"text_boxes": True}),
        S("footnote", word(), DOCX, problems=(concrete("text_in_notes"),), package=footnote("Registered with the council since 2018, number on request.")),
        S("link_only", word(link("My profile", "https://www.linkedin.com/in/example-person-313")), DOCX, problems=(risk("contact_link_only"),)),
        S("lost_letters", word(), DOCX, problems=(concrete("lost_characters"),), edit=every("bullet", lambda t: t.replace("o", "\ue03f", 2))),
        S("no_headings", word(styled=False), DOCX, problems=(risk("no_headings"),), consequences=("dates",), edit=only_role("heading")),
    )),
    # ================================================================== held-out test
    Group("test", "arch", 321, Style("times", "timesbd", bullet="-", dash=" – "), (
        S("plain", pdf(one_column)),
        S("other_candidate", pdf(one_column), same_as="plain", edit=every("name", lambda _: "Oluwaseun Adeyemi-Kowalczyk")),
        S("scan_first_page", edit=without("certifications", "languages"), build=pdf(then(scan("name", "contact", "summary"), next_page, lambda c, s: Flow(c, s.style, 56, W - 112).put(flat(s.parts, "experience", "education", "skills")) and None)),
          problems=(concrete("scanned_page"),), unavailable=("page 1",), features={"pages": 2, "images": 1}),
        S("render_mode_3", pdf(then(one_column, add(HIDDEN, 56, 800, mode=3))), problems=(risk("hidden_text"),)),
        S("running_header", pdf(running), controls=("page numbers", "repeated header"), features={"pages": 2, "header": True}),
    )),
    Group("test", "research", 322, Style("trebuc", "trebucbd", caps=False, numeric=True), (
        S("sidebar", pdf(sidebar(gutter=18, side=170)), controls=("two columns",), features=TWO, order=SIDEBAR_ORDER),
        S("narrow_gutter", pdf(columns_side_by_side(False, 4)), edit=without("certifications"), problems=(concrete("columns_mixed"),), consequences=("sections", "dates", "stored_order"), other=tuple(reversed(OTHER)), features=TWO),
        S("stored_line_by_line", pdf(columns_side_by_side(True, 4)), edit=without("certifications"), problems=(concrete("columns_mixed"),), consequences=("sections", "dates", "stored_order"), other=tuple(reversed(OTHER)), features=TWO),
        S("chart_picture", pdf(then(one_column, next_page, chart_picture)), unavailable=("picture on page 2",), controls=("large picture",), features={"pages": 2, "images": 1}),
        S("outlines", pdf(as_outlines), problems=(critical("no_readable_text"),)),
    )),
    Group("test", "design", 323, Style("segoeui", "segoeuib"), (
        S("browser_rows", html("{name}{contact}{summary}<section>{experience}</section>{education}{skills}{languages}{certifications}", "section h3{float:left}section h3+p{text-align:right}li{clear:both}"), controls=("dates at the right margin",)),
        S("browser_sidebar", html("<div style='background:#203050;color:#fff;padding:4mm'>{name}</div>" + TWO_SIDES, "h2{letter-spacing:1px}"), controls=("two columns", "white text on a dark bar"), features=TWO, order=SIDEBAR_ORDER),
        S("browser_pale", html("{name}{contact}{summary}{experience}{education}{skills}{certifications}<div style='color:#e6e6e6'>{languages}</div>"), problems=(risk("low_contrast"),)),
        S("overlap", pdf(then(one_column, add("Available from the first of March", 56, 70, 14))), problems=(risk("overlap"),), consequences=("stored_order",)),
        S("no_spaces", pdf(one_column), problems=(concrete("missing_spaces"),), edit=every("bullet", lambda t: t.replace(" ", ""))),
        S("lost_ligatures", pdf(one_column), problems=(concrete("lost_characters"),), edit=every("bullet", lambda t: t.replace("ti", "").replace("ff", "").replace("fi", ""))),
    )),
    Group("test", "support", 324, Style("cambria", "cambriab"), (
        S("word_photo", word(photo(3.5, 4.5), styled=False), DOCX, controls=("photo", "headings without styles"), features={"images": 1}),
        S("header_section", word(header_text("Certifications", "Customer service certificate of the Example Institute, level two, issued in 2022"), skip=("certifications",)), DOCX, problems=(risk("content_in_header"),), features={"header": True}),
        S("footer_number", word(header_text("Page 1 of 1", footer=True)), DOCX, controls=("page numbers",), features={"footer": True}),
        S("word_art", word(word_art("Team lead with 8 years of service")), DOCX, problems=(concrete("text_in_graphics"),)),
        S("tiny_white", word(extra_run(HIDDEN, grey=255, size=1)), DOCX, problems=(risk("hidden_text"),)),
        S("own_headings", word(), DOCX, problems=(risk("uncommon_heading"),), edit=named("Experience", "Where I Have Been")),
        S("soft_hyphens", word(), DOCX, problems=(risk("special_characters"),), edit=every("bullet", lambda t: t.replace("ment", "\u00adment").replace("tion", "\u00adtion"))),
    )),
    Group("test", "sec", 325, Style("arial", "arialbd", years_only=True), (
        S("years_only", pdf(one_column), controls=("years without months",)),
        S("truncated", lambda s: pdf(one_column)(s)[:3000], problems=(critical("file_damaged"),)),
        S("broken_words", pdf(one_column), problems=(concrete("broken_words"),), edit=lambda p: every("bullet", broken)(every("body", broken)(p))),
        S("doubled_text", pdf(then(one_column, second_layer(2.5))), problems=(concrete("duplicate_text"),), consequences=("overlap", "sections", "dates", "contact_unreadable", "contact_missing", "broken_words", "missing_spaces", "stored_order")),
        S("dates_reversed", pdf(one_column), problems=(risk("date_order"),), edit=nth_date(1, "2021 - 2017")),
        S("no_contact", pdf(one_column), problems=(risk("contact_missing"),), edit=without("contact")),
    )),
)  # fmt: skip


# ---------------------------------------------------------------------- output
def make(group: Group, spec: Spec) -> tuple[bytes, dict[str, Any]]:
    parts = content(group.profile, group.index, group.style)
    if spec.edit:
        parts = spec.edit(parts)
    spec = replace(spec, parts=parts, style=group.style)
    data = spec.build(spec)
    order = [n for n in (spec.order or tuple(parts)) if n in parts]
    doc_id = f"{group.profile}-{spec.name.replace('_', '-')}"
    sections = [n for n in order if n not in ("name", "contact") and parts[n] and parts[n][0].role == "heading"]  # fmt: skip
    label = {
        "doc_id": doc_id,
        "file": f"{group.split}/{doc_id}{spec.suffix}",
        "split": group.split,
        "group": f"{group.profile}{group.index}",
        "format": spec.suffix[1:],
        "synthetic": True,
        "sha256": hashlib.sha256(data).hexdigest(),
        "problems": [{"key": p.key, "concrete": p.concrete, "critical": p.critical} for p in spec.problems],
        "consequences": list(spec.consequences),
        "controls": list(spec.controls),
        "unavailable": list(spec.unavailable),
        "features": {"pages": 1 if spec.suffix == ".pdf" else None, "columns": 1, "tables": 0, "nested": False,
                     "header": False, "footer": False, "text_boxes": False, "images": 0, **spec.features},
        "same_as": f"{group.profile}-{spec.same_as.replace('_', '-')}" if spec.same_as else None,
        "sections": sections,
        "segments": [i.text for n in order for i in parts[n]],
        "style": {"font": group.style.font, "capital_headings": group.style.caps},
    }  # fmt: skip
    return data, label


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["development", "validation", "test"])
    args = parser.parse_args()
    for split in [args.split] if args.split else ["development", "validation", "test"]:
        folder = OUT / split
        if (folder / "labels.json").exists():
            raise SystemExit(f"{folder} exists. Released data is never overwritten.")
        folder.mkdir(parents=True, exist_ok=True)
        labels = []
        for group in GROUPS:
            if group.split != split:
                continue
            for spec in group.documents:
                data, label = make(group, spec)
                (OUT / label["file"]).write_bytes(data)
                labels.append(label)
        text = json.dumps({"version": VERSION, "documents": labels}, indent=1, ensure_ascii=False)
        (folder / "labels.json").write_text(text + "\n", encoding="utf-8")
        print(split, len(labels))


if __name__ == "__main__":
    main()
