from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ats_engine.core.errors import ConfigurationError
from ats_engine.parsing.config import load_parsing_config
from tests.conftest import PROJECT_ROOT

CONFIG_DIR = PROJECT_ROOT / "config" / "parsing"


def test_shipped_config_loads() -> None:
    cfg = load_parsing_config(CONFIG_DIR, "1.0.0")
    assert cfg.config_version == "1.0.0"
    assert cfg.scanned_detection.min_text_chars > 0
    assert cfg.ocr.dpi >= 150


def _write(tmp_path: Path, data: dict[str, object]) -> Path:
    (tmp_path / "v1.0.0.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    return tmp_path


def test_invalid_configs_fail_fast(tmp_path: Path) -> None:
    base = yaml.safe_load((CONFIG_DIR / "v1.0.0.yaml").read_text(encoding="utf-8"))
    with pytest.raises(ConfigurationError):
        load_parsing_config(tmp_path, "1.0.0")  # missing file
    with pytest.raises(ConfigurationError):
        load_parsing_config(CONFIG_DIR, "latest")  # not semver
    bad = {**base, "unexpected": 1}
    with pytest.raises(ConfigurationError):
        load_parsing_config(_write(tmp_path, bad), "1.0.0")
    bad = {**base, "config_version": "9.9.9"}
    with pytest.raises(ConfigurationError):
        load_parsing_config(_write(tmp_path, bad), "1.0.0")
    bad = {
        **base,
        "scanned_detection": {**base["scanned_detection"], "decorative_max_image_ratio": 0.9},
    }
    with pytest.raises(ConfigurationError):
        load_parsing_config(_write(tmp_path, bad), "1.0.0")
