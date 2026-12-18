"""Structured results of the document compatibility analysis (Phase 6).

Compatibility means: can software read this document? It says nothing about the candidate,
needs no job description and contains no score. Outcomes and severities are provisional
engineering policies of this project, not an industry standard.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, MediaType, NonEmptyStr
from ats_engine.domain.document import BoundingBox
from ats_engine.domain.evidence import TextSpan

Count = Annotated[int, Field(ge=0)]


class RuleOutcome(StrEnum):
    PASS = "pass"  # noqa: S105 - the evidence supports compatibility for this property
    WARNING = "warning"  # a supported risk; an actual failure is not established
    FAIL = "fail"  # a concrete processing problem is established
    UNKNOWN = "unknown"  # the evidence does not decide it; never counts as a pass
    NOT_APPLICABLE = "not_applicable"
    NOT_EVALUATED = "not_evaluated"  # the needed capability or input is not available


PROBLEMS = frozenset({RuleOutcome.WARNING, RuleOutcome.FAIL})


class CompatibilitySeverity(StrEnum):
    INFORMATIONAL = "informational"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CompatibilityCategory(StrEnum):
    FILE = "file"
    TEXT = "text"
    OCR = "ocr"
    LAYOUT = "layout"
    READING_ORDER = "reading_order"
    TABLES = "tables"
    HEADER_FOOTER = "header_footer"
    GRAPHICS = "graphics"
    TYPOGRAPHY = "typography"
    HIDDEN_TEXT = "hidden_text"
    INTEGRITY = "integrity"
    STRUCTURE = "structure"
    CONTACT = "contact"
    DATES = "dates"


class FindingBasis(StrEnum):
    OBSERVED = "observed"  # read directly from the file or from the extraction
    INFERRED = "inferred"  # a heuristic conclusion from observations


class Requirement(StrEnum):
    """What a check needs beyond the parsed document."""

    OCR = "ocr"
    RENDERING = "rendering"
    MANUAL_REVIEW = "manual_review"


class AnalysisStatus(StrEnum):
    COMPLETE = "complete"  # every page was read
    INCOMPLETE = "incomplete"  # some content could not be read
    UNAVAILABLE = "unavailable"  # nothing could be analysed; no compatibility claim


class DocumentState(StrEnum):
    VALID = "valid"
    INVALID = "invalid"  # corrupt, protected, empty or not what it claims to be
    UNSUPPORTED = "unsupported"  # a file type this engine does not read
    NOT_PROCESSED = "not_processed"  # a limit or an engine problem stopped the analysis


class CompatibilityEvidence(DomainModel):
    """A direct observation. ``span`` indexes ``ParsedDocument.normalized_text``."""

    observation: NonEmptyStr  # what was seen; never quotes the document
    snippet: str | None = None  # exactly the text at ``span``
    snippet_withheld: bool = False  # the text holds contact details or the name
    span: TextSpan | None = None
    page_number: Annotated[int, Field(ge=1)] | None = None
    block_id: str | None = None
    table_id: str | None = None
    bbox: BoundingBox | None = None
    source: NonEmptyStr  # e.g. "parser:LAY-060", "probe:render_mode", "extraction"

    @model_validator(mode="after")
    def _check(self) -> CompatibilityEvidence:
        if self.snippet is not None and (self.span is None or self.snippet_withheld):
            raise ValueError("a snippet needs a span and must not be withheld")
        return self


class CompatibilityRuleResult(DomainModel):
    rule_id: Annotated[str, Field(pattern=r"^[A-Z]{3,4}-\d{3}$")]
    rule_version: NonEmptyStr
    name: NonEmptyStr
    category: CompatibilityCategory
    outcome: RuleOutcome
    severity: CompatibilitySeverity
    message: NonEmptyStr
    basis: FindingBasis = FindingBasis.OBSERVED
    evidence: list[CompatibilityEvidence] = Field(default_factory=list)
    evidence_total: Count = 0  # observations before the report limit
    root_cause_id: str | None = None  # only for warnings and failures
    blocked_by: str | None = None  # the root cause that kept an unknown check from deciding
    requires: list[Requirement] = Field(default_factory=list)
    limitations: str = ""

    @model_validator(mode="after")
    def _check(self) -> CompatibilityRuleResult:
        if self.outcome in PROBLEMS and not (self.evidence and self.root_cause_id):
            raise ValueError("a warning or failure needs evidence and a root cause")
        if self.outcome not in PROBLEMS and (
            self.root_cause_id or self.severity is not CompatibilitySeverity.INFORMATIONAL
        ):
            raise ValueError("only warnings and failures have a root cause and a severity")
        return self


class CompatibilityIssue(DomainModel):
    """All warnings and failures with one cause. Count an issue once, not its rules."""

    root_cause_id: NonEmptyStr
    primary_rule_id: NonEmptyStr
    rule_ids: Annotated[list[str], Field(min_length=1)]
    outcome: RuleOutcome  # the worst one
    severity: CompatibilitySeverity  # the highest one
    categories: list[CompatibilityCategory]
    blocked_rule_ids: list[str] = Field(default_factory=list)  # unknown because of this issue


class CompatibilityRecommendation(DomainModel):
    root_cause_id: NonEmptyStr
    rule_ids: list[str]
    severity: CompatibilitySeverity
    finding: NonEmptyStr
    impact: NonEmptyStr
    action: NonEmptyStr


class CompatibilityCategoryReport(DomainModel):
    category: CompatibilityCategory
    outcomes: dict[RuleOutcome, Count]
    highest_severity: CompatibilitySeverity | None = None  # of warnings and failures


class AnalysisCoverage(DomainModel):
    """What was and was not checked. Counts are not a score and not an accuracy."""

    rules_total: Count
    performed: Count  # pass, warning or fail
    outcomes: dict[RuleOutcome, Count]
    requires: dict[Requirement, list[str]]  # open checks, by what would decide them
    disabled_rules: list[str]
    unsupported_checks: list[str]
    note: str = (
        "Checks without a finding do not prove that the document has no problem, and no "
        "commercial applicant tracking system was tested."
    )


class InformationState(StrEnum):
    DETECTED = "detected"
    NOT_DETECTED = "not_detected"  # apparently absent; not proof
    INACCESSIBLE = "inaccessible"  # present, but only outside readable text
    UNCERTAIN = "uncertain"  # content could not be read, or its form was not understood


class TableCharacteristics(DomainModel):
    table_id: NonEmptyStr
    rows: Count
    columns: Count
    nested: bool
    sections: list[str]  # kinds of CV section whose text is in the table


class DocumentCharacteristics(DomainModel):
    """Descriptive only. None of these values is good or bad."""

    page_count: Count | None = None  # None for DOCX: pages exist only after rendering
    word_count: Count = 0
    words_per_page: float | None = None
    section_count: Count = 0
    text_block_count: Count = 0
    column_count: Count | None = None
    image_count: Count = 0
    empty_pages: list[int] = Field(default_factory=list)
    tables: list[TableCharacteristics] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    information: dict[str, InformationState] = Field(default_factory=dict)
    likely_english: bool | None = None


class CompatibilityMetadata(DomainModel):
    analyzer_version: NonEmptyStr
    config_version: NonEmptyStr
    config_calibrated: bool
    parser: str | None = None
    parser_version: str | None = None
    parsing_config_version: str | None = None
    duration_ms: dict[str, float] = Field(default_factory=dict)  # varies between runs


class ATSCompatibilityReport(DomainModel):
    document_id: str | None = None
    media_type: MediaType | None = None
    size_bytes: Count
    document_state: DocumentState
    analysis_status: AnalysisStatus
    characteristics: DocumentCharacteristics | None = None
    rules: list[CompatibilityRuleResult]
    categories: list[CompatibilityCategoryReport]
    issues: list[CompatibilityIssue]
    recommendations: list[CompatibilityRecommendation]
    coverage: AnalysisCoverage
    uncertainty: list[str]
    metadata: CompatibilityMetadata
    contains_score: Literal[False] = False

    def deterministic_view(self) -> dict[str, object]:
        """Everything except durations."""
        return self.model_dump(mode="json", exclude={"metadata": {"duration_ms"}})


class CompatibilityScoringInput(DomainModel):
    """What a later compatibility score may use. Made by ``scoring_input``.

    * Deduct per ``issues`` entry, never per rule: rules of one issue share one cause.
    * ``unknown`` and ``not_evaluated`` are neither credit nor deduction. They belong in
      the coverage statement of the score.
    * ``not_applicable`` rules are left out of every total.
    * No score when ``analysis_status`` is ``unavailable``.
    """

    analysis_status: AnalysisStatus
    document_state: DocumentState
    config_version: NonEmptyStr
    issues: list[CompatibilityIssue]
    findings: list[CompatibilityRuleResult]  # warnings and failures, with evidence
    passed: list[str]
    unknown: list[str]
    not_evaluated: list[str]
    not_applicable: list[str]
    coverage: AnalysisCoverage


def scoring_input(report: ATSCompatibilityReport) -> CompatibilityScoringInput:
    def ids(outcome: RuleOutcome) -> list[str]:
        return [r.rule_id for r in report.rules if r.outcome is outcome]

    return CompatibilityScoringInput(
        analysis_status=report.analysis_status,
        document_state=report.document_state,
        config_version=report.metadata.config_version,
        issues=report.issues,
        findings=[r for r in report.rules if r.outcome in PROBLEMS],
        passed=ids(RuleOutcome.PASS),
        unknown=ids(RuleOutcome.UNKNOWN),
        not_evaluated=ids(RuleOutcome.NOT_EVALUATED),
        not_applicable=ids(RuleOutcome.NOT_APPLICABLE),
        coverage=report.coverage,
    )
