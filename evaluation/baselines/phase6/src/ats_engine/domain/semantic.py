"""Semantic evidence candidates, kept apart from every matching decision.

A candidate is a passage worth reading. Its similarity is a raw cosine between two texts: it is
not a probability, a percentage or an ATS score, and a denial can be more similar to a
requirement than the proof of it. Nothing here changes a deterministic status.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from ats_engine.domain.common import DomainModel, NonEmptyStr, UnitInterval
from ats_engine.domain.evidence import Evidence, TextSpan
from ats_engine.domain.matching import CandidateJobMatchReport, LogicalGroupMatch, MatchStatus

Count = Annotated[int, Field(ge=0)]
Rank = Annotated[int, Field(ge=1)]
Milliseconds = Annotated[float, Field(ge=0)]


class MatchingMode(StrEnum):
    DETERMINISTIC = "deterministic"
    SEMANTIC_ADVISORY = "semantic_advisory"  # adds candidates, changes no status
    # Internal diagnostic, not validated: shows an experimental status next to the deterministic
    # one. It brought no benefit and one false confirmation in step 9. Never score it.
    VALIDATED_HYBRID = "validated_hybrid"


class EvidenceState(StrEnum):
    """What is known about a passage, strongest first. Being found only says where to look."""

    DETERMINISTIC_CONTRADICTION = "deterministic_contradiction"
    DETERMINISTIC_SUPPORT = "deterministic_support"
    RELATED = "related"  # a related skill, never an equivalent
    INSUFFICIENT_INFORMATION = "insufficient_information"  # learning, limited or others' work
    UNCLASSIFIED = "unclassified"  # named, but the rules could not read the statement
    SEMANTIC_CANDIDATE = "semantic_candidate"
    LEXICAL_CANDIDATE = "lexical_candidate"


class RetrievalSource(StrEnum):
    DETERMINISTIC = "deterministic"  # extraction and canonical skill names
    LEXICAL = "lexical"
    SEMANTIC = "semantic"


class SemanticStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"  # a size limit was reached; see the warnings
    UNAVAILABLE = "unavailable"  # retrieval was not performed


class SemanticWarning(DomainModel):
    code: Annotated[str, Field(pattern=r"^SEM-\d{3}$")]
    message: NonEmptyStr
    related_ids: list[str] = Field(default_factory=list)


class SemanticEvidenceCandidate(Evidence):
    """A verbatim CV passage with everything that pointed to it."""

    evidence_id: NonEmptyStr
    state: EvidenceState
    sources: Annotated[list[RetrievalSource], Field(min_length=1)]
    similarity: Annotated[float, Field(ge=-1.0, le=1.0)] | None = None  # raw cosine
    semantic_rank: Rank | None = None  # None: not among the retrieved passages
    lexical_score: UnitInterval | None = None  # raw TF-IDF cosine
    lexical_rank: Rank | None = None
    record_id: str | None = None  # employment, project, education or certification record
    block_id: str | None = None  # block of the parsed document
    cautions: list[str] = Field(default_factory=list)
    # The same text elsewhere in the CV. Repetition is not further evidence.
    repeated_at: list[TextSpan] = Field(default_factory=list)


class ExperimentalDecision(DomainModel):
    """Internal diagnostic. Never replaces the deterministic status and never enters a score."""

    for_scoring: Literal[False] = False
    status: MatchStatus
    changed: bool
    explanation: NonEmptyStr
    rule_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class RequirementEvidence(DomainModel):
    requirement_id: NonEmptyStr
    requirement_text: NonEmptyStr  # the job description's own words; also the search query
    priority: str | None = None
    deterministic_status: MatchStatus
    deterministic_rule_ids: list[str] = Field(default_factory=list)
    candidates: list[SemanticEvidenceCandidate] = Field(default_factory=list)
    contradictory_evidence_ids: list[str] = Field(default_factory=list)
    uncertainty: list[str] = Field(default_factory=list)
    retrieval_skipped: str | None = None  # why no search was made for this requirement
    experimental: ExperimentalDecision | None = None
    explanation: NonEmptyStr


class ModelMetadata(DomainModel):
    model_id: NonEmptyStr
    revision: NonEmptyStr
    embedding_dimension: Count
    max_tokens: Count  # including special tokens
    device: NonEmptyStr
    cpu_threads: Count


class RetrievalMetadata(DomainModel):
    config_version: NonEmptyStr
    calibrated: Literal[False] = False
    top_k: Count
    lexical: bool
    evidence_units: Count = 0
    texts_encoded: Count = 0  # after removing repeated texts


class ProcessingMetadata(DomainModel):
    model_loaded_by_this_request: bool = False
    stage_ms: dict[str, Milliseconds] = Field(default_factory=dict)


class SemanticAnalysis(DomainModel):
    mode: MatchingMode
    status: SemanticStatus
    reason: str | None = None  # why it is unavailable
    experimental: Literal[True] = True
    model: ModelMetadata | None = None  # None when no model was used
    retrieval: RetrievalMetadata
    processing: ProcessingMetadata
    requirements: list[RequirementEvidence] = Field(default_factory=list)
    experimental_groups: list[LogicalGroupMatch] = Field(default_factory=list)
    warnings: list[SemanticWarning] = Field(default_factory=list)
    note: str = (
        "Candidates are passages worth reading, not proof. Similarity is a raw cosine: not a "
        "probability, a percentage or a score. Semantic retrieval is experimental and has not "
        "been validated by human review."
    )


class HybridMatchReport(CandidateJobMatchReport):
    """The unchanged deterministic report, plus ``semantic``."""

    semantic: SemanticAnalysis


def scoring_report(report: CandidateJobMatchReport) -> CandidateJobMatchReport:
    """The only view of a report that a score may use: the rule decisions, nothing semantic.

    Contract: docs/PHASE5_FINAL_REPORT.md. Candidates, similarities and experimental statuses
    are not in the result, whatever the mode was.
    """
    return CandidateJobMatchReport(
        **{name: getattr(report, name) for name in CandidateJobMatchReport.model_fields}
    )
