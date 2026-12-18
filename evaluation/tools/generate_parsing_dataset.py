"""Generate the synthetic parsing evaluation dataset and its ground truth.

Usage (from the project root)::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\generate_parsing_dataset.py

The ground truth is built from the *specification* each template renders: the text
segments in their intended reading order, the critical fields it draws, the links it
creates and the layout features it uses. It is never produced by running the parser.
Every document is therefore marked ``ground_truth_origin = "generated_from_spec"`` and
``review_status = "unreviewed"`` until a human checks it.

Reading-order conventions encoded in the expected order:
* full-width content above/below columns is read in vertical order;
* columns are read left column first, top to bottom;
* side-by-side items on one row (title + right-aligned date) are read left to right;
* tables are read row by row; running headers first and footers last on each page;
* DOCX text boxes follow the paragraph they are anchored to.

Requirements: reportlab, Pillow, python-docx, and the Windows fonts Arial, Times New
Roman, Calibri and Georgia (``C:\\Windows\\Fonts``). Set ``ATS_DATASET_FONT_DIR`` to
use another folder with the same TrueType files.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import random
import sys
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from personas import PERSONAS, Persona

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evaluation" / "datasets" / "parsing_v1"
DATASET_VERSION = "parsing-v1.1.0"
GENERATOR_VERSION = "1.0.0"
FONT_DIR = Path(os.environ.get("ATS_DATASET_FONT_DIR", r"C:\Windows\Fonts"))
DASH = "\u2013"
BUL = "\u2022"

# --------------------------------------------------------------------------- ground truth


@dataclass
class GroundTruth:
    segments: list[str] = field(default_factory=list)
    critical: list[dict[str, str]] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    labels: set[str] = field(default_factory=set)
    page_classes: dict[int, str] = field(default_factory=dict)

    def seg(self, text: str) -> None:
        if text.strip():
            self.segments.append(text)

    def crit(self, kind: str, value: str) -> None:
        if {"type": kind, "value": value} not in self.critical:
            self.critical.append({"type": kind, "value": value})


def date_range(a: str, b: str) -> str:
    return f"{a} {DASH} {b}"


# --------------------------------------------------------------------------- PDF helpers

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.utils import ImageReader, simpleSplit  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.pdfgen import canvas as rl_canvas  # noqa: E402
from reportlab.platypus import Table, TableStyle  # noqa: E402

FONTS = {
    "Arial": "arial.ttf",
    "Arial-Bold": "arialbd.ttf",
    "Arial-Italic": "ariali.ttf",
    "Times": "times.ttf",
    "Times-Bold": "timesbd.ttf",
    "Times-Italic": "timesi.ttf",
    "Calibri": "calibri.ttf",
    "Calibri-Bold": "calibrib.ttf",
    "Calibri-Italic": "calibrii.ttf",
    "Georgia": "georgia.ttf",
    "Georgia-Bold": "georgiab.ttf",
}
for _name, _file in FONTS.items():
    pdfmetrics.registerFont(TTFont(_name, str(FONT_DIR / _file)))

W, H = A4


class Pdf:
    """Canvas wrapper with a y cursor (top-down coordinates) and GT recording."""

    def __init__(
        self,
        path: Path,
        gt: GroundTruth,
        *,
        top: float = 50,
        bottom: float = 60,
        header: Callable[[Pdf], None] | None = None,
        footer: Callable[[Pdf], None] | None = None,
    ):
        self.c = rl_canvas.Canvas(str(path), pagesize=A4, invariant=1)
        self.c.setTitle("Synthetic CV")
        self.c.setAuthor("ATS engine dataset generator")
        self.gt = gt
        self.top, self.bottom = top, bottom
        self.y = top
        self.page = 1
        self.header, self.footer = header, footer
        if header:
            header(self)

    # coordinates: y measured from the top of the page
    def _ry(self, y: float) -> float:
        return H - y

    def line(
        self,
        x: float,
        y: float,
        text: str,
        font: str,
        size: float,
        *,
        align: str = "left",
        color: colors.Color = colors.black,
        record: bool = True,
    ) -> None:
        self.c.setFont(font, size)
        self.c.setFillColor(color)
        if align == "center":
            self.c.drawCentredString(x, self._ry(y), text)
        elif align == "right":
            self.c.drawRightString(x, self._ry(y), text)
        else:
            self.c.drawString(x, self._ry(y), text)
        self.c.setFillColor(colors.black)
        if record:
            self.gt.seg(text)

    def link(self, x: float, y: float, text: str, url: str, font: str, size: float) -> None:
        self.line(x, y, text, font, size, color=colors.HexColor("#1a4f9c"))
        w = pdfmetrics.stringWidth(text, font, size)
        self.c.linkURL(url, (x, self._ry(y) - 2, x + w, self._ry(y) + size), relative=0)
        self.gt.links.append(url)
        self.gt.labels.add("hyperlinks")

    def ensure(self, needed: float) -> None:
        if self.y + needed > H - self.bottom:
            self.new_page()

    def new_page(self) -> None:
        if self.footer:
            self.footer(self)
        self.c.showPage()
        self.page += 1
        self.y = self.top
        if self.header:
            self.header(self)

    def para(
        self,
        text: str,
        x: float,
        width: float,
        font: str,
        size: float,
        leading: float,
        *,
        bullet: str | None = None,
        space_after: float = 0.0,
        flow: bool = True,
    ) -> None:
        """Wrapped paragraph at the cursor. Records one GT segment (bullet included)."""
        indent = 11 if bullet else 0
        lines = simpleSplit(text, font, size, width - indent)
        if flow:
            self.ensure(leading * len(lines))
        for i, ln in enumerate(lines):
            self.y += leading
            if bullet and i == 0:
                self.line(x, self.y, bullet, font, size, record=False)
            self.line(x + indent, self.y, ln, font, size, record=False)
        self.gt.seg(f"{bullet} {text}" if bullet else text)
        self.y += space_after

    def heading(
        self,
        text: str,
        x: float,
        font: str,
        size: float,
        *,
        rule_to: float | None = None,
        space_before: float = 10,
        space_after: float = 3,
        color: colors.Color = colors.black,
    ) -> None:
        self.ensure(space_before + size + 20)
        self.y += space_before + size
        self.line(x, self.y, text, font, size, color=color)
        if rule_to is not None:
            self.c.setStrokeColor(colors.HexColor("#888888"))
            self.c.setLineWidth(0.6)
            self.c.line(x, self._ry(self.y + 4), rule_to, self._ry(self.y + 4))
        self.y += space_after

    def save(self) -> None:
        if self.footer:
            self.footer(self)
        self.c.showPage()
        self.c.save()


def logo_png(seed: int, size: int = 120) -> bytes:
    from PIL import Image, ImageDraw

    rnd = random.Random(seed)
    img = Image.new(
        "RGB", (size, size), (rnd.randint(30, 90), rnd.randint(80, 140), rnd.randint(140, 200))
    )
    d = ImageDraw.Draw(img)
    for i in range(4):
        d.ellipse(
            (10 + i * 20, 10 + i * 15, 70 + i * 10, 70 + i * 12), outline=(255, 255, 255), width=4
        )
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def contact_crit(gt: GroundTruth, p: Persona) -> None:
    gt.crit("name", p.name)
    gt.crit("email", p.email)
    gt.crit("phone", p.phone)


# --------------------------------------------------------------------------- PDF templates


def pdf_classic(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.add("single_column")
    d = Pdf(path, gt)
    x, wd = 56, W - 112
    d.y = 40
    d.y += 22
    d.line(x, d.y, p.name, "Arial-Bold", 20)
    d.y += 16
    d.line(x, d.y, p.title, "Arial", 12)
    d.y += 15
    d.line(x, d.y, f"{p.email}  |  {p.phone}  |  {p.location}", "Arial", 9.5)
    contact_crit(gt, p)
    for text, url in p.links:
        d.y += 13
        d.link(x, d.y, text, url, "Arial", 9.5)
    d.heading("SUMMARY", x, "Arial-Bold", 11)
    d.para(p.summary, x, wd, "Arial", 10, 13)
    d.heading("EXPERIENCE", x, "Arial-Bold", 11)
    for job in p.jobs:
        d.ensure(60)
        d.y += 15
        d.line(x, d.y, job.title, "Arial-Bold", 10.5)
        gt.crit("job_title", job.title)
        d.y += 13
        d.line(x, d.y, f"{job.org}, {job.location}", "Arial-Italic", 9.5)
        gt.crit("organisation", job.org)
        d.y += 13
        d.line(x, d.y, date_range(job.start, job.end), "Arial", 9.5)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 8, wd - 8, "Arial", 10, 13, bullet=BUL)
    d.heading("EDUCATION", x, "Arial-Bold", 11)
    for e in p.education:
        d.y += 14
        d.line(x, d.y, e.degree, "Arial-Bold", 10)
        gt.crit("degree", e.degree)
        d.y += 13
        d.line(x, d.y, f"{e.institution}, {e.start} {DASH} {e.end}", "Arial", 9.5)
        gt.crit("institution", e.institution)
    d.heading("SKILLS", x, "Arial-Bold", 11)
    d.para(", ".join(p.skills), x, wd, "Arial", 10, 13)
    for s in p.skills:
        gt.crit("skill", s)
    d.heading("CERTIFICATIONS", x, "Arial-Bold", 11)
    for cert in p.certifications:
        d.para(cert, x + 8, wd - 8, "Arial", 10, 13, bullet=BUL)
        gt.crit("certification", cert)
    d.heading("LANGUAGES", x, "Arial-Bold", 11)
    d.para(", ".join(p.languages), x, wd, "Arial", 10, 13)
    d.save()


def _sidebar(
    d: Pdf, p: Persona, x: float, wd: float, font: str, bold: str, gt: GroundTruth
) -> None:
    d.heading("CONTACT", x, bold, 10, space_before=6)
    for item in (p.email, p.phone, p.location):
        d.para(item, x, wd, font, 9, 12)
    contact_crit(gt, p)
    for text, url in p.links:
        d.y += 12
        d.link(x, d.y, text, url, font, 8)
    d.heading("SKILLS", x, bold, 10)
    for s in p.skills:
        d.para(s, x, wd, font, 9, 12, bullet=BUL)
        gt.crit("skill", s)
    d.heading("LANGUAGES", x, bold, 10)
    for lang in p.languages:
        d.para(lang, x, wd, font, 9, 12)
    d.heading("CERTIFICATIONS", x, bold, 10)
    for cert in p.certifications:
        d.para(cert, x, wd, font, 9, 12)
        gt.crit("certification", cert)


def _main(
    d: Pdf, p: Persona, x: float, wd: float, font: str, bold: str, italic: str, gt: GroundTruth
) -> None:
    d.heading("PROFILE", x, bold, 11, space_before=6)
    d.para(p.summary, x, wd, font, 9.5, 12.5)
    d.heading("EXPERIENCE", x, bold, 11)
    for job in p.jobs:
        d.y += 14
        d.line(x, d.y, job.title, bold, 10)
        gt.crit("job_title", job.title)
        d.y += 12
        d.line(x, d.y, f"{job.org} | {job.location}", italic, 9)
        gt.crit("organisation", job.org)
        d.y += 12
        d.line(x, d.y, date_range(job.start, job.end), font, 9)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 4, wd - 4, font, 9.5, 12, bullet=BUL)
    d.heading("EDUCATION", x, bold, 11)
    for e in p.education:
        d.y += 13
        d.line(x, d.y, e.degree, bold, 9.5)
        gt.crit("degree", e.degree)
        d.y += 12
        d.line(x, d.y, f"{e.institution} {DASH} {e.end}", font, 9)
        gt.crit("institution", e.institution)


def pdf_sidebar_left(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.add("multi_column")
    d = Pdf(path, gt)
    d.c.setFillColor(colors.HexColor("#eef1f5"))
    d.c.rect(0, 0, 195, H - 110, stroke=0, fill=1)
    d.c.setFillColor(colors.black)
    d.y = 48
    d.line(40, d.y, p.name, "Calibri-Bold", 24)
    d.y += 20
    d.line(40, d.y, p.title, "Calibri", 13)
    top = 110
    d.y = top
    _sidebar(d, p, 30, 150, "Calibri", "Calibri-Bold", gt)
    d.y = top
    _main(d, p, 215, 340, "Calibri", "Calibri-Bold", "Calibri-Italic", gt)
    d.save()


def pdf_ruled_tables(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"single_column", "tables"})
    d = Pdf(path, gt)
    x, wd = 50, W - 100
    d.y = 45
    d.line(x, d.y, p.name, "Georgia-Bold", 19)
    d.y += 16
    d.line(x, d.y, f"{p.title} {DASH} {p.location}", "Georgia", 11)
    d.y += 14
    d.line(x, d.y, f"{p.email} {BUL} {p.phone}", "Georgia", 9.5)
    contact_crit(gt, p)
    d.heading("Profile", x, "Georgia-Bold", 12)
    d.para(p.summary, x, wd, "Georgia", 9.5, 12.5)

    def table(rows: list[list[str]], widths: list[float]) -> None:
        t = Table(rows, colWidths=widths)
        t.setStyle(
            TableStyle(
                [
                    ("FONT", (0, 0), (-1, -1), "Arial", 8.5),
                    ("FONT", (0, 0), (-1, 0), "Arial-Bold", 8.5),
                    ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#555555")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        _, th = t.wrapOn(d.c, wd, H)
        d.ensure(th + 10)
        d.y += 6
        t.drawOn(d.c, x, H - d.y - th)
        d.y += th
        for row in rows:
            for cell in row:
                gt.seg(cell)

    d.heading("Experience", x, "Georgia-Bold", 12)
    table(
        [["Period", "Role", "Organisation"]]
        + [[date_range(j.start, j.end), j.title, j.org] for j in p.jobs],
        [110, 190, 195],
    )
    for j in p.jobs:
        gt.crit("job_title", j.title)
        gt.crit("organisation", j.org)
        gt.crit("date_range", date_range(j.start, j.end))
    d.heading("Key achievements", x, "Georgia-Bold", 12)
    for j in p.jobs:
        for b in j.bullets[:2]:
            d.para(b, x + 6, wd - 6, "Georgia", 9.5, 12.5, bullet=BUL)
    d.heading("Education", x, "Georgia-Bold", 12)
    table(
        [["Years", "Qualification", "Institution"]]
        + [[f"{e.start}{DASH}{e.end}", e.degree, e.institution] for e in p.education],
        [80, 210, 205],
    )
    for e in p.education:
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.heading("Skills", x, "Georgia-Bold", 12)
    skills = list(p.skills)
    rows = [
        skills[i : i + 3] + [""] * (3 - len(skills[i : i + 3])) for i in range(0, len(skills), 3)
    ]
    table(rows, [165, 165, 165])
    for s in skills:
        gt.crit("skill", s)
    d.heading("Certifications and languages", x, "Georgia-Bold", 12)
    d.para("; ".join(p.certifications + p.languages), x, wd, "Georgia", 9.5, 12.5)
    for cert in p.certifications:
        gt.crit("certification", cert)
    d.save()


def pdf_multipage_running(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"single_column", "header_footer_text"})
    total = 2

    def header(d: Pdf) -> None:
        d.line(
            56,
            30,
            f"{p.name} {DASH} Curriculum Vitae",
            "Arial-Italic",
            8,
            color=colors.HexColor("#666666"),
        )

    def footer(d: Pdf) -> None:
        d.line(W / 2, H - 28, f"Page {d.page} of {total}", "Arial", 8, align="center")

    d = Pdf(path, gt, top=60, bottom=70, header=header, footer=footer)
    x, wd = 56, W - 112
    d.y += 22
    d.line(x, d.y, p.name, "Arial-Bold", 22)
    d.y += 18
    d.line(x, d.y, p.title, "Arial", 13)
    d.y += 16
    d.line(x, d.y, p.email, "Arial", 10.5)
    d.y += 14
    d.line(x, d.y, p.phone, "Arial", 10.5)
    contact_crit(gt, p)
    d.heading("Professional summary", x, "Arial-Bold", 13, space_before=16)
    d.para(p.summary, x, wd, "Arial", 11, 16)
    d.heading("Work experience", x, "Arial-Bold", 13, space_before=16)
    for job in p.jobs:
        d.ensure(80)
        d.y += 18
        d.line(x, d.y, f"{job.title}, {job.org}", "Arial-Bold", 11)
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        d.y += 15
        d.line(x, d.y, f"{date_range(job.start, job.end)} | {job.location}", "Arial", 10)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 10, wd - 10, "Arial", 11, 16, bullet=BUL, space_after=2)
    d.new_page()
    d.heading("Education", x, "Arial-Bold", 13, space_before=6)
    for e in p.education:
        d.y += 17
        d.line(x, d.y, f"{e.degree} {DASH} {e.institution} ({e.end})", "Arial", 11)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.heading("Skills", x, "Arial-Bold", 13, space_before=16)
    for s in p.skills:
        d.para(s, x + 10, wd - 10, "Arial", 11, 15, bullet=BUL)
        gt.crit("skill", s)
    d.heading("Certifications", x, "Arial-Bold", 13, space_before=16)
    for cert in p.certifications:
        d.para(cert, x, wd, "Arial", 11, 15)
        gt.crit("certification", cert)
    d.heading("Languages", x, "Arial-Bold", 13, space_before=16)
    d.para(", ".join(p.languages), x, wd, "Arial", 11, 15)
    d.save()


def _scan_image(lines: list[tuple[str, int, bool]], seed: int) -> bytes:
    """Render text lines (text, size_pt, bold) to a noisy 150-dpi page image."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    dpi = 150
    px = lambda pt: int(pt * dpi / 72)  # noqa: E731
    img = Image.new("L", (px(W), px(H)), 248)
    draw = ImageDraw.Draw(img)
    y = px(50)
    x = px(60)
    max_w = px(W - 120)
    for text, size, bold in lines:
        font = ImageFont.truetype(
            str(FONT_DIR / ("arialbd.ttf" if bold else "arial.ttf")), px(size)
        )
        words, current = text.split(), ""
        wrapped: list[str] = []
        for w_ in words:
            trial = f"{current} {w_}".strip()
            if font.getlength(trial) <= max_w:
                current = trial
            else:
                wrapped.append(current)
                current = w_
        wrapped.append(current)
        for ln in wrapped:
            draw.text((x, y), ln, fill=25, font=font)
            y += int(px(size) * 1.45)
        y += px(3)
    rnd = random.Random(seed)
    for _ in range(1500):
        cx, cy = rnd.randrange(img.width), rnd.randrange(img.height)
        draw.point((cx, cy), fill=rnd.randint(120, 200))
    img = img.rotate(0.4, resample=Image.Resampling.BICUBIC, fillcolor=248).filter(
        ImageFilter.GaussianBlur(0.5)
    )
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def _scan_lines(p: Persona, gt: GroundTruth, part: str = "all") -> list[tuple[str, int, bool]]:
    lines: list[tuple[str, int, bool]] = []

    def add(text: str, size: int = 11, bold: bool = False) -> None:
        lines.append((text, size, bold))
        gt.seg(text)

    if part in ("all", "first"):
        add(p.name, 20, True)
        add(p.title, 13)
        add(f"{p.email} | {p.phone}", 11)
        contact_crit(gt, p)
        add("SUMMARY", 12, True)
        add(p.summary)
        add("EXPERIENCE", 12, True)
        for j in p.jobs:
            add(f"{j.title}, {j.org}", 11, True)
            gt.crit("job_title", j.title)
            gt.crit("organisation", j.org)
            add(date_range(j.start, j.end))
            for b in j.bullets[:2]:
                add(f"- {b}")
    if part in ("all", "second"):
        add("EDUCATION", 12, True)
        for e in p.education:
            add(f"{e.degree}, {e.institution}")
            gt.crit("degree", e.degree)
            gt.crit("institution", e.institution)
        add("SKILLS", 12, True)
        add(", ".join(p.skills))
        for s in p.skills:
            gt.crit("skill", s)
        add("LANGUAGES", 12, True)
        add(", ".join(p.languages))
    return lines


