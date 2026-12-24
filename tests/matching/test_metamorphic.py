"""Changes that must not change a decision."""

from __future__ import annotations

from ats_engine.domain.matching import CandidateJobMatchReport, MatchStatus
from tests.matching.conftest import Analyze, skill

SKILLS = "Skills\nPython, Docker, PostgreSQL\n"
WORK = (
    "Experience\nSoftware Engineer | Alpha Ltd | Jan 2020 - Present\n• Built tools with Python.\n"
)
EDU = "Education\nBSc in Computer Science | Example University | 2014 - 2018\n"
JOB = (
    "- 5+ years of experience in software development.\n- Python and Terraform.\n"
    "- Bachelor's degree in Computer Science.\n- Experience with MySQL or PostgreSQL."
)


def decisions(r: CandidateJobMatchReport) -> list[tuple[str | None, MatchStatus]]:
    return [(m.requirement_text, m.status) for m in r.requirement_matches] + [
        (g.relation, g.status) for g in r.group_matches
    ]


def test_same_input_gives_the_same_report(analyze: Analyze) -> None:
    skip = {"metadata": {"duration_ms", "component_timings_ms"}}
    a, b = (analyze("\n".join([SKILLS, WORK, EDU]), JOB) for _ in range(2))
    assert a.model_dump(exclude=skip) == b.model_dump(exclude=skip)


def test_section_order_is_irrelevant(analyze: Analyze) -> None:
    a = analyze("\n".join([SKILLS, WORK, EDU]), JOB)
    b = analyze("\n".join([EDU, WORK, SKILLS]), JOB)
    assert decisions(a) == decisions(b)


def test_repetition_is_flagged_but_adds_nothing(analyze: Analyze) -> None:
    once = analyze("\n".join([SKILLS, WORK, EDU]), JOB)
    stuffed = SKILLS.replace("Python", ", ".join(["Python"] * 12))
    many = analyze("\n".join([stuffed, WORK, EDU]), JOB)
    assert decisions(once) == decisions(many)
    assert once.stuffing_flags == []
    assert many.stuffing_flags[0].skill_ids == ["skill:python"]


def test_alias_swap_keeps_the_decision(analyze: Analyze) -> None:
    a = analyze("\n".join([SKILLS, WORK, EDU]), JOB)
    b = analyze("\n".join([SKILLS.replace("PostgreSQL", "Postgres"), WORK, EDU]), JOB)
    assert decisions(a) == decisions(b)


def test_personal_details_have_no_effect(analyze: Analyze) -> None:
    body = "\n".join([SKILLS, WORK, EDU])
    people = (
        "Amaya Silva\nFemale, 24, single\nNationality: Sri Lankan\nReligion: Buddhist\n\n",
        "John Smith\nMale, 58, married\nNationality: British\nReligion: Christian\n\n",
    )
    results = [decisions(analyze(p + body, JOB)) for p in people]
    assert results[0] == results[1] == decisions(analyze(body, JOB))


def test_employer_and_institution_prestige_have_no_effect(analyze: Analyze) -> None:
    body = "\n".join([SKILLS, WORK, EDU])
    other = body.replace("Alpha Ltd", "World Famous Group").replace(
        "Example University", "Very Famous University"
    )
    assert decisions(analyze(body, JOB)) == decisions(analyze(other, JOB))


def test_or_order_is_irrelevant(analyze_historical: Analyze, analyze_active: Analyze) -> None:
    # From policy 1.2.0 a list entry meets "knowledge of", not "experience with".
    for run, ask in ((analyze_historical, "Experience with"), (analyze_active, "Knowledge of")):
        for line in ("MySQL or PostgreSQL", "PostgreSQL or MySQL"):
            report = run(SKILLS, f"- {ask} {line}.")
            assert report.group_matches[0].status is MatchStatus.CONFIRMED
            assert skill(report, "skill:mysql").status is MatchStatus.RELATED
