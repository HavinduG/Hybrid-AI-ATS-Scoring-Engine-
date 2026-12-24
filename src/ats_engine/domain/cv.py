"""Structured CV information extracted from a parsed document (Phase 3).

Personal contact data lives only in :class:`ContactInformation`, separate from the
matching-relevant :class:`CandidateProfile`. Future scoring must not read it.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from ats_engine.domain.common import DomainModel, NonEmptyStr
from ats_engine.domain.evidence import TextSpan
from ats_engine.domain.extraction import (
    DateRange,
    ExperienceDuration,
    ExtractionMetadata,
    ExtractionStatus,
    ExtractionWarning,
    SourceEvidence,
)


class CVSectionType(StrEnum):
    CONTACT = "contact"
    SUMMARY = "summary"  # professional summary, personal profile, career objective
    EXPERIENCE = "experience"
    INTERNSHIPS = "internships"
    EDUCATION = "education"
    SKILLS = "skills"  # technical / core / professional skills
    SOFT_SKILLS = "soft_skills"
    PROJECTS = "projects"
    CERTIFICATIONS = "certifications"  # certifications, licences, professional qualifications
    TRAINING = "training"  # training, courses, professional development
    AWARDS = "awards"
    PUBLICATIONS = "publications"
    LANGUAGES = "languages"
    VOLUNTEERING = "volunteering"
    MEMBERSHIPS = "memberships"
    REFERENCES = "references"
    INTERESTS = "interests"
    UNCLASSIFIED = "unclassified"  # content not confidently in a section (kept, not dropped)


class CVSection(DomainModel):
    section_id: NonEmptyStr  # "sec-001"...
    section_type: CVSectionType
    heading: str | None = None  # verbatim heading text; None for headless regions
    char_start: Annotated[int, Field(ge=0)]  # content span (heading included)
    char_end: Annotated[int, Field(ge=0)]
    parent_section_id: str | None = None  # nested subsection
    detection_rules: list[str] = Field(default_factory=list)  # e.g. ["SEC-001", "SEC-010"]
    status: ExtractionStatus = ExtractionStatus.CLEAR
    evidence: list[SourceEvidence] = Field(default_factory=list)  # the heading, if any


# ----------------------------------------------------------------------------- skills


class SkillCategory(StrEnum):
    TECHNICAL = "technical"
    TOOL = "tool"
    DOMAIN = "domain"  # professional domain knowledge (finance, marketing, clinical...)
    SOFT = "soft"
    UNKNOWN = "unknown"


class SkillContext(StrEnum):
    """What a single mention says about the skill."""

    SKILL_LIST = "skill_list"  # listed in a skills section
    SUMMARY_CLAIM = "summary_claim"  # claimed in a summary/profile
    WORK_EXPERIENCE = "work_experience"
    PROJECT = "project"
    EDUCATION = "education"
    CERTIFICATION = "certification"
    TRAINING = "training"
    LEARNING = "learning"  # "currently learning", "interested in learning"
    NEGATED = "negated"  # "no experience with"
    UNCERTAIN = "uncertain"  # "some exposure to", "familiar with"
    THIRD_PARTY = "third_party"  # "worked with a team that used"
    SELF_REPORTED_CLAIM = "self_reported_claim"  # soft skill: "excellent leadership skills"
    DEMONSTRATED_ACTIVITY = "demonstrated_activity"  # soft skill: "led a team of five"
    UNCLASSIFIED = "unclassified"  # free text that does not say whether the candidate has it
    OTHER = "other"


class MentionQualifier(StrEnum):
    """What a denial, or a positive mention, is limited to."""

    DENIED = "denied"  # denied outright
    PROFESSIONAL_DENIED = "professional_denied"  # only professional or commercial use
    PRODUCTION_DENIED = "production_denied"
    ADVANCED_DENIED = "advanced_denied"  # only deep or extensive knowledge
    CREDENTIAL_DENIED = "credential_denied"  # only a certificate, licence or formal training
    NOT_CURRENT = "not_current"  # "do not currently use": past use is unknown
    HISTORICAL = "historical"  # used in the past
    BASIC = "basic"  # familiarity or limited use: supports a request for familiarity
    PLANNED = "planned"  # intends to learn it
    PERSONAL = "personal"  # hobby or private projects


# Denials that leave room for other evidence of the same skill.
SCOPED_DENIALS: frozenset[MentionQualifier] = frozenset(
    {
        MentionQualifier.PROFESSIONAL_DENIED,
        MentionQualifier.PRODUCTION_DENIED,
        MentionQualifier.ADVANCED_DENIED,
        MentionQualifier.CREDENTIAL_DENIED,
    }
)


class SkillEvidenceStatus(StrEnum):
    """Aggregate over all mentions of one skill (strongest positive evidence wins)."""

    DEMONSTRATED = "demonstrated"  # work or project evidence
    CERTIFIED = "certified"
    EDUCATION_OR_TRAINING = "education_or_training"
    LISTED = "listed"  # skills list / summary claim only
    UNCERTAIN = "uncertain"
    THIRD_PARTY_ONLY = "third_party_only"
    LEARNING_ONLY = "learning_only"
    UNCLASSIFIED_ONLY = "unclassified_only"  # mentioned, but no statement supports a claim
    NEGATED_ONLY = "negated_only"
    CONFLICTING = "conflicting"  # asserted somewhere and negated elsewhere


POSITIVE_SKILL_STATUSES: frozenset[SkillEvidenceStatus] = frozenset(
    {
        SkillEvidenceStatus.DEMONSTRATED,
        SkillEvidenceStatus.CERTIFIED,
        SkillEvidenceStatus.EDUCATION_OR_TRAINING,
        SkillEvidenceStatus.LISTED,
    }
)


class MatchMethodKind(StrEnum):
    EXACT = "exact"  # canonical name
    ALIAS = "alias"  # explicit alias from the taxonomy
    FUZZY = "fuzzy"  # controlled fuzzy match (long names only)
    ACTIVITY_PATTERN = "activity_pattern"  # soft-skill activity cue


class SkillOccurrence(DomainModel):
    surface_form: NonEmptyStr
    match_method: MatchMethodKind
    matched_alias: NonEmptyStr
    fuzzy_similarity: Annotated[float, Field(ge=0, le=100)] | None = None  # not an accuracy
    context: SkillContext
    context_cue: str | None = None  # the cue phrase that set the context, verbatim
    qualifier: MentionQualifier | None = None
    section_type: CVSectionType
    record_id: str | None = None  # employment/project/education record it belongs to
    proficiency_text: str | None = None  # explicit, verbatim ("advanced", "5 years")
    proficiency_span: TextSpan | None = None  # where that wording stands (configuration 1.1.0)
    evidence: SourceEvidence


class SkillExperienceStatement(DomainModel):
    """Experience tied to a skill. Never derived by spreading a job's length."""

    kind: Annotated[str, Field(pattern=r"^(explicit_duration|role_associated)$")]
    record_id: str | None = None
    duration: ExperienceDuration


