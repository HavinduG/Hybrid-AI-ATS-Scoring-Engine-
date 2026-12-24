"""Job description input and structured requirements (Phase 3).

Job descriptions are untrusted text. Requirements reference the original text by
character offsets and are never weighted or matched in this phase.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr
from ats_engine.domain.evidence import TextSpan
from ats_engine.domain.extraction import (
    ExtractionMetadata,
    ExtractionStatus,
    ExtractionWarning,
    SourceEvidence,
)


class JobDescriptionInput(DomainModel):
    """Raw job description supplied by the caller (untrusted text)."""

    text: Annotated[str, Field(min_length=1)]
    title: str | None = None

    @model_validator(mode="after")
    def _not_blank(self) -> JobDescriptionInput:
        if not self.text.strip():
            raise ValueError("job description text must not be blank")
        return self


class RequirementPriority(StrEnum):
    REQUIRED = "required"
    PREFERRED = "preferred"
    OPTIONAL = "optional"
    NOT_REQUIRED = "not_required"  # the JD says it is not needed; never counts against a CV
    UNSPECIFIED = "unspecified"  # the JD does not say
    AMBIGUOUS = "ambiguous"  # conflicting cues


class JDSectionType(StrEnum):
    TITLE = "title"
    SUMMARY = "summary"  # job summary / about the role
    COMPANY = "company"  # company marketing: never requirements
    RESPONSIBILITIES = "responsibilities"
    REQUIREMENTS = "requirements"  # required / minimum / essential qualifications
    PREFERRED = "preferred"  # preferred / desirable / nice to have
    SKILLS = "skills"  # unlabelled "skills" section (priority from local cues only)
    EMPLOYMENT_DETAILS = "employment_details"  # type, location, salary
    BENEFITS = "benefits"
    APPLICATION = "application"  # how to apply / instructions to applicants
    EQUAL_OPPORTUNITY = "equal_opportunity"
    UNCLASSIFIED = "unclassified"


NON_REQUIREMENT_SECTIONS: frozenset[JDSectionType] = frozenset(
    {
        JDSectionType.COMPANY,
        JDSectionType.BENEFITS,
        JDSectionType.APPLICATION,
        JDSectionType.EQUAL_OPPORTUNITY,
        JDSectionType.EMPLOYMENT_DETAILS,
        JDSectionType.TITLE,
    }
)


class JDSection(DomainModel):
    section_id: NonEmptyStr
    section_type: JDSectionType
    heading: str | None = None
    char_start: Annotated[int, Field(ge=0)]
    char_end: Annotated[int, Field(ge=0)]
    is_requirement_section: bool
    # Priority implied by the heading ("Requirements" -> required, "Nice to have" ->
    # preferred). None when the heading implies none ("What you bring", "Skills").
    default_priority: RequirementPriority | None = None


class RequirementCategory(StrEnum):
    TECHNICAL_SKILL = "technical_skill"
    SOFT_SKILL = "soft_skill"
    WORK_EXPERIENCE = "work_experience"
    EDUCATION = "education"
    CERTIFICATION = "certification"
    LANGUAGE = "language"
    RESPONSIBILITY = "responsibility"
    DOMAIN_KNOWLEDGE = "domain_knowledge"
    OTHER = "other"


class PriorityBasis(StrEnum):
    LOCAL_CUE = "local_cue"  # a cue in the requirement's own clause
    SECTION_HEADING = "section_heading"
    GROUP_INHERITED = "group_inherited"
    DEFAULT = "default"  # no evidence: unspecified


class RequirementPolarity(StrEnum):
    POSITIVE = "positive"
    NEGATED = "negated"  # "no prior experience required", "X is not required"


class ExperienceRequirement(DomainModel):
    min_years: Annotated[float, Field(ge=0, le=60)] | None = None
    max_years: Annotated[float, Field(ge=0, le=60)] | None = None
    experience_type: Annotated[
        str, Field(pattern=r"^(general|skill_specific|role_specific|internship|none_required)$")
    ]
    associated_skill_ids: list[str] = Field(default_factory=list)
    associated_role: str | None = None  # verbatim, e.g. "software development"
    original_text: NonEmptyStr

    @model_validator(mode="after")
    def _check(self) -> ExperienceRequirement:
        if (
            self.min_years is not None
            and self.max_years is not None
            and self.max_years < self.min_years
        ):
            raise ValueError("max_years is below min_years")
        return self


class RequirementQualifiers(DomainModel):
    """How something is asked for. Words are verbatim; nothing is converted to a number."""

    # "Familiarity with X" is not "knowledge of X", and neither is use at work.
    depth: Literal["familiarity", "knowledge", "practical", "professional"] | None = None
    level: str | None = None  # "advanced", "working knowledge"
    validity: str | None = None  # "currently valid"
    completion: str | None = None  # "completed"


class JobRequirement(DomainModel):
    requirement_id: NonEmptyStr  # "req-001"
    category: RequirementCategory
    canonical_skill_id: str | None = None
    canonical_name: str | None = None
    original_text: NonEmptyStr  # verbatim span of the requirement itself
    clause_text: NonEmptyStr  # verbatim clause it was found in
    normalized_text: NonEmptyStr
    priority: RequirementPriority
    priority_basis: PriorityBasis
    priority_cue: str | None = None  # verbatim cue or heading
    polarity: RequirementPolarity = RequirementPolarity.POSITIVE
    experience: ExperienceRequirement | None = None
    qualification: str | None = None  # education requirement (verbatim / normalized level)
    qualification_level: str | None = None
    certification: str | None = None
    language: str | None = None
    condition: str | None = None  # verbatim condition for conditional requirements
    condition_evidence: SourceEvidence | None = None
    # "unresolved": the text does not say whether the condition holds. Only the caller can (the
    # ``applicability`` of the scoring endpoints).
    applicability: Literal["unresolved"] | None = None
    qualifiers: RequirementQualifiers | None = None  # extraction configuration 1.1.0 and later
    group_ids: list[str] = Field(default_factory=list)
    section_id: str | None = None
    is_explicit: bool  # False when only inferred (e.g. a skill inside a responsibility)
    evidence: Annotated[list[SourceEvidence], Field(min_length=1)]
    status: ExtractionStatus = ExtractionStatus.CLEAR
    uncertainty: list[str] = Field(default_factory=list)


class GroupRelation(StrEnum):
    ALL_OF = "all_of"  # AND
    ANY_OF = "any_of"  # OR (min_count = 1 unless stated)
    ALTERNATIVE_QUALIFICATION = "alternative_qualification"  # degree OR equivalent experience
    AMBIGUOUS = "ambiguous"


class RequirementGroup(DomainModel):
    group_id: NonEmptyStr  # "grp-001"
    relation: GroupRelation
    member_ids: Annotated[list[str], Field(min_length=2)]
    min_count: Annotated[int, Field(ge=1)] | None = None
    basis: NonEmptyStr  # rule that formed the group
    priority: RequirementPriority
    condition: str | None = None  # when every member has the same condition
    evidence: Annotated[list[SourceEvidence], Field(min_length=1)]
    status: ExtractionStatus = ExtractionStatus.CLEAR


class JobDescriptionProfile(DomainModel):
    title: str | None = None
    employment_type: str | None = None  # verbatim value of an explicit field
    sections: list[JDSection] = Field(default_factory=list)
    requirements: list[JobRequirement] = Field(default_factory=list)
    groups: list[RequirementGroup] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> JobDescriptionProfile:
        ids = [r.requirement_id for r in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError("requirement_id values must be unique")
        group_ids = [g.group_id for g in self.groups]
        if len(group_ids) != len(set(group_ids)):
            raise ValueError("group_id values must be unique")
        # A member may be another group (nested alternatives); cycles are rejected when
        # the groups are evaluated.
        known = set(ids) | set(group_ids)
        for group in self.groups:
            if not set(group.member_ids) <= known:
                raise ValueError("group references an unknown requirement")
        return self


class UnresolvedStatement(DomainModel):
    span: TextSpan
    snippet: NonEmptyStr
    state: Literal["partially_extracted", "ambiguous", "unsupported", "not_evaluated"]
    reason: NonEmptyStr


class ExtractionCompleteness(DomainModel):
    """How many statements were read. Not a measure of accuracy, readability or score coverage."""

    statements: Annotated[int, Field(ge=0)]  # in parts of the text that can hold requirements
    extracted: Annotated[int, Field(ge=0)]
    partially_extracted: Annotated[int, Field(ge=0)]  # some words are in no requirement
    ambiguous: Annotated[int, Field(ge=0)]  # conflicting priority or logic
    unsupported: Annotated[int, Field(ge=0)]  # kept as text; the rules know no such kind
    not_evaluated: Annotated[int, Field(ge=0)]  # may hold a requirement, but nothing says so
    # False: something is known to be open. None: nothing is known to be open, which is no proof.
    complete: Literal[False] | None
    limitations: list[str] = Field(default_factory=list)
    unresolved: list[UnresolvedStatement] = Field(default_factory=list)


class JobExtractionResult(DomainModel):
    status: ExtractionStatus
    profile: JobDescriptionProfile
    completeness: ExtractionCompleteness | None = None  # configuration 1.1.0 and later
    warnings: list[ExtractionWarning] = Field(default_factory=list)
    metadata: ExtractionMetadata
