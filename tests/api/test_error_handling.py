from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from ats_engine.core.errors import FileTooLargeError, InsufficientInformationError


class _Payload(BaseModel):
    text: str
    count: int


@pytest.fixture
def error_client(app: FastAPI) -> TestClient:
    @app.get("/_test/engine-error")
    async def engine_error() -> None:
        raise FileTooLargeError()

    @app.get("/_test/insufficient")
    async def insufficient() -> None:
        raise InsufficientInformationError()

    @app.get("/_test/crash")
    async def crash() -> None:
        raise RuntimeError("secret CV content jane.doe@example.com")

    @app.post("/_test/validate")
    async def validate(payload: _Payload) -> dict[str, str]:
        return {"ok": payload.text}

    return TestClient(app, raise_server_exceptions=False)


def test_engine_error_maps_to_status_and_code(error_client: TestClient) -> None:
    response = error_client.get("/_test/engine-error")
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "file_too_large"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_insufficient_information_is_explicit(error_client: TestClient) -> None:
    response = error_client.get("/_test/insufficient")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "insufficient_information"


def test_unexpected_error_hides_details(
    error_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR):
        response = error_client.get("/_test/crash")
    assert response.status_code == 500
    body = response.text
    assert "secret" not in body and "jane.doe" not in body
    assert response.json()["error"]["code"] == "internal_error"
    # The log records the exception type, never its message.
    assert not any("jane.doe" in r.getMessage() for r in caplog.records)
    assert any(getattr(r, "error_type", None) == "RuntimeError" for r in caplog.records)


def test_validation_error_does_not_echo_input(error_client: TestClient) -> None:
    sensitive = "Jane Doe, +44 7700 900123"
    response = error_client.post("/_test/validate", json={"text": sensitive, "count": "NaN-x"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_input"
    assert error["details"][0]["loc"] == ["body", "count"]
    assert "Jane" not in response.text and "7700" not in response.text


def test_unknown_route_uses_envelope(client: TestClient) -> None:
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_docs_disabled_in_production() -> None:
    from ats_engine.api.app import create_app
    from ats_engine.core.config import Environment, Settings
    from tests.conftest import SCORING_CONFIG_DIR

    prod = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.PRODUCTION,
        scoring_config_dir=SCORING_CONFIG_DIR,
    )
    with TestClient(create_app(prod)) as prod_client:
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404
        assert prod_client.get("/health").status_code == 200
