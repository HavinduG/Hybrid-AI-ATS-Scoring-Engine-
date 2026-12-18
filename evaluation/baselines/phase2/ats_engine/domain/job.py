"""Job description input and extracted requirements."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr, UnitInterval
from ats_engine.domain.evidence import Evidence


class JobDescriptionInput(DomainModel):
    """Raw job description supplied by the caller (untrusted text)."""

    text: Annotated[str, Field(min_length=1)]
    title: str | None = None

    @model_validator(mode="after")
    def _not_blank(self) -> JobDescriptionInput:
        if not self.text.strip():
            raise ValueError("job description text must not be blank")
        return self


class RequirementType(StrEnum):
    SKILL = "skill"
    TOOL = "tool"
    EXPERIENCE = "experience"
    EDUCATION = "education"
    CERTIFICATION = "certification"
    LANGUAGE = "language"
    RESPONSIBILITY = "responsibility"
    OTHER = "other"


class RequirementPriority(StrEnum):
    REQUIRED = "required"
    PREFERRED = "preferred"
    # The JD does not indicate priority; scoring config decides how to weight it.
    UNSPECIFIED = "unspecified"


class JobRequirement(DomainModel):
    requirement_id: NonEmptyStr
    text: NonEmptyStr  # verbatim / minimally normalised requirement statement
    requirement_type: RequirementType
    priority: RequirementPriority
    priority_confidence: UnitInterval
    canonical_skill: str | None = None
    esco_uri: str | None = None
    aliases: list[str] = Field(default_factory=list)
    min_years_experience: Annotated[float, Field(ge=0, le=60)] | None = None
    evidence: Annotated[list[Evidence], Field(min_length=1)]  # where in the JD it was found
    extraction_method: NonEmptyStr


class JobProfile(DomainModel):
    title: str | None = None
    requirements: list[JobRequirement] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> JobProfile:
        ids = [r.requirement_id for r in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError("requirement_id values must be unique")
        return self
