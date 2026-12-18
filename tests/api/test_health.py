from __future__ import annotations

from fastapi.testclient import TestClient

from ats_engine import __version__


def test_liveness_returns_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "status": "ok",
        "service": "ATS Scoring Engine",
        "version": __version__,
        "environment": "test",
    }


def test_response_carries_request_id(client: TestClient) -> None:
    response = client.get("/health")
    assert len(response.headers["X-Request-ID"]) >= 8


def test_safe_incoming_request_id_is_propagated(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "abc-12345678"})
    assert response.headers["X-Request-ID"] == "abc-12345678"


def test_unsafe_incoming_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert response.headers["X-Request-ID"] != "bad id\nwith newline"


def test_readiness_reports_config_and_honest_capabilities(client: TestClient) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["scoring_config_version"] == "2.2.0"  # Phase 7.4: the policy of the scores
    assert body["calibration_status"] == "uncalibrated"
    # Phase 2: parsing stages exist; matching stages do not, and the API must say so.
    components = body["components"]
    assert components["pdf_parsing"]["implemented"] is True
    assert components["docx_parsing"]["implemented"] is True
    assert components["ocr"]["implemented"] is True
    assert components["ocr"]["enabled"] is False  # OCR is opt-in
    assert components["information_extraction"]["implemented"] is True
    assert components["semantic_matching"]["implemented"] is True
    assert body["components"]["ocr"]["enabled"] is False
