"""Evidence: verbatim spans that justify every match and every deduction."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr


class EvidenceOrigin(StrEnum):
    CV = "cv"
    JOB_DESCRIPTION = "job_description"
    DOCUMENT_LAYOUT = "document_layout"  # e.g. "two-column layout on page 1"


class TextSpan(DomainModel):
    """Half-open character interval ``[start, end)`` within the origin's full text."""

    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def _check(self) -> TextSpan:
        if self.end <= self.start:
            raise ValueError("span end must be greater than start")
        return self


class Evidence(DomainModel):
    """A verifiable pointer back into the source document."""

    origin: EvidenceOrigin
    snippet: NonEmptyStr  # short verbatim excerpt
    span: TextSpan | None = None
    page_number: Annotated[int, Field(ge=1)] | None = None
    section: str | None = None  # CVSectionType value when origin is CV

    @model_validator(mode="after")
    def _check_span_length(self) -> Evidence:
        if self.span is not None and (self.span.end - self.span.start) < len(self.snippet.strip()):
            # The snippet may be whitespace-normalised, but can never be longer than its span.
            raise ValueError("snippet is longer than the referenced span")
        return self
