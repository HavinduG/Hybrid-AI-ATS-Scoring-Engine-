"""Candidate-to-job requirement matching results (Phase 4).

Every decision is a categorical status with verbatim evidence and a deterministic
explanation. There are no percentages, weights, scores, rankings or hiring decisions
here: those are out of scope for matching. ``MatchSignals`` is kept for later phases
and is never filled in Phase 4 (no semantic model is used).
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr, UnitInterval
from ats_engine.domain.cv import MentionQualifier
from ats_engine.domain.eligibility import EvidenceEligibility, EvidenceEligibilityReport
from ats_engine.domain.evidence import Evidence, EvidenceOrigin

NonNegInt = Annotated[int, Field(ge=0)]


class MatchStatus(StrEnum):
    CONFIRMED = "confirmed"  # direct CV evidence satisfies the requirement
    PARTIAL = "partial"  # some but incomplete or weaker evidence (fewer years, claim only)
    RELATED = "related"  # evidence of a related skill/credential: never an equivalent
    NOT_EVIDENCED = "not_evidenced"  # the analysable CV contains no supporting evidence
    CONTRADICTION = "contradiction"  # the CV asserts and denies the same thing in scope
    INSUFFICIENT_INFORMATION = "insufficient_information"  # cannot decide (unreadable CV …)
    AMBIGUOUS = "ambiguous"  # evidence or requirement admits more than one reading
    NOT_APPLICABLE = "not_applicable"  # e.g. "no prior experience required"


SUPPORTING_STATUSES: frozenset[MatchStatus] = frozenset(
    {MatchStatus.CONFIRMED, MatchStatus.PARTIAL, MatchStatus.RELATED}
)


class MatchMethod(StrEnum):
    EXACT = "exact"  # canonical skill name
    ALIAS = "alias"  # explicit taxonomy alias
    FUZZY = "fuzzy"  # controlled fuzzy match made during extraction
    ACTIVITY_PATTERN = "activity_pattern"  # soft skill shown by a described activity
    RELATED_SKILL = "related_skill"  # taxonomy relation (related / parent / child)
    NORMALIZED_TEXT = "normalized_text"  # certification / language name comparison
    QUALIFICATION_MAPPING = "qualification_mapping"  # versioned qualification table
    OCCUPATION_MAPPING = "occupation_mapping"  # versioned occupation table
    DURATION_RULE = "duration_rule"  # dated periods compared with a minimum
    LOGICAL_GROUP = "logical_group"
    RULE = "rule"  # other documented rule
    # Reserved for later phases; never produced in Phase 4.
    SEMANTIC = "semantic"
    CROSS_ENCODER_VERIFIED = "cross_encoder_verified"


class MatchSignals(DomainModel):
    """Raw model/heuristic outputs, kept separate from the final decision.

    ``semantic_similarity`` is a cosine similarity in [-1, 1]; it is an input to
    calibrated thresholds and is never reported as an accuracy or a percentage.
    Unused in Phase 4.
    """

    lexical_score: UnitInterval | None = None
    semantic_similarity: Annotated[float, Field(ge=-1.0, le=1.0)] | None = None
    cross_encoder_logit: float | None = None
    calibrated_probability: UnitInterval | None = None


class EvidenceReading(StrEnum):
    """What the sentence of a piece of evidence says the candidate did (policy 1.3.0 and later)."""

    OWN_PRACTICE = "own_practice"  # the candidate did something with it ("built", "I use")
    OWN_STATEMENT = "own_statement"  # the candidate claims it without describing use
    LISTED = "listed"  # an entry of a list
    ASSISTED = "assisted"  # helped with or contributed to someone else's activity
    LEARNING = "learning"  # being learned, explored or self-taught
    TRAINING = "training"  # a course, tutorial or training was completed
    PLANNED = "planned"  # only an intention
    PASSIVE_EXPOSURE = "passive_exposure"  # received, watched, reviewed others' output
    ENVIRONMENT = "environment"  # named only as the setting of the work
    OTHERS_WORK = "others_work"  # belongs to a team, vendor, client or colleague
    DENIED = "denied"  # an indirect denial ("stops short of", "rather than")


class MatchEvidence(Evidence):
    """A verbatim span with its matching provenance."""

    record_id: str | None = None  # CV record (employment, education, cert …)
    context: str | None = None  # SkillContext value for skill evidence
    qualifier: MentionQualifier | None = None  # what the statement is limited to
    context_cue: str | None = None
    rule_id: str | None = None
    component: str | None = None
    # True/False after span validation against the source text; None when the source
    # text was not available to check.
    valid: bool | None = None
    # Matching policy 1.2.0 and later: may this text count, and what does it show. None before.
    eligibility: EvidenceEligibility | None = None
    # Matching policy 1.3.0 and later: how the sentence was read, and the words that decided it.
    reading: EvidenceReading | None = None
    reading_cue: str | None = None


class MatchingWarning(DomainModel):
    code: Annotated[str, Field(pattern=r"^MAT-\d{3}$")]
    message: NonEmptyStr
    component: NonEmptyStr
    related_ids: list[str] = Field(default_factory=list)


# ----------------------------------------------------------------------------- details


class SkillMatch(DomainModel):
    required_skill_id: NonEmptyStr
    cv_skill_id: str | None = None  # the same id when matched directly
    cv_evidence_status: str | None = None  # SkillEvidenceStatus value
    contexts: list[str] = Field(default_factory=list)  # SkillContext values seen
    related_skill_ids: list[str] = Field(default_factory=list)
    relation: str | None = None  # related | parent | child (taxonomy relation)
    claim_only: bool = False  # soft skill stated but not demonstrated
    occurrence_count: NonNegInt = 0  # repetitions are counted once for the decision


class ExperienceInterval(DomainModel):
    """One counted or possible period. Year-only dates give an earliest and a latest month."""

    source: NonEmptyStr  # dated_role | dated_project | dated_statement | continuous_role | ...
    experience_type: NonEmptyStr  # employment | freelance | internship | academic_project | ...
    record_id: str | None = None
    title: str | None = None
    start_earliest: NonEmptyStr  # YYYY-MM
    start_latest: NonEmptyStr
    end_earliest: NonEmptyStr
    end_latest: NonEmptyStr
    months_min: NonNegInt  # 0 when the period is possible but not documented
    months_max: NonNegInt
    evidence: MatchEvidence | None = None


class ExperienceTotal(DomainModel):
    """Calendar time of one type of experience, overlaps counted once."""

    experience_type: NonEmptyStr
    months_min: NonNegInt
    months_max: NonNegInt
    overlap_months: NonNegInt = 0  # what a simple sum of the periods would count twice
    intervals: list[ExperienceInterval] = Field(default_factory=list)
    undated_records: dict[str, str] = Field(default_factory=dict)  # record id -> reason
    excluded_records: dict[str, str] = Field(default_factory=dict)


class ExperienceAnalysis(DomainModel):
    """How the length of experience was worked out (matching policy 1.4.0 and later)."""

    experience_kinds: list[str] = Field(default_factory=list)  # types that may count
    required_months_min: NonNegInt | None = None
    required_months_max: NonNegInt | None = None
    documented_months_min: NonNegInt = 0
    documented_months_max: NonNegInt = 0  # above the minimum only for year-only dates
    # With every period that is possible but not documented. None: the CV sets no upper bound.
    possible_months_max: NonNegInt | None = None
    # Documented minus required minimum, for the lower and the upper bound.
    difference_months_min: int | None = None
    difference_months_max: int | None = None
    precision: NonEmptyStr = "unknown"  # month | approximate | unknown
    skill_evidence: str | None = None  # the strongest kind of evidence for the length of use
    role_relations: dict[str, str] = Field(default_factory=dict)  # record id -> relation
    counted_intervals: list[ExperienceInterval] = Field(default_factory=list)
    possible_intervals: list[ExperienceInterval] = Field(default_factory=list)
    overlap_months: NonNegInt = 0
    excluded_records: dict[str, str] = Field(default_factory=dict)
    stated_months: NonNegInt | None = None  # a length the candidate states
    stated_evidence: MatchEvidence | None = None
    discrepancy: str | None = None  # a stated length that the dated records do not reach


class ExperienceMatch(DomainModel):
    experience_type: NonEmptyStr  # general | skill_specific | role_specific | internship …
    required_min_years: float | None = None
    required_max_years: float | None = None
    max_is_explicit_cap: bool = False
    candidate_months_min: NonNegInt | None = None
    candidate_months_estimate: NonNegInt | None = None
    candidate_months_max: NonNegInt | None = None
    basis: str | None = None  # how the candidate figure was obtained
    counted_record_ids: list[str] = Field(default_factory=list)
    excluded_records: dict[str, str] = Field(default_factory=dict)  # record id -> reason
    skill_duration_source: str | None = None  # explicit | role_associated | none
    required_role: str | None = None
    occupation_family: str | None = None
    required_seniority: str | None = None
    candidate_seniority: str | None = None
    analysis: ExperienceAnalysis | None = None  # matching policy 1.4.0 and later


class EducationMatch(DomainModel):
    required_text: NonEmptyStr
    required_level: str | None = None
    required_fields: list[str] = Field(default_factory=list)
    related_field_accepted: bool = False
    candidate_record_id: str | None = None
    candidate_level: str | None = None
    candidate_field: str | None = None
    completion: str | None = None
    level_met: bool | None = None
    field_met: bool | None = None


class CertificationMatch(DomainModel):
    required_text: NonEmptyStr
    candidate_record_id: str | None = None
    candidate_name: str | None = None
    candidate_status: str | None = None
    verified: bool = False  # never verified externally
    note: str = "Self-reported in the CV; not verified with the issuer."


class LanguageMatch(DomainModel):
    required_language: NonEmptyStr
    required_proficiency: str | None = None
    candidate_record_id: str | None = None
    candidate_proficiency_text: str | None = None
    proficiency_met: bool | None = None  # None when no proficiency was stated


class RequirementMatch(DomainModel):
    requirement_id: NonEmptyStr
    status: MatchStatus
    method: MatchMethod | None = None
    cv_evidence: list[MatchEvidence] = Field(default_factory=list)  # supporting only
    # Non-supporting CV evidence: negations, third-party use, related-skill context …
    observations: list[MatchEvidence] = Field(default_factory=list)
    jd_evidence: list[MatchEvidence] = Field(default_factory=list)
    signals: MatchSignals = Field(default_factory=MatchSignals)
    explanation: NonEmptyStr
    # Phase 4 fields (defaults keep the Phase 1 contract valid).
    category: str | None = None  # RequirementCategory value
    priority: str | None = None  # RequirementPriority value, preserved verbatim
    priority_basis: str | None = None
    requirement_text: str | None = None
    canonical_skill_id: str | None = None
    group_ids: list[str] = Field(default_factory=list)
    component: str | None = None
    rule_ids: list[str] = Field(default_factory=list)
    uncertainty: list[str] = Field(default_factory=list)
    recommendation: str | None = None  # truthful clarification only
    skill: SkillMatch | None = None
    experience: ExperienceMatch | None = None
    education: EducationMatch | None = None
    certification: CertificationMatch | None = None
    language: LanguageMatch | None = None

    @model_validator(mode="after")
    def _evidence_rules(self) -> RequirementMatch:
        if self.status in SUPPORTING_STATUSES:
            if not self.cv_evidence:
                raise ValueError(f"a {self.status.value} match requires CV evidence")
            if self.method is None:
                raise ValueError(f"a {self.status.value} match requires a match method")
        if any(e.origin is not EvidenceOrigin.CV for e in (*self.cv_evidence, *self.observations)):
            raise ValueError("cv_evidence must originate from the CV")
        if any(e.origin is not EvidenceOrigin.JOB_DESCRIPTION for e in self.jd_evidence):
            raise ValueError("jd_evidence must originate from the job description")
        if self.status is MatchStatus.NOT_EVIDENCED and self.cv_evidence:
            raise ValueError("a not_evidenced requirement cannot carry supporting evidence")
        if self.status is MatchStatus.CONTRADICTION and not (
            self.cv_evidence and self.observations
        ):
            raise ValueError("a contradiction needs both asserting and denying evidence")
        return self


class LogicalGroupMatch(DomainModel):
    group_id: NonEmptyStr
    relation: NonEmptyStr  # GroupRelation value
    min_count: Annotated[int, Field(ge=1)] | None = None
    member_ids: list[str]  # requirement ids or nested group ids
    member_statuses: dict[str, MatchStatus]
    distinct_satisfied: NonNegInt  # confirmed members, duplicates counted once
    status: MatchStatus
    priority: str | None = None
    explanation: NonEmptyStr
    warnings: list[str] = Field(default_factory=list)


class ContradictoryEvidence(DomainModel):
    contradiction_id: NonEmptyStr  # "con-001"
    subject: NonEmptyStr  # skill id or record id
    kind: NonEmptyStr  # skill | education | certification
    asserting: Annotated[list[MatchEvidence], Field(min_length=1)]
    denying: Annotated[list[MatchEvidence], Field(min_length=1)]
    explanation: NonEmptyStr


class KeywordStuffingFlag(DomainModel):
    """A pattern worth a human look. It never changes a decision or deducts anything."""

    flag_id: NonEmptyStr
    kind: NonEmptyStr  # repeated_skill | long_keyword_list | skill_in_unrelated_context
    skill_ids: list[str] = Field(default_factory=list)
    count: NonNegInt
    evidence: list[MatchEvidence] = Field(default_factory=list)
    explanation: NonEmptyStr


class ComponentDescriptor(DomainModel):
    name: NonEmptyStr
    version: NonEmptyStr
    config_version: NonEmptyStr


class MatchingMetadata(DomainModel):
    engine_version: NonEmptyStr
    matching_config_version: NonEmptyStr
    matching_config_calibrated: bool = False
    taxonomy_version: NonEmptyStr
    extraction_config_version: str | None = None
    components: list[ComponentDescriptor] = Field(default_factory=list)
    reference_date: date
    cv_extraction_status: NonEmptyStr
    cv_is_complete: bool
    cv_text_basis: str | None = None
    job_extraction_status: NonEmptyStr
    evidence_validation: NonEmptyStr  # checked | not_checked
    duration_ms: Annotated[float, Field(ge=0)] | None = None  # excluded from determinism
    component_timings_ms: dict[str, float] = Field(default_factory=dict)
    note: str = (
        "Statuses come from documented, versioned rules. They are not probabilities, "
        "are not calibrated, and are not a measure of accuracy."
    )


class MatchingSummary(DomainModel):
    requirement_count: NonNegInt
    by_status: dict[str, int]
    by_priority: dict[str, dict[str, int]]  # priority -> status -> count
    by_category: dict[str, dict[str, int]]
    required_not_evidenced: list[str] = Field(default_factory=list)
    required_unresolved: list[str] = Field(default_factory=list)  # insufficient / ambiguous
    group_count: NonNegInt = 0
    groups_by_status: dict[str, int] = Field(default_factory=dict)
    contradiction_count: NonNegInt = 0
    stuffing_flag_count: NonNegInt = 0
    note: str = (
        "Counts only. No score, percentage, ranking, weighting or hiring decision is "
        "produced, and a missing requirement never rejects a candidate."
    )


class MatchRecommendation(DomainModel):
    recommendation_id: NonEmptyStr
    requirement_ids: Annotated[list[str], Field(min_length=1)]
    message: NonEmptyStr  # always conditional on the statement being true


MATCHING_DISCLAIMER = (
    "This report lists evidence found in the CV for each job requirement. It is not a "
    "score, a ranking or a hiring recommendation. Extracted qualifications and "
    "certifications are self-reported and have not been verified."
)


class CandidateJobMatchReport(DomainModel):
    schema_version: NonEmptyStr = "1.0.0"
    metadata: MatchingMetadata
    summary: MatchingSummary
    requirement_matches: list[RequirementMatch] = Field(default_factory=list)
    group_matches: list[LogicalGroupMatch] = Field(default_factory=list)
    contradictions: list[ContradictoryEvidence] = Field(default_factory=list)
    stuffing_flags: list[KeywordStuffingFlag] = Field(default_factory=list)
    recommendations: list[MatchRecommendation] = Field(default_factory=list)
    warnings: list[MatchingWarning] = Field(default_factory=list)
    disclaimer: str = MATCHING_DISCLAIMER
    # Matching policy 1.2.0 and later: the text that was not counted, and why. None before.
    evidence_eligibility: EvidenceEligibilityReport | None = None
    # Matching policy 1.4.0 and later: calendar time per type of experience. Empty before.
    experience_totals: list[ExperienceTotal] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> CandidateJobMatchReport:
        ids = [m.requirement_id for m in self.requirement_matches]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate requirement matches")
        known = set(ids) | {g.group_id for g in self.group_matches}
        for group in self.group_matches:
            if not set(group.member_ids) <= known:
                raise ValueError("group match references an unknown member")
        return self
