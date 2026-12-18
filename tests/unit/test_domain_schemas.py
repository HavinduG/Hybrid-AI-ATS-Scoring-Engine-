"""Domain invariants: these encode the 'no fake scores / evidence required' rules."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from ats_engine.domain import (
    AnalysisReport,
    BoundingBox,
    Deduction,
    DocumentSource,
    Evidence,
    EvidenceOrigin,
    JobDescriptionInput,
    JobDescriptionProfile,
    JobRequirement,
    MatchMethod,
    MatchStatus,
    MediaType,
    ParsingSummary,
    RequirementCategory,
    RequirementMatch,
    RequirementPriority,
    ScoreComponent,
    ScoreResult,
    ScoreStatus,
    ScoreType,
    TextSpan,
)
from ats_engine.domain.cv import SkillEntity
from ats_engine.domain.extraction import (
    DatePrecision,
    DateRange,
    EvidenceTextBasis,
    PartialDate,
    SourceEvidence,
)
from ats_engine.domain.job import PriorityBasis
from ats_engine.domain.matching import MatchEvidence, MatchSignals

CV_EVIDENCE = Evidence(
    origin=EvidenceOrigin.CV, snippet="Built ETL pipelines in Python", section="experience"
)
JD_EVIDENCE = Evidence(
    origin=EvidenceOrigin.JOB_DESCRIPTION, snippet="Strong Python skills required"
)
SOURCE = DocumentSource(filename="cv.pdf", media_type=MediaType.PDF, size_bytes=10, sha256="a" * 64)
VERSIONS = {"algorithm_version": "1.0.0", "config_version": "1.0.0"}


def _component(weight: float, raw: float) -> ScoreComponent:
    return ScoreComponent(
        name="c",
        status=ScoreStatus.COMPUTED,
        weight=weight,
        raw_value=raw,
        weighted_points=weight * raw * 100,
        explanation="test",
    )


# ------------------------------------------------------------------ scores


def test_computed_score_must_equal_component_sum() -> None:
    comps = [_component(0.6, 1.0), _component(0.4, 0.5)]
    score = ScoreResult(
        score_type=ScoreType.JOB_MATCH,
        status=ScoreStatus.COMPUTED,
        value=80.0,
        components=comps,
        **VERSIONS,
    )
    assert score.value == 80.0
    with pytest.raises(ValidationError, match="sum of component"):
        ScoreResult(
            score_type=ScoreType.JOB_MATCH,
            status=ScoreStatus.COMPUTED,
            value=95.0,
            components=comps,
            **VERSIONS,
        )


def test_computed_score_requires_components() -> None:
    with pytest.raises(ValidationError, match="at least one computed component"):
        ScoreResult(
            score_type=ScoreType.JOB_MATCH, status=ScoreStatus.COMPUTED, value=50.0, **VERSIONS
        )


def test_insufficient_information_has_no_value() -> None:
    with pytest.raises(ValidationError, match="must not have a value"):
        ScoreResult(
            score_type=ScoreType.JOB_MATCH,
            status=ScoreStatus.INSUFFICIENT_INFORMATION,
            value=50.0,
            missing_information=["no requirements extracted"],
            **VERSIONS,
        )
    with pytest.raises(ValidationError, match="missing information"):
        ScoreResult(
            score_type=ScoreType.JOB_MATCH, status=ScoreStatus.INSUFFICIENT_INFORMATION, **VERSIONS
        )


@pytest.mark.parametrize("value", [-1.0, 100.5])
def test_score_range_enforced(value: float) -> None:
    with pytest.raises(ValidationError):
        ScoreResult(
            score_type=ScoreType.ATS_COMPATIBILITY,
            status=ScoreStatus.COMPUTED,
            value=value,
            components=[_component(1.0, 1.0)],
            **VERSIONS,
        )


def test_component_points_must_be_consistent() -> None:
    with pytest.raises(ValidationError, match="raw_value \\* weight"):
        ScoreComponent(
            name="c",
            status=ScoreStatus.COMPUTED,
            weight=0.5,
            raw_value=1.0,
            weighted_points=40.0,
            explanation="x",
        )
    with pytest.raises(ValidationError, match="iff component is computed"):
        ScoreComponent(
            name="c",
            status=ScoreStatus.NOT_APPLICABLE,
            weight=0.5,
            raw_value=1.0,
            weighted_points=50.0,
            explanation="x",
        )


def test_deduction_requires_evidence_and_reason() -> None:
    with pytest.raises(ValidationError):
        Deduction(
            rule_id="JOB-001", component="required_requirements", points=5, reason="x", evidence=[]
        )
    with pytest.raises(ValidationError):
        Deduction(
            rule_id="JOB-001",
            component="required_requirements",
            points=0,
            reason="x",
            evidence=[JD_EVIDENCE],
        )


# ------------------------------------------------------------------ matches


def test_confirmed_match_requires_cv_evidence_and_method() -> None:
    with pytest.raises(ValidationError, match="requires CV evidence"):
        RequirementMatch(
            requirement_id="r1",
            status=MatchStatus.CONFIRMED,
            method=MatchMethod.EXACT,
            explanation="x",
        )
    with pytest.raises(ValidationError, match="match method"):
        RequirementMatch(
            requirement_id="r1",
            status=MatchStatus.PARTIAL,
            cv_evidence=[MatchEvidence(**CV_EVIDENCE.model_dump())],
            explanation="x",
        )
    ok = RequirementMatch(
        requirement_id="r1",
        status=MatchStatus.CONFIRMED,
        method=MatchMethod.EXACT,
        cv_evidence=[MatchEvidence(**CV_EVIDENCE.model_dump())],
        explanation="exact term 'Python' in experience",
    )
    assert ok.status is MatchStatus.CONFIRMED


def test_match_evidence_must_come_from_cv() -> None:
    with pytest.raises(ValidationError, match="originate from the CV"):
        RequirementMatch(
            requirement_id="r1",
            status=MatchStatus.CONFIRMED,
            method=MatchMethod.EXACT,
            cv_evidence=[MatchEvidence(**JD_EVIDENCE.model_dump())],
            explanation="x",
        )


def test_not_evidenced_match_cannot_carry_evidence() -> None:
    with pytest.raises(ValidationError, match="not_evidenced requirement"):
        RequirementMatch(
            requirement_id="r1",
            status=MatchStatus.NOT_EVIDENCED,
            cv_evidence=[MatchEvidence(**CV_EVIDENCE.model_dump())],
            explanation="x",
        )


def test_similarity_is_bounded_cosine_not_percentage() -> None:
    assert MatchSignals(semantic_similarity=-0.2).semantic_similarity == -0.2
    with pytest.raises(ValidationError):
        MatchSignals(semantic_similarity=87.0)


# ------------------------------------------------------------------ documents / CV / JD


def test_evidence_span_rules() -> None:
    with pytest.raises(ValidationError):
        TextSpan(start=5, end=5)
    with pytest.raises(ValidationError, match="longer than"):
        Evidence(origin=EvidenceOrigin.CV, snippet="0123456789", span=TextSpan(start=0, end=3))


def test_raw_block_ocr_invariants() -> None:
    from ats_engine.domain import ExtractionMethod, RawBlock, StructuralElement, TableCellRef
    from ats_engine.domain.common import TextSource

    RawBlock(
        block_id="b",
        text="x",
        extraction_index=0,
        extraction_method=ExtractionMethod.PDF_TEXT_LAYER,
    )
    with pytest.raises(ValidationError, match="only valid for OCR"):
        RawBlock(
            block_id="b",
            text="x",
            extraction_index=0,
            extraction_method=ExtractionMethod.PDF_TEXT_LAYER,
            ocr_confidence=0.9,
        )
    with pytest.raises(ValidationError, match="must agree"):
        RawBlock(block_id="b", text="x", extraction_index=0, extraction_method=ExtractionMethod.OCR)
    ocr = RawBlock(
        block_id="b",
        text="x",
        extraction_index=0,
        extraction_method=ExtractionMethod.OCR,
        source=TextSource.OCR,
        ocr_confidence=0.8,
    )
    assert ocr.ocr_confidence == 0.8
    with pytest.raises(ValidationError, match="table-capable"):
        RawBlock(
            block_id="b",
            text="x",
            extraction_index=0,
            extraction_method=ExtractionMethod.DOCX_XML,
            structural_element=StructuralElement.BODY,
            table_cell=TableCellRef(table_id="t", row=0, column=0, nesting_level=0),
        )


def test_bbox_and_dates_validated() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x0=10, top=0, x1=5, bottom=10)
    with pytest.raises(ValidationError):  # a year-precision date cannot carry a month
        PartialDate(year=2020, month=1, precision=DatePrecision.YEAR, original_text="2020")
    with pytest.raises(ValidationError):  # a current period has no end
        DateRange(
            end=PartialDate(year=2020, precision=DatePrecision.YEAR, original_text="2020"),
            is_current=True,
            original_text="2020 - present",
        )


def test_source_sha256_format() -> None:
    with pytest.raises(ValidationError):
        DocumentSource(
            filename="cv.pdf", media_type=MediaType.PDF, size_bytes=1, sha256="not-a-hash"
        )


def test_skill_requires_evidence() -> None:
    with pytest.raises(ValidationError):
        SkillEntity(
            skill_id="skill:python",
            canonical_name="Python",
            category="technical",
            taxonomy_source="curated",
            evidence_status="listed",
            is_asserted=True,
            occurrences=[],
            distinct_context_count=1,
        )


def test_job_description_must_not_be_blank() -> None:
    with pytest.raises(ValidationError):
        JobDescriptionInput(text="   \n ")


def test_job_requirement_ids_unique() -> None:
    evidence = SourceEvidence(
        origin=EvidenceOrigin.JOB_DESCRIPTION,
        snippet="Python",
        span=TextSpan(start=0, end=6),
        text_basis=EvidenceTextBasis.JOB_DESCRIPTION_TEXT,
        extraction_method="phrase",
        extractor="test",
        extractor_version="0",
    )
    req = JobRequirement(
        requirement_id="r1",
        category=RequirementCategory.TECHNICAL_SKILL,
        original_text="Python",
        clause_text="Python",
        normalized_text="python",
        priority=RequirementPriority.REQUIRED,
        priority_basis=PriorityBasis.LOCAL_CUE,
        is_explicit=True,
        evidence=[evidence],
    )
    with pytest.raises(ValidationError, match="unique"):
        JobDescriptionProfile(requirements=[req, req])


def test_models_are_immutable_and_strict() -> None:
    with pytest.raises(ValidationError):
        CV_EVIDENCE.snippet = "changed"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        Evidence(origin=EvidenceOrigin.CV, snippet="x", unexpected=True)  # type: ignore[call-arg]


# ------------------------------------------------------------------ report


def _report(**overrides: object) -> AnalysisReport:
    ats = ScoreResult(
        score_type=ScoreType.ATS_COMPATIBILITY,
        status=ScoreStatus.COMPUTED,
        value=100.0,
        components=[_component(1.0, 1.0)],
        **VERSIONS,
    )
    job = ScoreResult.not_applicable(ScoreType.JOB_MATCH, "no job description provided", **VERSIONS)
    fields: dict[str, object] = {
        "engine_version": "0.1.0",
        "scoring_config_version": "1.0.0",
        "document": SOURCE,
        "parsing": ParsingSummary(
            page_count=1, is_likely_scanned=False, ocr_applied=False, parser="p", parser_version="0"
        ),
        "job_description_provided": False,
        "ats_compatibility": ats,
        "job_match": job,
    }
    fields.update(overrides)
    return AnalysisReport.model_validate(fields)


def test_report_without_jd_has_not_applicable_job_match() -> None:
    report = _report()
    assert report.job_match.value is None
    assert "do not reproduce" in report.disclaimer


def test_report_rejects_job_score_without_jd() -> None:
    job = ScoreResult(
        score_type=ScoreType.JOB_MATCH,
        status=ScoreStatus.COMPUTED,
        value=100.0,
        components=[_component(1.0, 1.0)],
        **VERSIONS,
    )
    with pytest.raises(ValidationError, match="not_applicable without a job description"):
        _report(job_match=job)


def test_report_rejects_swapped_score_types() -> None:
    job = ScoreResult.not_applicable(ScoreType.JOB_MATCH, "x", **VERSIONS)
    with pytest.raises(ValidationError, match="ATS compatibility"):
        _report(ats_compatibility=job)


def test_report_config_versions_must_agree() -> None:
    with pytest.raises(ValidationError, match="config versions"):
        _report(scoring_config_version="2.0.0")
