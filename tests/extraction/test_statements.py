"""Job description statements read with extraction configuration 1.1.0 (step 8.5)."""

from __future__ import annotations

from typing import Any

import pytest

from ats_engine.core.config import Environment, Settings
from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult
from ats_engine.extraction.service import ExtractionService
from ats_engine.extraction.text import evidence_is_valid
from tests.extraction.conftest import REF


def service_for(version: str) -> ExtractionService:
    return ExtractionService(
        Settings(_env_file=None, environment=Environment.TEST, extraction_config_version=version)  # type: ignore[call-arg]
    )


@pytest.fixture(scope="module")
def service() -> ExtractionService:
    return service_for("1.1.0")


def read(service: ExtractionService, text: str) -> JobExtractionResult:
    return service.extract_job(JobDescriptionInput(text=text), REF)


def one(
    service: ExtractionService, line: str, heading: str = "Requirements"
) -> JobExtractionResult:
    return read(service, f"{heading}\n- {line}\n")


def names(result: JobExtractionResult) -> dict[str, str]:
    """Name -> priority."""
    return {
        r.canonical_name or r.certification or r.language or r.qualification or r.original_text: r.priority.value
        for r in result.profile.requirements
    }  # fmt: skip


def tree(result: JobExtractionResult) -> list[Any]:
    """Groups that stand in no other group, by member name."""
    p = result.profile
    named = {r.requirement_id: r.canonical_name or r.original_text for r in p.requirements}
    groups = {g.group_id: g for g in p.groups}

    def build(gid: str) -> Any:
        g = groups[gid]
        head = g.relation.value if g.min_count is None else f"{g.min_count} of"
        return (head, [build(m) if m in groups else named[m] for m in g.member_ids])

    inner = {m for g in p.groups for m in g.member_ids}
    return [build(g) for g in groups if g not in inner]


# ------------------------------------------------------------------- requirements keep qualifiers
@pytest.mark.parametrize(
    ("line", "name", "depth", "level"),
    [
        ("Knowledge of React", "React", "knowledge", None),
        ("Familiarity with Docker", "Docker", "familiarity", None),
        ("Hands-on experience with AWS", "AWS", "practical", None),
        ("Professional experience building REST APIs", "REST API", "professional", None),
        ("Working knowledge of Linux", "Linux", "knowledge", "Working knowledge"),
        ("Advanced Excel proficiency", "Microsoft Excel", None, "Advanced"),
        ("Python at an advanced level", "Python", None, "advanced"),
    ],
)
def test_the_kind_of_knowledge_is_kept(
    service: ExtractionService, line: str, name: str, depth: str | None, level: str | None
) -> None:
    (req,) = one(service, line).profile.requirements
    assert (req.canonical_name, req.priority.value) == (name, "required")
    assert req.qualifiers is not None
    assert (req.qualifiers.depth, req.qualifiers.level) == (depth, level)