def pdf_scanned(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"scanned_pages", "images"})
    gt.page_classes[1] = "scanned"
    image = _scan_image(_scan_lines(p, gt), seed=zlib.crc32(p.key.encode()) % 1000)
    c = rl_canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.drawImage(ImageReader(io.BytesIO(image)), 0, 0, W, H)
    c.showPage()
    c.save()


def pdf_unicode_links(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"single_column", "hyperlinks"})
    d = Pdf(path, gt)
    x, wd = 60, W - 120
    accent = colors.HexColor("#2b6f73")
    d.y = 50
    d.line(x, d.y, p.name, "Calibri-Bold", 22, color=accent)
    d.y += 18
    d.line(x, d.y, f"{p.title} {BUL} {p.location}", "Calibri", 12)
    d.y += 16
    d.link(x, d.y, p.email, f"mailto:{p.email}", "Calibri", 10)
    d.y += 13
    d.line(x, d.y, p.phone, "Calibri", 10)
    contact_crit(gt, p)
    for text, url in p.links:
        d.y += 13
        d.link(x, d.y, text, url, "Calibri", 10)
    d.heading("Profile", x, "Calibri-Bold", 13, rule_to=W - 60, color=accent)
    d.para(p.summary, x, wd, "Calibri", 10.5, 14)
    d.heading("Experience", x, "Calibri-Bold", 13, rule_to=W - 60, color=accent)
    for job in p.jobs:
        d.y += 15
        d.line(x, d.y, f"{job.title} {DASH} {job.org}", "Calibri-Bold", 11)
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        d.y += 13
        d.line(
            x, d.y, f"{job.location} {BUL} {date_range(job.start, job.end)}", "Calibri-Italic", 10
        )
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 6, wd - 6, "Calibri", 10.5, 14, bullet=BUL)
    d.heading("Education", x, "Calibri-Bold", 13, rule_to=W - 60, color=accent)
    for e in p.education:
        d.para(f"{e.degree}, {e.institution} ({e.start}{DASH}{e.end})", x, wd, "Calibri", 10.5, 14)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.heading("Skills & tools", x, "Calibri-Bold", 13, rule_to=W - 60, color=accent)
    d.para(" · ".join(p.skills), x, wd, "Calibri", 10.5, 14)
    for s in p.skills:
        gt.crit("skill", s)
    d.heading("Languages & certificates", x, "Calibri-Bold", 13, rule_to=W - 60, color=accent)
    d.para("Languages: " + " · ".join(p.languages), x, wd, "Calibri", 10.5, 14)
    d.para("Certificates: " + " · ".join(p.certifications), x, wd, "Calibri", 10.5, 14)
    for cert in p.certifications:
        gt.crit("certification", cert)
    d.para(
        "Availability: 4 weeks’ notice · Salary range ≥ €55k / £48k · Hybrid (≈ 60% on-site)",
        x,
        wd,
        "Calibri",
        10,
        13,
    )
    d.save()


