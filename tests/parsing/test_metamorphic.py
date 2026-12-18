"""Metamorphic tests: transformations that must not change the extracted text.

One synthetic CV page (header, two-column block, dated rows, sidebar-free body) is drawn
with one transformation at a time. Two kinds of invariance are checked:

* **exact**: ``reading_order_text`` and ``normalized_text`` are byte-identical
  (drawing order, margins, vertical shift, gutter width, date position within its row,
  decorative graphics, document metadata, font size with proportional spacing).
* **semantic**: the evaluation-normalised text (whitespace collapsed, Unicode NFKC) is
  identical, but raw text may differ (extra spaces inside a line).

Run with parsing config 1.1.0. All content is fictional.
"""

from __future__ import annotations

import io
import random
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as rl_canvas

from ats_engine.core.config import Settings
from ats_engine.domain.document import ParsedDocument
from ats_engine.evaluation.parsing_metrics import eval_normalize
from ats_engine.parsing.config import load_parsing_config
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.security.file_validation import validate_upload

W, H = A4


@dataclass(frozen=True)
class Variant:
    dx: float = 0.0  # horizontal shift of everything (margin change)
    dy: float = 0.0  # vertical shift of everything
    scale: float = 1.0  # font size and line spacing factor
    gutter: float = 0.0  # extra space between the two columns
    date_shift: float = 0.0  # move right-aligned dates left within their row
    decor: bool = False  # rules, boxes and a filled band behind the header
    metadata: bool = False  # title / author / subject set
    spaces: int = 1  # spaces between words inside lines
    order: str = "logical"  # drawing order of the text operations


def _cv(v: Variant) -> bytes:
    s = v.scale
    sp = " " * v.spaces
    ops: list[Callable[[Any], None]] = []

    def text(x: float, y: float, value: str, size: float, font: str = "Helvetica") -> None:
        def op(c: Any) -> None:
            c.setFont(font, size * s)
            c.drawString(x + v.dx, H - (y * s + v.dy), value.replace(" ", sp))

        ops.append(op)

    def right(x: float, y: float, value: str, size: float) -> None:
        def op(c: Any) -> None:
            c.setFont("Helvetica", size * s)
            c.drawRightString(x + v.dx - v.date_shift, H - (y * s + v.dy), value.replace(" ", sp))

        ops.append(op)

    text(50, 60, "Jamie Example", 18, "Helvetica-Bold")
    text(50, 80, "Data Engineer", 11)
    text(50, 110, "About", 12, "Helvetica-Bold")
    text(50, 126, "Fictional engineer building", 10)
    text(50, 139, "reliable data pipelines.", 10)
    text(320 + v.gutter, 110, "Contact", 12, "Helvetica-Bold")
    text(320 + v.gutter, 126, "jamie@example.com", 10)
    text(320 + v.gutter, 139, "+1 555-0102", 10)
    text(50, 170, "Experience", 12, "Helvetica-Bold")
    y = 188.0
    for title, dates in (
        ("Senior Data Engineer", "2021 - Present"),
        ("Data Engineer", "2017 - 2021"),
    ):
        text(50, y, title, 10, "Helvetica-Bold")
        right(W - 60, y, dates, 10)
        text(60, y + 14, "- Built batch and streaming pipelines for fictional clients.", 10)
        y += 42

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4, invariant=1)
    if v.metadata:
        c.setTitle("Fictional CV")
        c.setAuthor("Test Fixture")
        c.setSubject("Metamorphic test")
    if v.decor:
        c.setFillColorRGB(0.92, 0.94, 0.98)
        c.rect(0, H - 100 - v.dy, W, 70, stroke=0, fill=1)
        c.setStrokeColorRGB(0.6, 0.6, 0.6)
        c.line(50 + v.dx, H - 160 - v.dy, W - 50, H - 160 - v.dy)
        c.rect(40 + v.dx, H - 300 - v.dy, 10, 10, stroke=1, fill=0)
        c.setFillColorRGB(0, 0, 0)
    if v.order == "reverse":
        ops.reverse()
    elif v.order == "random":
        random.Random(11).shuffle(ops)
    for op in ops:
        op(c)
    c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture
def parse(parse_settings: Settings, tmp_path: Path) -> Callable[[bytes], ParsedDocument]:
    svc = DocumentParsingService(
        parse_settings, load_parsing_config(parse_settings.parsing_config_dir, "1.1.0")
    )

    def _parse(content: bytes) -> ParsedDocument:
        path = tmp_path / "cv.pdf"
        path.write_bytes(content)
        return svc.parse(path, validate_upload("cv.pdf", content, parse_settings))

    return _parse


BASE = Variant()

EXACT = {
    "drawing_order_reverse": replace(BASE, order="reverse"),
    "drawing_order_random": replace(BASE, order="random"),
    "margin_shift": replace(BASE, dx=18),
    "vertical_shift": replace(BASE, dy=40),
    "wider_gutter": replace(BASE, gutter=30),
    "date_moved_within_row": replace(BASE, date_shift=60),
    "decorative_graphics": replace(BASE, decor=True),
    "metadata": replace(BASE, metadata=True),
    "font_size_and_spacing": replace(BASE, scale=1.1),
}


def test_base_document_reads_in_the_expected_order(
    parse: Callable[[bytes], ParsedDocument],
) -> None:
    text = parse(_cv(BASE)).reading_order_text
    needles = [
        "Jamie Example",
        "Data Engineer",
        "About",
        "reliable data",
        "Contact",
        "+1 555-0102",
        "Experience",
        "Senior Data Engineer",
        "2021 - Present",
        "Built batch",
        "2017 - 2021",
    ]
    positions = [text.index(n) for n in needles]
    assert positions == sorted(positions)


@pytest.mark.parametrize("name", sorted(EXACT))
def test_exact_invariance(parse: Callable[[bytes], ParsedDocument], name: str) -> None:
    base = parse(_cv(BASE))
    other = parse(_cv(EXACT[name]))
    assert other.reading_order_text == base.reading_order_text
    assert other.normalized_text == base.normalized_text
    assert len(other.blocks) == len(base.blocks)


def test_whitespace_is_semantic_invariant_only(parse: Callable[[bytes], ParsedDocument]) -> None:
    base = parse(_cv(BASE))
    spaced = parse(_cv(replace(BASE, spaces=2)))
    assert eval_normalize(spaced.normalized_text) == eval_normalize(base.normalized_text)


def test_repeated_parsing_is_deterministic(parse: Callable[[bytes], ParsedDocument]) -> None:
    content = _cv(replace(BASE, order="random", decor=True))
    first, second = parse(content), parse(content)
    assert first.deterministic_view() == second.deterministic_view()