# ------------------------------------------------------------------------------------ priority
@pytest.mark.parametrize(
    ("heading", "line", "expected"),
    [
        ("Required Qualifications", "Python", {"Python": "required"}),
        ("Nice to Have", "Docker", {"Docker": "preferred"}),
        ("Bonus skills", "Docker", {"Docker": "preferred"}),
        ("Optional qualifications", "Docker", {"Docker": "optional"}),
        ("**Must have:**", "Docker", {"Docker": "required"}),
        ("### Desirable skills", "Docker", {"Docker": "preferred"}),
        ("Requirements", "React is essential", {"React": "required"}),
        ("Requirements", "Java knowledge would be an advantage", {"Java": "preferred"}),
        ("Requirements", "React is not mandatory but would be beneficial", {"React": "preferred"}),
        ("Preferred Qualifications", "Python is essential", {"Python": "required"}),
        ("Requirements", "SQL is required, Docker is preferred", {"SQL": "required", "Docker": "preferred"}),
        ("Requirements", "SQL, Docker (preferred)", {"SQL": "required", "Docker": "preferred"}),
        ("Requirements", "SQL, Docker is a plus", {"SQL": "required", "Docker": "preferred"}),
        ("Requirements", "Docker is required and preferred", {"Docker": "ambiguous"}),
        ("Skills", "Docker", {"Docker": "unspecified"}),
        # both read correctly by 1.0.0 (reliability_v1)
        ("Requirements", "Bonus points for Terraform.", {"Terraform": "preferred"}),
        ("Requirements", "We cannot consider applicants without Python.", {"Python": "required"}),
        # removal of a requirement, removal of its mandatory status, and no removal at all
        ("Requirements", "Docker experience is not required", {"Docker": "not_required"}),
        ("Requirements", "You do not need to know Java", {"Java": "not_required"}),
        ("Requirements", "We are not looking for Kubernetes experts", {"Kubernetes": "not_required"}),
        ("Requirements", "You won't need any prior SAP knowledge", {"SAP": "not_required"}),
        ("Requirements", "Not only React but also Angular", {"React": "required", "Angular": "required"}),
        ("Requirements", "Docker is not required, but SQL is", {"Docker": "not_required", "SQL": "required"}),
        ("Requirements", "AWS certification is unnecessary", {"AWS": "not_required"}),
        ("Requirements", "AWS certification is desirable", {"AWS": "preferred"}),
    ],
)  # fmt: skip
def test_priority(
    service: ExtractionService, heading: str, line: str, expected: dict[str, str]
) -> None:
    assert names(one(service, line, heading)) == expected


def test_minimum_is_a_quantity_and_not_a_priority(service: ExtractionService) -> None:
    length, skill = one(
        service, "Minimum three years of Java", "Preferred Qualifications"
    ).profile.requirements
    assert length.experience is not None and length.experience.min_years == 3
    assert length.priority.value == skill.priority.value == "preferred"


# ------------------------------------------------------------------------------------ sections
def test_company_text_benefits_and_unknown_headings_ask_for_nothing(
    service: ExtractionService,
) -> None:
    text = """About Northwind
We build logistics software. Our platform runs on Java and Kafka.

Our tech stack
- Rust

Requirements: SQL, Git
Nice to have: Terraform

What we offer
- AWS training
"""
    result = read(service, text)
    assert names(result) == {"SQL": "required", "Git": "required", "Terraform": "preferred"}


def test_text_without_headings_is_read_and_reported_as_uncertain(
    service: ExtractionService,
) -> None:
    result = read(
        service,
        "We build tools with Kubernetes. You need Python and strong SQL. Docker is a plus. "
        "We offer Excel training.",
    )
    assert names(result) == {"Python": "required", "SQL": "required", "Docker": "preferred"}
    assert result.status.value == "partial"
    assert result.completeness is not None and result.completeness.complete is False


def test_numbered_and_wrapped_lines_are_one_statement(service: ExtractionService) -> None:
    result = read(
        service, "Requirements\n1. Hands-on experience with Docker and\n   Kubernetes\n2) SQL\n"
    )
    assert names(result) == {"Docker": "required", "Kubernetes": "required", "SQL": "required"}
    assert tree(result) == [("all_of", ["Docker", "Kubernetes"])]


# ---------------------------------------------------------------------------------- conditions
@pytest.mark.parametrize(
    ("line", "name", "condition"),
    [
        ("If working remotely, Docker is required", "Docker", "If working remotely"),
        ("Terraform where required by the project", "Terraform", "where required by the project"),
        ("Azure, depending on the assigned project", "Microsoft Azure", "depending on the assigned project"),
        ("For candidates working with cloud infrastructure, Terraform is required", "Terraform",
         "For candidates working with cloud infrastructure"),
        ("When applicable to the role, SAP", "SAP", "When applicable to the role"),
        ("Tableau for particular client assignments", "Tableau", "for particular client assignments"),
    ],
)  # fmt: skip
def test_conditions(service: ExtractionService, line: str, name: str, condition: str) -> None:
    text = f"Requirements\n- {line}\n"
    (req,) = read(service, text).profile.requirements
    assert (req.canonical_name, req.condition, req.applicability) == (name, condition, "unresolved")
    assert req.priority.value == "required"  # "where required" is no priority word
    assert req.condition_evidence is not None and req.condition_evidence.span is not None
    span = req.condition_evidence.span
    assert text[span.start : span.end] == condition