def pdf_modern_rows(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.add("single_column")
    d = Pdf(path, gt)
    x, right = 60, W - 60
    d.y = 52
    d.line(W / 2, d.y, p.name.upper(), "Times-Bold", 22, align="center")
    gt.crit("name", p.name.upper())
    gt.crit("email", p.email)
    gt.crit("phone", p.phone)
    d.y += 18
    d.line(W / 2, d.y, p.title, "Times-Italic", 13, align="center")
    d.y += 16
    d.line(W / 2, d.y, f"{p.email} {BUL} {p.phone} {BUL} {p.location}", "Times", 10, align="center")
    d.heading("Summary", x, "Times-Bold", 13, rule_to=right)
    d.para(p.summary, x, right - x, "Times", 10.5, 13.5)
    d.heading("Professional Experience", x, "Times-Bold", 13, rule_to=right)
    for job in p.jobs:
        d.ensure(70)
        d.y += 16
        d.line(x, d.y, job.title, "Times-Bold", 11)
        d.line(right, d.y, date_range(job.start, job.end), "Times", 10.5, align="right")
        gt.crit("job_title", job.title)
        gt.crit("date_range", date_range(job.start, job.end))
        d.y += 13
        d.line(x, d.y, job.org, "Times-Italic", 10.5)
        d.line(right, d.y, job.location, "Times-Italic", 10.5, align="right")
        gt.crit("organisation", job.org)
        for b in job.bullets:
            d.para(b, x + 10, right - x - 10, "Times", 10.5, 13.5, bullet=BUL)
    d.heading("Education", x, "Times-Bold", 13, rule_to=right)
    for e in p.education:
        d.y += 15
        d.line(x, d.y, e.degree, "Times-Bold", 11)
        d.line(right, d.y, f"{e.start} {DASH} {e.end}", "Times", 10.5, align="right")
        d.y += 13
        d.line(x, d.y, e.institution, "Times-Italic", 10.5)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.heading("Skills", x, "Times-Bold", 13, rule_to=right)
    d.para("; ".join(p.skills), x, right - x, "Times", 10.5, 13.5)
    for s in p.skills:
        gt.crit("skill", s)
    d.heading("Certifications", x, "Times-Bold", 13, rule_to=right)
    for cert in p.certifications:
        d.para(cert, x, right - x, "Times", 10.5, 13.5)
        gt.crit("certification", cert)
    d.save()


def pdf_sidebar_right(path: Path, p: Persona, gt: GroundTruth, seed: int) -> None:
    gt.labels.update({"multi_column", "images"})
    d = Pdf(path, gt)
    d.c.drawImage(ImageReader(io.BytesIO(logo_png(seed))), W - 150, H - 140, 100, 100)
    d.y = 60
    d.line(40, d.y, p.name, "Arial-Bold", 23)
    d.y += 20
    d.line(40, d.y, p.title, "Arial", 13)
    d.y += 16
    d.line(40, d.y, p.location, "Arial", 10)
    d.c.setFillColor(colors.HexColor("#f3efe6"))
    d.c.rect(380, 40, W - 380, H - 200, stroke=0, fill=1)
    d.c.setFillColor(colors.black)
    top = 160
    d.y = top
    _main(d, p, 40, 320, "Arial", "Arial-Bold", "Arial-Italic", gt)
    d.y = top
    _sidebar(d, p, 395, 160, "Arial", "Arial-Bold", gt)
    d.save()


def pdf_three_column(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.add("multi_column")
    d = Pdf(path, gt)
    x, wd = 45, W - 90
    d.y = 50
    d.line(x, d.y, p.name, "Verdana-Bold" if "Verdana-Bold" in FONTS else "Arial-Bold", 19)
    d.y += 17
    d.line(x, d.y, f"{p.title} | {p.email} | {p.phone}", "Arial", 9.5)
    contact_crit(gt, p)
    d.heading("Summary", x, "Arial-Bold", 12)
    d.para(p.summary, x, wd, "Arial", 9.5, 12.5)
    top = d.y + 8
    col_w = (wd - 30) / 3
    cols = [
        ("Core skills", list(p.skills)),
        ("Certifications", list(p.certifications)),
        ("Languages", list(p.languages)),
    ]
    bottoms = []
    for i, (title, items) in enumerate(cols):
        cx = x + i * (col_w + 15)
        d.y = top
        d.heading(title, cx, "Arial-Bold", 11, space_before=6)
        for item in items:
            d.para(item, cx, col_w, "Arial", 9, 12, bullet=BUL, flow=False)
        bottoms.append(d.y)
    for s in p.skills:
        gt.crit("skill", s)
    for cert in p.certifications:
        gt.crit("certification", cert)
    d.y = max(bottoms) + 6
    d.heading("Experience", x, "Arial-Bold", 12)
    for job in p.jobs:
        d.y += 14
        d.line(
            x, d.y, f"{job.title} | {job.org} | {date_range(job.start, job.end)}", "Arial-Bold", 9.5
        )
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 6, wd - 6, "Arial", 9.5, 12.5, bullet=BUL)
    d.heading("Education", x, "Arial-Bold", 12)
    for e in p.education:
        d.para(f"{e.degree} {DASH} {e.institution}, {e.end}", x, wd, "Arial", 9.5, 12.5)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.save()


def pdf_multipage_numbers(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"single_column", "header_footer_text"})

    def footer(d: Pdf) -> None:
        d.line(W / 2, H - 30, str(d.page), "Georgia", 9, align="center")

    d = Pdf(path, gt, top=50, bottom=70, footer=footer)
    x, wd = 70, W - 140
    d.y += 24
    d.line(x, d.y, p.name, "Georgia-Bold", 24)
    d.y += 20
    d.line(x, d.y, p.title, "Georgia", 14)
    d.y += 18
    d.line(x, d.y, f"{p.email} / {p.phone}", "Georgia", 11)
    contact_crit(gt, p)
    d.heading("About me", x, "Georgia-Bold", 15, space_before=20)
    d.para(p.summary, x, wd, "Georgia", 12, 18)
    d.heading("Career history", x, "Georgia-Bold", 15, space_before=20)
    for job in p.jobs:
        d.ensure(90)
        d.y += 20
        d.line(x, d.y, job.title, "Georgia-Bold", 12.5)
        gt.crit("job_title", job.title)
        d.y += 16
        d.line(x, d.y, f"{job.org} ({date_range(job.start, job.end)})", "Georgia", 11.5)
        gt.crit("organisation", job.org)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 12, wd - 12, "Georgia", 12, 18, bullet=BUL, space_after=3)
    d.new_page()
    d.heading("Education", x, "Georgia-Bold", 15, space_before=6)
    for e in p.education:
        d.para(f"{e.degree}, {e.institution}, {e.start}{DASH}{e.end}", x, wd, "Georgia", 12, 18)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.new_page()
    d.heading("Skills", x, "Georgia-Bold", 15, space_before=6)
    for s in p.skills:
        d.para(s, x + 12, wd - 12, "Georgia", 12, 18, bullet=BUL)
        gt.crit("skill", s)
    d.heading("Certifications and languages", x, "Georgia-Bold", 15, space_before=20)
    for item in p.certifications + p.languages:
        d.para(item, x, wd, "Georgia", 12, 18)
    for cert in p.certifications:
        gt.crit("certification", cert)
    d.save()


