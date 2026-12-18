"""POST /api/v1/documents/parse: success payloads, stable error codes, privacy."""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from ats_engine.core.config import Environment, LogFormat, ParserIsolation, Settings
from tests.conftest import SCORING_CONFIG_DIR
from tests.parsing.builders import H, W, docx_bytes, lines_at, pdf_bytes
from tests.security_fixtures import FILLER, build_docx, build_pdf

URL = "/api/v1/documents/parse"
MARKER = "Zyxwvutsrq"  # unusual token used to detect CV content leaking into logs


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "environment": Environment.TEST,
        "log_format": LogFormat.CONSOLE,
        "scoring_config_dir": SCORING_CONFIG_DIR,
        "temp_dir": tmp_path,
        "max_upload_bytes": 1024 * 1024,
        "parser_isolation": ParserIsolation.IN_PROCESS,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[call-arg]


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(_settings(tmp_path)), raise_server_exceptions=False) as c:
        yield c


def cv_pdf() -> bytes:
    return pdf_bytes(
        lambda c: lines_at(
            c,
            50,
            60,
            [
                f"Riley {MARKER}",
                "riley@example.com +1 555-0101",
                "Backend engineer: Python 3.11, C++, PostgreSQL and CI/CD.",
                FILLER[:80],
            ],
        )
    )


def _post(
    client: TestClient, name: str, content: bytes, media: str = "application/octet-stream"
) -> Any:
    return client.post(URL, files={"file": (name, io.BytesIO(content), media)})


def test_parse_pdf(api: TestClient) -> None:
    r = _post(api, "cv.pdf", cv_pdf(), "application/pdf")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "success"
    assert body["page_count"] == 1
    assert "Python 3.11" in body["normalized_text"]
    assert body["blocks"][0]["bbox"] is not None
    assert body["processing"]["parser"] == "pdfplumber-layout"
    assert "score" not in r.text.lower()


def test_parse_docx(api: TestClient) -> None:
    content = docx_bytes(
        lambda d: (d.add_heading("Riley Example", 0), d.add_paragraph("C# and .NET. " + FILLER))
    )
    r = _post(api, "cv.docx", content)
    assert r.status_code == 200, r.text
    assert r.json()["page_count"] is None
    assert "C# and .NET" in r.json()["normalized_text"]


def _scanned() -> bytes:
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    buf = io.BytesIO()
    Image.new("RGB", (300, 400), (230, 230, 230)).save(buf, "PNG")
    buf.seek(0)
    return pdf_bytes(lambda c: c.drawImage(ImageReader(buf), 0, 0, W, H))


@pytest.mark.parametrize(
    ("name", "content", "status", "code"),
    [
        ("cv.txt", b"plain text", 415, "unsupported_file_type"),
        ("cv.pdf", build_docx(), 415, "file_content_mismatch"),
        ("cv.pdf", b"", 422, "empty_document"),
        ("cv.pdf", b"%PDF-1.4\n" + b"0" * (1024 * 1024), 413, "file_too_large"),
        ("cv.pdf", b"%PDF-1.7\ngarbage\n%%EOF", 422, "malformed_document"),
        ("cv.pdf", build_pdf(encrypt="pw-fixture"), 422, "password_protected"),
        ("cv.pdf", build_pdf(31), 413, "page_limit_exceeded"),
        ("cv.pdf", build_pdf(1, text=False), 422, "empty_document"),
        (
            "cv.docx",
            build_docx("<w:p><w:r><w:t>Hi</w:t></w:r></w:p>"),
            422,
            "insufficient_extraction",
        ),
        ("cv.pdf", _scanned(), 422, "ocr_required"),
    ],
)
def test_error_codes(api: TestClient, name: str, content: bytes, status: int, code: str) -> None:
    r = _post(api, name, content)
    assert r.status_code == status, r.text
    error = r.json()["error"]
    assert error["code"] == code
    assert error["request_id"]
    assert "Traceback" not in r.text and "\\" not in error["message"]


def test_ocr_unavailable_and_timeout(tmp_path: Path) -> None:
    settings = _settings(tmp_path, ocr_enabled=True, tesseract_cmd="C:/missing/tesseract.exe")
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        r = _post(c, "cv.pdf", _scanned())
    assert (r.status_code, r.json()["error"]["code"]) == (503, "ocr_unavailable")

    settings = _settings(
        tmp_path, parser_isolation=ParserIsolation.SUBPROCESS, parse_timeout_seconds=0.05
    )
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        r = _post(c, "cv.pdf", cv_pdf())
    assert (r.status_code, r.json()["error"]["code"]) == (504, "parsing_timeout")


def test_missing_file_is_invalid_input(api: TestClient) -> None:
    r = api.post(URL)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_input"


def test_internal_errors_are_opaque(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    service = api.app.state.parsing_service  # type: ignore[attr-defined]

    def boom(*_: Any, **__: Any) -> None:
        raise RuntimeError(f"secret {MARKER} at C:/Users/someone/cv.pdf")

    monkeypatch.setattr(service, "parse_upload", boom)
    r = _post(api, "cv.pdf", cv_pdf())
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert MARKER not in r.text and "someone" not in r.text


def test_cv_content_never_reaches_logs(api: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    assert _post(api, "Riley_Zyxwvutsrq_CV.pdf", cv_pdf()).status_code == 200
    _post(api, "cv.pdf", b"%PDF-1.7\n" + MARKER.encode() + b"\n%%EOF")
    text = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert MARKER not in text
    assert "riley@example.com" not in text
    assert any(getattr(r, "event", None) == "document_parsed" for r in caplog.records)


def test_openapi_documents_endpoint(api: TestClient) -> None:
    spec = api.get("/openapi.json").json()
    op = spec["paths"][URL]["post"]
    assert {"200", "413", "415", "422", "500", "503", "504"} <= set(op["responses"])
    assert "local development" in op["description"]
