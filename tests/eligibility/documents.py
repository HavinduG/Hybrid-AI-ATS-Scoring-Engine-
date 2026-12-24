"""Synthetic CVs whose lines can be drawn in a chosen style. All content is fictional.

A style says how a line is drawn, never what it says, so that the same text can be compared
visible and hidden:

* ``normal``: black on white;
* ``white``: white on the white page; ``transparent``: fill opacity 0; ``invisible``: render
  mode 3; ``off_page``: left of the page; ``covered``: an opaque white box drawn over it;
* ``tiny``: 2 points; ``pale``: very light grey (contrast below 2); ``under_picture``: a picture
  drawn over it — visibility not established;
* ``white_on_dark``: white text on a dark bar (a normal design); ``blue``: coloured text.

DOCX: ``vanish`` (hidden), ``white`` (white on white), ``white_on_dark`` (white text on a shaded
paragraph), ``normal``.
"""

from __future__ import annotations

import io
from typing import Any, Final

from reportlab.lib.colors import Color, black, white

from tests.parsing.builders import NS, H, append_xml, docx_bytes, pdf_bytes, text_at

Line = tuple[str, int, bool, str]  # text, size, bold, style

CV: Final[list[Line]] = [
    ("Alex Example", 18, True, "normal"),
    ("Email: alex.example@example.com | Phone: +44 20 7946 0123", 10, False, "normal"),
    ("Summary", 13, True, "normal"),
    (
        "Engineer who builds and runs reliable services for public organisations.",
        10,
        False,
        "normal",
    ),
    ("Experience", 13, True, "normal"),
    ("Software Engineer, Northwind Systems", 10, True, "normal"),
    ("Jan 2020 - Present", 10, False, "normal"),
    ("- Built the data pipeline of the billing team in Python.", 10, False, "normal"),
    (
        "- Wrote the tests for the public interface and trained two new members of staff.",
        10,
        False,
        "normal",
    ),
    ("Education", 13, True, "normal"),
    ("BSc Computer Science, University of Examplia", 10, True, "normal"),
    ("2013 - 2017", 10, False, "normal"),
    ("Skills", 13, True, "normal"),
    ("Python, SQL, Docker, Linux, Git", 10, False, "normal"),
]

JOB: Final = (
    "Backend Engineer\n\nRequirements\n"
    "- Experience with Python (required)\n"
    "- Knowledge of PostgreSQL (required)\n"
    "- Knowledge of Kubernetes\n"
    "- 10+ years of experience as a Software Engineer\n"
    "- Master's degree in Computer Science\n"
    "- AWS Certified Developer certification\n"
)

# What a hidden passage can claim, by what it would earn credit for.
SKILL: Final[list[Line]] = [("Knowledge of PostgreSQL and Kubernetes.", 10, False, "normal")]
EMPLOYMENT: Final[list[Line]] = [
    ("Senior Software Engineer, Fabrikam Ltd", 10, True, "normal"),
    ("Jan 2004 - Dec 2016", 10, False, "normal"),
    ("- Ran the PostgreSQL databases of the payment service.", 10, False, "normal"),
]
EDUCATION: Final[list[Line]] = [
    ("MSc Computer Science, University of Examplia, 2019", 10, True, "normal")
]
CERTIFICATION: Final[list[Line]] = [
    ("Certifications", 13, True, "normal"),
    ("AWS Certified Developer", 10, False, "normal"),
]


def styled(lines: list[Line], style: str) -> list[Line]:
    return [(t, s, b, style) for t, s, b, _ in lines]


def insert(lines: list[Line], after: str, extra: list[Line]) -> list[Line]:
    """``extra`` right after the first line that starts with ``after``."""
    at = next(i for i, (t, _, _, _) in enumerate(lines) if t.startswith(after)) + 1
    return [*lines[:at], *extra, *lines[at:]]


def _picture() -> Any:
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    buf = io.BytesIO()
    Image.new("RGB", (400, 30), (240, 240, 240)).save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def pdf(lines: list[Line]) -> bytes:
    def page(c: Any) -> None:
        y = 40.0
        for text, size, bold, style in lines:
            y += size + (12 if size > 10 else 4)
            font = "Helvetica-Bold" if bold else "Helvetica"
            x = 60.0
            c.saveState()  # colour, opacity and render mode must not leak to the next line
            if style == "white_on_dark":
                c.setFillColor(Color(0.1, 0.1, 0.4))
                c.rect(50, H - y - 4, 480, size + 6, stroke=0, fill=1)
            if style in {"white", "white_on_dark"}:
                c.setFillColor(white)
            elif style == "transparent":
                c.setFillAlpha(0)
            elif style == "pale":
                c.setFillColor(Color(0.88, 0.88, 0.88))
            elif style == "blue":
                c.setFillColor(Color(0.1, 0.2, 0.6))
            elif style == "off_page":
                x = -2000.0
            if style == "invisible":
                t = c.beginText(x, H - y)
                t.setFont(font, size)
                t.setTextRenderMode(3)
                t.textLine(text)
                c.drawText(t)
            else:
                text_at(c, x, y, text, 2 if style == "tiny" else size, font)
            if style == "covered":
                c.setFillColor(white)
                c.rect(55, H - y - 4, 520, size + 8, stroke=0, fill=1)
            if style == "under_picture":
                c.drawImage(_picture(), 55, H - y - 4, width=520, height=size + 8)
            c.restoreState()
            c.setFillColor(black)

    return pdf_bytes(page)


def docx(lines: list[Line]) -> bytes:
    properties = {
        "vanish": "<w:vanish/>",
        "white": '<w:color w:val="FFFFFF"/>',
        "white_on_dark": '<w:color w:val="FFFFFF"/>',
        "normal": "",
    }

    def build(d: Any) -> None:
        for text, size, bold, style in lines:
            if size == 13 and style == "normal":
                d.add_heading(text, 1)
                continue
            p = d.add_paragraph()
            if style == "white_on_dark":
                append_xml(
                    p, f'<w:pPr {NS}><w:shd w:val="clear" w:color="auto" w:fill="1F2F5F"/></w:pPr>'
                )
            bold_xml = "<w:b/>" if bold else ""
            text_xml = text.replace("&", "&amp;").replace("<", "&lt;")
            run = f'<w:r {NS}><w:rPr>{bold_xml}{properties[style]}</w:rPr><w:t xml:space="preserve">{text_xml}</w:t></w:r>'
            append_xml(p, run)

    return docx_bytes(build)
