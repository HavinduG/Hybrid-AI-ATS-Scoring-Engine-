"""Responses of the scoring endpoints (Phase 7.4).

Every score is a complete ``ScoreResult``: value or null, status, coverage, bounds or null,
contributions with evidence references, open and excluded criteria, warnings,
recommendations, versions, calibration and limitations. There is no combined score.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from ats_engine.domain.common import DomainModel, MediaType
from ats_engine.domain.compatibility import CompatibilityIssue, DocumentState
from ats_engine.domain.document import ParseStatus
from ats_engine.domain.eligibility import EvidenceEligibilityReport
from ats_engine.domain.extraction import ExtractionStatus
from ats_engine.domain.scoring import CalibrationStatus, ScoreResult
from ats_engine.domain.semantic import SemanticAnalysis


class DocumentCompleteness(DomainModel):
    """Whether the whole file was read. Separate from the coverage of the criteria of a score."""

    readable: bool
    document_state: DocumentState
    media_type: MediaType | None = None
    page_count: int | None = None  # None for DOCX: pages exist only after rendering
    # Pages that needed OCR and were not read by it. Their content is unknown, not absent.
    unread_pages: list[int] = Field(default_factory=list)
    parse_status: ParseStatus | None = None
    extraction_status: ExtractionStatus | None = None
    complete: bool  # readable, every page read and the extraction found nothing missing
    note: str = (
        "Describes the reading of the file, not the candidate. Criterion coverage is reported "
        "inside each score."
    )


class ConfigurationVersions(DomainModel):
    """The versions this server used. Clients cannot choose them."""

    scoring_policy: str
    scoring_algorithm: str
    matching: str
    compatibility: str
    extraction: str
    parsing: str
    taxonomy: str
    semantic: str


class CalibrationNotice(DomainModel):
    """What stands behind the numbers. Machine-readable, so that no client can miss it."""

    experimental: Literal[True] = True
    status: CalibrationStatus
    basis: str = (
        "Experimental self-assessment on synthetic documents by the author of the engine. "
        "No measured accuracy."
    )
    human_reviewed: bool
    commercial_ats_validated: Literal[False] = False
    intended_use: str
    limitations: list[str]


class ApiWarning(DomainModel):
    code: str = Field(pattern=r"^API-\d{3}$")
    message: str


class ScoringProcessing(DomainModel):
    """Work done for this request. Durations vary between runs."""

    parser_runs: int  # parsing and probing of the file, in one worker
    cv_extractions: int
    job_extractions: int
    semantic_requested: bool
    duration_ms: dict[str, float] = Field(default_factory=dict)


class _ScoringResponse(DomainModel):
    request_id: str | None = None
    experimental: Literal[True] = True
    contains_combined_score: Literal[False] = False
    document: DocumentCompleteness
    configuration: ConfigurationVersions
    calibration: CalibrationNotice
    processing: ScoringProcessing
    warnings: list[ApiWarning] = Field(default_factory=list)
    limitations: list[str]


class CompatibilityScoringResponse(_ScoringResponse):
    compatibility: ScoreResult
    compatibility_issues: list[CompatibilityIssue]  # the findings, one per cause


class JobMatchScoringResponse(_ScoringResponse):
    job_match: ScoreResult
    requirement_count: int
    semantic: SemanticAnalysis | None = None  # advisory only: changes no status and no score
    # Matching policy 1.2.0 and later: text not counted as evidence, located but not quoted.
    evidence_eligibility: EvidenceEligibilityReport | None = None


class CombinedScoringResponse(_ScoringResponse):
    """Both scores side by side. Each has its own status; neither depends on the other."""

    compatibility: ScoreResult
    compatibility_issues: list[CompatibilityIssue]
    job_match: ScoreResult  # not_applicable without a job description, never zero
    requirement_count: int | None = None
    semantic: SemanticAnalysis | None = None
    evidence_eligibility: EvidenceEligibilityReport | None = None  # see JobMatchScoringResponse
