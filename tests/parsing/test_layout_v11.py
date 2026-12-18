"""Reading-order behaviour added in parsing config 1.1.0 (Phase 2.1).

Each test builds a small synthetic page that reproduces a *pattern* behind a Phase 2
failure (the failing documents themselves are not used). All content is fictional.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ats_engine.core.config import Settings
from ats_engine.domain.document import LayoutType, ParsedDocument
from ats_engine.parsing.config import ReadingOrderStrategy, load_parsing_config
from ats_engine.parsing.pdf_parser import PdfPlumberParser
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.security.file_validation import validate_upload
from tests.parsing.builders import W, pdf_bytes, right_at, text_at

Parse = Callable[[bytes], ParsedDocument]
Op = Callable[[Any], None]


def _make(settings: Settings, tmp_path: Path, version: str, strategy: str | None = None) -> Parse:
    cfg = load_parsing_config(settings.parsing_config_dir, version)
    if strategy is not None:
        layout = cfg.layout.model_copy(
            update={"reading_order_strategy": ReadingOrderStrategy(strategy)}
        )
        cfg = cfg.model_copy(update={"layout": layout})
    service = DocumentParsingService(settings, cfg)

    def _parse(content: bytes) -> ParsedDocument:
        path = tmp_path / "cv.pdf"
        path.write_bytes(content)
        return service.parse(path, validate_upload("cv.pdf", content, settings))

    return _parse


@pytest.fixture
def parse11(parse_settings: Settings, tmp_path: Path) -> Parse:
    return _make(parse_settings, tmp_path, "1.1.0")


def _order(doc: ParsedDocument, *needles: str) -> list[int]:
    text = doc.reading_order_text
    positions = []
    for n in needles:
        assert n in text, n
        positions.append(text.index(n))
    return positions


def _page(ops: list[Op], order: str = "logical", seed: int = 7) -> Op:
    """Draw the same text operations in a chosen order (visual result is identical)."""

    def draw(c: Any) -> None:
        seq = list(ops)
        if order == "reverse":
            seq.reverse()
        elif order == "random":
            random.Random(seed).shuffle(seq)
        for op in seq:
            op(c)

    return draw


def _t(x: float, y: float, s: str, size: float = 10, font: str = "Helvetica") -> Op:
    return lambda c: text_at(c, x, y, s, size, font)


def _r(x: float, y: float, s: str, size: float = 10, font: str = "Helvetica") -> Op:
    return lambda c: right_at(c, x, y, s, size, font)


def _c(x: float, y: float, s: str, size: float = 10) -> Op:
    def op(c: Any) -> None:
        c.setFont("Helvetica", size)
        c.drawCentredString(x, 842 - y, s)

    return op


# ---------------------------------------------------------------- page patterns

R = W - 50


def centred_contact_then_left_heading() -> list[Op]:
    """Centred contact line directly above a left-aligned section heading."""
    ops = [
        _c(W / 2, 50, "Robin Example", 18),
        _c(W / 2, 72, "robin@example.com | +1 555-0100 | Springfield"),
        _t(50, 100, "Summary", 12, "Helvetica-Bold"),
        _t(50, 116, "Fictional analyst with experience in reporting, forecasting and audits."),
        _t(50, 140, "Experience", 12, "Helvetica-Bold"),
    ]
    y = 158.0
    for title, dates in (("Senior Analyst", "2021 - Present"), ("Analyst", "2018 - 2021")):
        ops += [_t(50, y, title, 10, "Helvetica-Bold"), _r(R, y, dates)]
        ops.append(_t(60, y + 14, "- Built monthly dashboards for fictional finance teams."))
        y += 40
    return ops


def two_columns_then_dated_rows() -> list[Op]:
    """A two-column About | Contact block followed by a full-width section of rows."""
    ops = [
        _t(50, 60, "About", 12, "Helvetica-Bold"),
        _t(50, 76, "Fictional designer focused on"),
        _t(50, 89, "accessible public services."),
        _t(330, 60, "Contact", 12, "Helvetica-Bold"),
        _t(330, 76, "casey@example.org"),
        _t(330, 89, "+1 555-0101"),
        _t(50, 116, "Experience", 12, "Helvetica-Bold"),
    ]
    y = 134.0
    for title, dates in (
        ("Lead Designer", "Mar 2022 - Present"),
        ("Designer", "Jan 2019 - Feb 2022"),
    ):
        ops += [_t(50, y, title, 10, "Helvetica-Bold"), _r(R, y, dates)]
        ops.append(_t(60, y + 14, "- Ran research sessions with fictional service users."))
        y += 40
    return ops


def header_row_over_sidebar() -> list[Op]:
    """Name on the left, right-aligned contact block on the right, sidebar layout below."""
    ops = [
        _t(50, 50, "Morgan Example", 18),
        _r(R, 44, "morgan@example.net"),
        _r(R, 57, "+44 20 7946 0000"),
        _r(R, 70, "Leeds, UK"),
        _t(50, 110, "SKILLS", 11, "Helvetica-Bold"),
        _t(240, 110, "SUMMARY", 11, "Helvetica-Bold"),
        _t(240, 126, "Fictional chef focused on seasonal menus and kitchen training."),
        _t(240, 150, "EXPERIENCE", 11, "Helvetica-Bold"),
    ]
    for i, skill in enumerate(("Butchery", "Menu costing", "Food safety", "Team leadership")):
        ops.append(_t(50, 126 + 13 * i, f"- {skill}"))
    y = 168.0
    for dates, title in (("Apr 2023 - Present", "Sous Chef"), ("Feb 2019 - Mar 2023", "Head Chef")):
        ops += [_t(240, y, dates, 9), _t(350, y, title, 10, "Helvetica-Bold")]
        ops.append(_t(350, y + 13, "- Planned menus for a fictional bistro."))
        y += 40
    return ops


def unruled_grid() -> list[Op]:
    ops = [_t(50, 60, "SKILLS", 11, "Helvetica-Bold")]
    rows = [("Cell culture", "Flow cytometry", "Gene editing"), ("R", "Python", "Grant writing")]
    for r, row in enumerate(rows):
        for c, item in enumerate(row):
            ops.append(_t(50 + 165 * c, 78 + 13 * r, item))
    ops.append(_t(50, 104, "Western blotting"))
    ops += [_t(50, 130, "LANGUAGES", 11, "Helvetica-Bold"), _t(50, 146, "German (B1)")]
    return ops


def side_by_side_lists() -> list[Op]:
    ops = []
    for c, (head, items) in enumerate(
        (
            ("Skills", ("Critical care", "Ventilation", "Sepsis care")),
            ("Languages", ("English", "Welsh")),
            ("Certificates", ("ALS", "PILS")),
        )
    ):
        ops.append(_t(50 + 170 * c, 60, head, 12, "Helvetica-Bold"))
        ops += [_t(50 + 170 * c, 76 + 12 * i, item) for i, item in enumerate(items)]
    return ops


# ---------------------------------------------------------------- tests


def test_centred_line_above_left_heading_is_not_two_columns(parse11: Parse) -> None:
    doc = parse11(pdf_bytes(_page(centred_contact_then_left_heading())))
    assert doc.layout.layout_type is LayoutType.SINGLE_COLUMN
    positions = _order(doc, "Robin Example", "robin@example.com", "Summary", "Senior Analyst")
    assert positions == sorted(positions)


def test_config_100_has_every_new_behaviour_switched_off(parse_settings: Settings) -> None:
    """Config 1.0.0 is immutable; the Phase 2.1 behaviour only exists in 1.1.0. (Output
    equality with the frozen Phase 2 parser is checked over all datasets by
    evaluation/tools/check_config_100_equivalence.py.)"""
    old = load_parsing_config(parse_settings.parsing_config_dir, "1.0.0").layout
    new = load_parsing_config(parse_settings.parsing_config_dir, "1.1.0").layout
    assert old.row_pair_alignment_tolerance is None
    assert old.column_min_support is None
    assert old.grid_detection is False
    assert old.reading_order_strategy is ReadingOrderStrategy.GEOMETRIC
    assert new.row_pair_alignment_tolerance is not None
    assert new.column_min_support is not None
    assert new.grid_detection is True


def test_title_date_rows_after_two_columns(parse11: Parse) -> None:
    doc = parse11(pdf_bytes(_page(two_columns_then_dated_rows())))
    positions = _order(
        doc,
        "About",
        "accessible public",
        "Contact",
        "+1 555-0101",
        "Experience",
        "Lead Designer",
        "Mar 2022",
        "Ran research",
        "\nDesigner\n",
        "Jan 2019",
    )
    assert positions == sorted(positions)
    assert "LAY-003" in {f.rule_id for f in doc.findings}


def test_header_row_is_read_before_the_columns_below(parse11: Parse) -> None:
    doc = parse11(pdf_bytes(_page(header_row_over_sidebar())))
    positions = _order(
        doc,
        "Morgan Example",
        "morgan@example.net",
        "Leeds, UK",
        "SKILLS",
        "Team leadership",
        "SUMMARY",
        "EXPERIENCE",
        "Apr 2023",
        "Sous Chef",
        "Feb 2019",
        "Head Chef",
    )
    assert positions == sorted(positions)


def test_unruled_grid_is_read_row_by_row(parse11: Parse) -> None:
    doc = parse11(pdf_bytes(_page(unruled_grid())))
    positions = _order(
        doc,
        "Cell culture",
        "Flow cytometry",
        "Gene editing",
        "R\n",
        "Python",
        "Grant writing",
        "Western blotting",
        "LANGUAGES",
        "German",
    )
    assert positions == sorted(positions)


def test_side_by_side_lists_are_read_list_by_list(parse11: Parse) -> None:
    doc = parse11(pdf_bytes(_page(side_by_side_lists())))
    positions = _order(doc, "Skills", "Sepsis care", "Languages", "Welsh", "Certificates", "PILS")
    assert positions == sorted(positions)


@pytest.mark.parametrize(
    "build",
    [
        centred_contact_then_left_heading,
        two_columns_then_dated_rows,
        header_row_over_sidebar,
        unruled_grid,
    ],
)
@pytest.mark.parametrize("order", ["reverse", "random"])
def test_drawing_order_does_not_change_geometric_output(
    parse11: Parse, build: Callable[[], list[Op]], order: str
) -> None:
    logical = parse11(pdf_bytes(_page(build())))
    shuffled = parse11(pdf_bytes(_page(build(), order)))
    assert shuffled.reading_order_text == logical.reading_order_text
    assert shuffled.normalized_text == logical.normalized_text


def test_content_order_records_the_drawing_order(parse_settings: Settings, tmp_path: Path) -> None:
    content = pdf_bytes(_page(two_columns_then_dated_rows(), "reverse"))
    path = tmp_path / "cv.pdf"
    path.write_bytes(content)
    parser = PdfPlumberParser(
        parse_settings, load_parsing_config(parse_settings.parsing_config_dir, "1.1.0")
    )
    extracted = parser.extract(path, validate_upload("cv.pdf", content, parse_settings))
    order = {b.text: b.content_order for b in extracted.blocks}
    assert all(v is not None for v in order.values())
    assert order["About"] > order["Experience"]  # drawn in reverse: Experience came first


def test_content_stream_strategy_follows_the_drawing_order(
    parse_settings: Settings, tmp_path: Path
) -> None:
    ops = [
        _t(330, 200, "Right column first line"),
        _t(330, 213, "Right column second line"),
        _t(50, 200, "Left column first line"),
        _t(50, 213, "Left column second line"),
    ]
    doc = _make(parse_settings, tmp_path, "1.1.0", "content_stream")(pdf_bytes(_page(ops)))
    positions = _order(doc, "Right column first", "Right column second", "Left column first")
    assert positions == sorted(positions)
    assert "LAY-004" in {f.rule_id for f in doc.findings}
    # hybrid rejects it: reading leftwards along the same rows is not a plausible order
    hybrid = _make(parse_settings, tmp_path, "1.1.0", "hybrid")(pdf_bytes(_page(ops)))
    geometric = _make(parse_settings, tmp_path, "1.1.0", "geometric")(pdf_bytes(_page(ops)))
    assert hybrid.reading_order_text == geometric.reading_order_text
    assert _order(hybrid, "Left column first")[0] == 0
    assert "LAY-004" not in {f.rule_id for f in hybrid.findings}


@pytest.mark.parametrize("build", [two_columns_then_dated_rows, header_row_over_sidebar])
def test_hybrid_keeps_geometry_when_the_drawing_order_is_implausible(
    parse_settings: Settings, tmp_path: Path, build: Callable[[], list[Op]]
) -> None:
    geometric = _make(parse_settings, tmp_path, "1.1.0", "geometric")(pdf_bytes(_page(build())))
    for order in ("logical", "reverse", "random"):
        content = pdf_bytes(_page(build(), order))
        hybrid = _make(parse_settings, tmp_path, "1.1.0", "hybrid")(content)
        assert hybrid.reading_order_text == geometric.reading_order_text, order
    stream = _make(parse_settings, tmp_path, "1.1.0", "content_stream")(
        pdf_bytes(_page(build(), "reverse"))
    )
    assert stream.reading_order_text != geometric.reading_order_text


def test_words_split_by_a_font_change_are_rejoined(
    parse_settings: Settings, tmp_path: Path
) -> None:
    """A dash drawn in another font, touching its neighbours (as Word does with a
    different embedded font subset), is part of the same word."""

    def page(c: Any) -> None:
        y = 842 - 200
        c.setFont("Helvetica", 10)
        c.drawString(50, y, "BSc Physics (2017")
        x = 50 + c.stringWidth("BSc Physics (2017", "Helvetica", 10)
        c.setFont("Times-Roman", 10)
        c.drawString(x, y, "–")
        x += c.stringWidth("–", "Times-Roman", 10)
        c.setFont("Helvetica", 10)
        c.drawString(x, y, "2020) and more")

    content = pdf_bytes(page)
    new = _make(parse_settings, tmp_path, "1.1.0")(content)
    old = _make(parse_settings, tmp_path, "1.0.0")(content)
    assert "(2017–2020)" in new.normalized_text
    assert "(2017 – 2020)" in old.normalized_text  # 1.0.0 output is unchanged
