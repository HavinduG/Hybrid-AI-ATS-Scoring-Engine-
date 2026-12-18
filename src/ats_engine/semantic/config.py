"""Versioned settings of semantic evidence retrieval (``config/semantic/vX.Y.Z.yaml``)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ats_engine.core.errors import ConfigurationError
from ats_engine.domain.semantic import MatchingMode
from ats_engine.scoring.config import SEMVER_RE
from ats_engine.semantic.models import read_lock

PosInt = Annotated[int, Field(gt=0)]
Seconds = Annotated[float, Field(gt=0, le=600)]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ModelConfig(_Strict):
    name: str
    revision: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    device: Literal["cpu"]
    cpu_threads: Annotated[int, Field(ge=1, le=64)]
    batch_size: Annotated[int, Field(ge=1, le=256)]
    max_tokens: PosInt


class SegmentationConfig(_Strict):
    overlap_tokens: Annotated[int, Field(ge=0)]


class RetrievalConfig(_Strict):
    top_k: Annotated[int, Field(ge=1, le=20)]
    lexical: bool
    reranking: Literal[False]  # rejected models: there is no code path that loads them
    nli: Literal[False]


class SemanticLimits(_Strict):
    max_requirements: PosInt
    max_evidence_units: PosInt
    max_encoded_chars: PosInt
    timeout_seconds: Seconds
    concurrent_requests: Annotated[int, Field(ge=1, le=16)]
    wait_seconds: Seconds


class SemanticConfig(_Strict):
    config_version: str
    calibrated: Literal[False]
    default_mode: MatchingMode
    model: ModelConfig
    segmentation: SegmentationConfig
    retrieval: RetrievalConfig
    advisory_policy: Literal["never_change_status"]
    on_unavailable: Literal["deterministic_report", "error"]
    limits: SemanticLimits

    @model_validator(mode="after")
    def _matches_the_registry(self) -> SemanticConfig:
        lock = read_lock(self.model.name)
        if lock["type"] != "embedding":
            raise ValueError(f"{self.model.name} is not an embedding model")
        if lock["revision"] != self.model.revision:
            raise ValueError("the revision differs from the model registry")
        if self.model.max_tokens > lock["max_sequence_length"]:
            raise ValueError(f"max_tokens is above the limit {lock['max_sequence_length']}")
        if self.segmentation.overlap_tokens >= self.model.max_tokens // 2:
            raise ValueError("overlap_tokens must be below half of max_tokens")
        return self


def load_semantic_config(config_dir: Path, version: str) -> SemanticConfig:
    if not SEMVER_RE.match(version):
        raise ConfigurationError("Semantic config version must be MAJOR.MINOR.PATCH.")
    path = config_dir / f"v{version}.yaml"
    if not path.is_file():
        raise ConfigurationError(f"Semantic config version {version} not found.")
    try:
        config = SemanticConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(f"Semantic config {version} is invalid: {exc}") from exc
    if config.config_version != version:
        raise ConfigurationError(f"Semantic config v{version}.yaml declares another version.")
    return config