class SkillEntity(DomainModel):
    """One canonical skill, aggregating every meaningful mention."""

    skill_id: NonEmptyStr
    canonical_name: NonEmptyStr
    category: SkillCategory
    subcategory: str | None = None
    taxonomy_source: NonEmptyStr
    evidence_status: SkillEvidenceStatus
    is_asserted: bool  # True when the status is a positive one
    occurrences: Annotated[list[SkillOccurrence], Field(min_length=1)]
    distinct_context_count: Annotated[int, Field(ge=1)]
    # Explicit proficiency wording only (self-reported, not verified competence).
    self_reported_proficiency: list[str] = Field(default_factory=list)
    experience: list[SkillExperienceStatement] = Field(default_factory=list)
    explicit_skill_duration: ExperienceDuration | None = None
    status: ExtractionStatus = ExtractionStatus.CLEAR
    notes: list[str] = Field(default_factory=list)


# ----------------------------------------------------------------------------- records


class EmploymentType(StrEnum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    INTERNSHIP = "internship"
    CONTRACT = "contract"
    FREELANCE = "freelance"
    SELF_EMPLOYED = "self_employed"
    VOLUNTEER = "volunteer"
    UNSPECIFIED = "unspecified"  # not stated: never assumed to be full-time


class EmploymentRecord(DomainModel):
    record_id: NonEmptyStr  # "emp-001"
    job_title: str | None = None
    employer: str | None = None
    department: str | None = None
    location: str | None = None
    is_remote: bool | None = None
    period: DateRange | None = None
    is_current: bool | None = None
    employment_type: EmploymentType = EmploymentType.UNSPECIFIED
    responsibilities: list[str] = Field(default_factory=list)
    achievement_ids: list[str] = Field(default_factory=list)
    skill_ids: list[str] = Field(default_factory=list)
    duration: ExperienceDuration | None = None
    section_id: str | None = None
    evidence: list[SourceEvidence] = Field(default_factory=list)
    status: ExtractionStatus = ExtractionStatus.CLEAR
    uncertainty: list[str] = Field(default_factory=list)


class QualificationType(StrEnum):
    SCHOOL = "school"  # GCE O/L, A/L, A-levels, high school
    VOCATIONAL = "vocational"
    CERTIFICATE = "certificate"
    DIPLOMA = "diploma"
    HIGHER_DIPLOMA = "higher_diploma"  # HND, higher / advanced diplomas
    ASSOCIATE = "associate"
    BACHELOR = "bachelor"
    POSTGRADUATE_DIPLOMA = "postgraduate_diploma"
    MASTER = "master"
    DOCTORATE = "doctorate"
    PROFESSIONAL = "professional"  # chartered / professional body qualifications
    OTHER = "other"


class CompletionStatus(StrEnum):
    COMPLETED = "completed"
    ONGOING = "ongoing"
    EXPECTED = "expected"  # expected completion date given
    INCOMPLETE = "incomplete"  # discontinued / not completed
    UNKNOWN = "unknown"


class EducationRecord(DomainModel):
    record_id: NonEmptyStr  # "edu-001"
    qualification: str | None = None
    qualification_type: QualificationType = QualificationType.OTHER
    field_of_study: str | None = None
    institution: str | None = None
    period: DateRange | None = None
    completion_status: CompletionStatus = CompletionStatus.UNKNOWN
    grade: str | None = None  # verbatim, only when explicitly present
    evidence: list[SourceEvidence] = Field(default_factory=list)
    status: ExtractionStatus = ExtractionStatus.CLEAR
    uncertainty: list[str] = Field(default_factory=list)


class CertificationStatus(StrEnum):
    COMPLETED = "completed"
    IN_PROGRESS = "in_progress"
    TRAINING_COURSE = "training_course"
    WORKSHOP = "workshop"
    PARTICIPATION = "participation"
    EXPIRED = "expired"
    UNKNOWN = "unknown"


class CertificationRecord(DomainModel):
    record_id: NonEmptyStr  # "cert-001"
    name: NonEmptyStr
    issuer: str | None = None
    issue_date: DateRange | None = None
    expiry_date: DateRange | None = None
    credential_id: str | None = None
    certification_status: CertificationStatus = CertificationStatus.UNKNOWN
    # A stated exam result is not a certificate: "passed" leaves the status unknown.
    exam_result: Literal["passed", "partial", "failed"] | None = None
    skill_ids: list[str] = Field(default_factory=list)
    verified: bool = False  # always False: credentials are never verified externally
    evidence: list[SourceEvidence] = Field(default_factory=list)
    status: ExtractionStatus = ExtractionStatus.CLEAR
    uncertainty: list[str] = Field(default_factory=list)


class ProjectType(StrEnum):
    PROFESSIONAL = "professional"
    ACADEMIC = "academic"
    PERSONAL = "personal"
    RESEARCH = "research"
    FREELANCE = "freelance"
    OPEN_SOURCE = "open_source"
    UNSPECIFIED = "unspecified"


class ProjectRecord(DomainModel):
    record_id: NonEmptyStr  # "proj-001"
    name: str | None = None
    project_type: ProjectType = ProjectType.UNSPECIFIED
    description: str | None = None
    role: str | None = None
    technologies: list[str] = Field(default_factory=list)  # skill ids
    responsibilities: list[str] = Field(default_factory=list)
    achievement_ids: list[str] = Field(default_factory=list)
    period: DateRange | None = None
    links: list[str] = Field(default_factory=list)  # recorded, never fetched
    evidence: list[SourceEvidence] = Field(default_factory=list)
    status: ExtractionStatus = ExtractionStatus.CLEAR
    uncertainty: list[str] = Field(default_factory=list)


class MetricType(StrEnum):
    PERCENTAGE_CHANGE = "percentage_change"
    BEFORE_AFTER = "before_after"
    COUNT = "count"
    TEAM_SIZE = "team_size"
    CURRENCY = "currency"
    TIME_REDUCTION = "time_reduction"
    OTHER = "other"


class AchievementRecord(DomainModel):
    record_id: NonEmptyStr  # "ach-001"
    text: NonEmptyStr  # verbatim sentence
    value: float
    value_text: NonEmptyStr  # verbatim number, e.g. "5,000" or "30%"
    unit: str | None = None
    metric_type: MetricType
    parent_record_id: str | None = None  # employment / project record
    evidence: SourceEvidence
    note: str = "Self-reported; causation and figures are not verified."


class LanguageRecord(DomainModel):
    record_id: NonEmptyStr  # "lang-001"
    language: NonEmptyStr
    proficiency_text: str | None = None  # verbatim
    normalized_proficiency: str | None = None  # e.g. "native", "C1"; None when unjustified
    evidence: list[SourceEvidence] = Field(default_factory=list)


class ContactInformation(DomainModel):
    """Personal data. Kept apart from the profile; never logged; never scored."""

    name: str | None = None
    emails: list[str] = Field(default_factory=list)
    phones: list[str] = Field(default_factory=list)
    linkedin_urls: list[str] = Field(default_factory=list)
    github_urls: list[str] = Field(default_factory=list)
    websites: list[str] = Field(default_factory=list)
    evidence: list[SourceEvidence] = Field(default_factory=list)
    is_redacted: bool = False


class CandidateProfile(DomainModel):
    """Matching-relevant information. Contains no contact data."""

    sections: list[CVSection] = Field(default_factory=list)
    skills: list[SkillEntity] = Field(default_factory=list)
    employment: list[EmploymentRecord] = Field(default_factory=list)
    education: list[EducationRecord] = Field(default_factory=list)
    certifications: list[CertificationRecord] = Field(default_factory=list)
    projects: list[ProjectRecord] = Field(default_factory=list)
    achievements: list[AchievementRecord] = Field(default_factory=list)
    languages: list[LanguageRecord] = Field(default_factory=list)
    experience_durations: list[ExperienceDuration] = Field(default_factory=list)


class CVExtractionResult(DomainModel):
    """Output of CV extraction. ``status`` covers the whole result."""

    document_id: str | None = None
    status: ExtractionStatus
    is_complete: bool  # False when pages were unreadable / OCR was required / text missing
    profile: CandidateProfile
    contact: ContactInformation | None = None
    warnings: list[ExtractionWarning] = Field(default_factory=list)
    parser_warnings: list[str] = Field(default_factory=list)  # propagated from parsing
    metadata: ExtractionMetadata
