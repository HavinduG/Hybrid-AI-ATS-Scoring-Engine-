"""Versioned compatibility configuration (``config/compatibility/vX.Y.Z.yaml``)."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ats_engine.core.errors import ConfigurationError
from ats_engine.domain.compatibility import CompatibilitySeverity, FindingKind
from ats_engine.scoring.config import SEMVER_RE

Unit = Annotated[float, Field(ge=0.0, le=1.0)]
Positive = Annotated[float, Field(gt=0.0)]
PosInt = Annotated[int, Field(gt=0)]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Format(StrEnum):
    PDF = "pdf"
    DOCX = "docx"


class Need(StrEnum):
    TEXT = "text"
    EXTRACTION = "extraction"
    PROBE = "probe"


class Limits(_Strict):
    timeout_seconds: Annotated[float, Field(gt=0, le=60)]
    max_evidence_per_rule: Annotated[int, Field(ge=1, le=50)]
    max_snippet_chars: Annotated[int, Field(ge=20, le=500)]


class Thresholds(_Strict):
    """Why each value was chosen: see the comments in the YAML file."""

    min_words_for_structure: PosInt
    min_english_share: Unit
    large_image_ratio: Unit
    outline_min_paths: PosInt
    interleaved_min_switches: PosInt
    interleaved_min_chars: PosInt
    merged_line_min_distance: PosInt
    merged_line_min_count: PosInt
    stored_order_max_share: Unit
    stored_order_min_count: PosInt
    page_edge_tolerance: Positive
    header_content_min_words: PosInt
    text_box_min_share: Unit
    min_hidden_chars: PosInt
    tiny_font_size: Positive
    low_contrast_ratio: Annotated[float, Field(ge=1.0, le=21.0)]
    duplicate_layer_ratio: Annotated[float, Field(gt=1.0)]
    repeated_word_share: Unit
    repeated_block_min_chars: PosInt
    repeated_block_min_count: PosInt
    long_token_letters: PosInt
    long_token_min_count: PosInt
    single_letter_share: Unit
    detached_date_cluster: Annotated[int, Field(ge=2)]
    # New in 1.1.0. The defaults keep the released file 1.0.0 loadable.
    picture_text_rows: PosInt = 8
    picture_text_few_rows: PosInt = 3
    picture_text_ink_share: Unit = 0.5
    picture_text_few_share: Unit = 0.7
    overlap_min_share: Unit = 0.1
    overlap_min_letters: PosInt = 4


class SeverityPolicy(_Strict):
    warning: CompatibilitySeverity | None = None
    fail: CompatibilitySeverity | None = None


class KindPolicy(_Strict):
    """What a problem means for a later score. Open outcomes cannot be changed here."""

    warning: Literal[
        FindingKind.COMPATIBILITY_WARNING,
        FindingKind.PORTABILITY_RISK,
        FindingKind.PRACTICAL_ADVICE,
        FindingKind.DESCRIPTIVE,
    ] = FindingKind.COMPATIBILITY_WARNING
    fail: Literal[FindingKind.DEMONSTRATED_FAILURE, FindingKind.DESCRIPTIVE] = (
        FindingKind.DEMONSTRATED_FAILURE
    )


class RecommendationText(_Strict):
    impact: Annotated[str, Field(min_length=1)]
    action: Annotated[str, Field(min_length=1)]


class RulePolicy(_Strict):
    enabled: bool
    formats: Annotated[list[Format], Field(min_length=1)]
    needs: list[Need]
    severity: SeverityPolicy
    kind: KindPolicy = KindPolicy()  # absent in 1.0.0
    recommendation: RecommendationText | None = None


class CompatibilityConfig(_Strict):
    config_version: str
    calibrated: Literal[False]
    supported_languages: Annotated[list[Literal["en"]], Field(min_length=1)]
    limits: Limits
    thresholds: Thresholds
    rules: dict[str, RulePolicy]
    unsupported_checks: list[str]


def load_compatibility_config(config_dir: Path, version: str) -> CompatibilityConfig:
    from ats_engine.compatibility.registry import RULES  # the rules import this module

    if not SEMVER_RE.fullmatch(version):
        raise ConfigurationError("Compatibility config version must be MAJOR.MINOR.PATCH.")
    path = config_dir / f"v{version}.yaml"
    if not path.is_file():
        raise ConfigurationError(f"Compatibility config version {version} not found.")
    try:
        config = CompatibilityConfig.model_validate(
            yaml.safe_load(path.read_text(encoding="utf-8"))
        )
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(f"Compatibility config {version} is invalid: {exc}") from exc
    if config.config_version != version:
        raise ConfigurationError(f"Compatibility config v{version}.yaml declares another version.")
    if config.rules.keys() != RULES.keys():
        odd = sorted(config.rules.keys() ^ RULES.keys())
        raise ConfigurationError(f"Compatibility config {version}: rules do not match: {odd}")
    for rule_id, policy in config.rules.items():
        given = {k for k, v in policy.severity.model_dump().items() if v is not None}
        if given != {o.value for o in RULES[rule_id].problems}:
            raise ConfigurationError(f"{rule_id}: severities do not match its possible outcomes")
        if given and policy.recommendation is None:
            raise ConfigurationError(f"{rule_id}: a recommendation is missing")
    return config
