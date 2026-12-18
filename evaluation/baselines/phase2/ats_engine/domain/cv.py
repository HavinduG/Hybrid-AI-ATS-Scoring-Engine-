"""Structured CV information extracted from a parsed document."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr, UnitInterval
from ats_engine.domain.evidence import Evidence


class CVSectionType(StrEnum):
    CONTACT = "contact"
    SUMMARY = "summary"
    EXPERIENCE = "experience"
    EDUCATION = "education"
    SKILLS = "skills"
    CERTIFICATIONS = "certifications"
    PROJECTS = "projects"
    PUBLICATIONS = "publications"
    LANGUAGES = "languages"
    AWARDS = "awards"
    VOLUNTEERING = "volunteering"
    INTERESTS = "interests"
    REFERENCES = "references"
    OTHER = "other"


class CVSection(DomainModel):
    section_type: CVSectionType
    heading: str | None = None  # verbatim heading text, if any
    char_start: Annotated[int, Field(ge=0)]
    char_end: Annotated[int, Field(ge=0)]
    confidence: UnitInterval

    @model_validator(mode="after")
    def _check(self) -> CVSection:
        if self.char_end < self.char_start:
            raise ValueError("char_end must be >= char_start")
        return self


class SkillCategory(StrEnum):
    HARD = "hard"
    SOFT = "soft"
    TOOL = "tool"
    LANGUAGE = "language"
    CERTIFICATION = "certification"
    UNKNOWN = "unknown"


class ExtractedSkill(DomainModel):
    """A skill mention. ``canonical_name``/``esco_uri`` are set once normalised."""

    surface_form: NonEmptyStr
    canonical_name: str | None = None
    esco_uri: str | None = None
    category: SkillCategory = SkillCategory.UNKNOWN
    evidence: Annotated[list[Evidence], Field(min_length=1)]
    # Number of *distinct contexts* the skill was seen in; repeated mentions in a
    # keyword dump count once (anti-stuffing).
    distinct_context_count: Annotated[int, Field(ge=1)] = 1
    extraction_method: NonEmptyStr
    confidence: UnitInterval


class DateRange(DomainModel):
    start: date | None = None
    end: date | None = None
    is_current: bool = False

    @model_validator(mode="after")
    def _check(self) -> DateRange:
        if self.start and self.end and self.end < self.start:
            raise ValueError("end date precedes start date")
        if self.is_current and self.end is not None:
            raise ValueError("a current position cannot have an end date")
        return self


class ExperienceEntry(DomainModel):
    job_title: str | None = None
    organisation: str | None = None
    period: DateRange | None = None
    description: str = ""
    evidence: list[Evidence] = Field(default_factory=list)


class EducationLevel(StrEnum):
    SECONDARY = "secondary"
    VOCATIONAL = "vocational"
    ASSOCIATE = "associate"
    BACHELOR = "bachelor"
    MASTER = "master"
    DOCTORATE = "doctorate"
    OTHER = "other"


class EducationEntry(DomainModel):
    qualification: str | None = None
    level: EducationLevel | None = None
    field_of_study: str | None = None
    institution: str | None = None
    period: DateRange | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class ContactPresence(DomainModel):
    """Records only whether contact channels exist (ATS formatting check).

    The actual values are deliberately not stored in the profile: they are personal
    data and irrelevant to scoring.
    """

    has_email: bool = False
    has_phone: bool = False
    has_location: bool = False
    has_profile_link: bool = False


class CVProfile(DomainModel):
    sections: list[CVSection] = Field(default_factory=list)
    skills: list[ExtractedSkill] = Field(default_factory=list)
    experience: list[ExperienceEntry] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    certifications: list[NonEmptyStr] = Field(default_factory=list)
    languages: list[NonEmptyStr] = Field(default_factory=list)
    contact: ContactPresence = Field(default_factory=ContactPresence)
    total_experience_months: Annotated[int, Field(ge=0)] | None = None
    warnings: list[str] = Field(default_factory=list)
