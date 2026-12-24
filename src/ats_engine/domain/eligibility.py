"""Evidence eligibility (matching policy 1.2.0): which CV text may count as evidence.

Two separate questions are answered for every piece of evidence:

* **state**: may this text count at all? ``ineligible`` for text a reader cannot see, text
  copied from the job description and disconnected keyword collections; ``uncertain`` when
  visibility could not be established; ``eligible`` otherwise.
* **evidence_class**: what the visible text shows (professional use, a project, a self-reported
  skill …). Whether that is enough for a requirement is decided by the requirement, not here.

Nothing here says that a candidate acted in bad faith. Excluded text is described by what was
measured (colour, position, word-for-word overlap), never by intent.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from ats_engine.domain.common import DomainModel, NonEmptyStr
from ats_engine.domain.document import BoundingBox
from ats_engine.domain.evidence import TextSpan

NonNegInt = Annotated[int, Field(ge=0)]


class EligibilityState(StrEnum):
    ELIGIBLE = "eligible"  # may support a decision (what it supports depends on its class)
    INELIGIBLE = "ineligible"  # never supports a decision
    UNCERTAIN = "uncertain"  # visibility unknown: never confirms, and the decision stays open


class EvidenceClass(StrEnum):
    # Eligible text, by what it shows.
    PROFESSIONAL_EXPERIENCE = "professional_experience"  # use described in a job
    PRACTICAL_EXPERIENCE = "practical_experience"  # a described activity without a job
    PROJECT_EXPERIENCE = "project_experience"  # academic or personal project
    SELF_REPORTED_SKILL = "self_reported_skill"  # skills list, summary or other statement
    CREDENTIAL = "credential"  # a listed certification, degree or language
    TRAINING_OR_LEARNING = "training_or_learning"
    UNSUPPORTED_CLAIM = "unsupported_claim"  # mentioned without saying the candidate has it
    # Excluded or open text.
    HIDDEN_TEXT = "hidden_text"
    COPIED_JOB_DESCRIPTION = "copied_job_description"
    KEYWORD_COLLECTION = "keyword_collection"
    UNCERTAIN_VISIBILITY = "uncertain_visibility"


class EvidenceEligibility(DomainModel):
    """The eligibility decision attached to one piece of match evidence."""

    state: EligibilityState
    evidence_class: EvidenceClass
    reason_code: Annotated[str, Field(pattern=r"^ELG-[A-Z]{2,3}-\d{3}$")]
    explanation: NonEmptyStr
    region_id: str | None = None  # the excluded region, when the text lies in one
    sources: list[str] = Field(default_factory=list)  # e.g. "probe:same_colour", "parser:bbox"


class ExcludedRegion(DomainModel):
    """A stretch of CV text that may not count (or whose visibility is unknown).

    ``snippet`` quotes the CV and is only filled in reports that already quote it (matching);
    scoring responses carry the location without text."""

    region_id: NonEmptyStr
    state: EligibilityState
    evidence_class: EvidenceClass
    reason_code: Annotated[str, Field(pattern=r"^ELG-[A-Z]{2,3}-\d{3}$")]
    explanation: NonEmptyStr
    located: bool  # False: found by a check, but not found in the extracted text
    span: TextSpan | None = None  # in the normalised CV text
    page_number: Annotated[int, Field(ge=1)] | None = None
    bbox: BoundingBox | None = None
    section: str | None = None  # CVSectionType value where the text starts
    characters: NonNegInt = 0
    sources: list[str] = Field(default_factory=list)
    snippet: str | None = None


class EvidenceEligibilityReport(DomainModel):
    policy_version: NonEmptyStr  # the matching policy that holds the rules
    visibility_checked: bool  # False for plain text or when the file could not be probed
    notes: list[str] = Field(default_factory=list)  # what could not be checked
    regions: list[ExcludedRegion] = Field(default_factory=list)
    by_reason: dict[str, int] = Field(default_factory=dict)  # reason code -> regions
    excluded_evidence_count: NonNegInt = 0  # evidence items moved out of support
    affected_requirement_ids: list[str] = Field(default_factory=list)

    def without_text(self) -> EvidenceEligibilityReport:
        return self.model_copy(
            update={"regions": [r.model_copy(update={"snippet": None}) for r in self.regions]}
        )
