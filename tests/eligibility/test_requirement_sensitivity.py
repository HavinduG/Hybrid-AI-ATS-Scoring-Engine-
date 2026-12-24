"""What a piece of evidence establishes depends on what the requirement asks for (step 8.3 §6).

A listed skill confirms knowledge, not professional use and not a duration. Described work
confirms practical use. A university project is project experience, not employment. No
proficiency or duration is invented, and basic knowledge never needs a job.
"""

from __future__ import annotations

import pytest

from ats_engine.domain.matching import RequirementMatch
from ats_engine.matching.service import MatchingService
from tests.eligibility.conftest import analyze_text

HEAD = (
    "Sam Example\n\nExperience\nSoftware Engineer, Northwind Ltd\nJan 2022 - Present\n"
    "- Maintained internal services.\n\n"
)
LISTED = "Skills\nPython, SQL\n"
LEARNING = "Summary\nCurrently learning React.\n"
DASHBOARDS = "Experience\nDeveloper, Acme\nJan 2023 - Present\n- Developed React dashboards for sales teams.\n"
EXPERT = "Summary\nExpert in Docker.\n"
PROJECT = "Projects\nUniversity project: built a booking app using Docker.\n"


def skill_match(service: MatchingService, cv: str, requirement: str) -> RequirementMatch:
    report = analyze_text(service, HEAD + cv, f"- {requirement}")
    found = [m for m in report.requirement_matches if m.category == "technical_skill"]
    assert len(found) == 1, [(m.category, m.status) for m in report.requirement_matches]
    return found[0]


@pytest.mark.parametrize(
    ("cv", "requirement", "status", "rule"),
    [
        (LISTED, "Knowledge of Python", "confirmed", "MAT-SK-001"),
        (LISTED, "Python", "confirmed", "MAT-SK-001"),
        (LISTED, "Professional Python experience", "partial", "MAT-SG-005"),
        (LISTED, "Experience with Python", "partial", "MAT-SG-009"),
        (LEARNING, "Professional experience with React", "partial", None),
        (DASHBOARDS, "Experience with React", "confirmed", "MAT-SK-001"),
        (EXPERT, "Docker", "confirmed", "MAT-SK-001"),
        (PROJECT, "Practical Docker experience", "confirmed", "MAT-SK-001"),
        (PROJECT, "Professional Docker experience", "partial", "MAT-SG-010"),
    ],
)
def test_evidence_meets_what_is_asked(
    text_service: MatchingService, cv: str, requirement: str, status: str, rule: str | None
) -> None:
    m = skill_match(text_service, cv, requirement)
    assert m.status == status, m.explanation
    if rule:
        assert rule in m.rule_ids


@pytest.mark.parametrize(
    ("cv", "requirement"),
    [(LISTED, "3 years of Python experience"), (EXPERT, "5 years of Docker experience")],
)
def test_a_duration_is_never_invented(
    text_service: MatchingService, cv: str, requirement: str
) -> None:
    report = analyze_text(text_service, HEAD + cv, f"- {requirement}")
    duration = [m for m in report.requirement_matches if m.category == "work_experience"]
    assert duration and duration[0].status == "partial"
    assert "MAT-EX-021" in duration[0].rule_ids  # present, but no duration is stated


def test_described_work_is_classed_as_professional(text_service: MatchingService) -> None:
    m = skill_match(text_service, DASHBOARDS, "Experience with React")
    classes = {e.eligibility.evidence_class for e in m.cv_evidence if e.eligibility}
    assert "professional_experience" in classes


def test_a_university_project_is_classed_as_a_project(text_service: MatchingService) -> None:
    m = skill_match(text_service, PROJECT, "Practical Docker experience")
    classes = {e.eligibility.evidence_class for e in m.cv_evidence if e.eligibility}
    assert classes == {"project_experience"}


def test_a_listed_skill_is_classed_as_self_reported(text_service: MatchingService) -> None:
    m = skill_match(text_service, LISTED, "Knowledge of Python")
    assert {e.eligibility.evidence_class for e in m.cv_evidence if e.eligibility} == {
        "self_reported_skill"
    }
    assert all(e.eligibility and e.eligibility.state == "eligible" for e in m.cv_evidence)


def test_basic_knowledge_needs_no_job(text_service: MatchingService) -> None:
    """A graduate with a skills list and no employment keeps the confirmation."""
    cv = "Sam Example\n\nEducation\nBSc Computing, University of Examplia\n2022 - 2025\n\n" + LISTED
    report = analyze_text(text_service, cv, "- Knowledge of Python")
    assert [m.status for m in report.requirement_matches] == ["confirmed"]
