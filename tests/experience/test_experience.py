"""Step 8.6: dates, intervals, roles, skills and types of experience (matching policy 1.4.0).

``old`` is matching 1.3.0 with extraction 1.1.0: a few tests also state what it did, so that the
corrected defect stays documented.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
import yaml

from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import CandidateJobMatchReport, ExperienceAnalysis, RequirementMatch
from ats_engine.extraction.dates import extended_dates, find_dates
from ats_engine.matching.experience_analysis import stated_periods
from ats_engine.matching.service import MatchingService
from tests.versions import EXPERIENCE, ROOT, STEP_8_5, matching_service

REF = date(2026, 6, 30)
Run = Callable[[str, str], RequirementMatch]


def report(service: MatchingService, cv: str, *needs: str) -> CandidateJobMatchReport:
    job = JobDescriptionInput(text="Role\n\nRequirements\n" + "".join(f"- {n}\n" for n in needs))
    return service.engine.match(
        service.extraction.extract_cv_text(cv, REF), service.extraction.extract_job(job, REF), REF,
        cv_text=cv, job_text=job.text,
    )  # fmt: skip


def _runner(service: MatchingService) -> Run:
    def run(cv: str, need: str) -> RequirementMatch:
        found = [m for m in report(service, cv, need).requirement_matches if m.experience]
        assert len(found) == 1, need
        return found[0]

    return run


@pytest.fixture(scope="module")
def service() -> MatchingService:
    return matching_service(EXPERIENCE)


@pytest.fixture(scope="module")
def run(service: MatchingService) -> Run:
    return _runner(service)


@pytest.fixture(scope="module")
def old() -> Run:
    return _runner(matching_service(STEP_8_5))


def cv(*jobs: str, head: str = "", heading: str = "Experience") -> str:
    """Each job: "Title | dates | bullet | bullet"."""
    text = f"Sam Example\n\n{head}{heading}\n"
    for i, job in enumerate(jobs):
        title, dates, *bullets = (p.strip() for p in job.split("|"))
        text += f"{title}, Firm{i} Ltd\n{dates}\n" + "".join(f"- {b}\n" for b in bullets)
    return text


def account(m: RequirementMatch) -> ExperienceAnalysis:
    assert m.experience is not None and m.experience.analysis is not None
    return m.experience.analysis


# ---------------------------------------------------------------------------------- roles
TITLES = [
    "Software Engineer", "Full-Stack Developer", "Backend Developer", "DevOps Engineer",
    "Cloud Engineer", "QA Engineer", "Data Analyst", "Accountant", "Sales Executive",
    "Civil Engineer", "Radiographer",
]  # fmt: skip


@pytest.mark.parametrize("title", TITLES)
@pytest.mark.parametrize(
    "need", ["10 years of experience as a {}", "10+ years {} experience", "10 years in a {} role"]
)
def test_ten_years_under_the_exact_title(run: Run, title: str, need: str) -> None:
    if title == "Radiographer" and "as a" not in need:
        pytest.skip("an unlisted word is read as a title only after 'as a'")
    m = run(cv(f"{title} | Jan 2016 - Present | Did the work."), need.format(title))
    assert m.status.value == "confirmed", m.explanation
    assert account(m).documented_months_min == 126
    assert account(m).role_relations == {"emp-001": "exact"}


def test_ten_years_as_civil_engineer_was_open_before(old: Run) -> None:
    m = old(cv("Civil Engineer | Jan 2016 - Present | Did it."), "10 years as a Civil Engineer")
    assert m.status.value == "ambiguous"


@pytest.mark.parametrize(
    ("asked", "held", "relation", "status"),
    [
        ("Software Engineer", "Software Developer", "alias", "confirmed"),
        ("Full-Stack Developer", "Fullstack Engineer", "alias", "confirmed"),
        ("QA Engineer", "Quality Assurance Engineer", "alias", "confirmed"),
        ("Accountant", "Senior Accountant", "exact", "confirmed"),
        ("DevOps Engineer or Cloud Engineer", "Cloud Engineer", "exact", "confirmed"),
        ("Cloud Engineer", "DevOps Engineer", "related", "partial"),
        ("Backend Developer", "Frontend Developer", "related", "partial"),
        ("Accountant", "Assistant Accountant", "related", "partial"),
        ("Civil Engineer", "Civil Engineer Assistant", "related", "partial"),
        ("Senior Accountant", "Accountant", "lower_seniority", "partial"),
        ("Civil Engineer", "Waiter", "unrelated", "not_evidenced"),
        ("Radiographer", "Archivist", "unknown", "ambiguous"),
    ],
)
def test_title_relations(run: Run, asked: str, held: str, relation: str, status: str) -> None:
    m = run(cv(f"{held} | Jan 2018 - Dec 2024 | Did the work."), f"5 years as a {asked}")
    assert (m.status.value, account(m).role_relations["emp-001"]) == (status, relation)


def test_jobs_without_duties_keep_their_own_dates(run: Run) -> None:
    """The second job was lost, and the third one got its dates."""
    text = (
        "Sam Example\n\nExperience\nJunior Accountant, Oak Ltd\nJan 2018 - Dec 2019\n"
        "Accountant, Oak Ltd\nJan 2020 - Dec 2022\nSenior Accountant, Elm Ltd\nJan 2023 - Present\n"
    )
    assert account(run(text, "8 years as an Accountant")).documented_months_min == 102
    assert account(run(text, "3 years as a Senior Accountant")).documented_months_min == 42


def test_a_title_that_names_the_skill(run: Run) -> None:
    text = cv("Python Developer | Jan 2021 - Dec 2024 | Built services in Python and Flask.")
    assert account(run(text, "4 years of Python")).documented_months_min == 48
    assert account(run(text, "4 years of Flask")).documented_months_min == 0
    bare = cv("Python Developer | Jan 2021 - Dec 2024 | Attended meetings.")
    assert run(bare, "4 years of Python").status.value != "confirmed"


def test_no_seniority_from_length(run: Run) -> None:
    m = run(cv("Accountant | Jan 2000 - Present | Kept books."), "5 years as a Senior Accountant")
    assert m.status.value == "partial"


# ------------------------------------------------------------------------------ intervals
@pytest.mark.parametrize(
    ("periods", "months", "overlap"),
    [
        (["Jan 2020 - Dec 2022", "Jan 2022 - Dec 2023"], 48, 12),  # the example of the request
        (["Jan 2020 - Dec 2023", "Mar 2021 - May 2021"], 48, 3),  # contained
        (["Jan 2020 - Dec 2020", "Jan 2021 - Dec 2021"], 24, 0),  # consecutive
        (["Jan 2020 - Jun 2020", "Jan 2021 - Jun 2021"], 12, 0),  # a gap is not counted
        (["Jan 2020 - Dec 2021", "Jul 2020 - Jun 2021", "Jan 2021 - Dec 2022"], 36, 24),
    ],
)
def test_overlaps_count_once(run: Run, periods: list[str], months: int, overlap: int) -> None:
    jobs = [f"Accountant | {p} | Kept the books of client {i}." for i, p in enumerate(periods)]
    a = account(run(cv(*jobs), "1 year of experience"))
    assert (a.documented_months_min, a.documented_months_max, a.overlap_months) == (
        months, months, overlap,
    )  # fmt: skip


def test_duplicate_reversed_future_and_open_entries(run: Run) -> None:
    same = "Accountant, Oak Ltd\nJan 2020 - Dec 2021\n- Kept books.\n"
    text = (
        "Sam Example\n\nExperience\n" + same + same
        + "Accountant, Elm Ltd\nDec 2019 - Jan 2018\n- Kept books.\n"
        + "Accountant, Ash Ltd\nJan 2027 - Dec 2029\n- Will keep books.\n"
        + "Accountant, Fir Ltd\nMar 2022 -\n- Kept books.\n"
    )  # fmt: skip
    a = account(run(text, "2 years of experience"))
    assert a.documented_months_min == 24
    assert a.possible_months_max is None
    assert a.excluded_records == {
        "emp-002": "repeats emp-001",
        "emp-003": "the end is before the start",
        "emp-004": "starts after the reference date",
        "emp-005": "no end date",
    }


def test_year_only_dates_give_a_range(run: Run) -> None:
    text = cv("Accountant | 2020 - 2023 | Kept books.")
    a = account(run(text, "3 years of experience"))
    assert (a.documented_months_min, a.documented_months_max, a.precision) == (
        26,
        48,
        "approximate",
    )
    assert run(text, "3 years of experience").status.value == "ambiguous"
    assert run(text, "2 years of experience").status.value == "confirmed"
    assert run(text, "5 years of experience").status.value == "partial"


# ---------------------------------------------------------------------------- constraints
@pytest.mark.parametrize(
    ("need", "status"),
    [
        ("35 months of experience", "confirmed"),
        ("At least three years of experience", "confirmed"),
        ("Three or more years of experience", "confirmed"),
        ("A minimum of 36 months of experience", "confirmed"),
        ("37 months of experience", "partial"),
        ("More than 3 years of experience", "partial"),
        ("Between two and five years of experience", "confirmed"),
        ("Up to three years of experience", "confirmed"),
        ("No more than five years of experience", "confirmed"),
        ("No more than two years of experience", "partial"),
        ("Six months of experience", "confirmed"),
    ],
)
def test_exactly_36_months(run: Run, need: str, status: str) -> None:
    m = run(cv("Accountant | Jan 2020 - Dec 2022 | Kept books."), need)
    a = account(m)
    assert m.status.value == status, m.explanation
    assert a.documented_months_min == 36
    if a.required_months_min is not None:
        assert a.difference_months_min == 36 - a.required_months_min


# --------------------------------------------------------------------------------- skills
JOB = "Software Engineer | Jan 2020 - Dec 2025 | "


@pytest.mark.parametrize(
    ("bullet", "low", "high", "kind"),
    [
        ("Started using React in January 2023.", 36, 36, "dated_statement"),
        ("Started using React in 2023.", 25, 36, "dated_statement"),
        ("Used React from March 2021 to June 2023.", 28, 28, "dated_statement"),
        ("Used React, Redux and Docker since January 2022.", 48, 48, "dated_statement"),
        ("Switched from Angular to React in July 2024.", 18, 18, "dated_statement"),
        ("Used React and Redux throughout.", 72, 72, "continuous_role"),
        ("Built the portal in React.", 0, 0, "employment_associated"),
        ("Used Java until 2022 and React since January 2023.", 36, 36, "dated_statement"),
        ("Wrote Java tools and started using React in January 2025.", 12, 12, "dated_statement"),
    ],
)
def test_use_of_a_skill_in_a_six_year_job(
    run: Run, bullet: str, low: int, high: int, kind: str
) -> None:
    a = account(run(cv(JOB + bullet), "1 year of React"))
    assert (a.documented_months_min, a.documented_months_max, a.skill_evidence) == (low, high, kind)


def test_a_role_is_never_taken_as_the_length_of_a_skill(run: Run) -> None:
    m = run(cv(JOB + "Built the portal in React."), "2 years of React")
    assert m.status.value == "partial"
    assert m.experience is not None and m.experience.candidate_months_min is None  # stays open
    assert account(m).possible_months_max == 72


def test_date_of_another_skill_is_not_used(run: Run) -> None:
    text = cv(JOB + "Built Java tools, and started using Python in January 2025.")
    assert account(run(text, "1 year of Java")).documented_months_min == 0
    assert account(run(text, "1 year of Python")).documented_months_min == 12


@pytest.mark.parametrize(
    ("bullet", "status"),
    [
        ("Worked with a team that has used Kotlin since 2015.", "insufficient_information"),
        ("Started learning Kotlin in 2021.", "partial"),
        ("Never used Kotlin.", "not_evidenced"),
    ],
)
def test_others_work_and_learning_have_no_length(run: Run, bullet: str, status: str) -> None:
    m = run(cv(JOB + bullet), "3 years of Kotlin")
    assert m.status.value == status
    assert m.experience is not None and not m.experience.candidate_months_min


def test_copied_requirement_gives_no_length(service: MatchingService) -> None:
    need = "3 years of Scala experience in production data pipelines"
    text = cv("Data Engineer | Jan 2015 - Present | Built loaders in Python.") + need + "\n"
    found = [m for m in report(service, text, need).requirement_matches if m.experience]
    assert [m.status.value for m in found] == ["not_evidenced"]


def test_certain_shortfall_is_measured(run: Run) -> None:
    """FC-08: the start is stated, so five years are impossible."""
    m = run(
        cv("Developer | Jan 2018 - Present | Wrote Ruby services since Jan 2024."),
        "5+ years of Ruby",
    )
    assert m.status.value == "partial" and "MAT-EX-031" in m.rule_ids
    assert m.experience is not None
    assert (m.experience.candidate_months_min, m.experience.candidate_months_max) == (30, 30)


# ---------------------------------------------------------------------------------- types
MIXED = cv(
    "Software Engineering Intern | Jan 2024 - Jun 2024 | Wrote tests.",
    "Freelance Web Developer | Mar 2021 - Dec 2023 | Built sites.",
    "Volunteer Developer | Jan 2019 - Dec 2020 | Built a site.",
    "Junior Developer (part-time) | Jan 2018 - Dec 2018 | Fixed bugs.",
)


@pytest.mark.parametrize(
    ("need", "months"),
    [
        ("1 year of experience", 46),
        ("1 year of professional experience", 46),
        ("1 year of experience including internships", 52),
        ("1 year of freelance experience", 34),
        ("6 months of internship experience", 6),
        ("1 year of volunteering experience", 24),
        ("1 year of experience including volunteering", 70),
        ("1 year of experience, including freelance work", 46),
    ],
)
def test_wording_decides_the_types(run: Run, need: str, months: int) -> None:
    assert account(run(MIXED, need)).documented_months_min == months


def test_totals_keep_the_types_apart(service: MatchingService) -> None:
    text = MIXED + (
        "\nProjects\nShop app (university project)\nJan 2017 - Jun 2017\n- Built it.\n"
        "Robot (personal project)\nJan 2025 - Dec 2025\n- Built it.\n"
    )
    found = {t.experience_type: t for t in report(service, text, "Python").experience_totals}
    assert {k: t.months_min for k, t in found.items()} == {
        "total_documented_work": 52, "professional": 46, "internship": 6, "freelance": 34,
        "volunteer": 24, "academic_project": 6, "personal_project": 12,
    }  # fmt: skip
    assert all(i.evidence is not None for t in found.values() for i in t.intervals)


@pytest.mark.parametrize(
    ("kind", "need", "status"),
    [
        ("university project", "3 months of React", "partial"),
        ("personal project", "3 months of React", "confirmed"),
        ("personal project", "3 months of professional React experience", "partial"),
    ],
)
def test_projects(run: Run, kind: str, need: str, status: str) -> None:
    text = f"Sam Example\n\nProjects\nShop ({kind})\nJan 2024 - Jun 2024\n- Built it in React.\n"
    assert run(text, need).status.value == status


# -------------------------------------------------------------------------- discrepancies
def test_stated_length_against_the_dates(run: Run) -> None:
    text = cv(
        "Data Engineer | Jan 2024 - Dec 2025 | Built pipelines in Python.",
        head="Summary\nFive years of Python.\n\n",
    )
    m = run(text, "4 years of Python")
    a = account(m)
    assert m.status.value == "ambiguous" and "MAT-EX-032" in m.rule_ids
    assert (a.stated_months, a.possible_months_max) == (60, 24)
    assert a.discrepancy and a.stated_evidence is not None
    # Both sources agree on these, so the discrepancy is only reported.
    assert run(text, "1 year of Python").status.value == "confirmed"
    assert run(text, "8 years of Python").status.value == "partial"


def test_study_can_explain_a_stated_length(run: Run) -> None:
    text = cv("Engineer | Sep 2025 - Present | Built tools in Python.",
              head="Skills\nPython (3 years)\n\nEducation\nBSc Computing, 2021 - 2025\n\n")  # fmt: skip
    m = run(text, "2 years of Python")
    assert m.status.value == "confirmed" and account(m).discrepancy is None


def test_stated_total_against_the_records(run: Run) -> None:
    text = cv("Accountant | Jan 2022 - Present | Kept books.",
              head="Summary\nOver 15 years of professional experience.\n\n")  # fmt: skip
    assert run(text, "10 years of experience").status.value == "ambiguous"
    assert run(text, "20 years of experience").status.value == "partial"


# ---------------------------------------------------------------------------------- dates
@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("15 March 2021 - 3 June 2023", "2021-03-15", "2023-06-03"),
        ("March 15, 2021 to June 3, 2023", "2021-03-15", "2023-06-03"),
        ("Mar-2021 – Jun-2023", "2021-03", "2023-06"),
        ("03/21 - 06/23", "2021-03", "2023-06"),
        ("Jan – Jun 2021", "2021-01", "2021-06"),
        ("2005-2008", "2005", "2008"),
        ("1st June 2023 to date", "2023-06-01", None),
        ("Q1 2021 – Q3 2022", "2021", "2022"),
        ("Jan 2021 –", "2021-01", None),
    ],
)
def test_new_date_forms_need_the_new_configuration(text: str, start: str, end: str | None) -> None:
    def read() -> tuple[str | None, str | None]:
        r = find_dates(text)[0].range if find_dates(text) else None
        return (r and r.start and r.start.iso) or None, (r and r.end and r.end.iso) or None

    assert read() != (start, end)
    with extended_dates():
        assert read() == (start, end)
    assert read() != (start, end)


@pytest.mark.parametrize(
    ("text", "readings"),
    [("Nov – Feb 2021", 1), ("5/12 - 7/12", 0), ("Mar 21 - Jun 23", 0), ("13/2021 - 06/2022", 1)],
)
def test_nothing_is_guessed(text: str, readings: int) -> None:
    with extended_dates():
        found = find_dates(text)
    assert len(found) == readings
    assert not any(m.is_range for m in found)


@pytest.mark.parametrize(
    ("sentence", "skill", "expected"),
    [
        ("Python, SQL (since 2021)", "python", []),
        ("Rust | 2021 - 2023 | Go | 2023 - 2024", "go", [("2023", "2024")]),
        ("Java 2015-2018, 2020-2022", "java", [("2015", "2018"), ("2020", "2022")]),
        ("Adopted React in 2023 and retired it in 2024", "react", [("2023", "2024")]),
        ("Won the 2021 prize for a Python tool", "python", []),
        ("Since joining in 2019, built Java services", "java", []),
    ],
)
def test_stated_periods(sentence: str, skill: str, expected: list[tuple[str, str]]) -> None:
    at = sentence.lower().index(skill)
    found = stated_periods(sentence, at, at + len(skill), listed=sentence.startswith("Python,"))
    assert [(p.start and p.start.iso, p.end and p.end.iso) for p in found] == expected


def test_result_is_repeatable(service: MatchingService) -> None:
    def once() -> str:
        r = report(service, MIXED, "2 years of experience", "3 years of React")
        return r.model_copy(update={"metadata": None}).model_dump_json(exclude={"metadata"})

    assert once() == once()


def test_one_huge_line_stays_fast(run: Run) -> None:
    line = "Used " + "React, Python, Java, Docker, " * 800 + "since 2021."
    t = time.perf_counter()
    run(cv(JOB + line), "2 years of Python")
    assert time.perf_counter() - t < 20  # quadratic: minutes


# ------------------------------------------------------------------------------ versions
def test_only_the_experience_parts_of_the_configurations_change() -> None:
    def read(path: str) -> dict[str, Any]:
        return dict(yaml.safe_load((ROOT / "config" / path).read_text(encoding="utf-8")))

    old, new = read("scoring/v2.4.0.yaml"), read("scoring/v2.5.0.yaml")
    old["job_match"]["scoring"]["matching_versions"].append("1.4.0")
    assert {**new, "config_version": ""} == {**old, "config_version": ""}
    old, new = read("matching/v1.3.0.yaml"), read("matching/v1.4.0.yaml")
    new.pop("experience_analysis")
    changed = {k for k in new if new[k] != old.get(k)}
    assert changed == {"config_version", "occupations"}
    assert set(old) == set(new)
    assert all(new["occupations"][k] == v for k, v in old["occupations"].items())
    old, new = read("extraction/v1.1.0.yaml"), read("extraction/v1.2.0.yaml")
    assert new["corrections"].pop("experience") is True
    changed = {k for k in new if new[k] != old.get(k)}
    assert changed == {"config_version", "description"}
    assert set(old) == set(new)


def test_the_older_policy_reports_no_analysis() -> None:
    r = report(matching_service(STEP_8_5), MIXED, "2 years of experience")
    assert r.experience_totals == [] or r.experience_totals is None
    assert all(m.experience.analysis is None for m in r.requirement_matches if m.experience)
