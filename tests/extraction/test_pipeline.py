"""End-to-end CV pipeline: parsed documents, evidence validity, determinism, status."""

from __future__ import annotations

from pathlib import Path

import pytest

from ats_engine.core.config import Environment, LogFormat, ParserIsolation, Settings
from ats_engine.domain.document import PageAnalysis, PageContentClass, ParsedDocument
from ats_engine.domain.extraction import EvidenceTextBasis, ExtractionStatus
from ats_engine.extraction.cv_extractor import CVExtractor, iter_evidence
from ats_engine.extraction.text import evidence_is_valid
from ats_engine.parsing.service import DocumentParsingService
from tests.conftest import SCORING_CONFIG_DIR
from tests.extraction.conftest import REF
from tests.parsing.builders import docx_bytes, lines_at, pdf_bytes

CV_LINES = [
    "Jordan Sample",
    "jordan.sample@example.com",
    "",
    "EXPERIENCE",
    "Backend Developer | Sample Systems Ltd | Jan 2021 - Present",
    "- Built REST APIs with Python and Django.",
    "- Reduced deployment time by 40% using Docker.",
    "",
    "EDUCATION",
    "BSc in Software Engineering | Example University | 2016 - 2020",
    "",
    "SKILLS",
    "Python, Django, PostgreSQL, Git",
]


@pytest.fixture
def parser(tmp_path: Path) -> DocumentParsingService:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        log_format=LogFormat.CONSOLE,
        scoring_config_dir=SCORING_CONFIG_DIR,
        temp_dir=tmp_path,
        parser_isolation=ParserIsolation.IN_PROCESS,
    )
    return DocumentParsingService(settings)


def _pdf() -> bytes:
    # Blank lines leave vertical gaps, as real CVs do around headings.
    return pdf_bytes(lambda c: lines_at(c, 50, 60, CV_LINES, leading=14))


def _docx() -> bytes:
    def build(doc):  # type: ignore[no-untyped-def]
        for ln in CV_LINES:
            doc.add_paragraph(ln)

    return docx_bytes(build)


def _check(result, document: ParsedDocument) -> None:  # type: ignore[no-untyped-def]
    p = result.profile
    assert result.metadata.text_basis is EvidenceTextBasis.DOCUMENT_NORMALIZED_TEXT
    assert {s.skill_id for s in p.skills} >= {
        "skill:python",
        "skill:django",
        "skill:docker",
        "skill:postgresql",
    }
    assert [e.job_title for e in p.employment] == ["Backend Developer"]
    assert p.employment[0].employer == "Sample Systems Ltd"
    assert len(p.education) == 1
    for ev in iter_evidence(p, result.contact):
        assert evidence_is_valid(document.normalized_text, ev)
        assert ev.block_ids, "document evidence must name its blocks"


def test_pdf_end_to_end(parser: DocumentParsingService, cv_extractor: CVExtractor) -> None:
    doc = parser.parse_upload("cv.pdf", _pdf())
    result = cv_extractor.extract(doc, REF)
    _check(result, doc)
    ev = result.profile.employment[0].evidence[0]
    assert ev.page_number == 1 and ev.bboxes  # PDFs carry coordinates


def test_docx_end_to_end_has_no_invented_coordinates(
    parser: DocumentParsingService, cv_extractor: CVExtractor
) -> None:
    doc = parser.parse_upload("cv.docx", _docx())
    result = cv_extractor.extract(doc, REF)
    _check(result, doc)
    for ev in iter_evidence(result.profile, result.contact):
        assert ev.bboxes == []


def test_ocr_required_page_makes_result_incomplete(
    parser: DocumentParsingService, cv_extractor: CVExtractor
) -> None:
    doc = parser.parse_upload("cv.pdf", _pdf())
    scanned = PageAnalysis(
        page_number=2, width=595, height=842, native_char_count=0, image_coverage=0.95,
        classification=PageContentClass.SCANNED, classification_reason="synthetic test page",
        needs_ocr=True,
    )  # fmt: skip
    doc = doc.model_copy(update={"pages": [*doc.pages, scanned]})
    result = cv_extractor.extract(doc, REF)
    assert result.is_complete is False
    assert result.status is ExtractionStatus.PARTIAL
    assert "EXT-001" in {w.code for w in result.warnings}
    assert result.profile.skills  # what was readable is still extracted


def test_empty_text_is_unavailable(cv_extractor: CVExtractor) -> None:
    result = cv_extractor.extract_text("   \n  ", REF)
    assert result.status is ExtractionStatus.UNAVAILABLE
    assert result.is_complete is False


def test_extraction_is_deterministic(cv_extractor: CVExtractor) -> None:
    text = "\n".join(CV_LINES)
    a = cv_extractor.extract_text(text, REF).model_dump(
        mode="json", exclude={"metadata": {"duration_ms", "component_timings_ms"}}
    )
    b = cv_extractor.extract_text(text, REF).model_dump(
        mode="json", exclude={"metadata": {"duration_ms", "component_timings_ms"}}
    )
    assert a == b


def test_reference_date_is_recorded_and_used(cv_extractor: CVExtractor) -> None:
    from datetime import date

    text = "\n".join(CV_LINES)
    early = cv_extractor.extract_text(text, date(2022, 1, 1))
    late = cv_extractor.extract_text(text, date(2024, 1, 1))
    assert early.metadata.reference_date == date(2022, 1, 1)
    d_early = early.profile.employment[0].duration
    d_late = late.profile.employment[0].duration
    assert d_early is not None and d_late is not None
    assert d_late.months_estimate - d_early.months_estimate == 24  # type: ignore[operator]


def test_metadata_versions(cv_extractor: CVExtractor) -> None:
    md = cv_extractor.extract_text("\n".join(CV_LINES), REF).metadata
    assert md.extraction_config_version == "1.0.0"
    assert md.taxonomy_version == "1.0.0"
    assert {c.name for c in md.components} >= {"skill_extractor", "cv_section_detector"}