def test_a_condition_belongs_to_its_item_only(service: ExtractionService) -> None:
    reqs = one(service, "SQL, and Docker if assigned to the cloud team").profile.requirements
    assert {r.canonical_name: r.condition for r in reqs} == {
        "SQL": None,
        "Docker": "if assigned to the cloud team",
    }


@pytest.mark.parametrize("line", ["Able to decide if a design needs Python", "Python is required for this role"])  # fmt: skip
def test_not_every_if_is_a_condition(service: ExtractionService, line: str) -> None:
    assert {r.condition for r in one(service, line).profile.requirements} == {None}


# -------------------------------------------------------------------------------------- groups
@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("React and TypeScript", [("all_of", ["React", "TypeScript"])]),
        ("React or Angular", [("1 of", ["React", "Angular"])]),
        ("Experience with at least two of Python, Java and C#", [("2 of", ["Python", "Java", "C#"])]),
        ("Docker and either AWS or Azure", [("all_of", ["Docker", ("1 of", ["AWS", "Microsoft Azure"])])]),
        ("Java or (Python and Django)", [("1 of", ["Java", ("all_of", ["Python", "Django"])])]),
        ("AWS certification or Azure certification", [("1 of", ["AWS certification", "Azure certification"])]),
        ("PostgreSQL or MySQL (preferred)", [("1 of", ["PostgreSQL", "MySQL"])]),
        ("Fluency in German or French", [("1 of", ["German", "French"])]),
        ("React or Vue and Node.js", [("ambiguous", ["React", "Vue.js", "Node.js"])]),
        ("Docker", []),
    ],
)  # fmt: skip
def test_groups(service: ExtractionService, line: str, expected: list[Any]) -> None:
    assert tree(one(service, line)) == expected


def test_one_of_the_following_list(service: ExtractionService) -> None:
    result = read(service, "Requirements\nOne of the following:\n- Docker\n- Kubernetes\n")
    assert tree(result) == [("1 of", ["Docker", "Kubernetes"])]


def test_degree_or_experience(service: ExtractionService) -> None:
    (group,) = one(
        service, "Bachelor's degree or equivalent professional experience"
    ).profile.groups
    assert group.relation.value == "alternative_qualification" and len(group.member_ids) == 2


# ---------------------------------------------------------------------------------- quantities
@pytest.mark.parametrize(
    ("line", "low", "high", "kind"),
    [
        ("At least three years of Python experience", 3, None, "skill_specific"),
        ("Three or more years of experience with Python", 3, None, "skill_specific"),
        ("3+ years of Python", 3, None, "skill_specific"),
        ("A minimum of 36 months of Python experience", 3, None, "skill_specific"),
        ("Two to five years of experience", 2, 5, "general"),
        ("Between two and five years of experience", 2, 5, "general"),
        ("Up to three years of experience", None, 3, "general"),
        ("No more than five years of experience", None, 5, "general"),
        ("No less than three years of experience", 3, None, "general"),
        ("Six months of practical experience with Docker", 0.5, None, "skill_specific"),
        ("Five years as a QA Engineer", 5, None, "role_specific"),
        ("One year of managing AWS infrastructure", 1, None, "skill_specific"),
        ("MySQL (three years minimum)", 3, None, "skill_specific"),
    ],
)
def test_lengths(
    service: ExtractionService, line: str, low: float | None, high: float | None, kind: str
) -> None:
    exp = next(r.experience for r in one(service, line).profile.requirements if r.experience)
    assert (exp.min_years, exp.max_years, exp.experience_type) == (low, high, kind)


def test_two_lengths_in_one_line(service: ExtractionService) -> None:
    lengths = [
        (r.experience.min_years, r.experience.associated_skill_ids)
        for r in one(service, "5 years of Java, 2 years of Python").profile.requirements
        if r.experience
    ]
    assert lengths == [(5, ["skill:java"]), (2, ["skill:python"])]


