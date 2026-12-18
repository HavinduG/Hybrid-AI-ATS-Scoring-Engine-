"""Shared Phase 3 extraction schemas: evidence, status, warnings, dates and durations.

Rules encoded here:

* Every extracted entity carries :class:`SourceEvidence` whose ``snippet`` is the exact
  source text at ``span`` (validated by the extractors and by the evaluation).
* Unknown information is ``None`` (or an explicit status), never ``0`` or ``""``.
* Dates keep their precision: a year-only date is never expanded to an exact day.
* Status values describe how an item was extracted. They are not measured accuracy.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr
from ats_engine.domain.document import BoundingBox
from ats_engine.domain.evidence import Evidence

NonNegInt = Annotated[int, Field(ge=0)]


class ExtractionStatus(StrEnum):
    """How an item (or a whole result) was extracted. Not an accuracy estimate."""

    CLEAR = "clear"  # extracted with clear evidence
    AMBIGUOUS = "ambiguous"  # evidence admits more than one reading
    PARTIAL = "partial"  # some fields could not be determined
    CONFLICTING = "conflicting"  # the document contradicts itself
    UNSUPPORTED = "unsupported"  # the content type is not supported
    UNKNOWN = "unknown"
    NOT_FOUND = "not_found"  # absent from the provided content (not proof of absence)
    UNAVAILABLE = "unavailable"  # the input could not be read (e.g. OCR required)


class EvidenceTextBasis(StrEnum):
    """Which text ``span`` offsets index into."""

    DOCUMENT_NORMALIZED_TEXT = "document_normalized_text"  # ParsedDocument.normalized_text
    PLAIN_TEXT = "plain_text"  # caller-supplied text (oracle-text evaluation)
    JOB_DESCRIPTION_TEXT = "job_description_text"  # the original job description


class SourceEvidence(Evidence):
    """Evidence with full provenance: where the text is and which rule found it."""

    text_basis: EvidenceTextBasis
    document_id: str | None = None
    block_ids: list[str] = Field(default_factory=list)
    section_id: str | None = None
    # Only blocks with real geometry contribute (never for DOCX).
    bboxes: list[BoundingBox] = Field(default_factory=list)
    extraction_method: NonEmptyStr
    rule_id: str | None = None
    extractor: NonEmptyStr
    extractor_version: NonEmptyStr
    taxonomy_version: str | None = None
    status: ExtractionStatus = ExtractionStatus.CLEAR


class ExtractionWarning(DomainModel):
    """A machine-readable warning. Messages never contain document text."""

    code: Annotated[str, Field(pattern=r"^[A-Z]{3}-\d{3}$")]
    message: NonEmptyStr
    component: NonEmptyStr
    related_ids: list[str] = Field(default_factory=list)


class ComponentVersion(DomainModel):
    name: NonEmptyStr
    version: NonEmptyStr
    config_version: str | None = None


class ExtractionMetadata(DomainModel):
    """Provenance of an extraction result (variable timing kept separate)."""

    extraction_config_version: NonEmptyStr
    taxonomy_version: NonEmptyStr
    taxonomy_sources: list[str] = Field(default_factory=list)
    components: list[ComponentVersion] = Field(default_factory=list)
    reference_date: date
    text_basis: EvidenceTextBasis
    nlp_model: str | None = None  # spaCy model name/version when one was used
    duration_ms: Annotated[float, Field(ge=0)] | None = None
    # Wall-clock time per pipeline stage (diagnostic; not part of deterministic output).
    component_timings_ms: dict[str, float] = Field(default_factory=dict)
    note: str = (
        "Extracted items are evidence found in the submitted text. They are not externally "
        "verified qualifications, and absent items do not prove that a candidate lacks them."
    )


# ----------------------------------------------------------------------------- dates


class DatePrecision(StrEnum):
    YEAR = "year"
    MONTH = "month"
    DAY = "day"


class PartialDate(DomainModel):
    """A calendar date known only to ``precision``. Missing parts stay ``None``."""

    year: Annotated[int, Field(ge=1900, le=2100)]
    month: Annotated[int, Field(ge=1, le=12)] | None = None
    day: Annotated[int, Field(ge=1, le=31)] | None = None
    precision: DatePrecision
    original_text: NonEmptyStr
    ambiguous: bool = False
    # Alternative readings of an ambiguous numeric date, e.g. 03/04/2023.
    alternatives: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> PartialDate:
        if self.precision is DatePrecision.YEAR and (self.month or self.day):
            raise ValueError("a year-precision date has no month or day")
        if self.precision is DatePrecision.MONTH and (self.month is None or self.day):
            raise ValueError("a month-precision date has a month and no day")
        if self.precision is DatePrecision.DAY and (self.month is None or self.day is None):
            raise ValueError("a day-precision date needs month and day")
        return self

    @property
    def iso(self) -> str:
        if self.precision is DatePrecision.YEAR:
            return f"{self.year:04d}"
        if self.precision is DatePrecision.MONTH:
            return f"{self.year:04d}-{self.month:02d}"
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"


class DateRangeStatus(StrEnum):
    VALID = "valid"
    OPEN_ENDED = "open_ended"  # start only, no end and no "present" marker
    REVERSED = "reversed"  # end before start (kept, flagged)
    INVALID = "invalid"
    AMBIGUOUS = "ambiguous"


class DateRange(DomainModel):
    """A period as written. ``is_current`` means "present"/"current"/"ongoing"."""

    start: PartialDate | None = None
    end: PartialDate | None = None
    is_current: bool = False
    is_expected: bool = False  # the end is a future/expected date ("Expected 2027")
    original_text: NonEmptyStr
    status: DateRangeStatus = DateRangeStatus.VALID
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> DateRange:
        if self.is_current and self.end is not None:
            raise ValueError("a current period has no end date")
        if self.start is None and self.end is None and not self.is_current:
            raise ValueError("a date range needs a start, an end or a current marker")
        return self


class DurationPrecision(StrEnum):
    MONTH = "month"  # both ends known to the month
    APPROXIMATE = "approximate"  # at least one end known only to the year
    UNKNOWN = "unknown"


class ExperienceDuration(DomainModel):
    """A duration in months with explicit bounds.

    ``months_min``/``months_max`` bound the true value given the date precision;
    ``months_estimate`` places a year-only end point in June (the middle month), see
    ``ats_engine.extraction.durations``. ``None`` means unknown, not zero.
    """

    months_estimate: NonNegInt | None = None
    months_min: NonNegInt | None = None
    months_max: NonNegInt | None = None
    precision: DurationPrecision
    basis: NonEmptyStr
    record_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> ExperienceDuration:
        lo, hi = self.months_min, self.months_max
        if lo is not None and hi is not None and lo > hi:
            raise ValueError("months_min exceeds months_max")
        return self
