"""Shared domain primitives."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

# A probability-like value in [0, 1]. Used for model confidences / similarities, which
# are *not* accuracy figures and must never be presented as percentages of correctness.
UnitInterval = Annotated[float, Field(ge=0.0, le=1.0)]
Score100 = Annotated[float, Field(ge=0.0, le=100.0)]
NonEmptyStr = Annotated[str, Field(min_length=1)]


class DomainModel(BaseModel):
    """Base class for all domain schemas: immutable, strict about unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=False)


class MediaType(StrEnum):
    PDF = "application/pdf"
    DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class TextSource(StrEnum):
    """Where a piece of text came from (affects trust in extraction)."""

    NATIVE_TEXT = "native_text"
    OCR = "ocr"


class ComponentInfo(DomainModel):
    """Identifies an engine component and its version for report provenance."""

    name: NonEmptyStr
    version: NonEmptyStr