@pytest.mark.parametrize(
    "line", ["Fixed-term contract of two years", "A company founded 20 years ago"]
)
def test_other_lengths_are_no_experience(service: ExtractionService, line: str) -> None:
    assert not any(r.experience for r in one(service, line).profile.requirements)


# ------------------------------------------------------------------- credentials and skill names
def test_certificate_with_validity(service: ExtractionService) -> None:
    (req,) = one(
        service, "A currently valid AWS Solutions Architect certification"
    ).profile.requirements
    assert req.certification == "AWS Solutions Architect certification"
    assert req.qualifiers is not None and req.qualifiers.validity == "currently valid"


def test_two_degrees_of_one_line(service: ExtractionService) -> None:
    result = one(service, "Master's degree preferred; bachelor's degree required")
    assert names(result) == {"Master's degree": "preferred", "bachelor's degree": "required"}


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Node.js, Next.js and React.js", {"Node.js", "Next.js", "React"}),
        ("Java and JavaScript", {"Java", "JavaScript"}),
        ("C, C++ or C#", {"C", "C++", "C#"}),
        ("SQL, MySQL and PostgreSQL", {"SQL", "MySQL", "PostgreSQL"}),
        ("Git and GitHub", {"Git", "GitHub"}),
        ("Power BI or Tableau", {"Power BI", "Tableau"}),
        ("Go or Rust for backend services", {"Go", "Rust"}),
        ("Swift and accurate data entry", {"Data Entry"}),
        ("Able to react to incidents and go the extra mile", set()),
    ],
)
def test_related_names_stay_apart(
    service: ExtractionService, line: str, expected: set[str]
) -> None:
    found = {r.canonical_name for r in one(service, line).profile.requirements}
    assert found - {None} == expected


# -------------------------------------------------------------------------------- completeness
def test_what_was_not_understood_is_reported(service: ExtractionService) -> None:
    text = "Requirements\n- Python\n- Ability to lift 20 kg\n- Java and Hibernatix\n"
    done = read(service, text).completeness
    assert done is not None
    assert (done.statements, done.extracted, done.complete) == (3, 1, False)
    assert [(u.state, text[u.span.start : u.span.end]) for u in done.unresolved] == [
        ("unsupported", "Ability to lift 20 kg"),
        ("partially_extracted", "Hibernatix"),
    ]


def test_nothing_unresolved_is_no_claim_of_completeness(service: ExtractionService) -> None:
    done = one(service, "Python").completeness
    assert done is not None and done.complete is None and not done.unresolved


# -------------------------------------------------------------------------- general properties
TEXT = """**Requirements**
- Python, and Docker where required by the project
- Two to four years of experience with Java or C#
- Bachelor's degree or equivalent experience
Preferred: AWS certification or Azure certification
"""


def test_ids_and_evidence(service: ExtractionService) -> None:
    a, b = read(service, TEXT), read(service, TEXT)
    assert a.profile == b.profile and a.completeness == b.completeness
    ids = [r.requirement_id for r in a.profile.requirements]
    assert ids == [f"req-{i:03d}" for i in range(1, len(ids) + 1)]
    known = {*ids, *(g.group_id for g in a.profile.groups)}
    assert all(m in known for g in a.profile.groups for m in g.member_ids)
    for r in a.profile.requirements:
        assert all(evidence_is_valid(TEXT, e) for e in r.evidence)


def test_a_title_adds_no_requirement(service: ExtractionService) -> None:
    job = JobDescriptionInput(text=TEXT, title="Kubernetes Engineer")
    assert service.extract_job(job, REF).profile.requirements == read(service, TEXT).profile.requirements  # fmt: skip


def test_the_old_configuration_reads_as_before() -> None:
    old = read(service_for("1.0.0"), TEXT)
    assert old.completeness is None
    assert not any(r.condition or r.qualifiers or r.applicability for r in old.profile.requirements)


def test_very_long_lines_stay_fast(service: ExtractionService) -> None:
    line = "Python or Java, and either Docker or AWS if needed, 3 years of SQL (preferred), " * 100
    assert read(service, "Requirements\n- " + line).metadata.duration_ms < 5000
