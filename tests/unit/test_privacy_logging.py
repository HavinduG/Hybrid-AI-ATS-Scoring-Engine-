from __future__ import annotations

import json
import logging

import pytest

from ats_engine.core.config import LogFormat
from ats_engine.core.logging import (
    ConsoleFormatter,
    JsonFormatter,
    configure_logging,
    request_id_var,
)
from ats_engine.core.privacy import REDACTED, fingerprint, redact_pii


@pytest.mark.parametrize(
    "text",
    [
        "contact jane.doe+cv@example.co.uk now",
        "call +44 7700 900123",
        "call (555) 123-4567",
        "see https://linkedin.com/in/janedoe",
        "see www.example.com/profile",
        "id 123456789",
    ],
)
def test_redact_pii_removes_identifiers(text: str) -> None:
    out = redact_pii(text)
    assert REDACTED in out
    for fragment in ("jane", "7700", "4567", "linkedin", "example.com", "123456789"):
        assert fragment not in out


def test_redact_pii_keeps_ordinary_text() -> None:
    text = "Python 3.11, 5 years experience, 2019-2024"
    assert redact_pii(text) == text


def test_fingerprint_is_stable_and_short() -> None:
    assert fingerprint("abc") == fingerprint(b"abc")
    assert len(fingerprint("abc")) == 12


def _record(msg: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("t", logging.INFO, __file__, 1, msg, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    record.request_id = request_id_var.get()
    return record


def test_json_formatter_redacts_and_whitelists_extras() -> None:
    record = _record(
        "upload from jane@example.com",
        event="upload",
        file_size_bytes=100,
        cv_text="Jane Doe secret CV body",  # not whitelisted -> must be dropped
    )
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == f"upload from {REDACTED}"
    assert payload["event"] == "upload"
    assert payload["file_size_bytes"] == 100
    assert "cv_text" not in payload
    assert "Jane" not in json.dumps(payload)


def test_formatters_never_emit_exception_messages() -> None:
    try:
        raise ValueError("Jane Doe 07700900123")
    except ValueError:
        import sys

        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())
    record.request_id = None
    for formatter in (JsonFormatter(), ConsoleFormatter()):
        out = formatter.format(record)
        assert "Jane" not in out and "07700900123" not in out
        assert "ValueError" in out


def test_configure_logging_is_idempotent() -> None:
    configure_logging("INFO", LogFormat.JSON)
    configure_logging("INFO", LogFormat.CONSOLE)
    ours = [h for h in logging.getLogger().handlers if getattr(h, "_ats_engine_handler", False)]
    assert len(ours) == 1
