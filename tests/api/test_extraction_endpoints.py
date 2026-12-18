"""POST /api/v1/documents/extract and /api/v1/jobs/extract."""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from tests.api.test_documents_endpoint import MARKER, _settings
from tests.parsing.builders import lines_at, pdf_bytes
from tests.security_fixtures import build_docx

DOC_URL = "/api/v1/documents/extract"
JOB_URL = "/api/v1/jobs/extract"
EMAIL = "zyx.sample@example.com"
PHONE = "+1 555 010 0177"


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(_settings(tmp_path, max_job_description_chars=2000)),
                    raise_server_exceptions=False) as c:  # fmt: skip
        yield c


def cv_pdf() -> bytes:
    return pdf_bytes(
        lambda c: lines_at(
            c, 50, 60,
            [f"Riley {MARKER}", f"{EMAIL} | {PHONE}", "", "EXPERIENCE",
             "Data Engineer | Sample Data Ltd | Feb 2020 - Present",
             "- Built pipelines with Python and Apache Spark.", "", "SKILLS", "Python, SQL, Airflow"],
            leading=14,
        )
    )  # fmt: skip


def post_cv(api: TestClient, content: bytes, name: str = "cv.pdf", **params: str) -> object:
    return api.post(DOC_URL, files={"file": (name, io.BytesIO(content), "application/pdf")},
                    params=params)  # fmt: skip


def test_extract_document(api: TestClient) -> None:
    r = post_cv(api, cv_pdf(), reference_date="2026-01-01")
    assert r.status_code == 200, r.text  # type: ignore[attr-defined]
    body = r.json()  # type: ignore[attr-defined]
    ids = {s["skill_id"] for s in body["profile"]["skills"]}
    assert {"skill:python", "skill:sql", "skill:spark"} <= ids
    emp = body["profile"]["employment"][0]
    assert emp["job_title"] == "Data Engineer"
    assert emp["employer"] == "Sample Data Ltd"
    assert body["metadata"]["reference_date"] == "2026-01-01"
    assert "score" not in r.text.lower()  # type: ignore[attr-defined]


def test_contact_redacted_by_default(api: TestClient) -> None:
    r = post_cv(api, cv_pdf())
    body = r.json()  # type: ignore[attr-defined]
    assert body["contact"]["is_redacted"] is True
    assert EMAIL not in r.text and PHONE not in r.text  # type: ignore[attr-defined]
    full = post_cv(api, cv_pdf(), include_contact="true").json()  # type: ignore[attr-defined]
    assert full["contact"]["emails"] == [EMAIL]


def test_extract_reuses_parser_errors(api: TestClient) -> None:
    r = post_cv(api, build_docx(), name="cv.pdf")
    assert r.status_code == 415  # type: ignore[attr-defined]
    assert r.json()["error"]["code"] == "file_content_mismatch"  # type: ignore[attr-defined]


def test_extraction_logs_contain_no_cv_content(
    api: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    post_cv(api, cv_pdf(), include_contact="true")
    logged = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    for secret in (MARKER, EMAIL, "555 010", "Sample Data Ltd", "Riley"):
        assert secret not in logged
    assert any(getattr(r, "event", None) == "document_extracted" for r in caplog.records)


def test_extract_job(api: TestClient) -> None:
    text = "Requirements\n- 3+ years of experience with Python.\n- Experience with AWS or Azure.\n"
    r = api.post(JOB_URL, json={"text": text, "reference_date": "2026-01-01"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert any(q["canonical_skill_id"] == "skill:python" for q in body["profile"]["requirements"])
    assert body["profile"]["groups"][0]["relation"] == "any_of"
    assert "score" not in r.text.lower()


@pytest.mark.parametrize(
    ("payload", "status", "code"),
    [
        ({"text": "x" * 2001}, 413, "resource_limit_exceeded"),
        ({"text": "   "}, 422, "invalid_input"),
        ({"text": ""}, 422, None),
        ({"text": "Requirements", "unexpected": 1}, 422, None),
    ],
)
def test_job_input_errors(
    api: TestClient, payload: dict[str, object], status: int, code: str | None
) -> None:
    r = api.post(JOB_URL, json=payload)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["error"]["code"] == code


def test_job_text_never_logged(api: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    api.post(JOB_URL, json={"text": f"Requirements\n- Python {MARKER}\n"})
    logged = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert MARKER not in logged
