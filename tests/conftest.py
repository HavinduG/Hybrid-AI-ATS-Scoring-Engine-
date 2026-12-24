from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from ats_engine.core.config import Environment, LogFormat, Settings, get_settings
from ats_engine.matching.service import MatchingService
from ats_engine.scoring.config import ScoringConfig, load_scoring_config

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Settings() reads ./.env unless told otherwise. Tests never do: session fixtures and module
# constants are built before any function fixture, so this is set once, at import. A test that
# wants a file passes _env_file.
Settings.model_config["env_file"] = None
SCORING_CONFIG_DIR = PROJECT_ROOT / "config" / "scoring"


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Prevent a developer's ATS_* env vars / .env from leaking into tests."""
    import os

    for key in list(os.environ):
        if key.startswith("ATS_"):
            monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        log_format=LogFormat.CONSOLE,
        scoring_config_dir=SCORING_CONFIG_DIR,
        temp_dir=tmp_path,
        max_upload_bytes=1024 * 1024,
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def historical_service() -> MatchingService:
    from tests.versions import HISTORICAL, matching_service

    return matching_service(HISTORICAL)


@pytest.fixture(scope="session")
def active_service() -> MatchingService:
    from tests.versions import ACTIVE, matching_service

    return matching_service(ACTIVE)


@pytest.fixture(scope="session")
def scoring_config() -> ScoringConfig:
    return load_scoring_config(SCORING_CONFIG_DIR, "1.0.0")
