"""Every hostile / malformed fixture must fail safely with its stable error code."""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

import pytest

from ats_engine.core.config import Environment, LogFormat, ParserIsolation, Settings
from ats_engine.core.errors import ATSEngineError
from ats_engine.parsing.service import DocumentParsingService, ensure_usable
from tests.conftest import SCORING_CONFIG_DIR
from tests.security_fixtures import SecurityFixture, security_fixtures

MAX_UPLOAD = 1024 * 1024
MAX_PAGES = 30
FIXTURES = security_fixtures(MAX_UPLOAD, MAX_PAGES)


@pytest.mark.parametrize("fixture", FIXTURES, ids=[f.name for f in FIXTURES])
def test_security_fixture(
    fixture: SecurityFixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolation = (
        ParserIsolation.SUBPROCESS
        if "parse_timeout_seconds" in fixture.settings_overrides
        else ParserIsolation.IN_PROCESS
    )
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        log_format=LogFormat.CONSOLE,
        scoring_config_dir=SCORING_CONFIG_DIR,
        temp_dir=tmp_path,
        max_upload_bytes=MAX_UPLOAD,
        max_pages=MAX_PAGES,
        parser_isolation=isolation,
        **fixture.settings_overrides,  # type: ignore[arg-type]
    )

    def no_network(*_: Any, **__: Any) -> None:
        raise AssertionError("network access attempted while parsing")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    service = DocumentParsingService(settings)
    got, message, findings = None, "", set()
    try:
        doc = ensure_usable(service.parse_upload(fixture.filename, fixture.build()))
        findings = {f.rule_id for f in doc.findings}
    except ATSEngineError as exc:
        got, message = exc.code.value, exc.message
    if got is not None:
        assert "Traceback" not in message
        assert str(tmp_path) not in message
    assert got == fixture.expected_error, fixture.description
    if fixture.expected_finding:
        assert fixture.expected_finding in findings
    assert list(tmp_path.iterdir()) == []  # the temporary copy is always removed
