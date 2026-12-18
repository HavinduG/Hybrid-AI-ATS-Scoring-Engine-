"""PDF extraction and reading order on small synthetic documents."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from reportlab.lib import colors

from ats_engine.core.errors import (
    MalformedDocumentError,
    PageLimitExceededError,
    PasswordProtectedError,
)
from ats_engine.domain.document import (
    BlockType,
    ExtractionMethod,
    LayoutType,
    ParsedDocument,
    ParseStatus,
    StructuralElement,
)
from ats_engine.parsing.service import DocumentParsingService
from tests.parsing.builders import H, W, lines_at, pdf_bytes, right_at, text_at, unicode_font
from tests.security_fixtures import build_pdf

Parse = Callable[..., ParsedDocument]
LEFT = [f"Left column sentence number {i} with words." for i in range(8)]
RIGHT = [f"Right column line {i} about skills." for i in range(8)]


def _index(doc: ParsedDocument, needle: str) -> int:
    idx = doc.reading_order_text.find(needle)
    assert idx >= 0, f"{needle!r} not extracted"
    return idx


def test_single_column_text_and_metadata(parse: Parse) -> None:
    def page(c: Any) -> None:
        text_at(c, 60, 60, "Alex Example", 18, "Helvetica-Bold")
        lines_at(
            c,
            60,
            90,
            [
                "Software engineer building C++ and Node.js services.",
                "Experienced with CI/CD, REST API design and PostgreSQL.",
            ],
        )
        text_at(c, 60, 140, "- Reduced latency by 40% using TCP/IP tuning.")

    doc = parse(pdf_bytes(page))
    assert doc.status is ParseStatus.SUCCESS
    assert doc.page_count == 1
    assert doc.layout.layout_type is LayoutType.SINGLE_COLUMN
    for term in ("C++", "Node.js", "CI/CD", "REST API", "PostgreSQL", "TCP/IP"):
        assert term in doc.normalized_text
    first = doc.blocks[0]
    assert first.raw_text == "Alex Example"
    assert first.block_type is BlockType.HEADING
    assert first.bbox is not None and first.font is not None and first.font.bold
    assert first.page_number == 1
    assert first.extraction_method is ExtractionMethod.PDF_TEXT_LAYER
    assert any(b.block_type is BlockType.LIST_ITEM for b in doc.blocks)
    assert doc.raw_text  # raw extraction order is preserved alongside reading order


def test_two_columns_are_read_column_by_column(parse: Parse) -> None:
    def page(c: Any) -> None:
        lines_at(c, 50, 80, LEFT)
        lines_at(c, 340, 80, RIGHT)

    doc = parse(pdf_bytes(page))
    assert doc.layout.layout_type is LayoutType.MULTI_COLUMN
    assert _index(doc, LEFT[-1]) < _index(doc, RIGHT[0])
    assert "LAY-001" in {f.rule_id for f in doc.findings}
    assert {b.column_index for b in doc.blocks} == {0, 1}


def test_full_width_heading_above_columns_comes_first(parse: Parse) -> None:
    def page(c: Any) -> None:
        text_at(c, 50, 50, "Jordan Example - Senior Data Engineer - jordan@example.com", 12)
        lines_at(c, 50, 90, LEFT)
        lines_at(c, 340, 90, RIGHT)
        text_at(
            c,
            50,
            260,
            "Full width closing statement placed below both columns of text, crossing the gutter.",
            10,
        )

    doc = parse(pdf_bytes(page))
    head = _index(doc, "Jordan Example")
    assert head < _index(doc, LEFT[0]) < _index(doc, LEFT[-1]) < _index(doc, RIGHT[0])
    assert _index(doc, RIGHT[-1]) < _index(doc, "Full width closing")


def test_right_aligned_dates_are_read_row_by_row(parse: Parse) -> None:
    def page(c: Any) -> None:
        y = 60
        for title, dates in (
            ("Senior Engineer", "Jan 2020 - Present"),
            ("Engineer", "Mar 2016 - Dec 2019"),
        ):
            text_at(c, 50, y, title, 11, "Helvetica-Bold")
            right_at(c, W - 50, y, dates, 10)
            lines_at(
                c, 60, y + 14, ["Built services used by many internal fictional teams every day."]
            )
            y += 50

    doc = parse(pdf_bytes(page))
    assert doc.layout.layout_type is LayoutType.SINGLE_COLUMN
    order = [_index(doc, s) for s in ("Senior Engineer", "Jan 2020", "Built services", "Mar 2016")]
    assert order == sorted(order)
    assert "LAY-003" in {f.rule_id for f in doc.findings}


def test_table_text_is_not_duplicated(parse: Parse) -> None:
    from reportlab.platypus import Table, TableStyle

    def page(c: Any) -> None:
        text_at(c, 50, 50, "Experience table", 12)
        t = Table(
            [["Period", "Role"], ["2020-2024", "Platform Lead"], ["2016-2020", "Developer"]],
            colWidths=[150, 200],
        )
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.7, colors.black)]))
        t.wrapOn(c, W, H)
        t.drawOn(c, 50, H - 150)

    doc = parse(pdf_bytes(page))
    assert doc.layout.has_tables and len(doc.tables) == 1
    assert doc.reading_order_text.count("Platform Lead") == 1
    cells = [b for b in doc.blocks if b.extraction_method is ExtractionMethod.PDF_TABLE]
    assert {b.structural_element for b in cells} == {StructuralElement.TABLE_CELL}
    # cells are read row by row
    assert (
        _index(doc, "Period")
        < _index(doc, "Role")
        < _index(doc, "2020-2024")
        < _index(doc, "Platform Lead")
    )


def test_repeated_header_and_footer_are_labelled(parse: Parse) -> None:
    def page(n: int) -> Callable[[Any], None]:
        def draw(c: Any) -> None:
            text_at(c, 50, 25, "Alex Example - Curriculum Vitae", 8)
            lines_at(
                c,
                50,
                90,
                [f"Body text of page {n} with several words in it.", "More body text here."],
            )
            text_at(c, W / 2, H - 20, f"Page {n} of 2", 8)

        return draw

    doc = parse(pdf_bytes(page(1), page(2)))
    headers = [b for b in doc.blocks if b.structural_element is StructuralElement.HEADER]
    footers = [b for b in doc.blocks if b.structural_element is StructuralElement.FOOTER]
    assert len(headers) == 2 and len(footers) == 2
    # genuine repeated content is kept (once per page), and ordered header-first per page
    assert doc.reading_order_text.count("Curriculum Vitae") == 2
    assert _index(doc, "Curriculum Vitae") < _index(doc, "Body text of page 1")
    assert "LAY-040" in {f.rule_id for f in doc.findings}


def test_hyperlinks_are_extracted_and_attached(parse: Parse) -> None:
    def page(c: Any) -> None:
        text_at(c, 50, 60, "Alex Example", 14)
        text_at(c, 50, 80, "github.com/alex-example", 10)
        c.linkURL("https://github.com/alex-example", (50, H - 82, 170, H - 70), relative=0)
        lines_at(c, 50, 110, ["Some more text so that the page is readable and long enough."])

    doc = parse(pdf_bytes(page))
    assert [h.uri for h in doc.hyperlinks] == ["https://github.com/alex-example"]
    link = doc.hyperlinks[0]
    assert link.page_number == 1 and link.bbox is not None
    assert link.block_id is not None
    assert "github.com/alex-example" in (link.anchor_text or "")


def test_unicode_text_is_preserved(parse: Parse) -> None:
    font = unicode_font()
    if font is None:
        pytest.skip("Arial TrueType font not available for non-Latin-1 text")

    def page(c: Any) -> None:
        lines_at(c, 50, 60, [], 10)
        c.setFont(font, 11)
        for i, line in enumerate(
            ("Léa Fontaine – Montréal", "±5% • 7 °C • €55k ≥ £48k", "Zażółć gęślą jaźń — Łódź")
        ):
            c.drawString(50, H - 60 - 16 * i, line)
        lines_at(
            c, 50, 120, ["Additional ASCII sentence to keep the page above the text threshold."]
        )

    doc = parse(pdf_bytes(page))
    for s in ("Léa Fontaine", "Montréal", "±5%", "7 °C", "€55k", "Łódź"):
        assert s in doc.normalized_text


def test_unmapped_glyphs_are_reported_not_guessed(parse: Parse) -> None:
    def page(c: Any) -> None:
        # reportlab's built-in Helvetica writes this bullet without a Unicode mapping
        lines_at(
            c,
            50,
            60,
            [
                "\u2022 Item drawn with an unmapped bullet glyph in the font.",
                "A second ordinary line of text that is long enough to read.",
            ],
        )

    doc = parse(pdf_bytes(page))
    assert "\ufffd" in doc.reading_order_text
    assert doc.completeness.replacement_char_count >= 1
    assert "LAY-086" in {f.rule_id for f in doc.findings}


def test_hidden_white_text_is_flagged(parse: Parse) -> None:
    def page(c: Any) -> None:
        lines_at(
            c,
            50,
            60,
            [
                "Visible CV text with a normal amount of content on the line.",
                "Another visible line with ordinary words in it.",
            ],
        )
        c.setFillColor(colors.white)
        text_at(c, 50, 120, "kubernetes kubernetes kubernetes")

    doc = parse(pdf_bytes(page))
    assert "LAY-070" in {f.rule_id for f in doc.findings}


def test_encrypted_and_corrupted_pdfs_raise(parse: Parse) -> None:
    with pytest.raises(PasswordProtectedError):
        parse(build_pdf(encrypt="fixture-password"))
    with pytest.raises(MalformedDocumentError):
        parse(b"%PDF-1.7\nnot a real pdf\n%%EOF")


def test_page_limit_is_enforced_before_page_processing(
    parse: Parse, service: DocumentParsingService, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    parser = service._parsers[next(iter(service._parsers))]
    original = parser._extract_page  # type: ignore[attr-defined]

    def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(parser, "_extract_page", spy)
    with pytest.raises(PageLimitExceededError):
        parse(build_pdf(service.settings.max_pages + 1))
    assert calls == []


def test_empty_page_reports_insufficient_extraction(parse: Parse) -> None:
    doc = parse(build_pdf(1, text=False))
    assert doc.status is ParseStatus.INSUFFICIENT_EXTRACTION
    assert doc.pages[0].classification.value == "empty"
