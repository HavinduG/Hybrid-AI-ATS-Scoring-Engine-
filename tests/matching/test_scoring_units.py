"""Phase 7.1: units of a future job match score. No credit is calculated here."""

from __future__ import annotations

from pathlib import Path

import pytest

from ats_engine.domain.job import JobDescriptionInput, JobDescriptionProfile, RequirementPriority
from ats_engine.domain.matching import CandidateJobMatchReport, MatchMethod, MatchStatus
from ats_engine.domain.scoring import MandatoryState
from ats_engine.domain.semantic import HybridMatchReport
from ats_engine.matching.service import MatchingService
from ats_engine.scoring.policy import load_scoring_policy
from ats_engine.scoring.requirements import (
    ScoringUnit,
    mandatory_summary,
    repeated_identities,
    scoring_units,
)
from tests.matching.conftest import REF

POLICY = load_scoring_policy(
    Path(__file__).resolve().parents[2] / "config" / "scoring", "2.0.0"
).job_match
CV = """Jordan Example
jordan@example.com

Work Experience
Software Engineer, Example Ltd
January 2021 - January 2023
- Developed services in Python and PostgreSQL.

Skills
Python, PostgreSQL
"""
Case = tuple[JobDescriptionProfile, CandidateJobMatchReport, list[ScoringUnit]]


def run(service: MatchingService, requirements: str) -> Case:
    job = JobDescriptionInput(text=f"Software Engineer\n\nRequirements\n{requirements}\n")
    profile = service.extraction.extract_job(job, REF).profile
    report = service.analyze_text(CV, job, REF)
    return profile, report, scoring_units(profile, report, POLICY)


def test_every_requirement_is_in_exactly_one_unit(service: MatchingService) -> None:
    job, _, units = run(
        service,
        "- Python is required\n- Java or Go is required\n- Docker and Kubernetes are required\n"
        "- English is preferred\n- Bachelor's degree in Computer Science\n- AWS is a plus",
    )
    counted = [i for u in units for i in u.requirement_ids]
    assert sorted(counted) == sorted(r.requirement_id for r in job.requirements)
    assert len(counted) == len(set(counted))
    assert all(u.categories for u in units)


def test_a_group_is_one_unit_and_keeps_its_logic(service: MatchingService) -> None:
    _, _, units = run(service, "- Python or Java is required")
    (either,) = units
    assert either.relation == "any_of" and len(either.requirement_ids) == 2
    assert either.satisfied is True  # one alternative is enough

    _, _, units = run(service, "- Must have Python and Kubernetes")
    (both,) = units
    assert both.relation == "all_of" and both.satisfied is False
    assert MatchStatus.CONFIRMED in both.member_statuses.values()  # progress, kept apart


def grouped(job: JobDescriptionProfile, relations: dict[str, tuple[str, list[str], int | None]]):  # type: ignore[no-untyped-def]
    """The same job with other groups. Only the structure matters."""
    template = job.groups[0]
    return job.model_copy(
        update={
            "groups": [
                template.model_copy(
                    update={"group_id": g, "relation": r, "member_ids": m, "min_count": n}
                )
                for g, (r, m, n) in relations.items()
            ]
        }
    )


def test_nested_shared_and_circular_groups(service: MatchingService) -> None:
    job, report, _ = run(service, "- Python or Java or Go or Kubernetes is required")
    a, b, c, d = (r.requirement_id for r in job.requirements)
    match = report.group_matches[0]

    def units(groups: dict[str, list[str]]) -> list[ScoringUnit]:
        new = grouped(job, {g: ("any_of", m, None) for g, m in groups.items()})
        matches = [
            match.model_copy(update={"group_id": g, "member_ids": m, "member_statuses": {}})
            for g, m in groups.items()
        ]
        return scoring_units(new, report.model_copy(update={"group_matches": matches}), POLICY)

    nested = units({"inner": [a, b], "outer": ["inner", c]})
    assert [u.unit_id for u in nested] == ["outer", d]
    assert sorted(nested[0].requirement_ids) == sorted([a, b, c])

    shared = units({"g1": [a, b], "g2": [b, c]})
    assert list(repeated_identities(shared).values()) == [["g1", "g2"]]

    circular = units({"g1": ["g2", a], "g2": ["g1", b]})
    assert [u.unit_id for u in circular] == ["g1", c, d]  # nothing vanishes


def test_skill_and_experience_with_it_share_an_identity(service: MatchingService) -> None:
    _, _, units = run(service, "- Python is required\n- 3 years of experience with Python")
    assert {c.value for u in units for c in u.categories} == {"skills", "experience"}
    assert repeated_identities(units) == {"skill:python": [u.unit_id for u in units]}


def test_mandatory_gaps_stay_visible(service: MatchingService) -> None:
    job, report, units = run(
        service,
        "- Must have Python\n- Must have Kubernetes\n- Java is preferred\n- AWS is a plus",
    )
    summary = mandatory_summary(units, job, report)
    required = [r for r in job.requirements if r.priority is RequirementPriority.REQUIRED]
    assert len(summary.requirements) == len(required) == 2
    (met,) = summary.ids(MandatoryState.CONFIRMED)
    (gap,) = summary.ids(MandatoryState.UNSATISFIED)
    entry = {r.unit_id: r for r in summary.requirements}
    assert entry[met].evidence and not entry[met].open_requirements
    assert "Kubernetes" in entry[gap].requirement_texts[0]
    assert "no hiring decision" in summary.note


def test_unmet_condition_is_open_not_failed(service: MatchingService) -> None:
    job, report, units = run(service, "- Must have Kubernetes")
    open_ = [u.model_copy(update={"conditional": True}) for u in units]
    (entry,) = mandatory_summary(open_, job, report).requirements
    assert entry.state == "unresolved"


def test_not_required_never_becomes_mandatory(service: MatchingService) -> None:
    job, report, units = run(service, "- No degree required\n- Python is optional")
    assert mandatory_summary(units, job, report).requirements == []
    assert all(u.priority is not RequirementPriority.REQUIRED for u in units)


def test_semantic_results_cannot_enter(service: MatchingService) -> None:
    job, report, units = run(service, "- Must have Python\n- Must have Kubernetes")
    hybrid = HybridMatchReport.model_construct(**dict(report), semantic="anything")
    assert scoring_units(job, hybrid, POLICY) == units

    first = report.requirement_matches[0]
    for method in (MatchMethod.SEMANTIC, MatchMethod.CROSS_ENCODER_VERIFIED):
        bad = [first.model_copy(update={"method": method}), *report.requirement_matches[1:]]
        with pytest.raises(ValueError, match="must not be scored"):
            scoring_units(job, report.model_copy(update={"requirement_matches": bad}), POLICY)


def test_repeated_keywords_change_nothing(service: MatchingService) -> None:
    text = "Software Engineer\n\nRequirements\n- Must have Python\n- Must have Kubernetes\n"
    job = JobDescriptionInput(text=text)
    profile = service.extraction.extract_job(job, REF).profile
    once, often = (
        scoring_units(profile, service.analyze_text(cv, job, REF), POLICY)
        for cv in (CV, CV + "Python, " * 30 + "Python\n")
    )
    assert [(u.unit_id, u.status) for u in once] == [(u.unit_id, u.status) for u in often]


def test_report_of_another_job_is_refused(service: MatchingService) -> None:
    job, _, _ = run(service, "- Must have Python")
    _, other, _ = run(service, "- Must have Python\n- Must have Kubernetes")
    with pytest.raises(ValueError, match="does not belong"):
        scoring_units(job, other, POLICY)
