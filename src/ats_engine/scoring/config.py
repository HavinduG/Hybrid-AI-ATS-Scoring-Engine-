"""Versioned scoring configuration: schema, validation and loading.

Configs live in ``config/scoring/v<MAJOR>.<MINOR>.<PATCH>.yaml`` and are immutable once
released: any change to weights, thresholds or rules requires a new version so that
historical reports remain reproducible.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Final, TypeVar

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ats_engine.core.errors import ConfigurationError
from ats_engine.core.privacy import EXCLUDED_PERSONAL_CHARACTERISTICS
from ats_engine.domain.scoring import CalibrationStatus

SEMVER_RE: Final = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
WEIGHT_SUM_TOLERANCE: Final = 1e-6

Unit = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


ConfigT = TypeVar("ConfigT", bound=_Strict)


class Calibration(_Strict):
    status: CalibrationStatus
    dataset_id: str | None = None
    method: str | None = None
    calibrated_on: date | None = None
    notes: str = ""

    @model_validator(mode="after")
    def _check(self) -> Calibration:
        if self.status is CalibrationStatus.CALIBRATED and not (
            self.dataset_id and self.method and self.calibrated_on
        ):
            raise ValueError("calibrated configs must record dataset_id, method and date")
        return self


class WeightedComponent(_Strict):
    weight: Unit
    description: str


class DeductionRuleConfig(_Strict):
    rule_id: Annotated[str, Field(pattern=r"^[A-Z]{2,5}-\d{3}$")]
    component: str
    max_points: Annotated[float, Field(gt=0.0, le=100.0)]
    description: str


def check_excluded(attributes: frozenset[str]) -> None:
    missing = EXCLUDED_PERSONAL_CHARACTERISTICS - attributes
    if missing:
        raise ValueError(
            f"excluded_attributes must include all protected characteristics; missing: "
            f"{sorted(missing)}"
        )


def check_weight_sum(weights: Iterable[float], label: str) -> None:
    total = math.fsum(weights)
    if abs(total - 1.0) > WEIGHT_SUM_TOLERANCE:
        raise ValueError(f"{label}: component weights must sum to 1.0 (got {total:.6f})")


def _check_weights(components: dict[str, WeightedComponent], label: str) -> None:
    if not components:
        raise ValueError(f"{label}: at least one component is required")
    check_weight_sum((c.weight for c in components.values()), label)


class ATSCompatibilityConfig(_Strict):
    components: dict[str, WeightedComponent]
    deduction_rules: list[DeductionRuleConfig] = Field(default_factory=list)
    # Heuristic thresholds used by the scanned-document detector / readability checks.
    min_chars_per_page_for_native_text: Annotated[int, Field(ge=0)]
    max_recommended_pages: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _check(self) -> ATSCompatibilityConfig:
        _check_weights(self.components, "ats_compatibility")
        _check_rules(self.deduction_rules, set(self.components), "ats_compatibility")
        return self


class RequirementCredit(_Strict):
    """Fraction of a requirement's weight awarded per match status."""

    confirmed: Unit = 1.0
    partial: Unit
    missing: Unit = 0.0

    @model_validator(mode="after")
    def _check(self) -> RequirementCredit:
        if not (self.missing <= self.partial <= self.confirmed):
            raise ValueError("credit must satisfy missing <= partial <= confirmed")
        return self


class UnspecifiedPriorityPolicy(StrEnum):
    TREAT_AS_REQUIRED = "required"
    TREAT_AS_PREFERRED = "preferred"


class JobMatchConfig(_Strict):
    components: dict[str, WeightedComponent]
    deduction_rules: list[DeductionRuleConfig] = Field(default_factory=list)
    requirement_credit: RequirementCredit
    unspecified_priority_policy: UnspecifiedPriorityPolicy
    # Below this many extracted requirements the job match is insufficient_information.
    min_requirements: Annotated[int, Field(ge=1)]
    # If more than this fraction of requirements are insufficient_evidence, do not score.
    max_insufficient_evidence_fraction: Unit

    @model_validator(mode="after")
    def _check(self) -> JobMatchConfig:
        _check_weights(self.components, "job_match")
        _check_rules(self.deduction_rules, set(self.components), "job_match")
        return self


