"""Versioned parsing configuration (``config/parsing/vX.Y.Z.yaml``)."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ats_engine.core.errors import ConfigurationError
from ats_engine.domain.document import Severity
from ats_engine.scoring.config import SEMVER_RE

Unit = Annotated[float, Field(ge=0.0, le=1.0)]
Positive = Annotated[float, Field(gt=0.0)]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PdfConfig(_Strict):
    word_x_tolerance: Positive
    word_y_tolerance: Positive
    line_merge_ratio: Positive
    segment_gap_ratio: Positive
    block_gap_ratio: Positive
    font_change_ratio: Positive
    min_column_gap: Positive
    header_band_ratio: Unit
    footer_band_ratio: Unit
    max_chars_per_page: Annotated[int, Field(gt=0)]
    tiny_font_size: Positive
    white_text_threshold: Unit
    table_min_rows: Annotated[int, Field(ge=1)]
    table_min_columns: Annotated[int, Field(ge=1)]
    # Added in 1.1.0. Words that pdfplumber split only because the font changed inside
    # them (e.g. a dash taken from another embedded font subset), with a gap below
    # word_x_tolerance, are joined again without a space. Off in 1.0.0.
    rejoin_font_splits: bool = False


class ReadingOrderStrategy(StrEnum):
    """How PDF body blocks are ordered.

    * ``geometric``: recursive XY-cut over block geometry only.
    * ``content_stream``: the order in which the PDF draws the text (producer order).
    * ``hybrid``: the content-stream order when it is consistent with the page geometry
      (no upward jumps inside a column, no leftward jumps to earlier content, no more
      column switches than the geometric order), otherwise the geometric order.
    """

    GEOMETRIC = "geometric"
    CONTENT_STREAM = "content_stream"
    HYBRID = "hybrid"


class LayoutConfig(_Strict):
    row_segment_max_chars: Annotated[int, Field(ge=1)]
    row_alignment_min_ratio: Unit
    overlap_min_ratio: Unit
    unusual_spacing_ratio: Positive
    corrupted_char_ratio: Unit
    header_footer_contact_severity: Severity
    # ---- added in config 1.1.0. The defaults reproduce config 1.0.0 behaviour exactly.
    reading_order_strategy: ReadingOrderStrategy = ReadingOrderStrategy.GEOMETRIC
    # Row pairing: a short single-line item aligned (within this many points) with the
    # region's right edge (or a date at its left edge) is read with the item beside it.
    # None disables row pairing.
    row_pair_alignment_tolerance: Positive | None = None
    # Row pairing needs at least this many aligned rows in the region.
    row_pair_min_rows: Annotated[int, Field(ge=1)] = 2
    # A column gutter must have content on both sides in one band, or at least this many
    # blocks on each side across the merged bands. None keeps the 1.0.0 rule (no check).
    column_min_support: Annotated[int, Field(ge=1)] | None = None
    # Read grids of short aligned items without headings (unruled tables) row by row.
    grid_detection: bool = False


class ScannedDetectionConfig(_Strict):
    min_text_chars: Annotated[int, Field(ge=1)]
    scanned_min_image_coverage: Unit
    mixed_min_image_ratio: Unit
    decorative_max_image_ratio: Unit

    @model_validator(mode="after")
    def _check(self) -> ScannedDetectionConfig:
        if self.decorative_max_image_ratio >= self.mixed_min_image_ratio:
            raise ValueError("decorative image ratio must be below the mixed-content ratio")
        return self


class OCRConfig(_Strict):
    dpi: Annotated[int, Field(ge=72, le=600)]
    page_segmentation_mode: Annotated[int, Field(ge=0, le=13)]
    low_confidence_threshold: Unit
    dedupe_overlap_ratio: Unit


class DocxConfig(_Strict):
    extra_heading_styles: list[str] = Field(default_factory=list)


class NormalizationConfig(_Strict):
    """Added in 1.1.0; the defaults reproduce the 1.0.0 normaliser."""

    # Join a line that ends in a dash attached to a letter or digit ("2014–" + "2017")
    # without a space, keeping the dash, also for en/em dashes and after digits.
    join_dash_line_breaks: bool = False


class ParsingConfig(_Strict):
    config_version: str
    description: str
    pdf: PdfConfig
    layout: LayoutConfig
    scanned_detection: ScannedDetectionConfig
    ocr: OCRConfig
    docx: DocxConfig
    normalization: NormalizationConfig = NormalizationConfig()

    @model_validator(mode="after")
    def _check(self) -> ParsingConfig:
        if not SEMVER_RE.match(self.config_version):
            raise ValueError("config_version must be MAJOR.MINOR.PATCH")
        return self


def load_parsing_config(config_dir: Path, version: str) -> ParsingConfig:
    if not SEMVER_RE.match(version):
        raise ConfigurationError("Parsing config version must be MAJOR.MINOR.PATCH.")
    path = config_dir / f"v{version}.yaml"
    if not path.is_file():
        raise ConfigurationError(f"Parsing config version {version} not found.")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        config = ParsingConfig.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(f"Parsing config {version} is invalid.") from exc
    if config.config_version != version:
        raise ConfigurationError(f"Parsing config file v{version}.yaml declares another version.")
    return config


@lru_cache(maxsize=8)
def cached_parsing_config(config_dir: str, version: str) -> ParsingConfig:
    return load_parsing_config(Path(config_dir), version)
