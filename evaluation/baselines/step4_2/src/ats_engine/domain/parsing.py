"""Contract models exchanged between parsing components (not part of the API output)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated

from pydantic import Field

from ats_engine.domain.common import DomainModel, UnitInterval
from ats_engine.domain.document import LayoutFinding, LayoutSummary, PageContentClass


class LayoutAnalysis(DomainModel):
    """Result of layout analysis: a reading order over block ids plus diagnostics."""

    ordered_block_ids: list[str]
    column_index: dict[str, int] = Field(default_factory=dict)
    page_column_counts: dict[int, int] = Field(default_factory=dict)
    findings: list[LayoutFinding] = Field(default_factory=list)
    summary: LayoutSummary


class PageClassification(DomainModel):
    classification: PageContentClass
    reason: str
    needs_ocr: bool


class OCRWord(DomainModel):
    text: str
    # Pixel box in the OCR'd image, origin top-left.
    left: float
    top: float
    width: Annotated[float, Field(ge=0)]
    height: Annotated[float, Field(ge=0)]
    confidence: UnitInterval | None = None
    block_num: int = 0
    par_num: int = 0
    line_num: int = 0


class OCRResult(DomainModel):
    words: list[OCRWord] = Field(default_factory=list)
    image_width: Annotated[int, Field(gt=0)]
    image_height: Annotated[int, Field(gt=0)]


@dataclass(frozen=True, slots=True)
class NormalizedText:
    """Normalized text plus, for every output character, the index of its source char.

    ``offsets[i]`` is the index in the original string that produced ``text[i]``;
    inserted characters (e.g. a space that replaces a line break) map to the position
    of the character they replace. ``len(offsets) == len(text)`` always holds.
    """

    original: str
    text: str
    offsets: tuple[int, ...] = field(default_factory=tuple)

    def source_span(self, start: int, end: int) -> tuple[int, int]:
        """Map a span of normalized text back to a span of the original text."""
        if not 0 <= start < end <= len(self.text):
            raise ValueError("invalid normalized span")
        return self.offsets[start], self.offsets[end - 1] + 1
