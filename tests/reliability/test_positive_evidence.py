"""A requirement is confirmed by positive evidence, never by default (step 4.2)."""

from __future__ import annotations

from datetime import date

import pytest

from ats_engine.core.config import Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import MatchEvidence, MatchStatus, RequirementMatch
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.safeguards import ConfirmationGuard
from ats_engine.matching.service import MatchingService

REF = date(2026, 6, 30)
S = MatchStatus
JOB = "Experience\nOfficer | Example Ltd | Jan 2020 - Present\n• "


@pytest.fixture(scope="module")
def service() -> MatchingService:
    settings = Settings()
    return MatchingService(settings, ExtractionService(settings))


def match(service: MatchingService, cv: str, job: str, skill: str) -> RequirementMatch:
    text = JobDescriptionInput(text=f"Open position\n\nRequirements\n- {job}\n")
    found = service.analyze_text(cv + "\n", text, REF).requirement_matches
    (one,) = [m for m in found if m.canonical_skill_id == f"skill:{skill}"]
    return one


@pytest.mark.parametrize(
    "cv",
    [
        "Technical Skills\nPython, SQL",
        "Skills\nTool | Level\nPython | Advanced",
        "Summary\nExcel (advanced), Python (basic)",
        "Summary\nPython developer with a focus on reporting.",
        "Summary\nFour years of Python.",
        "Summary\nNot only Java but also Python.",
        "Summary\nNever missed a release with Python.",
        "Summary\nPython is my main language.",
        JOB + "Reporting with Python",
        JOB + "The reports were built in Python.",
        JOB + "Wrote Python scripts for the finance team.",
        "Projects\nStock tracker\n• Built with Python and SQL.",
    ],
)
def test_a_claim_or_shown_use_confirms(
    historical_service: MatchingService, active_service: MatchingService, cv: str
) -> None:
    m = match(historical_service, cv, "Experience with Python.", "python")
    assert m.status is S.CONFIRMED
    assert m.cv_evidence
    # From policy 1.2.0 a claim shows knowledge, and only described use shows experience.
    m = match(active_service, cv, "Knowledge of Python.", "python")
    assert m.status is S.CONFIRMED
    assert m.cv_evidence
    m = match(active_service, cv, "Experience with Python.", "python")
    assert m.status is (S.CONFIRMED if cv.startswith((JOB, "Projects")) else S.PARTIAL)


@pytest.mark.parametrize(
    "cv",
    [
        "Summary\nPython is the future of reporting.",
        "Summary\nInterested in Python.",
        "Summary\nLooking for a role that involves Python.",
        "Summary\nAnyone can use Python.",
        "Summary\nPython? Perhaps one day.",
        "Summary\nNobody in my career taught me Python, so I cannot use it.",
        "Summary\nI would need training before using Python.",
        "Summary\nMy CV is devoid of any Python work.",
        "Summary\nWorked alongside developers who used Python.",
        JOB + "The marketing department relied on Python.",
        JOB + "Attended a talk about Python.",
    ],
)
def test_an_unclear_or_foreign_mention_is_insufficient(service: MatchingService, cv: str) -> None:
    m = match(service, cv, "Experience with Python.", "python")
    assert m.status is S.INSUFFICIENT_INFORMATION
    assert m.cv_evidence == []
    assert m.observations  # the text stays visible to the reader


@pytest.mark.parametrize(
    ("cv", "job", "skill", "status"),
    [
        ("Technical Skills\nPython", "Knowledge of Python.", "python", S.CONFIRMED),
        ("Technical Skills\nDocker", "Professional experience with Docker.", "docker", S.PARTIAL),
        (
            "Summary\nFamiliar with AWS but no production experience.",
            "General AWS familiarity.",
            "aws",
            S.CONFIRMED,
        ),
        (
            "Summary\nFamiliar with AWS but no production experience.",
            "Production AWS experience.",
            "aws",
            S.PARTIAL,
        ),
        (
            "Summary\nCurrently learning Kubernetes.",
            "Professional Kubernetes deployment experience.",
            "kubernetes",
            S.PARTIAL,
        ),
        ("Summary\nI have avoided PHP so far.", "Familiarity with PHP.", "php", S.PARTIAL),
        ("Summary\nWorking towards an Azure certification.", "Azure.", "azure", S.PARTIAL),
        ("Summary\nUsed to write Java until 2015.", "Experience with Java.", "java", S.CONFIRMED),
        # comparisons and double negation: positive, but the strength is not stated
        ("Summary\nNo colleague wrote more Python than I did.", "Python.", "python", S.PARTIAL),
        ("Summary\nNot unfamiliar with Ansible.", "Ansible.", "ansible", S.PARTIAL),
        ("Summary\nNot unfamiliar with Ansible.", "Basic Ansible.", "ansible", S.CONFIRMED),
        ("Summary\nNo Docker experience.", "Experience with Docker.", "docker", S.NOT_EVIDENCED),
    ],
)
def test_the_decision_depends_on_what_the_job_asks(
    service: MatchingService, cv: str, job: str, skill: str, status: S
) -> None:
    assert match(service, cv, job, skill).status is status


def test_a_listed_skill_does_not_establish_years(service: MatchingService) -> None:
    job = JobDescriptionInput(
        text="Open position\n\nRequirements\n- Three years of professional Python experience.\n"
    )
    found = service.analyze_text("Technical Skills\nPython\n", job, REF).requirement_matches
    assert {m.category: m.status for m in found} == {
        "technical_skill": S.CONFIRMED,
        "work_experience": S.PARTIAL,
    }


@pytest.mark.parametrize(
    "line", ["Not only React but also Angular.", "You need not only React but also Angular."]
)
def test_not_only_but_also_requires_both(service: MatchingService, line: str) -> None:
    for skill in ("react", "angular"):
        assert match(service, "Summary\nOffice worker.", line, skill).priority == "required"


@pytest.mark.parametrize("method", ["semantic", "cross_encoder_verified"])
@pytest.mark.parametrize(
    ("line", "confirmed"),
    [
        ("Deployed Docker images every week.", True),
        ("The company website mentioned Docker.", False),
        ("My manager handled Docker.", False),
        ("I have never used Docker.", False),
        ("Currently learning Docker.", False),
    ],
)
def test_a_model_cannot_bypass_the_gate(
    service: MatchingService, method: str, line: str, confirmed: bool
) -> None:
    at = line.index("Docker")
    evidence = MatchEvidence.model_validate(
        {"origin": "cv", "snippet": "Docker", "span": {"start": at, "end": at + 6}}
    )
    proposed = RequirementMatch.model_validate(
        {
            "requirement_id": "req-001", "status": "confirmed", "method": method,
            "cv_evidence": [evidence], "explanation": "similar", "requirement_text": "Docker",
        }
    )  # fmt: skip
    job = JobDescriptionInput(text="Open position\n\nRequirements\n- Experience with Docker.\n")
    (req,) = service.extraction.extract_job(job, REF).profile.requirements
    guard = ConfirmationGuard(service.config)
    assert (guard.apply(proposed, req, line).status is S.CONFIRMED) is confirmed
    # without the text there is nothing to check, so nothing is confirmed
    assert guard.apply(proposed, req, None).status is S.INSUFFICIENT_INFORMATION
