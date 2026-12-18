from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from ats_engine.core.errors import ConfigurationError
from ats_engine.scoring.config import (
    CalibrationStatus,
    ScoringConfig,
    available_versions,
    load_scoring_config,
)
from tests.conftest import SCORING_CONFIG_DIR


@pytest.fixture
def raw_config() -> dict[str, Any]:
    data = yaml.safe_load((SCORING_CONFIG_DIR / "v1.0.0.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_shipped_config_is_valid(scoring_config: ScoringConfig) -> None:
    assert scoring_config.config_version == "1.0.0"
    assert scoring_config.calibration.status is CalibrationStatus.UNCALIBRATED
    assert set(scoring_config.ats_compatibility.components) >= {"parseability", "formatting"}
    assert scoring_config.job_match.requirement_credit.partial == 0.5


def test_available_versions_lists_shipped_config() -> None:
    assert "1.0.0" in available_versions(SCORING_CONFIG_DIR)


def test_weights_must_sum_to_one(raw_config: dict[str, Any]) -> None:
    raw_config["job_match"]["components"]["education"]["weight"] = 0.5
    with pytest.raises(ValidationError, match=r"sum to 1\.0"):
        ScoringConfig.model_validate(raw_config)


def test_excluded_attributes_cannot_be_removed(raw_config: dict[str, Any]) -> None:
    raw_config["excluded_attributes"].remove("gender")
    with pytest.raises(ValidationError, match="gender"):
        ScoringConfig.model_validate(raw_config)


def test_partial_credit_cannot_exceed_confirmed(raw_config: dict[str, Any]) -> None:
    raw_config["job_match"]["requirement_credit"]["partial"] = 1.0
    raw_config["job_match"]["requirement_credit"]["confirmed"] = 0.8
    with pytest.raises(ValidationError):
        ScoringConfig.model_validate(raw_config)


def test_semantic_thresholds_ordered(raw_config: dict[str, Any]) -> None:
    raw_config["matching"]["semantic_partial_min_similarity"] = 0.9
    with pytest.raises(ValidationError, match="below the confirmed"):
        ScoringConfig.model_validate(raw_config)


def test_rules_must_reference_known_components(raw_config: dict[str, Any]) -> None:
    raw_config["ats_compatibility"]["deduction_rules"][0]["component"] = "nonexistent"
    with pytest.raises(ValidationError, match="unknown component"):
        ScoringConfig.model_validate(raw_config)


def test_duplicate_rule_ids_rejected(raw_config: dict[str, Any]) -> None:
    rules = raw_config["ats_compatibility"]["deduction_rules"]
    rules.append(copy.deepcopy(rules[0]))
    with pytest.raises(ValidationError, match="unique"):
        ScoringConfig.model_validate(raw_config)


def test_calibrated_status_requires_provenance(raw_config: dict[str, Any]) -> None:
    raw_config["calibration"] = {"status": "calibrated"}
    with pytest.raises(ValidationError, match="dataset_id"):
        ScoringConfig.model_validate(raw_config)


def test_unknown_keys_rejected(raw_config: dict[str, Any]) -> None:
    raw_config["llm_score_override"] = True
    with pytest.raises(ValidationError):
        ScoringConfig.model_validate(raw_config)


def test_missing_version_raises_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_scoring_config(SCORING_CONFIG_DIR, "9.9.9")


@pytest.mark.parametrize("version", ["../secrets", "1.0", "v1.0.0", "1.0.0/../x"])
def test_malformed_version_rejected(version: str) -> None:
    with pytest.raises(ConfigurationError, match=r"MAJOR\.MINOR\.PATCH"):
        load_scoring_config(SCORING_CONFIG_DIR, version)


def test_file_version_must_match_declared(tmp_path: Path, raw_config: dict[str, Any]) -> None:
    (tmp_path / "v2.0.0.yaml").write_text(yaml.safe_dump(raw_config), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="declares version"):
        load_scoring_config(tmp_path, "2.0.0")


def test_invalid_file_raises_configuration_error(tmp_path: Path) -> None:
    (tmp_path / "v1.0.0.yaml").write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_scoring_config(tmp_path, "1.0.0")


def test_app_refuses_to_start_with_bad_config(tmp_path: Path) -> None:
    from ats_engine.api.app import create_app
    from ats_engine.core.config import Settings

    bad = Settings(_env_file=None, scoring_config_dir=tmp_path)  # type: ignore[call-arg]
    with pytest.raises(ConfigurationError):
        create_app(bad)
