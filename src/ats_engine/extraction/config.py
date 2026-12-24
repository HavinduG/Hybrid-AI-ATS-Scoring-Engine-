"""Versioned extraction configuration (``config/extraction/vX.Y.Z.yaml``)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ats_engine.core.errors import ConfigurationError
from ats_engine.scoring.config import SEMVER_RE

Positive = Annotated[float, Field(gt=0.0)]
PosInt = Annotated[int, Field(gt=0)]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class LimitsConfig(_Strict):
    max_text_chars: PosInt  # CV text handed to extraction
    max_job_description_chars: PosInt
    max_lines: PosInt
    timeout_seconds: Positive  # cooperative deadline checked between steps and lines
    max_occurrences_per_skill: PosInt  # stored occurrences (all are counted)


class FuzzyConfig(_Strict):
    enabled: bool
    # Only aliases at least this long (characters, spaces excluded) are fuzzy-matched;
    # short or ambiguous names never are.
    min_alias_chars: PosInt
    min_similarity: Annotated[float, Field(ge=80, le=100)]
    # Fuzzy matching only compares n-grams whose first character equals the alias's.
    max_ngram_tokens: PosInt


class SkillsConfig(_Strict):
    context_window_tokens: PosInt  # cue search window (same clause only)
    ambiguous_neighbour_window: PosInt  # tokens around an ambiguous name to find tech context


class SectionsConfig(_Strict):
    max_heading_words: PosInt
    max_heading_chars: PosInt


class CorrectionsConfig(_Strict):
    """Step 8.5. The two parts can be switched on separately to compare them."""

    job_statements: bool  # headings, priorities, conditions, nested groups, completeness
    cv_records: bool  # stated skill levels, subject-first degrees, certificates in prose and exams
    # Step 8.6: more date forms, bracketed job types, stated length of internships.
    experience: bool = False


class ExtractionConfig(_Strict):
    config_version: str
    description: str = ""
    # Fixed reference date for durations and "expired"; None = the caller supplies one
    # (the API uses the request date; evaluation always passes a fixed date).
    reference_date: date | None = None
    limits: LimitsConfig
    fuzzy: FuzzyConfig
    skills: SkillsConfig
    sections: SectionsConfig
    corrections: CorrectionsConfig | None = None  # None: the rules of configuration 1.0.0

    @model_validator(mode="after")
    def _check_version(self) -> ExtractionConfig:
        if not SEMVER_RE.match(self.config_version):
            raise ValueError("config_version must be MAJOR.MINOR.PATCH")
        return self


def load_extraction_config(config_dir: Path, version: str) -> ExtractionConfig:
    if not SEMVER_RE.match(version):
        raise ConfigurationError("Extraction config version must be MAJOR.MINOR.PATCH.")
    path = config_dir / f"v{version}.yaml"
    if not path.is_file():
        raise ConfigurationError(f"Extraction config version {version} not found.")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        config = ExtractionConfig.model_validate(raw)
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(f"Extraction config {version} is invalid.") from exc
    if config.config_version != version:
        raise ConfigurationError(f"Extraction config v{version}.yaml declares another version.")
    return config
