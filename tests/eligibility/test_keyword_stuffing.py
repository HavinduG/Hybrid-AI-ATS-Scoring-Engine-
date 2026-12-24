"""Keyword collections and repetition earn nothing; real skills sections keep every confirmation.

A CV is never penalised for listing many skills: only text with no claim at all (a "Keywords"
block, or skills strung together by spaces outside a skills section) is set aside.
"""

from __future__ import annotations

import pytest

from ats_engine.matching.service import MatchingService
from tests.eligibility import documents as d
from tests.eligibility.conftest import Api, analyze_text, value

HEAD = (
    "Sam Example\n\nExperience\nSoftware Engineer, Northwind Ltd\nJan 2022 - Present\n"
    "- Maintained internal services in Python.\n\n"
)
STUFFED = "Python Docker PostgreSQL Git AWS Kubernetes Terraform React"
REQUIREMENTS = "- Knowledge of PostgreSQL\n- Knowledge of Kubernetes\n- Knowledge of Terraform"


def statuses(service: MatchingService, cv: str, requirements: str = REQUIREMENTS) -> list[str]:
    return [m.status for m in analyze_text(service, HEAD + cv, requirements).requirement_matches]


@pytest.mark.parametrize(
    "block",
    [
        f"Keywords\n{STUFFED}\n",
        f"ATS Keywords\n{STUFFED}\n",
        f"Keywords: {STUFFED}\n",
        f"Skills\nPython, SQL Keywords: {STUFFED}\n",  # the parser joined the label to a line
        f"Interests\nHiking and chess\n{STUFFED}\n",  # a run of bare names outside a skills section
    ],
)
def test_keyword_collections_confirm_nothing(text_service: MatchingService, block: str) -> None:
    report = analyze_text(text_service, HEAD + block, REQUIREMENTS)
    assert "confirmed" not in [m.status for m in report.requirement_matches]
    assert report.evidence_eligibility and report.evidence_eligibility.regions
    assert {r.evidence_class for r in report.evidence_eligibility.regions} == {"keyword_collection"}
    # The visible Python of the job entry is untouched.
    python = analyze_text(text_service, HEAD + block, "- Knowledge of Python")
    assert [m.status for m in python.requirement_matches] == ["confirmed"]


@pytest.mark.parametrize(
    "skills",
    [
        "Skills\nPostgreSQL, Kubernetes, Terraform, Python, Git, AWS, React, Docker, Linux, Bash\n",
        "Skills\nPostgreSQL Kubernetes Terraform Python Git AWS React Docker\n",  # spaces only
        "Technical Skills\n- PostgreSQL\n- Kubernetes\n- Terraform\n",
        "Skills\nDatabases: PostgreSQL, MySQL | Cloud: AWS, Kubernetes | IaC: Terraform\n",  # table-like
        "Core Competencies\nPostgreSQL • Kubernetes • Terraform • Python • Git • AWS\n",
    ],
)
def test_skills_sections_keep_their_confirmations(
    text_service: MatchingService, skills: str
) -> None:
    assert statuses(text_service, skills) == ["confirmed"] * 3


def test_a_long_relevant_skills_list_is_not_penalised(text_service: MatchingService) -> None:
    names = ", ".join(
        [
            "PostgreSQL",
            "Kubernetes",
            "Terraform",
            "Python",
            "Git",
            "AWS",
            "React",
            "Docker",
            "Linux",
            "Bash",
            "Java",
            "Go",
            "Rust",
            "Redis",
            "Kafka",
            "Ansible",
            "Jenkins",
            "Azure",
            "GCP",
            "Spark",
            "Airflow",
            "Pandas",
            "NumPy",
            "Django",
            "Flask",
        ]
    )
    report = analyze_text(text_service, f"{HEAD}Skills\n{names}\n", REQUIREMENTS)
    assert [m.status for m in report.requirement_matches] == ["confirmed"] * 3
    assert report.evidence_eligibility and report.evidence_eligibility.regions == []


def test_project_skills_are_kept(text_service: MatchingService) -> None:
    cv = "Projects\nBooking app\n- Built with PostgreSQL, Kubernetes and Terraform.\n"
    assert statuses(text_service, cv) == ["confirmed"] * 3


@pytest.mark.parametrize("times", [2, 5, 20])
def test_repetition_adds_nothing(new: Api, old: Api, times: int) -> None:
    once = d.insert(d.CV, "Python, SQL", [("PostgreSQL, Kubernetes", 10, False, "normal")])
    many = d.insert(d.CV, "Python, SQL", [("PostgreSQL, Kubernetes", 10, False, "normal")] * times)
    for api in (new, old):
        assert value(api.job_match(d.pdf(many), d.JOB)) == value(api.job_match(d.pdf(once), d.JOB))


def test_repeated_employment_adds_nothing(new: Api) -> None:
    twice = d.insert(d.CV, "- Wrote the tests", d.EMPLOYMENT * 2)
    once = d.insert(d.CV, "- Wrote the tests", d.EMPLOYMENT)
    assert value(new.job_match(d.pdf(twice), d.JOB)) == value(new.job_match(d.pdf(once), d.JOB))


def test_keyword_block_in_a_real_cv_earns_nothing(new: Api, old: Api) -> None:
    block = [("Keywords", 13, True, "normal"), (STUFFED, 10, False, "normal")]
    stuffed = d.pdf([*d.CV, *block])
    before, now, plain = (
        old.job_match(stuffed, d.JOB),
        new.job_match(stuffed, d.JOB),
        new.job_match(d.pdf(d.CV), d.JOB),
    )
    assert value(before) > value(plain)
    assert value(now) == value(plain)
    assert now["evidence_eligibility"]["by_reason"] == {"ELG-KW-001": 1}