def pdf_mixed_scanned(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"single_column", "scanned_pages", "mixed_content", "images"})
    gt.page_classes.update({1: "text", 2: "scanned"})
    d = Pdf(path, gt)
    x, wd = 56, W - 112
    d.y = 50
    d.line(x, d.y, p.name, "Arial-Bold", 20)
    d.y += 16
    d.line(x, d.y, f"{p.title} | {p.email} | {p.phone}", "Arial", 10)
    contact_crit(gt, p)
    d.heading("SUMMARY", x, "Arial-Bold", 11)
    d.para(p.summary, x, wd, "Arial", 10, 13)
    d.heading("EXPERIENCE", x, "Arial-Bold", 11)
    for job in p.jobs:
        d.y += 15
        d.line(x, d.y, f"{job.title}, {job.org}", "Arial-Bold", 10.5)
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        d.y += 13
        d.line(x, d.y, date_range(job.start, job.end), "Arial", 9.5)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 8, wd - 8, "Arial", 10, 13, bullet=BUL)
    d.c.showPage()
    image = _scan_image(_scan_lines(p, gt, part="second"), seed=zlib.crc32(p.key.encode()) % 997)
    d.c.drawImage(ImageReader(io.BytesIO(image)), 0, 0, W, H)
    d.c.showPage()
    d.c.save()


