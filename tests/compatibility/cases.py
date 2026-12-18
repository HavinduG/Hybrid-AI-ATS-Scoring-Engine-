"""One small synthetic document per problem, and clean counterparts. All content is fictional."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from typing import Any

from reportlab.lib.colors import Color, black, white

from tests.parsing.builders import (
    NS,
    H,
    W,
    append_xml,
    docx_bytes,
    lines_at,
    pdf_bytes,
    text_at,
    text_box_run,
)
from tests.parsing.test_ocr import mixed_pdf, scanned_pdf
from tests.security_fixtures import build_docx

CONTACT = "Email: alex.example@example.com | Phone: +44 20 7946 0123"
CV = [
    ("Alex Example", 18, True),
    (CONTACT, 10, False),
    ("Summary", 13, True),
    ("Engineer with experience in the design and operation of reliable services for", 10, False),
    (
        "public organisations, with a focus on testing, monitoring and clear documentation.",
        10,
        False,
    ),
    ("Experience", 13, True),
    ("Software Engineer, Northwind Systems", 10, True),
    ("Jan 2020 - Present", 10, False),
    ("- Built the data pipeline of the billing team and reduced the number of errors", 10, False),
    ("- Wrote the tests for the public interface and trained two new members of staff", 10, False),
    ("Junior Developer, Contoso Labs", 10, True),
    ("Mar 2017 - Dec 2019", 10, False),
    ("- Maintained the internal tools of the company and answered the support requests", 10, False),
    ("Education", 13, True),
    ("BSc Computer Science, University of Examplia", 10, True),
    ("2013 - 2017", 10, False),
    ("Skills", 13, True),
    ("Python, SQL, Docker, Linux, Git", 10, False),
]
TEXT = [t for t, _, _ in CV]
PROSE = [
    "Planned the migration of the records and the archive to a new system",
    "Prepared the monthly figures for the board and explained the changes",
    "Introduced a checklist for the release of every version of the product",
    "Moved the documentation of the team to a shared and searchable place",
    "Reviewed the contracts with the suppliers and the terms of delivery",
    "Organised the training for the new members of the support department",
]
PROJECTS = [
    "Map of all public water fountains with opening hours and a search",
    "Small weather station with an open interface for local schools",
    "Reading list that suggests a new book for every week of the year",
    "Timetable for the volunteers of the repair cafe in the town hall",
    "Collection of old recipes with a calculator for the quantities",
    "Archive of the village newspaper with a search across all volumes",
]
SHORT = ["Education", "BSc Physics", "2013 - 2017", "Skills", "Budgeting", "Public speaking"]
Edit = Callable[[list[tuple[str, int, bool]]], list[tuple[str, int, bool]]]


def swap(old: str, new: str) -> Edit:
    """Replace part of one line."""
    return lambda cv: [(t.replace(old, new), s, b) for t, s, b in cv]


def draw_cv(c: Any, cv: list[tuple[str, int, bool]] = CV, x: float = 60, y: float = 60) -> float:
    for text, size, bold in cv:
        y += size + (12 if size > 10 else 4)
        text_at(c, x, y, text, size, "Helvetica-Bold" if bold else "Helvetica")
    return y


def pdf(edit: Edit | None = None, extra: Callable[[Any], None] | None = None) -> bytes:
    def page(c: Any) -> None:
        draw_cv(c, edit(CV) if edit else CV)
        if extra:
            extra(c)

    return pdf_bytes(page)


def docx(
    edit: Edit | None = None, extra: Callable[[Any], None] | None = None, *, contact: bool = True
) -> bytes:
    def build(d: Any) -> None:
        for text, size, bold in edit(CV) if edit else CV:
            if text.startswith("Email:") and not contact:
                continue
            if size == 13:
                d.add_heading(text, 1)
            else:
                d.add_paragraph().add_run(text).bold = bold
        if extra:
            extra(d)

    return docx_bytes(build)


def _coloured(colour: Any, text: str = "leadership kubernetes terraform") -> Callable[[Any], None]:
    def draw(c: Any) -> None:
        c.setFillColor(colour)
        text_at(c, 60, 700, text)
        c.setFillColor(black)

    return draw


def white_on_dark(c: Any) -> None:
    """A normal design: white text on a dark bar."""
    c.setFillColor(Color(0.1, 0.1, 0.4))
    c.rect(50, H - 710, 300, 20, stroke=0, fill=1)
    _coloured(white, "Available from January")(c)


def invisible(c: Any) -> None:
    text = c.beginText(60, H - 700)
    text.setFont("Helvetica", 10)
    text.setTextRenderMode(3)
    text.textLine("leadership kubernetes terraform")
    c.drawText(text)


def picture(draw: Callable[[Any], None], width: int = 1240, height: int = 1754) -> Any:
    """A picture for ``drawImage``; ``draw`` gets a Pillow drawing on white."""
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader

    image = Image.new("RGB", (width, height), "white")
    draw(ImageDraw.Draw(image))
    return ImageReader(image)


def _written(d: Any, lines: list[str], size: int = 22) -> None:
    from PIL import ImageFont

    for i, line in enumerate(lines):
        d.text((110, 110 + i * size * 1.6), line, fill="black", font=ImageFont.load_default(size))


def full_page(draw: Callable[[Any], None]) -> Callable[[Any], None]:
    return lambda c: c.drawImage(picture(draw), 0, 0, W, H)


scan_page = full_page(lambda d: _written(d, TEXT))


@cache
def scanned_cv() -> bytes:
    """The whole CV as one picture."""
    return pdf_bytes(scan_page)


def chart(d: Any) -> None:
    """Horizontal bars with labels on both sides."""
    from PIL import ImageFont

    font = ImageFont.load_default(24)
    for i in range(14):
        y = 160 + i * 100
        d.text((90, y), f"Region {i + 1} of the survey", fill="black", font=font)
        d.rectangle((420, y - 10, 560 + i * 35, y + 45), fill=(40, 100, 170))
        d.text((600 + i * 35, y), f"{10 + i * 3} of 100 people", fill="black", font=font)


def dots(d: Any) -> None:
    for x in range(40):
        for y in range(44):
            d.ellipse((60 + x * 28, 60 + y * 36, 72 + x * 28, 72 + y * 36), fill=(60, 60, 150))


def photo_page(c: Any) -> None:
    """Coarse grey clouds, like a photograph out of focus. Always the same picture."""
    import random

    from PIL import Image
    from reportlab.lib.utils import ImageReader

    r = random.Random(7)
    small = Image.frombytes("L", (40, 56), bytes(r.randrange(256) for _ in range(40 * 56)))
    c.drawImage(ImageReader(small.resize((800, 1120), Image.Resampling.BICUBIC)), 0, 0, W, H)


def with_page(page: Callable[[Any], None]) -> bytes:
    """The normal CV and one more page."""
    return pdf_bytes(draw_cv, page)


def drawing(c: Any) -> None:
    for i in range(200):
        c.rect(60 + (i % 20) * 24, 100 + (i // 20) * 60, 14, 20 + (i * 7) % 35, stroke=1, fill=1)


def covering(shift: float, size: float = 10) -> Callable[[Any], None]:
    """Two different lines, the second ``shift`` points below the first."""

    def draw(c: Any) -> None:
        text_at(c, 60, 700, "Available from January for projects abroad", 12)
        text_at(c, 60, 700 + shift, "Responsible management of several budgets", size)

    return draw


def typography(c: Any) -> None:
    """Tight letters, raised and lowered numbers, accents, bold text drawn twice, tight lines."""
    text = c.beginText(60, H - 680)
    text.setFont("Helvetica", 11)
    text.setCharSpace(-0.45)
    text.textLine("AVATAR Toyota Wave fjord Type AWAY")
    c.drawText(text)
    text_at(c, 60, 700, "Output of 20 m", 11)
    text_at(c, 137, 695, "2", 6)
    text_at(c, 60, 715, "Creme brulee, deja vu, facade", 11)
    for shift in (0, 0.3):
        text_at(c, 60 + shift, 730, "Drawn twice for a bold look", 11)
    for i in range(3):
        text_at(c, 60, 745 + i * 10, "Tightly set pages gypsy quiz", 11)


def background_letter(c: Any) -> None:
    c.setFillColor(Color(0.93, 0.93, 0.93))
    text_at(c, 60, 400, "AE", 180, "Helvetica-Bold")
    c.setFillColor(black)


def two_columns(gutter: float) -> bytes:
    """Left and right column, each drawn completely before the other."""
    left, right = PROSE, PROJECTS

    def page(c: Any) -> None:
        text_at(c, 40, 50, "Alex Example", 18, "Helvetica-Bold")
        text_at(c, 40, 70, CONTACT, 9)
        text_at(c, 40, 100, "Experience", 12, "Helvetica-Bold")
        lines_at(c, 40, 118, left, 7.5, 12)
        width = max(c.stringWidth(t, "Helvetica", 7.5) for t in left)
        text_at(c, 40 + width + gutter, 100, "Projects", 12, "Helvetica-Bold")
        lines_at(c, 40 + width + gutter, 118, right, 7.5, 12)

    return pdf_bytes(page)


def shuffled() -> bytes:
    """The normal page, drawn from the bottom to the top."""

    def page(c: Any) -> None:
        rows, y = [], 60.0
        for text, size, bold in CV:
            y += size + (12 if size > 10 else 4)
            rows.append((y, text, size, bold))
        for at, text, size, bold in reversed(rows):
            text_at(c, 60, at, text, size, "Helvetica-Bold" if bold else "Helvetica")

    return pdf_bytes(page)


def outlined() -> bytes:
    """Text as shapes: many small paths and no text."""

    def page(c: Any) -> None:
        for row, line in enumerate(TEXT):
            x = 50.0
            for char in line:
                width = 2 + ord(char) % 5  # as uneven as letters are
                if char != " ":
                    path = c.beginPath()
                    path.moveTo(x, 700 - row * 20)
                    path.lineTo(x + width / 2, 708 - row * 20)
                    path.lineTo(x + width, 700 - row * 20)
                    c.drawPath(path, stroke=0, fill=1)
                x += width + 1.5

    return pdf_bytes(page)


def copy_restricted() -> bytes:
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.pdfencrypt import StandardEncryption
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    protection = StandardEncryption("", ownerPassword="owner", canCopy=0)
    c = Canvas(buffer, pagesize=A4, invariant=1, encrypt=protection)
    draw_cv(c)
    c.save()
    return buffer.getvalue()


def doubled_layer(dx: float) -> bytes:
    def page(c: Any) -> None:
        draw_cv(c)
        draw_cv(c, x=60 + dx)

    return pdf_bytes(page)


def header_only(d: Any) -> None:
    d.sections[0].header.paragraphs[0].text = CONTACT


def header_content(d: Any) -> None:
    header = d.sections[0].header
    header.paragraphs[0].text = "Certifications"
    header.add_paragraph("Certified Example Administrator, issued in 2021")


def boxed(*lines: str) -> Callable[[Any], None]:
    return lambda d: append_xml(d.add_paragraph(), text_box_run(list(lines)))


def table(nested: bool = False) -> Callable[[Any], None]:
    def add(d: Any) -> None:
        t = d.add_table(rows=2, cols=2)
        for i, cell in enumerate(c for row in t.rows for c in row.cells):
            cell.text = f"Tool {i}"
        if nested:
            t.cell(1, 1).add_table(rows=1, cols=2).cell(0, 0).text = "Inner tool"

    return add


def run_with(
    properties: str, text: str = "leadership kubernetes terraform"
) -> Callable[[Any], None]:
    xml = f"<w:r {NS}><w:rPr>{properties}</w:rPr><w:t>{text}</w:t></w:r>"
    return lambda d: append_xml(d.add_paragraph(), xml)


def word_art(d: Any) -> None:
    append_xml(
        d.add_paragraph(),
        f'<w:r {NS}><w:pict><v:shape><v:textpath string="Senior Consultant"/></v:shape></w:pict></w:r>',
    )


def styled_table(d: Any) -> None:
    """The dark cells come from the table style; the white text is set by hand."""
    from docx.shared import RGBColor

    cell = d.add_table(rows=1, cols=1, style="Medium Shading 1 Accent 1").cell(0, 0)
    cell.paragraphs[0].add_run("Certificates and licences").font.color.rgb = RGBColor(255, 255, 255)


def modern_word_art(d: Any) -> None:
    """Text in a shape that is read, with a WordArt copy for old programs."""
    run = text_box_run(["Draft copy"]).replace(
        "<v:textbox>", '<v:textpath string="Draft copy"/><v:textbox>'
    )
    append_xml(d.add_paragraph(), run)


def white_on_gradient(c: Any) -> None:
    c.saveState()
    clip = c.beginPath()
    clip.rect(50, H - 710, 300, 20)
    c.clipPath(clip, stroke=0)
    c.linearGradient(50, 0, 350, 0, (Color(0, 0, 0.4), Color(0, 0.3, 0.3)))
    c.restoreState()
    _coloured(white, "Available from January")(c)


def linked(d: Any) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE

    url = "https://www.linkedin.com/in/alex-example"
    rel = d.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    append_xml(
        d.add_paragraph(),
        f'<w:hyperlink {NS} r:id="{rel}"><w:r><w:t>My profile</w:t></w:r></w:hyperlink>',
    )


_W = NS.split(" ", maxsplit=1)[0]
BODY = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in TEXT)
FOOTNOTES = (
    f'<w:footnotes {_W}><w:footnote w:id="2"><w:p><w:r><w:t>Awarded the Examplia prize in 2016.'
    "</w:t></w:r></w:p></w:footnote></w:footnotes>"
).encode()
SMART_ART = (
    b'<d:dataModel xmlns:d="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
    b'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
    b"<a:t>Team lead since 2021</a:t></d:dataModel>"
)


@dataclass(frozen=True)
class Case:
    name: str
    rule_id: str
    outcome: str
    build: Callable[[], bytes]
    suffix: str = ".pdf"

    @cache  # noqa: B019 - the cases are constants
    def content(self) -> bytes:
        return self.build()


def _d(name: str, rule_id: str, outcome: str, content: Callable[[], bytes]) -> Case:
    return Case(name, rule_id, outcome, content, ".docx")


def _without_headings(cv: list[tuple[str, int, bool]]) -> list[tuple[str, int, bool]]:
    return [(t, 10, False) for t, size, _ in cv if size != 13]


CASES = [
    Case("broken file", "FILE-002", "fail", lambda: b"%PDF-1.7\ngarbage\n%%EOF"),
    Case("copy restricted", "FILE-005", "warning", copy_restricted),
    _d("smart art", "GRA-003", "fail",
       lambda: build_docx(BODY, extra={"word/diagrams/data1.xml": SMART_ART})),
    _d("word art", "GRA-003", "fail", lambda: docx(extra=word_art)),
    _d("footnotes", "INT-003", "fail",
       lambda: build_docx(BODY, extra={"word/footnotes.xml": FOOTNOTES})),
    Case("scan", "TEXT-001", "fail", scanned_cv),
    Case("scan page", "TEXT-002", "fail", scanned_cv),
    Case("scan ocr", "OCR-001", "not_evaluated", scanned_cv),
    Case("scan order", "ORD-001", "unknown", scanned_cv),
    Case("scan as second page", "TEXT-002", "fail", lambda: with_page(scan_page)),
    Case("scan of short lines", "TEXT-002", "fail",
         lambda: with_page(full_page(lambda d: _written(d, SHORT)))),
    Case("blank picture", "TEXT-002", "unknown", scanned_pdf),
    Case("chart page", "TEXT-002", "unknown", lambda: with_page(full_page(chart))),
    Case("dots", "TEXT-002", "unknown", lambda: with_page(full_page(dots))),
    Case("photo page", "TEXT-002", "unknown", lambda: with_page(photo_page)),
    Case("photo page text", "TEXT-001", "pass", lambda: with_page(photo_page)),
    Case("drawing", "TEXT-003", "unknown", lambda: with_page(drawing)),
    Case("partly covered", "LYT-003", "warning", lambda: pdf(extra=covering(6))),
    Case("partly covered small", "LYT-003", "warning", lambda: pdf(extra=covering(5, 8))),
    Case("lines apart", "LYT-003", "pass", lambda: pdf(extra=covering(13))),
    Case("typography", "LYT-003", "pass", lambda: pdf(extra=typography)),
    Case("large letters behind", "LYT-003", "pass", lambda: pdf(extra=background_letter)),
    Case("large picture", "GRA-001", "unknown", mixed_pdf),
    Case("outlines", "TEXT-003", "warning", outlined),
    Case("page edge", "LYT-002", "warning",
         lambda: pdf(extra=lambda c: text_at(c, W - 60, 700, "This line leaves the page"))),
    Case("overlap", "LYT-003", "warning",
         lambda: pdf(extra=lambda c: (text_at(c, 60, 700, "Responsible"),
                                      text_at(c, 64, 703, "Manufacturing")))),
    Case("wide gutter", "ORD-001", "pass", lambda: two_columns(40)),
    Case("wide gutter lines", "ORD-003", "pass", lambda: two_columns(40)),
    Case("narrow gutter", "ORD-003", "fail", lambda: two_columns(4)),
    Case("shuffled", "ORD-002", "warning", shuffled),
    _d("table", "TAB-001", "pass", lambda: docx(extra=table())),
    _d("flat table", "TAB-002", "pass", lambda: docx(extra=table())),
    _d("nested table", "TAB-002", "warning", lambda: docx(extra=table(nested=True))),
    _d("contact in header", "HDR-001", "warning", lambda: docx(extra=header_only, contact=False)),
    _d("contact twice", "HDR-001", "pass", lambda: docx(extra=header_only)),
    _d("content in header", "HDR-002", "warning", lambda: docx(extra=header_content)),
    _d("heading in box", "GRA-002", "warning", lambda: docx(extra=boxed("Languages", "Welsh"))),
    _d("remark in box", "GRA-002", "pass", lambda: docx(extra=boxed("Draft copy"))),
    Case("mojibake", "TYP-002", "fail", lambda: pdf(swap("Contoso", "CafÃ© Contoso"))),
    Case("real accents", "TYP-002", "pass", lambda: pdf(swap("Contoso", "Café Contoso"))),
    _d("lost letters", "TYP-001", "fail", lambda: docx(swap("Wrote", "Wrte"))),
    _d("icon", "TYP-001", "pass", lambda: docx(swap("Email:", " Email:"))),
    _d("spaced word", "TYP-003", "fail", lambda: docx(swap("Skills", "S K I L L S"))),
    _d("initials", "TYP-003", "pass", lambda: docx(swap("Alex Example", "Alex J. R. Example"))),
    Case("missing spaces", "TYP-004", "fail",
         lambda: pdf(lambda cv: [(t.replace(" ", "") if t.startswith("- ") else t, s, b)
                                 for t, s, b in cv])),
    _d("soft hyphen", "TYP-005", "warning", lambda: docx(swap("Maintained", "Main­tained"))),
    Case("broken words", "TYP-006", "fail",
         lambda: pdf(lambda cv: [(" ".join(w if i % 2 else w[0] + " " + w[1:]
                                           for i, w in enumerate(t.split())), s, b)
                                 for t, s, b in cv])),
    Case("render mode", "HID-001", "warning", lambda: pdf(extra=invisible)),
    Case("white on white", "HID-001", "warning", lambda: pdf(extra=_coloured(white))),
    Case("white on dark", "HID-001", "pass", lambda: pdf(extra=white_on_dark)),
    _d("vanish", "HID-001", "warning", lambda: docx(extra=run_with("<w:vanish/>"))),
    _d("vanish off", "HID-001", "pass", lambda: docx(extra=run_with('<w:vanish w:val="0"/>'))),
    _d("white text", "HID-001", "warning",
       lambda: docx(extra=run_with('<w:color w:val="FFFFFF"/>'))),
    _d("white text on shading", "HID-001", "pass",
       lambda: docx(extra=run_with('<w:color w:val="FFFFFF"/><w:shd w:val="clear" w:fill="1F3864"/>'))),
    _d("white text in a styled table", "HID-001", "unknown", lambda: docx(extra=styled_table)),
    _d("modern word art", "GRA-003", "pass", lambda: docx(extra=modern_word_art)),
    Case("white on gradient", "HID-001", "unknown", lambda: pdf(extra=white_on_gradient)),
    Case("off page", "HID-002", "warning",
         lambda: pdf(extra=lambda c: text_at(c, 60, H + 80, "leadership kubernetes"))),
    Case("tiny", "HID-003", "warning",
         lambda: pdf(extra=lambda c: text_at(c, 60, 700, "leadership kubernetes", 1))),
    _d("tiny docx", "HID-003", "warning", lambda: docx(extra=run_with('<w:sz w:val="2"/>'))),
    Case("pale", "HID-004", "warning", lambda: pdf(extra=_coloured(Color(0.85, 0.85, 0.85)))),
    Case("grey", "HID-004", "pass", lambda: pdf(extra=_coloured(Color(0.4, 0.4, 0.4)))),
    Case("double layer", "INT-001", "warning", lambda: doubled_layer(0.3)),
    _d("copied page", "INT-002", "warning", lambda: docx(lambda cv: cv + cv)),
    _d("no headings", "STR-001", "warning", lambda: docx(_without_headings)),
    _d("odd heading", "STR-002", "warning", lambda: docx(swap("Skills", "What I Bring Along"))),
    _d("empty section", "STR-003", "warning",
       lambda: docx(lambda cv: [x for x in cv if not x[0].startswith("Python")] + [("Projects", 13, True)])),
    Case("no contact", "CON-001", "warning",
         lambda: pdf(lambda cv: [x for x in cv if x[0] != CONTACT])),
    Case("broken e-mail", "CON-001", "fail",
         lambda: pdf(swap(CONTACT, "Email: alex.example (at) example.com"))),
    _d("link only", "CON-002", "warning", lambda: docx(extra=linked)),
    Case("short years", "DAT-001", "warning", lambda: pdf(swap("Mar 2017 - Dec 2019", "'17 - '19"))),
    Case("year only", "DAT-001", "pass", lambda: pdf(swap("Mar 2017 - Dec 2019", "2017 - 2019"))),
    Case("ambiguous date", "DAT-002", "warning",
         lambda: pdf(swap("Mar 2017 - Dec 2019", "03/04/2017 - 05/06/2019"))),
    Case("reversed", "DAT-003", "warning",
         lambda: pdf(swap("Mar 2017 - Dec 2019", "Dec 2019 - Mar 2017"))),
    _d("detached dates", "DAT-004", "fail",
       lambda: docx(lambda cv: [x for x in cv[:13] if x not in (cv[7], cv[11])]
                    + [cv[7], cv[11]] + cv[13:])),
]  # fmt: skip
