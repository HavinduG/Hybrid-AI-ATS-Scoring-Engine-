"""POST /api/v1/compatibility/analyze: contract, errors and privacy."""

from __future__ import annotations

import logging
import socket

import pytest
from fastapi.testclient import TestClient

from tests.compatibility.cases import docx, pdf, scanned_cv
from tests.security_fixtures import build_pdf

URL = "/api/v1/compatibility/analyze"


def post(client: TestClient, content: bytes, name: str = "cv.pdf", **data: str):  # type: ignore[no-untyped-def]
    return client.post(URL, files={"file": (name, content, "application/octet-stream")}, data=data)


def test_report_through_the_isolated_worker(client: TestClient) -> None:
    for name, content in (("cv.pdf", pdf()), ("cv.docx", docx())):
        response = post(client, content, name, config_version="1.0.0")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["analysis_status"] == "complete"
        assert body["contains_score"] is False
        assert body["metadata"]["config_version"] == "1.0.0"
        assert body["coverage"]["rules_total"] == len(body["rules"])


def test_unreadable_documents_are_reports(client: TestClient) -> None:
    assert post(client, scanned_cv()).json()["analysis_status"] == "incomplete"
    body = post(client, build_pdf(encrypt="secret")).json()
    assert (body["document_state"], body["analysis_status"]) == ("invalid", "unavailable")
    assert post(client, b"hello", "cv.txt").json()["document_state"] == "unsupported"


def test_request_errors(client: TestClient) -> None:
    assert client.post(URL).status_code == 422
    for version in ("2.0.0", "../../secret", "1.0.0\n"):
        response = post(client, pdf(), config_version=version)
        assert response.status_code == 422, version
        assert "config" in response.text
    assert post(client, b"%PDF-" + b"0" * 1024 * 1024).status_code == 413


def test_no_job_description_is_asked_for(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    schema = spec["paths"][URL]["post"]["requestBody"]["content"]["multipart/form-data"]["schema"]
    fields = spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]["properties"]
    assert set(fields) == {"file", "config_version"}


def test_no_private_text_in_logs_and_no_network(
    client: TestClient, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise AssertionError("network access")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    with caplog.at_level(logging.DEBUG):
        assert post(client, docx(), "Alex Example CV.docx").status_code == 200
    log = "\n".join(str(vars(r)) for r in caplog.records if r.name.startswith("ats_engine"))
    assert "compatibility_analyzed" in log
    for private in ("Alex", "alex.example", "Northwind", "7946"):
        assert private not in log
