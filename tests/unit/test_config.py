from __future__ import annotations

import pytest
from pydantic import ValidationError

from ats_engine.core.config import Environment, Settings, get_settings


def test_defaults_are_safe() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.ocr_enabled is False
    assert s.semantic_matching_enabled is False
    assert s.allowed_extensions == (".docx", ".pdf")
    assert s.max_upload_bytes == 10 * 1024 * 1024
    assert s.host == "127.0.0.1"


def test_environment_variables_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATS_ENVIRONMENT", "production")
    monkeypatch.setenv("ATS_MAX_UPLOAD_BYTES", "2048")
    monkeypatch.setenv("ATS_LOG_LEVEL", "debug")
    s = get_settings()
    assert s.environment is Environment.PRODUCTION
    assert s.is_production
    assert s.max_upload_bytes == 2048
    assert s.log_level == "DEBUG"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("log_level", "LOUD"),
        ("max_upload_bytes", 0),
        ("max_upload_bytes", 500 * 1024 * 1024),
        ("port", 70000),
        ("allowed_extensions", (".exe",)),
    ],
)
def test_invalid_values_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})  # type: ignore[call-arg, arg-type]


def test_settings_are_immutable() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        s.max_pages = 1  # type: ignore[misc]
