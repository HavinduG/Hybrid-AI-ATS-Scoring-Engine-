"""The final, explainable analysis report."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from ats_engine.domain.common import ComponentInfo, DomainModel, NonEmptyStr
from ats_engine.domain.document import DocumentSource
from ats_engine.domain.evidence import Evidence
from ats_engine.domain.matching import RequirementMatch
from ats_engine.domain.scoring import ScoreResult, ScoreStatus, ScoreType

DISCLAIMER = (
    "Scores are produced by this engine's own documented, versioned algorithm. They do not "
    "reproduce or predict the proprietary scoring of any commercial applicant tracking system."
)


class RecommendationPriority(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class RecommendationCategory(StrEnum):
    FORMATTING = "formatting"
    STRUCTURE = "structure"
    MISSING_REQUIREMENT = "missing_requirement"
    EVIDENCE_STRENGTH = "evidence_strength"
    READABILITY = "readability"
    PARSING = "parsing"


class Recommendation(DomainModel):
    recommendation_id: NonEmptyStr
    category: RecommendationCategory
    priority: RecommendationPriority
    message: NonEmptyStr
    related_requirement_ids: list[str] = Field(default_factory=list)
    related_rule_ids: list[str] = Field(default_factory=list)
    evidence: Annotated[list[Evidence], Field(min_length=1)]


class ParsingSummary(DomainModel):
    page_count: Annotated[int, Field(ge=0)] | None  # None for DOCX (no pagination)
    is_likely_scanned: bool
    ocr_applied: bool
    parser: NonEmptyStr
    parser_version: NonEmptyStr
    warnings: list[str] = Field(default_factory=list)


class AnalysisReport(DomainModel):
    report_id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    engine_version: NonEmptyStr
    scoring_config_version: NonEmptyStr
    components: list[ComponentInfo] = Field(default_factory=list)
    document: DocumentSource
    parsing: ParsingSummary
    job_description_provided: bool
    ats_compatibility: ScoreResult
    job_match: ScoreResult
    requirement_matches: list[RequirementMatch] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    disclaimer: str = DISCLAIMER

    @model_validator(mode="after")
    def _check(self) -> AnalysisReport:
        if self.ats_compatibility.score_type is not ScoreType.ATS_COMPATIBILITY:
            raise ValueError("ats_compatibility must be an ATS compatibility score")
        if self.job_match.score_type is not ScoreType.JOB_MATCH:
            raise ValueError("job_match must be a job match score")
        if not self.job_description_provided:
            if self.job_match.status is not ScoreStatus.NOT_APPLICABLE:
                raise ValueError("job match must be not_applicable without a job description")
            if self.requirement_matches:
                raise ValueError("requirement matches require a job description")
        ids = [m.requirement_id for m in self.requirement_matches]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate requirement matches")
        for cfg_version in (self.ats_compatibility.config_version, self.job_match.config_version):
            if cfg_version != self.scoring_config_version:
                raise ValueError("score config versions must match the report config version")
        return self
