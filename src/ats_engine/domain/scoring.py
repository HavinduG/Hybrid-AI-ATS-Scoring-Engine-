"""Score schemas.

Invariants enforced here (so no implementation can bypass them):

* A score value exists **only** when ``status`` is ``computed`` or ``incomplete``; otherwise it
  is ``None``. Every status but ``computed`` explains in ``missing_information`` what is open.
  No arbitrary fallback numbers.
* A score with unresolved criteria cannot have the status ``computed``.
* A computed score equals the sum of its computed components' weighted points.
* Every deduction carries a rule id, a human-readable reason and evidence.

A score is the result of this project's own formula (docs/SCORING_MATHEMATICS.md). It is not a
probability, and nothing in it predicts an interview, a hiring decision or a commercial ATS.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr, Score100, UnitInterval
from ats_engine.domain.evidence import Evidence, TextSpan

SCORE_SUM_TOLERANCE = 0.05


class ScoreType(StrEnum):
    ATS_COMPATIBILITY = "ats_compatibility"
    JOB_MATCH = "job_match"


class ScoreStatus(StrEnum):
    """Availability of a score or of one category."""

    COMPUTED = "computed"  # complete: every applicable criterion was evaluated
    INCOMPLETE = "incomplete"  # a value, but some applicable criteria are unresolved
    INSUFFICIENT_INFORMATION = "insufficient_information"  # too little was evaluated: no value
    UNAVAILABLE = "unavailable"  # there is nothing to calculate with, e.g. an unreadable file
    NOT_APPLICABLE = "not_applicable"  # e.g. job match requested without a JD


WITH_VALUE: frozenset[ScoreStatus] = frozenset({ScoreStatus.COMPUTED, ScoreStatus.INCOMPLETE})


class CalibrationStatus(StrEnum):
    UNCALIBRATED = "uncalibrated"  # expert-chosen defaults, not yet fitted to labelled data
    CALIBRATED = "calibrated"


class CalibrationMetadata(DomainModel):
    """What stands behind the numbers of a configuration. Part of every score."""

    status: CalibrationStatus
    evaluation_dataset_version: str | None = None
    human_reviewed: bool
    intended_use: NonEmptyStr
    limitations: Annotated[list[str], Field(min_length=1)]

    @model_validator(mode="after")
    def _check(self) -> CalibrationMetadata:
        if self.status is CalibrationStatus.CALIBRATED and not (
            self.evaluation_dataset_version and self.human_reviewed
        ):
            raise ValueError("a calibrated configuration needs a human-reviewed dataset")
        return self


class CompatibilityScoreCategory(StrEnum):
    TEXT_ACCESSIBILITY = "text_accessibility"
    LAYOUT_READING_ORDER = "layout_reading_order"
    DOCUMENT_INTEGRITY = "document_integrity"
    SECTION_STRUCTURE = "section_structure"
    INFORMATION_ACCESSIBILITY = "information_accessibility"


class JobScoreCategory(StrEnum):
    SKILLS = "skills"
    EXPERIENCE = "experience"
    EDUCATION = "education"
    CERTIFICATIONS = "certifications"
    OTHER_REQUIREMENTS = "other_requirements"


class CriterionState(StrEnum):
    EVALUATED = "evaluated"
    UNKNOWN = "unknown"  # applies, but could not be decided
    NOT_EVALUATED = "not_evaluated"  # applies, but the check did not run
    UNSUPPORTED = "unsupported"  # applies, but this engine cannot check it
    NOT_APPLICABLE = "not_applicable"
    DISABLED = "disabled"  # diagnostic only, switched off by the configuration


UNRESOLVED: frozenset[CriterionState] = frozenset(
    {CriterionState.UNKNOWN, CriterionState.NOT_EVALUATED, CriterionState.UNSUPPORTED}
)
Finite = Annotated[float, Field(allow_inf_nan=False)]
Weight = Annotated[float, Field(ge=0.0, le=1_000_000.0, allow_inf_nan=False)]
Credit = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]


class EvidenceReference(DomainModel):
    """Where the evidence is. The text of the CV is left out on purpose."""

    source_id: NonEmptyStr  # rule or requirement
    page_number: Annotated[int, Field(ge=1)] | None = None
    block_id: str | None = None
    record_id: str | None = None
    span: TextSpan | None = None


class MergeKind(StrEnum):
    """Why a statement of the job description got no weight of its own."""

    EXACT_DUPLICATE = "exact_duplicate"
    ALIAS_DUPLICATE = "alias_duplicate"  # the same thing in other words
    EXTRACTION_ARTIFACT = "extraction_artifact"  # one statement, extracted as two requirements
    SUBSUMED = "subsumed"  # another requirement asks for at least this


class MergedRequirement(DomainModel):
    unit_id: NonEmptyStr
    requirement_ids: list[str]
    priority: NonEmptyStr
    kind: MergeKind


class JobCriterionDetail(DomainModel):
    """What a criterion of the job match score is about, next to its credit."""

    requirement_ids: list[str]
    identity: NonEmptyStr  # normalised; equal for equal requirements
    priority: NonEmptyStr
    match_status: NonEmptyStr  # unchanged decision of the matching engine
    satisfied: bool | None  # under the scoring policy; None: open
    relation: str | None = None  # of a logical group
    min_count: int | None = None
    member_statuses: dict[str, str] = Field(default_factory=dict)  # of the matching engine
    member_credits: dict[str, Credit | None] = Field(default_factory=dict)  # progress; no points
    required_months: Annotated[int, Field(ge=0)] | None = None
    evidenced_months: Annotated[int, Field(ge=0)] | None = None
    conditional: bool = False
    merged: list[MergedRequirement] = Field(default_factory=list)


class ScoreCriterion(DomainModel):
    """One thing that counts once. The input of every score."""

    criterion_id: NonEmptyStr
    # What the criterion is about. Two criteria with one identity are the same thing under two
    # names, and the calculation refuses them. Default: ``criterion_id``.
    identity: NonEmptyStr | None = None
    category: NonEmptyStr
    state: CriterionState
    weight: Weight = 1.0  # relative to the other criteria of the category
    credit: Credit | None = None  # only if evaluated
    min_credit: Credit = 0.0
    max_credit: Credit = 1.0
    reason: NonEmptyStr
    root_cause_id: str | None = None
    evidence: list[EvidenceReference] = Field(default_factory=list)
    rule_ids: list[str] = Field(default_factory=list)  # the checks behind the state
    requires: list[str] = Field(default_factory=list)  # what would decide an open criterion
    # How often the problem was seen. Information only: it changes no weight and no credit.
    occurrences: Annotated[int, Field(ge=0)] = 0
    recommendation: str | None = None
    job: JobCriterionDetail | None = None  # job match only

    @model_validator(mode="after")
    def _check(self) -> ScoreCriterion:
        if (self.state is CriterionState.EVALUATED) != (self.credit is not None):
            raise ValueError("a criterion has a credit if, and only if, it was evaluated")
        if self.min_credit > self.max_credit:
            raise ValueError("min_credit is above max_credit")
        if self.credit is not None and not self.min_credit <= self.credit <= self.max_credit:
            raise ValueError("credit is outside of its possible range")
        return self


class CriterionContribution(DomainModel):
    """A criterion and what it did to the score."""

    criterion: ScoreCriterion
    applied_weight: UnitInterval  # share of all applicable weight; 0 if it does not apply
    points: Score100  # part of the score value; 0 if it was not evaluated


class ScoreCoverage(DomainModel):
    """How much of the applicable weight was evaluated. Not a measure of accuracy."""

    total_weight: Annotated[Finite, Field(ge=0.0)]  # applicable; before other weights take over
    evaluated_weight: Annotated[Finite, Field(ge=0.0)]
    unresolved_weight: Annotated[Finite, Field(ge=0.0)] = 0.0
    excluded_weight: Annotated[Finite, Field(ge=0.0)] = 0.0  # of categories that do not apply
    ratio: UnitInterval | None  # None if nothing applies
    states: dict[CriterionState, Annotated[int, Field(ge=0)]]
    # Categories whose requirements could not be extracted reliably: not counted as absent.
    uncertain_categories: list[str] = Field(default_factory=list)
    # Things that matter but have no criterion, such as checks that this engine cannot do.
    gaps: list[str] = Field(default_factory=list)

    @property
    def complete(self) -> bool:
        open_criteria = any(self.states.get(s, 0) for s in UNRESOLVED)
        return not (open_criteria or self.uncertain_categories or self.gaps)


class ScoreBounds(DomainModel):
    """Lowest and highest score if the unresolved criteria had been decided.

    Only for criteria that are known. Not a confidence interval and not a probability.
    """

    lower: Score100
    upper: Score100
    note: str = (
        "Possible effect of the unresolved criteria under this scoring policy. Not a confidence "
        "interval, and blind to errors of parsing, extraction and matching."
    )

    @model_validator(mode="after")
    def _check(self) -> ScoreBounds:
        if self.lower > self.upper:
            raise ValueError("the lower bound is above the upper bound")
        return self


class ScoringWarning(DomainModel):
    code: Annotated[str, Field(pattern=r"^SCO-\d{3}$")]
    message: NonEmptyStr
    related_ids: list[str] = Field(default_factory=list)


class Prerequisite(DomainModel):
    """A condition for any number. Meeting it earns no credit."""

    prerequisite_id: NonEmptyStr
    met: bool
    reason: NonEmptyStr


class ExcludedFinding(DomainModel):
    """A finding that did not influence the calculation, and why."""

    root_cause_id: NonEmptyStr
    category: NonEmptyStr
    rule_ids: list[str]
    reason: NonEmptyStr
    evidence: list[EvidenceReference] = Field(default_factory=list)


class RecommendationBasis(StrEnum):
    """Why a recommendation is listed, most important first."""

    PREREQUISITE = "prerequisite"  # no number is possible because of this
    DEMONSTRATED_FAILURE = "demonstrated_failure"
    UNRESOLVED = "unresolved"
    NOT_SCORED = "not_scored"


class ScoreRecommendation(DomainModel):
    """Advice from the analysis. It promises no change of the score."""

    root_cause_id: NonEmptyStr
    basis: RecommendationBasis
    impact: NonEmptyStr
    action: NonEmptyStr


class ScoreLimitation(DomainModel):
    """Something that no criterion covers. Neither coverage nor bounds include it."""

    limitation_id: NonEmptyStr
    description: NonEmptyStr
    state: NonEmptyStr
    limits_criteria: list[str] = Field(default_factory=list)  # their pass does not cover it


class MandatoryState(StrEnum):
    CONFIRMED = "confirmed"
    UNSATISFIED = "unsatisfied"
    UNRESOLVED = "unresolved"


class MandatoryRequirement(DomainModel):
    unit_id: NonEmptyStr  # requirement or outermost group
    state: MandatoryState
    match_status: NonEmptyStr
    contradicted: bool = False
    conditional: bool = False  # nobody knows whether the condition holds
    required_months: Annotated[int, Field(ge=0)] | None = None
    evidenced_months: Annotated[int, Field(ge=0)] | None = None  # less than required: shortfall
    reason: str | None = None
    open_requirements: list[str] = Field(default_factory=list)  # ids that are not confirmed
    requirement_texts: list[str] = Field(default_factory=list)  # of those, from the job description
    evidence: list[EvidenceReference] = Field(default_factory=list)


class MandatorySummary(DomainModel):
    """Shown next to a job match score, so that a high value cannot hide an unmet requirement."""

    requirements: list[MandatoryRequirement] = Field(default_factory=list)
    note: str = "Information for a reader. It is no cap, no gate and no hiring decision."

    def ids(self, state: MandatoryState) -> list[str]:
        return [r.unit_id for r in self.requirements if r.state is state]


class Deduction(DomainModel):
    rule_id: NonEmptyStr  # stable id defined in the scoring config
    component: NonEmptyStr
    points: Annotated[float, Field(gt=0.0, le=100.0)]
    reason: NonEmptyStr
    evidence: Annotated[list[Evidence], Field(min_length=1)]


class ScoreComponent(DomainModel):
    name: NonEmptyStr
    status: ScoreStatus
    weight: UnitInterval  # effective weight after any re-normalisation
    raw_value: UnitInterval | None = None  # component quality in [0, 1]
    weighted_points: Annotated[float, Field(ge=0.0, le=100.0)] | None = None
    explanation: NonEmptyStr
    configured_weight: UnitInterval | None = None  # before any re-normalisation
    coverage: UnitInterval | None = None  # None if nothing applies
    bounds: ScoreBounds | None = None

    @model_validator(mode="after")
    def _check(self) -> ScoreComponent:
        computed = self.status in WITH_VALUE
        if computed != (self.raw_value is not None) or computed != (
            self.weighted_points is not None
        ):
            raise ValueError("raw_value/weighted_points must be set iff component is computed")
        if self.raw_value is not None and self.weighted_points is not None:
            expected = self.raw_value * self.weight * 100.0
            if abs(expected - self.weighted_points) > SCORE_SUM_TOLERANCE:
                raise ValueError("weighted_points must equal raw_value * weight * 100")
        return self


class ScoreResult(DomainModel):
    score_type: ScoreType
    status: ScoreStatus
    value: Score100 | None = None
    components: list[ScoreComponent] = Field(default_factory=list)
    deductions: list[Deduction] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    algorithm_version: NonEmptyStr
    config_version: NonEmptyStr
    # Filled by every policy from version 2.0.0.
    rounded_value: Score100 | None = None  # for display; ``value`` is never rounded
    coverage: ScoreCoverage | None = None
    bounds: ScoreBounds | None = None
    contributions: list[CriterionContribution] = Field(default_factory=list)
    mandatory: MandatorySummary | None = None  # job match only
    prerequisites: list[Prerequisite] = Field(default_factory=list)
    excluded_findings: list[ExcludedFinding] = Field(default_factory=list)
    recommendations: list[ScoreRecommendation] = Field(default_factory=list)
    limitations: list[ScoreLimitation] = Field(default_factory=list)
    warnings: list[ScoringWarning] = Field(default_factory=list)
    calibration: CalibrationMetadata | None = None

    @model_validator(mode="after")
    def _check(self) -> ScoreResult:
        if self.coverage and self.status is ScoreStatus.COMPUTED and not self.coverage.complete:
            raise ValueError("a score with unresolved criteria is incomplete")
        if self.mandatory and self.score_type is not ScoreType.JOB_MATCH:
            raise ValueError("only a job match has mandatory requirements")
        if self.value is not None and not all(p.met for p in self.prerequisites):
            raise ValueError("no value without every prerequisite")
        if self.rounded_value is not None and self.value is None:
            raise ValueError("a rounded value needs a value")
        if self.status in WITH_VALUE:
            if self.value is None:
                raise ValueError("a computed score requires a value")
            computed = [c for c in self.components if c.status in WITH_VALUE]
            if not computed:
                raise ValueError("a computed score requires at least one computed component")
            total = sum(c.weighted_points or 0.0 for c in computed)
            if abs(total - self.value) > SCORE_SUM_TOLERANCE:
                raise ValueError("score value must equal the sum of component weighted points")
        elif self.value is not None:
            raise ValueError(f"a score with status {self.status.value} must not have a value")
        if self.status is not ScoreStatus.COMPUTED and not self.missing_information:
            raise ValueError("a non-computed score must state the missing information")
        return self

    @classmethod
    def not_applicable(
        cls, score_type: ScoreType, reason: str, *, algorithm_version: str, config_version: str
    ) -> ScoreResult:
        return cls(
            score_type=score_type,
            status=ScoreStatus.NOT_APPLICABLE,
            missing_information=[reason],
            algorithm_version=algorithm_version,
            config_version=config_version,
        )