def pdf_complex_order(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.add("multi_column")
    d = Pdf(path, gt)
    x, right = 45, W - 45
    mid = W / 2 + 10
    d.y = 50
    d.line(x, d.y, p.name, "Calibri-Bold", 22)
    d.y += 18
    d.line(x, d.y, p.title, "Calibri", 12)
    top = d.y + 10
    # band 1: two columns (summary | contact + links)
    d.y = top
    d.heading("About", x, "Calibri-Bold", 12, space_before=4)
    d.para(p.summary, x, mid - x - 25, "Calibri", 10, 13)
    left_bottom = d.y
    d.y = top
    d.heading("Contact", mid, "Calibri-Bold", 12, space_before=4)
    for item in (p.email, p.phone, p.location):
        d.para(item, mid, right - mid, "Calibri", 10, 13)
    contact_crit(gt, p)
    for text, url in p.links:
        d.y += 13
        d.link(mid, d.y, text, url, "Calibri", 9.5)
    d.y = max(d.y, left_bottom) + 6
    # band 2: full width experience with right-aligned dates
    d.heading("Experience", x, "Calibri-Bold", 12)
    for job in p.jobs:
        d.y += 15
        d.line(x, d.y, f"{job.title}, {job.org}", "Calibri-Bold", 10.5)
        d.line(right, d.y, date_range(job.start, job.end), "Calibri", 10, align="right")
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 8, right - x - 8, "Calibri", 10, 13, bullet=BUL)
    top2 = d.y + 8
    # band 3: two columns again (education | skills + languages)
    d.y = top2
    d.heading("Education", x, "Calibri-Bold", 12, space_before=4)
    for e in p.education:
        d.para(e.degree, x, mid - x - 25, "Calibri-Bold", 10, 13)
        d.para(f"{e.institution}, {e.end}", x, mid - x - 25, "Calibri", 10, 13)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.heading("Certifications", x, "Calibri-Bold", 12)
    for cert in p.certifications:
        d.para(cert, x, mid - x - 25, "Calibri", 10, 13)
        gt.crit("certification", cert)
    d.y = top2
    d.heading("Skills", mid, "Calibri-Bold", 12, space_before=4)
    d.para(", ".join(p.skills), mid, right - mid, "Calibri", 10, 13)
    for s in p.skills:
        gt.crit("skill", s)
    d.heading("Languages", mid, "Calibri-Bold", 12)
    for lang in p.languages:
        d.para(lang, mid, right - mid, "Calibri", 10, 13)
    d.save()


def pdf_rows_compact(path: Path, p: Persona, gt: GroundTruth) -> None:
    """Validation counterpart of row layouts: title|dates and org|location rows."""
    gt.labels.add("single_column")
    d = Pdf(path, gt)
    x, right = 50, W - 50
    d.y = 48
    d.line(x, d.y, p.name, "Arial-Bold", 18)
    d.line(right, d.y, p.phone, "Arial", 9.5, align="right")
    d.y += 14
    d.line(x, d.y, p.title, "Arial", 11)
    d.line(right, d.y, p.email, "Arial", 9.5, align="right")
    contact_crit(gt, p)
    d.heading("EXPERIENCE", x, "Arial-Bold", 11, rule_to=right)
    for job in p.jobs:
        d.ensure(70)
        d.y += 15
        d.line(x, d.y, job.org, "Arial-Bold", 10.5)
        d.line(right, d.y, job.location, "Arial", 10, align="right")
        gt.crit("organisation", job.org)
        d.y += 13
        d.line(x, d.y, job.title, "Arial-Italic", 10)
        d.line(right, d.y, date_range(job.start, job.end), "Arial-Italic", 10, align="right")
        gt.crit("job_title", job.title)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 10, right - x - 10, "Arial", 10, 13, bullet=BUL)
    d.heading("EDUCATION", x, "Arial-Bold", 11, rule_to=right)
    for e in p.education:
        d.y += 14
        d.line(x, d.y, e.institution, "Arial-Bold", 10.5)
        d.line(right, d.y, e.end, "Arial", 10, align="right")
        d.y += 13
        d.line(x, d.y, e.degree, "Arial-Italic", 10)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.heading("SKILLS", x, "Arial-Bold", 11, rule_to=right)
    d.para(", ".join(p.skills), x, right - x, "Arial", 10, 13)
    for s in p.skills:
        gt.crit("skill", s)
    d.heading("CERTIFICATIONS", x, "Arial-Bold", 11, rule_to=right)
    for cert in p.certifications:
        d.para(cert, x, right - x, "Arial", 10, 13)
        gt.crit("certification", cert)
    d.save()


def pdf_banded_columns(path: Path, p: Persona, gt: GroundTruth) -> None:
    """Validation counterpart of banded layouts: full width, 3 headed columns, 2 columns."""
    gt.labels.add("multi_column")
    d = Pdf(path, gt)
    x, right = 50, W - 50
    wd = right - x
    d.y = 50
    d.line(x, d.y, p.name, "Georgia-Bold", 20)
    d.y += 16
    d.line(x, d.y, f"{p.title} {DASH} {p.email} {DASH} {p.phone}", "Georgia", 9.5)
    contact_crit(gt, p)
    d.heading("Profile", x, "Georgia-Bold", 12)
    d.para(p.summary, x, wd, "Georgia", 9.5, 12.5)
    top = d.y + 6
    col_w = (wd - 24) / 3
    bottoms = []
    for i, (title, items) in enumerate(
        (
            ("Skills", list(p.skills)),
            ("Languages", list(p.languages)),
            ("Certificates", list(p.certifications)),
        )
    ):
        cx = x + i * (col_w + 12)
        d.y = top
        d.heading(title, cx, "Georgia-Bold", 10.5, space_before=6)
        for item in items:
            d.para(item, cx, col_w, "Georgia", 9, 11.5, flow=False)
        bottoms.append(d.y)
    for s in p.skills:
        gt.crit("skill", s)
    for cert in p.certifications:
        gt.crit("certification", cert)
    d.y = max(bottoms) + 4
    d.heading("Experience", x, "Georgia-Bold", 12)
    for job in p.jobs:
        d.y += 14
        d.line(x, d.y, f"{job.title} {DASH} {job.org}", "Georgia-Bold", 10)
        d.line(right, d.y, date_range(job.start, job.end), "Georgia", 9.5, align="right")
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            d.para(b, x + 8, wd - 8, "Georgia", 9.5, 12.5, bullet=BUL)
    mid = x + wd / 2 + 8
    top2 = d.y + 6
    d.y = top2
    d.heading("Education", x, "Georgia-Bold", 12, space_before=4)
    for e in p.education:
        d.para(f"{e.degree}, {e.institution} ({e.end})", x, mid - x - 20, "Georgia", 9.5, 12.5)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    d.y = top2
    d.heading("Links", mid, "Georgia-Bold", 12, space_before=4)
    for text, url in p.links:
        d.y += 12.5
        d.link(mid, d.y, text, url, "Georgia", 9.5)
    d.para(p.location, mid, right - mid, "Georgia", 9.5, 12.5)
    d.save()


