"""Service-level guarantees: traceability, determinism, status, cleanup."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.core.errors import EmptyDocumentError, InsufficientExtractionError
from ats_engine.domain.document import PageMetrics, ParsedDocument, ParseStatus
from ats_engine.parsing.config import load_parsing_config
from ats_engine.parsing.layout import PageContentDetector
from ats_engine.parsing.service import DocumentParsingService, ensure_usable
from tests.conftest import PROJECT_ROOT
from tests.parsing.builders import docx_bytes, lines_at, pdf_bytes, text_at
from tests.security_fixtures import FILLER

Parse = Callable[..., ParsedDocument]


def two_column_pdf() -> bytes:
    def page(c: Any) -> None:
        text_at(c, 50, 50, "Casey Example - casey@example.com - +1 555-0100", 12)
        lines_at(c, 50, 90, [f"Left item {i} for the fictional CV." for i in range(10)])
        lines_at(c, 330, 90, [f"Right item {i} with C++ and Node.js." for i in range(10)])

    return pdf_bytes(page)


def _check_traceability(doc: ParsedDocument) -> None:
    for i, block in enumerate(doc.blocks):
        assert block.reading_order == i
        assert block.document_id == doc.document_id
        assert doc.reading_order_text[block.char_start : block.char_end] == block.raw_text
        assert doc.normalized_text[block.norm_start : block.norm_end] == block.normalized_text
        assert block.parser and block.parser_version
        assert block.extraction_method is not None


def test_blocks_trace_back_into_both_texts(parse: Parse) -> None:
    pdf = parse(two_column_pdf())
    _check_traceability(pdf)
    assert all(b.page_number == 1 and b.bbox is not None for b in pdf.blocks)

    def build(d: Any) -> None:
        d.add_heading("Casey Example", 0)
        d.add_paragraph("Uses C# and .NET daily. " + FILLER)

    docx = parse(docx_bytes(build), "cv.docx")
    _check_traceability(docx)


def test_spans_are_validated_by_the_schema(parse: Parse) -> None:
    doc = parse(two_column_pdf())
    data = doc.model_dump()
    data["reading_order_text"] = "tampered" + data["reading_order_text"]
    with pytest.raises(ValidationError):
        ParsedDocument.model_validate(data)


def test_block_ids_and_output_are_deterministic(parse: Parse) -> None:
    content = two_column_pdf()
    a, b = parse(content), parse(content)
    assert [x.block_id for x in a.blocks] == [x.block_id for x in b.blocks]
    assert json.dumps(a.deterministic_view(), sort_keys=True, default=str) == json.dumps(
        b.deterministic_view(), sort_keys=True, default=str
    )
    assert a.document_id == b.document_id == f"doc-{a.source.sha256[:16]}"


def test_processing_metadata_and_estimates(parse: Parse) -> None:
    doc = parse(two_column_pdf())
    assert doc.processing.parser == "pdfplumber-layout"
    assert doc.processing.parsing_config_version == "1.1.0"
    assert doc.completeness.is_estimate is True
    assert "not measured" in doc.completeness.note
    assert doc.limitations


def test_isolated_and_in_process_results_match(parse_settings: Settings, tmp_path: Path) -> None:
    content = two_column_pdf()
    isolated = DocumentParsingService(
        parse_settings.model_copy(update={"parser_isolation": ParserIsolation.SUBPROCESS})
    ).parse_upload("cv.pdf", content)
    in_process = DocumentParsingService(parse_settings).parse_upload("cv.pdf", content)
    assert isolated.processing.isolation == "subprocess"
    assert isolated.deterministic_view() == in_process.deterministic_view()
    assert list(tmp_path.iterdir()) == []  # temp files removed


def test_ensure_usable_maps_statuses(parse: Parse) -> None:
    doc = parse(two_column_pdf())
    assert ensure_usable(doc) is doc
    sparse = parse(pdf_bytes(lambda c: text_at(c, 50, 50, "Only a name")))
    assert sparse.status is ParseStatus.INSUFFICIENT_EXTRACTION
    with pytest.raises(InsufficientExtractionError):
        ensure_usable(sparse)
    blank = parse(pdf_bytes(lambda c: None))
    with pytest.raises(EmptyDocumentError):
        ensure_usable(blank)


@pytest.mark.parametrize(
    ("chars", "coverage", "largest", "expected", "needs_ocr"),
    [
        (2000, 0.0, 0.0, "text", False),
        (2000, 0.02, 0.02, "text", False),  # small logo: decorative, not mixed
        (2000, 0.45, 0.45, "mixed", True),
        (0, 0.98, 0.98, "scanned", True),
        (10, 0.9, 0.9, "scanned", True),
        (0, 0.0, 0.0, "empty", False),
        (30, 0.0, 0.0, "insufficient_text", False),  # low text is not automatically "scanned"
    ],
)
def test_page_content_classes(
    chars: int, coverage: float, largest: float, expected: str, needs_ocr: bool
) -> None:
    detector = PageContentDetector(
        load_parsing_config(PROJECT_ROOT / "config" / "parsing", "1.0.0")
    )
    metrics = PageMetrics(
        page_number=1,
        width=595,
        height=842,
        native_char_count=chars,
        native_word_count=chars // 5,
        image_count=1 if coverage else 0,
        image_coverage=coverage,
        largest_image_ratio=largest,
        vector_graphics_count=0,
        replacement_char_count=0,
    )
    result = detector.classify(metrics)
    assert result.classification.value == expected
    assert result.needs_ocr is needs_ocr
    assert result.reason
