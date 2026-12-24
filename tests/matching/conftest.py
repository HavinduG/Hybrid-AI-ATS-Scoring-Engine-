"""Shared fixtures for matching tests. All CV/JD text is synthetic."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest

from ats_engine.core.config import Environment, Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import CandidateJobMatchReport, RequirementMatch
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService

REF = date(2026, 6, 30)
Analyze = Callable[..., CandidateJobMatchReport]


@pytest.fixture(scope="session")
def service() -> MatchingService:
    settings = Settings(environment=Environment.TEST)
    return MatchingService(settings, ExtractionService(settings))


def analyzer(service: MatchingService) -> Analyze:
    def run(
        cv: str, requirements: str, title: str = "Software Engineer"
    ) -> CandidateJobMatchReport:
        job = f"{title}\n\nRequirements\n{requirements}\n"
        return service.analyze_text(cv, JobDescriptionInput(text=job), REF)

    return run


@pytest.fixture(scope="session")
def analyze(service: MatchingService) -> Analyze:
    return analyzer(service)


@pytest.fixture(scope="session")
def analyze_historical(historical_service: MatchingService) -> Analyze:
    return analyzer(historical_service)


@pytest.fixture(scope="session")
def analyze_active(active_service: MatchingService) -> Analyze:
    return analyzer(active_service)


def only(report: CandidateJobMatchReport, category: str) -> RequirementMatch:
    found = [m for m in report.requirement_matches if m.category == category]
    assert len(found) == 1, [(m.category, m.requirement_text) for m in report.requirement_matches]
    return found[0]


def skill(report: CandidateJobMatchReport, skill_id: str) -> RequirementMatch:
    return next(m for m in report.requirement_matches if m.canonical_skill_id == skill_id)