# --------------------------------------------------------------------------- DOCX helpers

import docx  # noqa: E402
from docx.enum.section import WD_SECTION  # noqa: E402
from docx.opc.constants import RELATIONSHIP_TYPE as RT  # noqa: E402
from docx.oxml import OxmlElement, parse_xml  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Pt  # noqa: E402

NS_DECL = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
    'xmlns:v="urn:schemas-microsoft-com:vml"'
)


FIXED_TIME = (2026, 1, 1, 0, 0, 0)


def save_docx(d: object, path: Path) -> None:
    """Save with fixed ZIP timestamps so regenerated files are byte-identical."""
    buf = io.BytesIO()
    d.save(buf)  # type: ignore[attr-defined]
    with (
        zipfile.ZipFile(io.BytesIO(buf.getvalue())) as src,
        zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as dst,
    ):
        for info in src.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME)
            fixed.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(fixed, src.read(info.filename))


def new_docx() -> docx.document.Document:
    from datetime import datetime as _dt

    d = docx.Document()
    d.core_properties.created = _dt(2026, 1, 1)
    d.core_properties.modified = _dt(2026, 1, 1)
    d.core_properties.last_modified_by = "generator"
    d.core_properties.revision = 1
    d.core_properties.author = "ATS engine dataset generator"
    d.core_properties.title = "Synthetic CV"
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(10.5)
    return d


