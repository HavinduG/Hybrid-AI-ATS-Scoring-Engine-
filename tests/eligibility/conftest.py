"""Fixtures for evidence eligibility (matching 1.2.0, scoring 2.3.0). All documents are synthetic.

``new`` runs the policies of step 8.3, ``old`` the frozen ones of Phase 7.5 (1.1.0 / 2.2.0), so a
test can show both that a manipulation worked before and that it earns nothing now.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from ats_engine.core.config import Environment, ParserIsolation, Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import CandidateJobMatchReport
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService

REF = "2026-06-30"
NEW = {"matching_config_version": "1.2.0", "scoring_config_version": "2.3.0"}
OLD = {"matching_config_version": "1.1.0", "scoring_config_version": "2.2.0"}


def settings_for(tmp: Path, **values: Any) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        parser_isolation=ParserIsolation.IN_PROCESS,
        temp_dir=tmp,
        **values,
    )


class Api:
    def __init__(self, client: TestClient) -> None:
        self.client = client

    def post(
        self, path: str, content: bytes, job: str | None, name: str = "cv.pdf", **form: str
    ) -> dict[str, Any]:
        data = {"reference_date": REF, **form}
        if job is not None:
            data["job_description"] = job
        r = self.client.post(
            f"/api/v1/{path}",
            files={"file": (name, content, "application/octet-stream")},
            data=data,
        )
        assert r.status_code == 200, r.text
        body: dict[str, Any] = r.json()
        return body

    def job_match(self, content: bytes, job: str, name: str = "cv.pdf") -> dict[str, Any]:
        return self.post("scoring/job-match", content, job, name)

    def matching(self, content: bytes, job: str, name: str = "cv.pdf") -> dict[str, Any]:
        return self.post("matching/analyze", content, job, name)


def _api(tmp: Path, **values: Any) -> Iterator[Api]:
    with TestClient(create_app(settings_for(tmp, **values))) as client:
        yield Api(client)


@pytest.fixture(scope="module")
def new(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Api]:
    yield from _api(tmp_path_factory.mktemp("new"), **NEW)


@pytest.fixture(scope="module")
def old(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Api]:
    yield from _api(tmp_path_factory.mktemp("old"), **OLD)


@pytest.fixture(scope="session")
def text_service() -> MatchingService:
    settings = Settings(_env_file=None, environment=Environment.TEST, **NEW)  # type: ignore[call-arg]
    return MatchingService(settings, ExtractionService(settings))


def analyze_text(service: MatchingService, cv: str, requirements: str) -> CandidateJobMatchReport:
    job = f"Software Engineer\n\nRequirements\n{requirements}\n"
    return service.analyze_text(cv, JobDescriptionInput(text=job), date(2026, 6, 30))


def value(body: dict[str, Any]) -> float | None:
    v = body["job_match"]["value"]
    return None if v is None else round(v, 6)


def lower(body: dict[str, Any]) -> float | None:
    """The score if every open criterion were unmet: what the evidence has actually earned."""
    jm = body["job_match"]
    if jm["bounds"] is not None:
        return round(jm["bounds"]["lower"], 6)
    return value(body)


def statuses(report: dict[str, Any]) -> dict[str, str]:
    return {m["requirement_text"]: m["status"] for m in report["requirement_matches"]}
