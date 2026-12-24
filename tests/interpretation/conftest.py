"""Fixtures for evidence interpretation (matching 1.3.0). All CVs are synthetic.

``decide(cv, requirement)`` returns the target requirement's match under 1.3.0; ``legacy`` runs
the same text under 1.2.0, so a test can show what changed and that the old policy did not. Both
read the CV with extraction 1.0.0, as in step 8.4; ``active`` uses the active versions.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

import pytest

from ats_engine.core.config import Environment, Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import RequirementMatch
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService

REF = date(2026, 6, 30)
JOB_HEAD = "Officer, Northwind Ltd\nJan 2020 - Present\n"
Decide = Callable[..., RequirementMatch]


def service(version: str, extraction: str = "1.0.0") -> MatchingService:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        matching_config_version=version,
        extraction_config_version=extraction,
    )
    return MatchingService(settings, ExtractionService(settings))


def cv_text(statement: str, section: str = "Experience") -> str:
    """A small CV with ``statement`` as a job bullet, or as the body of another section."""
    body = f"{JOB_HEAD}- {statement}" if section == "Experience" else statement
    tail = "" if section == "Experience" else f"\n\nExperience\n{JOB_HEAD}- Kept records."
    return f"Sam Example\n\n{section}\n{body}{tail}\n"


def _decider(svc: MatchingService) -> Decide:
    def decide(cv: str, requirement: str, *, raw: bool = False, **_: Any) -> RequirementMatch:
        text = cv if raw else cv_text(cv)
        report = svc.analyze_text(
            text, JobDescriptionInput(text=f"Role\n\nRequirements\n- {requirement}\n"), REF
        )
        assert report.requirement_matches, requirement
        order = {"education": 0, "certification": 0, "work_experience": 2}
        return sorted(report.requirement_matches, key=lambda m: order.get(m.category or "", 1))[0]

    return decide


@pytest.fixture(scope="session")
def decide() -> Decide:
    return _decider(service("1.3.0"))


@pytest.fixture(scope="session")
def active(active_service: MatchingService) -> Decide:
    return _decider(active_service)


@pytest.fixture(scope="session")
def legacy() -> Decide:
    return _decider(service("1.2.0"))