def add_hyperlink(paragraph: object, text: str, url: str, gt: GroundTruth) -> None:
    part = paragraph.part  # type: ignore[attr-defined]
    r_id = part.relate_to(url, RT.HYPERLINK, is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    run.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    run.append(t)
    h.append(run)
    paragraph._p.append(h)  # type: ignore[attr-defined]
    gt.links.append(url)
    gt.labels.add("hyperlinks")


def add_field_hyperlink(paragraph: object, text: str, url: str, gt: GroundTruth) -> None:
    xml = (
        f'<w:r {NS_DECL}><w:fldChar w:fldCharType="begin"/></w:r>',
        f'<w:r {NS_DECL}><w:instrText xml:space="preserve"> HYPERLINK "{escape(url)}" </w:instrText></w:r>',
        f'<w:r {NS_DECL}><w:fldChar w:fldCharType="separate"/></w:r>',
        f'<w:r {NS_DECL}><w:t xml:space="preserve">{escape(text)}</w:t></w:r>',
        f'<w:r {NS_DECL}><w:fldChar w:fldCharType="end"/></w:r>',
    )
    for x in xml:
        paragraph._p.append(parse_xml(x))  # type: ignore[attr-defined]
    gt.links.append(url)
    gt.labels.add("hyperlinks")


def add_text_box(
    paragraph: object, lines: list[tuple[str, bool]], box_id: int, *, fallback: bool = True
) -> None:
    """Anchored DrawingML text box; optional VML fallback holding the same content."""
    paras = "".join(
        f'<w:p><w:r>{"<w:rPr><w:b/></w:rPr>" if bold else ""}<w:t xml:space="preserve">{escape(t)}</w:t></w:r></w:p>'
        for t, bold in lines
    )
    fb = (
        f'<mc:Fallback><w:pict><v:shape id="tb{box_id}" type="#_x0000_t202" '
        f'style="position:absolute;margin-left:330pt;width:150pt;height:240pt">'
        f"<v:textbox><w:txbxContent>{paras}</w:txbxContent></v:textbox></v:shape></w:pict></mc:Fallback>"
        if fallback
        else ""
    )
    xml = (
        f'<w:r {NS_DECL}><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing>'
        f'<wp:anchor distT="0" distB="0" distL="114300" distR="114300" simplePos="0" relativeHeight="{251659264 + box_id}" '
        f'behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="column"><wp:posOffset>4200000</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="1900000" cy="3000000"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:wrapSquare wrapText="bothSides"/><wp:docPr id="{100 + box_id}" name="Text Box {box_id}"/>'
        f"<wp:cNvGraphicFramePr/><a:graphic><a:graphicData "
        f'uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
        f'<wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1900000" cy="3000000"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></wps:spPr>'
        f"<wps:txbx><w:txbxContent>{paras}</w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp>"
        f"</a:graphicData></a:graphic></wp:anchor></w:drawing></mc:Choice>{fb}</mc:AlternateContent></w:r>"
    )
    paragraph._p.append(parse_xml(xml))  # type: ignore[attr-defined]


def set_columns(section: object, num: int) -> None:
    sect_pr = section._sectPr  # type: ignore[attr-defined]
    cols = sect_pr.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        sect_pr.append(cols)
    cols.set(qn("w:num"), str(num))
    cols.set(qn("w:space"), "720")


def para(
    d: object,
    text: str,
    gt: GroundTruth,
    style: str | None = None,
    *,
    bold: bool = False,
    marker: str | None = None,
) -> object:
    p = d.add_paragraph(style=style)  # type: ignore[attr-defined]
    run = p.add_run(text)
    run.bold = bold
    gt.seg(f"{marker} {text}" if marker else text)
    return p


def docx_sections(
    d: object, p: Persona, gt: GroundTruth, *, heading_style: str = "Heading 1"
) -> None:
    """Common body: summary, experience, education, skills, certifications, languages."""
    para(d, "Summary", gt, heading_style)
    para(d, p.summary, gt)
    para(d, "Experience", gt, heading_style)
    for job in p.jobs:
        para(d, f"{job.title} {DASH} {job.org}", gt, bold=True)
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        para(d, f"{job.location} | {date_range(job.start, job.end)}", gt)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            para(d, b, gt, "List Bullet", marker=BUL)
    para(d, "Education", gt, heading_style)
    for e in p.education:
        para(d, f"{e.degree}, {e.institution} ({e.start}{DASH}{e.end})", gt)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    para(d, "Skills", gt, heading_style)
    para(d, ", ".join(p.skills), gt)
    for s in p.skills:
        gt.crit("skill", s)
    para(d, "Certifications", gt, heading_style)
    for i, cert in enumerate(p.certifications, 1):
        para(d, cert, gt, "List Number", marker=f"{i}.")
        gt.crit("certification", cert)
    para(d, "Languages", gt, heading_style)
    para(d, ", ".join(p.languages), gt)


# --------------------------------------------------------------------------- DOCX templates


def docx_standard(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.add("single_column")
    d = new_docx()
    para(d, p.name, gt, "Title")
    para(d, p.title, gt, "Subtitle")
    contact = d.add_paragraph()
    contact.add_run(f"{p.email} | {p.phone} | {p.location}")
    text = f"{p.email} | {p.phone} | {p.location}"
    contact_crit(gt, p)
    for label, url in p.links:
        contact.add_run(" | ")
        text += " | " + label
        add_hyperlink(contact, label, url, gt)
    gt.seg(text)
    docx_sections(d, p, gt)
    save_docx(d, path)


def docx_textbox_sidebar(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"single_column", "text_boxes"})
    d = new_docx()
    para(d, p.name, gt, "Title")
    para(d, p.title, gt)
    anchor = d.add_paragraph()
    lines = [
        ("Contact", True),
        (p.email, False),
        (p.phone, False),
        (p.location, False),
        ("Skills", True),
    ]
    lines += [(s, False) for s in p.skills]
    add_text_box(anchor, lines, 1, fallback=True)
    for t, _ in lines:
        gt.seg(t)
    contact_crit(gt, p)
    for s in p.skills:
        gt.crit("skill", s)
    para(d, "Summary", gt, "Heading 1")
    para(d, p.summary, gt)
    para(d, "Experience", gt, "Heading 1")
    for job in p.jobs:
        para(d, job.title, gt, "Heading 2")
        gt.crit("job_title", job.title)
        para(d, f"{job.org}, {job.location}, {date_range(job.start, job.end)}", gt)
        gt.crit("organisation", job.org)
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            para(d, b, gt, "List Bullet", marker=BUL)
    para(d, "Education", gt, "Heading 1")
    for e in p.education:
        para(d, f"{e.degree} {DASH} {e.institution}, {e.end}", gt)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    para(d, "Certifications and languages", gt, "Heading 1")
    for item in p.certifications + p.languages:
        para(d, item, gt, "List Bullet", marker=BUL)
    for cert in p.certifications:
        gt.crit("certification", cert)
    save_docx(d, path)


def docx_nested_tables(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"tables", "nested_tables"})
    d = new_docx()
    table = d.add_table(rows=1, cols=2)
    left, right = table.rows[0].cells
    left.paragraphs[0].add_run(p.name).bold = True
    gt.seg(p.name)
    for item in (p.title, p.email, p.phone, p.location):
        left.add_paragraph(item)
        gt.seg(item)
    contact_crit(gt, p)
    left.add_paragraph("Skills").runs[0].bold = True
    gt.seg("Skills")
    skills = list(p.skills)
    rows = (len(skills) + 1) // 2
    inner = left.add_table(rows=rows, cols=2)
    for i, s in enumerate(skills):
        inner.cell(i // 2, i % 2).paragraphs[0].add_run(s)
    for r in range(rows):
        for c in range(2):
            idx = r * 2 + c
            if idx < len(skills):
                gt.seg(skills[idx])
                gt.crit("skill", skills[idx])
    left.add_paragraph("Languages").runs[0].bold = True
    gt.seg("Languages")
    for lang in p.languages:
        left.add_paragraph(lang)
        gt.seg(lang)
    right.paragraphs[0].add_run("Profile").bold = True
    gt.seg("Profile")
    right.add_paragraph(p.summary)
    gt.seg(p.summary)
    right.add_paragraph().add_run("Experience").bold = True
    gt.seg("Experience")
    for job in p.jobs:
        right.add_paragraph().add_run(f"{job.title}, {job.org}").bold = True
        gt.seg(f"{job.title}, {job.org}")
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        right.add_paragraph(date_range(job.start, job.end))
        gt.seg(date_range(job.start, job.end))
        gt.crit("date_range", date_range(job.start, job.end))
        for b in job.bullets:
            right.add_paragraph(b, style="List Bullet")
            gt.seg(f"{BUL} {b}")
    right.add_paragraph().add_run("Education").bold = True
    gt.seg("Education")
    for e in p.education:
        right.add_paragraph(f"{e.degree}, {e.institution}, {e.end}")
        gt.seg(f"{e.degree}, {e.institution}, {e.end}")
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    right.add_paragraph().add_run("Certifications").bold = True
    gt.seg("Certifications")
    for cert in p.certifications:
        right.add_paragraph(cert)
        gt.seg(cert)
        gt.crit("certification", cert)
    save_docx(d, path)


def docx_table_layout_header(path: Path, p: Persona, gt: GroundTruth, seed: int) -> None:
    gt.labels.update({"tables", "header_footer_text", "images"})
    d = new_docx()
    sec = d.sections[0]
    sec.header.paragraphs[0].text = p.name
    hp = sec.header.add_paragraph(f"{p.email} | {p.phone}")
    gt.seg(p.name)
    gt.seg(hp.text)
    contact_crit(gt, p)
    logo = d.add_paragraph()
    logo.add_run().add_picture(io.BytesIO(logo_png(seed, 80)), width=Pt(40))
    para(d, p.title, gt, "Heading 1")
    para(d, p.summary, gt)
    para(d, "Experience", gt, "Heading 1")
    table = d.add_table(rows=0, cols=2)
    for job in p.jobs:
        row = table.add_row().cells
        row[0].paragraphs[0].add_run(date_range(job.start, job.end))
        gt.seg(date_range(job.start, job.end))
        gt.crit("date_range", date_range(job.start, job.end))
        row[1].paragraphs[0].add_run(job.title).bold = True
        gt.seg(job.title)
        gt.crit("job_title", job.title)
        row[1].add_paragraph(f"{job.org}, {job.location}")
        gt.seg(f"{job.org}, {job.location}")
        gt.crit("organisation", job.org)
        for b in job.bullets:
            row[1].add_paragraph(b, style="List Bullet")
            gt.seg(f"{BUL} {b}")
    para(d, "Education", gt, "Heading 1")
    t2 = d.add_table(rows=0, cols=2)
    for e in p.education:
        row = t2.add_row().cells
        row[0].paragraphs[0].add_run(f"{e.start}{DASH}{e.end}")
        gt.seg(f"{e.start}{DASH}{e.end}")
        row[1].paragraphs[0].add_run(f"{e.degree}, {e.institution}")
        gt.seg(f"{e.degree}, {e.institution}")
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    para(d, "Skills", gt, "Heading 1")
    for s in p.skills:
        para(d, s, gt, "List Bullet", marker=BUL)
        gt.crit("skill", s)
    para(d, "Certifications", gt, "Heading 1")
    for cert in p.certifications:
        para(d, cert, gt)
        gt.crit("certification", cert)
    sec.footer.paragraphs[0].text = "References available on request"
    gt.seg("References available on request")
    save_docx(d, path)


def docx_two_column_section(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"multi_column"})
    d = new_docx()
    para(d, p.name, gt, "Title")
    c = d.add_paragraph()
    c.add_run(f"{p.title} · {p.location} · {p.email} · {p.phone}")
    text = f"{p.title} · {p.location} · {p.email} · {p.phone}"
    contact_crit(gt, p)
    for label, url in p.links:
        c.add_run(" · ")
        text += " · " + label
        add_hyperlink(c, label, url, gt)
    gt.seg(text)
    para(d, p.summary, gt)
    new = d.add_section(WD_SECTION.CONTINUOUS)
    set_columns(new, 2)
    docx_sections(d, p, gt, heading_style="Heading 2")
    save_docx(d, path)


def docx_textbox_fieldlinks(path: Path, p: Persona, gt: GroundTruth) -> None:
    gt.labels.update({"single_column", "text_boxes", "header_footer_text"})
    d = new_docx()
    sec = d.sections[0]
    sec.header.paragraphs[0].text = f"Curriculum Vitae {DASH} {p.name}"
    gt.seg(f"Curriculum Vitae {DASH} {p.name}")
    para(d, p.name, gt, "Heading 1")
    gt.crit("name", p.name)
    cp = d.add_paragraph()
    cp.add_run(f"{p.phone} | ")
    add_field_hyperlink(cp, p.email, f"mailto:{p.email}", gt)
    gt.seg(f"{p.phone} | {p.email}")
    gt.crit("email", p.email)
    gt.crit("phone", p.phone)
    para(d, "Profile", gt, "Heading 2")
    anchor = para(d, p.summary, gt)
    box = [("Key skills", True)] + [(s, False) for s in p.skills]
    add_text_box(anchor, box, 2, fallback=True)
    for t, _ in box:
        gt.seg(t)
    for s in p.skills:
        gt.crit("skill", s)
    para(d, "Employment", gt, "Heading 2")
    for job in p.jobs:
        para(d, f"{job.title} at {job.org} ({date_range(job.start, job.end)})", gt, bold=True)
        gt.crit("job_title", job.title)
        gt.crit("organisation", job.org)
        gt.crit("date_range", date_range(job.start, job.end))
        for i, b in enumerate(job.bullets, 1):
            para(d, b, gt, "List Number", marker=f"{i}.")
        # restart numbering per job: python-docx shares one list; GT follows Word's
        # continuous numbering, so markers are recomputed below.
    para(d, "Education", gt, "Heading 2")
    for e in p.education:
        para(d, f"{e.degree}, {e.institution}, {e.end}", gt)
        gt.crit("degree", e.degree)
        gt.crit("institution", e.institution)
    para(d, "Certifications", gt, "Heading 2")
    for cert in p.certifications:
        para(d, cert, gt)
        gt.crit("certification", cert)
    sec.footer.paragraphs[0].text = f"{p.name} {DASH} page footer"
    gt.seg(f"{p.name} {DASH} page footer")
    _renumber_continuous(gt)
    save_docx(d, path)