class MatchingThresholds(_Strict):
    """Decision thresholds. Raw similarities are inputs to these, never final scores."""

    fuzzy_min_ratio: Unit
    semantic_confirmed_min_similarity: Unit
    semantic_partial_min_similarity: Unit
    cross_encoder_min_probability: Unit

    @model_validator(mode="after")
    def _check(self) -> MatchingThresholds:
        if self.semantic_partial_min_similarity >= self.semantic_confirmed_min_similarity:
            raise ValueError("semantic partial threshold must be below the confirmed threshold")
        return self


class AntiStuffingConfig(_Strict):
    max_counted_mentions_per_skill: Annotated[int, Field(ge=1)]
    # A skill only found in a bare keyword list (no experience/project context) earns
    # at most this fraction of credit.
    keyword_list_only_credit_cap: Unit
    keyword_density_warning_threshold: Unit


class ScoringConfig(_Strict):
    config_version: str
    algorithm_version: str
    released: date
    description: str
    calibration: Calibration
    ats_compatibility: ATSCompatibilityConfig
    job_match: JobMatchConfig
    matching: MatchingThresholds
    anti_stuffing: AntiStuffingConfig
    excluded_attributes: frozenset[str]

    @model_validator(mode="after")
    def _check(self) -> ScoringConfig:
        for field_name in ("config_version", "algorithm_version"):
            if not SEMVER_RE.match(getattr(self, field_name)):
                raise ValueError(f"{field_name} must be semantic version MAJOR.MINOR.PATCH")
        check_excluded(self.excluded_attributes)
        rule_ids = [
            r.rule_id
            for r in (*self.ats_compatibility.deduction_rules, *self.job_match.deduction_rules)
        ]
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError("deduction rule ids must be unique across the config")
        return self


def _check_rules(rules: list[DeductionRuleConfig], components: set[str], label: str) -> None:
    for rule in rules:
        if rule.component not in components:
            raise ValueError(f"{label}: rule {rule.rule_id} references unknown component")


# ------------------------------------------------------------------------- loading


def config_path(config_dir: Path, version: str) -> Path:
    if not SEMVER_RE.match(version):
        # Also prevents path traversal through the version string.
        raise ConfigurationError("Scoring config version must be MAJOR.MINOR.PATCH.")
    return config_dir / f"v{version}.yaml"


def available_versions(config_dir: Path) -> list[str]:
    versions = []
    for path in config_dir.glob("v*.yaml"):
        candidate = path.stem[1:]
        if SEMVER_RE.match(candidate):
            versions.append(candidate)
    return sorted(versions, key=lambda v: tuple(int(p) for p in v.split(".")))


class _UniqueKeyLoader(yaml.SafeLoader):
    """Plain YAML silently keeps the last of two equal keys, which would hide a category."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        keys = [self.construct_object(key, deep=True) for key, _ in node.value]
        if len(keys) != len(set(keys)):
            raise yaml.YAMLError("duplicate key")
        return super().construct_mapping(node, deep)


def load_scoring_config(config_dir: Path, version: str) -> ScoringConfig:
    """Load and validate a scoring config. Raises ``ConfigurationError`` on any problem."""
    return load_versioned(config_dir, version, ScoringConfig)


def load_versioned(config_dir: Path, version: str, schema: type[ConfigT]) -> ConfigT:
    path = config_path(config_dir, version)
    if not path.is_file():
        raise ConfigurationError(
            f"Scoring config version {version} not found.",
            context={"available": available_versions(config_dir)},
        )
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506 - safe loader
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigurationError(f"Scoring config {version} could not be read.") from exc
    if not isinstance(raw, dict):
        raise ConfigurationError(f"Scoring config {version} must be a mapping.")
    try:
        config = schema.model_validate(raw)
    except ValidationError as exc:
        raise ConfigurationError(
            f"Scoring config {version} is invalid: {exc.error_count()} error(s).",
            context={
                "errors": [".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors()]
            },
        ) from exc
    declared = raw.get("config_version")
    if declared != version:
        raise ConfigurationError(
            f"Scoring config file v{version}.yaml declares version {declared}."
        )
    return config