def _renumber_continuous(gt: GroundTruth) -> None:
    """All 'List Number' paragraphs share one Word list: numbering continues (1..n)."""
    import re as _re

    n = 0
    for i, s in enumerate(gt.segments):
        m = _re.match(r"^(\d+)\. (.*)$", s, _re.DOTALL)
        if m:
            n += 1
            gt.segments[i] = f"{n}. {m.group(2)}"


# --------------------------------------------------------------------------- registry


@dataclass(frozen=True)
class Template:
    name: str
    fmt: str
    split: str
    render: Callable[..., None]
    categories: tuple[str, ...]
    needs_seed: bool = False


TEMPLATES: tuple[Template, ...] = (
    # validation
    Template("pdf_classic", "pdf", "validation", pdf_classic, ("clean", "single_column")),
    Template("pdf_sidebar_left", "pdf", "validation", pdf_sidebar_left, ("clean", "multi_column")),
    Template("pdf_ruled_tables", "pdf", "validation", pdf_ruled_tables, ("clean", "table")),
    Template(
        "pdf_multipage_running",
        "pdf",
        "validation",
        pdf_multipage_running,
        ("clean", "single_column", "multi_page", "header_footer"),
    ),
    Template("pdf_scanned", "pdf", "validation", pdf_scanned, ("scanned",)),
    Template(
        "pdf_unicode_links",
        "pdf",
        "validation",
        pdf_unicode_links,
        ("clean", "single_column", "unicode", "hyperlinks"),
    ),
    Template(
        "docx_standard",
        "docx",
        "validation",
        docx_standard,
        ("clean", "single_column", "hyperlinks"),
    ),
    Template(
        "docx_textbox_sidebar",
        "docx",
        "validation",
        docx_textbox_sidebar,
        ("clean", "single_column", "text_box"),
    ),
    Template(
        "docx_nested_tables",
        "docx",
        "validation",
        docx_nested_tables,
        ("clean", "table", "nested_table"),
    ),
    # held-out test
    Template(
        "pdf_modern_rows",
        "pdf",
        "test",
        pdf_modern_rows,
        ("clean", "single_column", "complex_order"),
    ),
    Template(
        "pdf_sidebar_right",
        "pdf",
        "test",
        pdf_sidebar_right,
        ("clean", "multi_column", "images"),
        needs_seed=True,
    ),
    Template(
        "pdf_three_column",
        "pdf",
        "test",
        pdf_three_column,
        ("clean", "multi_column", "complex_order"),
    ),
    Template(
        "pdf_multipage_numbers",
        "pdf",
        "test",
        pdf_multipage_numbers,
        ("clean", "single_column", "multi_page", "header_footer"),
    ),
    Template("pdf_mixed_scanned", "pdf", "test", pdf_mixed_scanned, ("mixed_scanned",)),
    Template(
        "pdf_complex_order",
        "pdf",
        "test",
        pdf_complex_order,
        ("clean", "multi_column", "complex_order", "hyperlinks"),
    ),
    Template(
        "docx_table_layout_header",
        "docx",
        "test",
        docx_table_layout_header,
        ("clean", "table", "header_footer", "images"),
        needs_seed=True,
    ),
    Template(
        "docx_two_column_section",
        "docx",
        "test",
        docx_two_column_section,
        ("clean", "multi_column", "hyperlinks", "unicode"),
    ),
    Template(
        "docx_textbox_fieldlinks",
        "docx",
        "test",
        docx_textbox_fieldlinks,
        ("clean", "single_column", "text_box", "header_footer", "hyperlinks"),
    ),
    # validation templates added in dataset v1.1.0, after the first held-out run exposed
    # row and banded-column failures; appended so existing test documents are unchanged.
    Template(
        "pdf_rows_compact",
        "pdf",
        "validation",
        pdf_rows_compact,
        ("clean", "single_column", "complex_order"),
    ),
    Template(
        "pdf_banded_columns",
        "pdf",
        "validation",
        pdf_banded_columns,
        ("clean", "multi_column", "complex_order"),
    ),
)


def generate() -> None:
    manifest: dict[str, object] = {
        "dataset_version": DATASET_VERSION,
        "generator_version": GENERATOR_VERSION,
        "generated_on": "deterministic (see generator_version)",
        "ground_truth_origin": "generated_from_spec",
        "review_status": "unreviewed",
        "notes": (
            "Synthetic documents; all people, organisations and contact details are fictional. "
            "Ground truth is derived from the rendering specification, not from parser output. "
            "No document has been reviewed by a human yet."
        ),
        "documents": [],
    }
    counters = {"validation": 0, "test": 0}
    for t_index, tpl in enumerate(TEMPLATES):
        for k in range(2):
            persona = PERSONAS[(2 * t_index + k) % len(PERSONAS)]
            counters[tpl.split] += 1
            doc_id = f"{'val' if tpl.split == 'validation' else 'test'}-{counters[tpl.split]:03d}"
            folder = OUT / tpl.split
            (folder / "docs").mkdir(parents=True, exist_ok=True)
            (folder / "ground_truth").mkdir(parents=True, exist_ok=True)
            path = folder / "docs" / f"{doc_id}.{tpl.fmt}"
            gt = GroundTruth()
            if tpl.needs_seed:
                tpl.render(path, persona, gt, t_index * 10 + k)
            else:
                tpl.render(path, persona, gt)
            if tpl.fmt == "pdf" and not gt.page_classes:
                gt.page_classes = {}
            full = " ".join(gt.segments)
            tech = [t for t in persona.technical_terms if t in full]
            labels = sorted(gt.labels - {"single_column"})
            ocr_pages = sorted(n for n, c in gt.page_classes.items() if c == "scanned")
            record = {
                "doc_id": doc_id,
                "file": f"docs/{path.name}",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "format": tpl.fmt,
                "template": tpl.name,
                "split": tpl.split,
                "domain": persona.domain,
                "categories": sorted({tpl.fmt, *tpl.categories}),
                "ground_truth_origin": "generated_from_spec",
                "review_status": "unreviewed",
                "expected_segments": gt.segments,
                "critical_fields": gt.critical,
                "technical_terms": tech,
                "expected_hyperlinks": gt.links,
                "expected_layout_labels": labels,
                "expected_page_classes": {str(k_): v for k_, v in gt.page_classes.items()},
                "ocr_required_pages": ocr_pages,
                "expected_status_without_ocr": (
                    "insufficient_extraction"
                    if ocr_pages and len(gt.page_classes) == len(ocr_pages)
                    else "partial"
                    if ocr_pages
                    else "success"
                ),
            }
            (folder / "ground_truth" / f"{doc_id}.json").write_text(
                json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            manifest["documents"].append(  # type: ignore[union-attr]
                {
                    k_: record[k_]
                    for k_ in (
                        "doc_id",
                        "split",
                        "file",
                        "format",
                        "template",
                        "domain",
                        "categories",
                        "sha256",
                    )
                }
            )
            print(f"{doc_id:9s} {tpl.name:26s} {persona.key}", file=sys.stderr)
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    generate()
