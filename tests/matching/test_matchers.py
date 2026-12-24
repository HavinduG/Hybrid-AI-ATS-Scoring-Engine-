"""Rule-level tests of every requirement matcher (text in, decision out)."""

from __future__ import annotations

import pytest

from ats_engine.domain.matching import MatchMethod, MatchStatus
from tests.matching.conftest import Analyze, only, skill
from tests.versions import ACTIVE

S = MatchStatus
JOB = "Experience\nSoftware Engineer | Example Systems | {d}\n• {b}\n"


# ---------------------------------------------------------------- skills
@pytest.mark.parametrize(
    ("cv", "status"),
    [
        (JOB.format(d="Jan 2020 - Present", b="Built services with Docker."), S.CONFIRMED),
        ("Skills\nPython\nCurrently learning Docker.\n", S.PARTIAL),
        ("Skills\nPython\nSome exposure to Docker.\n", S.PARTIAL),
        ("Skills\nPython\nNo experience with Docker.\n", S.NOT_EVIDENCED),
        ("Skills\nPython\n", S.NOT_EVIDENCED),
        ("Skills\nDocker, Python\nNo experience with Docker.\n", S.CONTRADICTION),
        ("Skills\nDocker, Python\nNo professional experience with Docker.\n", S.PARTIAL),
        ("Skills\nPython, Kubernetes\n", S.RELATED),
        # An explicit denial is not softened by a related skill.
        ("Skills\nPython, Kubernetes\nNo experience with Docker.\n", S.NOT_EVIDENCED),
    ],
)
def test_skill_context_policy(analyze: Analyze, cv: str, status: MatchStatus) -> None:
    assert skill(analyze(cv, "- Experience with Docker."), "skill:docker").status is status


def test_a_list_entry_meets_experience_with_only_in_policy_1_1(
    analyze_historical: Analyze, analyze_active: Analyze
) -> None:
    cv, job = "Skills\nDocker, Python\n", "- Experience with Docker."
    assert skill(analyze_historical(cv, job), "skill:docker").status is S.CONFIRMED
    assert skill(analyze_active(cv, job), "skill:docker").status is S.PARTIAL  # MAT-SG-009


@pytest.mark.parametrize(
    "line",
    [
        "I do not yet have any formal training in Docker.",
        "Haven't personally worked with Docker.",
        "No real knowledge of Docker at this point.",
        "Never tried Docker.",
        "Without prior exposure to Docker.",
        "Docker: none",
        "Docker - no hands-on experience",
    ],
)
def test_denials_are_recognised_by_structure(analyze: Analyze, line: str) -> None:
    report = analyze(f"Skills\nPython\n{line}\n", "- Experience with Docker.")
    assert skill(report, "skill:docker").status is S.NOT_EVIDENCED


def test_a_scoped_denial_is_a_denial_only_in_policy_1_1(
    analyze_historical: Analyze, analyze_active: Analyze
) -> None:
    cv = "Skills\nPython\nZero commercial background in Docker.\n"
    job = "- Experience with Docker."
    assert skill(analyze_historical(cv, job), "skill:docker").status is S.NOT_EVIDENCED
    active = skill(analyze_active(cv, job), "skill:docker")
    assert active.status is S.INSUFFICIENT_INFORMATION and "MAT-IN-008" in active.rule_ids


@pytest.mark.parametrize(
    "bullet",
    [
        "Never built a release without Docker.",
        "Reduced errors to zero using Docker.",
        "Not only used Docker but also taught it.",
    ],
)
def test_negators_elsewhere_do_not_deny_a_skill(analyze: Analyze, bullet: str) -> None:
    report = analyze(JOB.format(d="Jan 2020 - Present", b=bullet), "- Experience with Docker.")
    assert skill(report, "skill:docker").status is S.CONFIRMED


def test_certificate_issuer_is_not_skill_evidence(analyze: Analyze) -> None:
    cv = "Certifications\nCertified Scrum Master | The Linux Foundation | 2023\n"
    report = analyze(cv, "- Experience with Linux.")
    assert skill(report, "skill:linux").status is S.NOT_EVIDENCED


def test_alias_is_the_same_skill_and_related_is_not(analyze: Analyze) -> None:
    alias = skill(analyze("Skills\nK8s, Python\n", "- Kubernetes experience."), "skill:kubernetes")
    assert (alias.status, alias.method) == (S.CONFIRMED, MatchMethod.ALIAS)
    related = skill(analyze("Skills\nPostgreSQL\n", "- Experience with MySQL."), "skill:mysql")
    assert related.status is S.RELATED
    assert related.skill is not None
    assert related.skill.related_skill_ids == ["skill:postgresql"]
    assert "not equivalent" in related.explanation


def test_similar_names_are_not_confused(analyze: Analyze) -> None:
    report = analyze("Skills\nJavaScript, HTML\n", "- Experience with Java.")
    assert skill(report, "skill:java").status is S.NOT_EVIDENCED


def test_third_party_use_is_an_observation_only(analyze: Analyze) -> None:
    # Policy v1.1.0 (step 4.2): work of others says nothing about the candidate.
    cv = JOB.format(d="Jan 2020 - Present", b="Worked with a team that used Terraform.")
    m = skill(analyze(cv, "- Experience with Terraform."), "skill:terraform")
    assert m.status is S.INSUFFICIENT_INFORMATION
    assert m.cv_evidence == []
    assert m.observations


def test_soft_skill_claim_is_partial_and_activity_confirms(analyze: Analyze) -> None:
    claim = analyze("Summary\nEngineer with leadership skills.\n", "- Strong leadership skills.")
    m = skill(claim, "skill:leadership")
    assert m.status is S.PARTIAL
    assert m.skill is not None
    assert m.skill.claim_only
    for bullet in ("Led a team of 5 people.", "Supervised 4 staff."):
        done = analyze(JOB.format(d="Jan 2020 - Present", b=bullet), "- Strong leadership skills.")
        assert skill(done, "skill:leadership").status is S.CONFIRMED


# ---------------------------------------------------------------- experience
@pytest.mark.parametrize(
    ("dates", "requirement", "status"),
    [
        ("Jan 2020 - Present", "- 5+ years of experience in software development.", S.CONFIRMED),
        ("Jan 2024 - Present", "- 5+ years of experience in software development.", S.PARTIAL),
        # Year-only dates: 4 to 6 years are possible.
        ("2020 - 2025", "- 5+ years of experience in software development.", S.AMBIGUOUS),
        # The top of a range is not a cap, an explicit maximum is.
        ("Jan 2016 - Present", "- 3-5 years of experience in software development.", S.CONFIRMED),
        ("Jan 2025 - Present", "- No more than 3 years of experience in software development.",
         S.CONFIRMED),
        ("Jan 2016 - Present", "- No more than 3 years of experience in software development.",
         S.PARTIAL),
    ],
)  # fmt: skip
def test_general_experience(
    analyze: Analyze, dates: str, requirement: str, status: MatchStatus
) -> None:
    cv = JOB.format(d=dates, b="Wrote documentation.")
    assert only(analyze(cv, requirement), "work_experience").status is status


def test_overlapping_jobs_are_counted_once(analyze: Analyze) -> None:
    cv = (
        "Experience\nSoftware Engineer | Alpha Ltd | Jan 2022 - Dec 2023\n• Wrote code.\n\n"
        "Software Developer | Beta Ltd | Jan 2022 - Dec 2023\n• Wrote code.\n"
    )
    m = only(analyze(cv, "- 3+ years of experience in software development."), "work_experience")
    assert m.status is S.PARTIAL
    assert m.experience is not None
    assert m.experience.candidate_months_estimate == 24


def test_internships_count_only_when_the_job_says_so(analyze: Analyze) -> None:
    cv = "Experience\nSoftware Engineer Intern | Alpha Ltd | Jan 2024 - Dec 2025\n• Wrote tests.\n"
    base = "- 1+ years of experience in software development"
    plain = only(analyze(cv, f"{base}."), "work_experience")
    assert plain.status is S.NOT_EVIDENCED
    assert plain.experience is not None
    assert list(plain.experience.excluded_records.values()) == ["internship not counted"]
    allowed = only(analyze(cv, f"{base}, including internships."), "work_experience")
    assert allowed.status is S.CONFIRMED


def test_other_occupation_does_not_count_and_unknown_title_is_ambiguous(analyze: Analyze) -> None:
    line = "Experience\n{t} | Alpha Ltd | Jan 2015 - Present\n• Prepared weekly reports.\n"
    need = "- 5+ years of experience in software development."
    other = only(analyze(line.format(t="Hotel Receptionist"), need), "work_experience")
    assert other.status is S.NOT_EVIDENCED
    unknown = only(analyze(line.format(t="Operations Manager"), need), "work_experience")
    assert unknown.status is S.AMBIGUOUS


def test_occupation_named_with_filler_words(analyze: Analyze) -> None:
    cv = "Experience\nCustomer Support Executive | Alpha Ltd | Jan 2019 - Present\n• Took calls.\n"
    need = "- 3+ years of experience in a customer service position."
    assert only(analyze(cv, need), "work_experience").status is S.CONFIRMED


def test_degree_in_a_language_is_not_a_language_requirement(analyze: Analyze) -> None:
    report = analyze("Skills\nPython\n", "- Bachelor's degree in English Language.")
    assert "language" not in {m.category for m in report.requirement_matches}


def test_seniority_is_not_inflated(analyze: Analyze) -> None:
    line = "Experience\n{t} | Alpha Ltd | Jan 2015 - Present\n• Wrote code.\n"
    need = "- 5+ years of experience as a senior software engineer."
    low = only(analyze(line.format(t="Software Engineer"), need), "work_experience")
    assert (low.status, low.rule_ids) == (S.PARTIAL, ["MAT-EX-012"])
    high = only(analyze(line.format(t="Senior Software Engineer"), need), "work_experience")
    assert high.status is S.CONFIRMED


def test_role_length_is_never_the_skill_length(analyze: Analyze) -> None:
    need = "- 3+ years of experience with Docker."
    cv = JOB.format(d="Jan 2012 - Present", b="Used Docker for deployments.")
    role = only(analyze(cv, need), "work_experience")
    assert role.status is S.PARTIAL
    assert role.experience is not None
    assert role.experience.skill_duration_source == "role_associated"
    stated = only(analyze("Skills\nDocker (4 years), Python\n", need), "work_experience")
    assert stated.status is S.CONFIRMED
    short = only(analyze("Skills\nDocker (2 years), Python\n", need), "work_experience")
    assert short.status is S.PARTIAL


def test_no_experience_required_is_not_applicable(analyze: Analyze) -> None:
    report = analyze("Skills\nPython\n", "- No prior experience required.")
    assert only(report, "work_experience").status is S.NOT_APPLICABLE


# ---------------------------------------------------------------- education
@pytest.mark.parametrize(
    ("education", "requirement", "status"),
    [
        ("BSc in Computer Science | Example University | 2014 - 2018",
         "- Bachelor's degree in Computer Science.", S.CONFIRMED),
        ("MSc in Computer Science | Example University | 2018 - 2020",
         "- Bachelor's degree in Computer Science.", S.CONFIRMED),
        ("BSc in Software Engineering | Example University | 2014 - 2018",
         "- Bachelor's degree in Computer Science or a related field.", S.CONFIRMED),
        ("BSc in Software Engineering | Example University | 2014 - 2018",
         "- Bachelor's degree in Computer Science.", S.PARTIAL),
        ("BSc in Nursing | Example University | 2014 - 2018",
         "- Bachelor's degree in Computer Science or a related field.", S.PARTIAL),
        ("BSc in Computer Science | Example University | Expected 2027",
         "- Bachelor's degree in Computer Science.", S.PARTIAL),
        ("Higher National Diploma in Computer Science | Example Institute | 2014 - 2016",
         "- Bachelor's degree in Computer Science.", S.PARTIAL),
        ("GCE Advanced Level | Example College | 2012",
         "- Bachelor's degree in Computer Science.", S.NOT_EVIDENCED),
    ],
)  # fmt: skip
def test_education(analyze: Analyze, education: str, requirement: str, status: MatchStatus) -> None:
    assert only(analyze(f"Education\n{education}\n", requirement), "education").status is status


# ---------------------------------------------------------------- certifications
@pytest.mark.parametrize(
    ("line", "status"),
    [
        ("Certified Kubernetes Administrator (CKA) | Example | 2023", S.CONFIRMED),
        ("Certified Kubernetes Administrator (CKA) | Example | In progress", S.PARTIAL),
        ("Certified Kubernetes Administrator (CKA) | Example | Expired 2021", S.PARTIAL),
        ("Certified Scrum Master | Example | 2023", S.NOT_EVIDENCED),
    ],
)
def test_certification_states(analyze: Analyze, line: str, status: MatchStatus) -> None:
    report = analyze(f"Certifications\n{line}\n", "- CKA certification.")
    m = only(report, "certification")
    assert m.status is status
    assert m.certification is not None
    assert m.certification.verified is False


def test_same_certificate_completed_and_in_progress_is_a_contradiction(analyze: Analyze) -> None:
    cv = (
        "Certifications\nCertified Kubernetes Administrator | Example | 2023\n"
        "Certified Kubernetes Administrator | Example | In progress\n"
    )
    report = analyze(cv, "- Certified Kubernetes Administrator certification.")
    assert only(report, "certification").status is S.CONTRADICTION
    assert len(report.contradictions) == 1


# ---------------------------------------------------------------- languages
@pytest.mark.parametrize(
    ("line", "requirement", "status"),
    [
        ("Tamil (Native)", "- Fluent Tamil.", S.CONFIRMED),
        ("Tamil (Basic)", "- Fluent Tamil.", S.PARTIAL),
        ("Tamil", "- Fluent Tamil.", S.PARTIAL),
        ("French (Fluent)", "- Fluent Tamil.", S.NOT_EVIDENCED),
        ("Tamil (Intermediate)", "- Excellent command of Tamil.", S.AMBIGUOUS),
    ],
)
def test_languages(analyze: Analyze, line: str, requirement: str, status: MatchStatus) -> None:
    assert only(analyze(f"Languages\n{line}\n", requirement), "language").status is status


def test_language_is_never_inferred_from_person_or_place(analyze: Analyze) -> None:
    cv = "Nimal Perera\nColombo, Sri Lanka\nNationality: Sri Lankan\n\nSkills\nPython\n"
    report = analyze(cv, "- Fluent Sinhala.")
    assert only(report, "language").status is S.NOT_EVIDENCED


# ---------------------------------------------------------------- report-level behaviour
def test_unread_pages_are_not_absence(service, analyze: Analyze) -> None:  # type: ignore[no-untyped-def]
    from ats_engine.domain.job import JobDescriptionInput
    from tests.matching.conftest import REF

    text = "Skills\nPython\nNo experience with Docker.\n"
    cv = service.extraction.extract_cv_text(text, REF).model_copy(update={"is_complete": False})
    job = service.extraction.extract_job(
        JobDescriptionInput(
            text="Engineer\n\nRequirements\n- Python\n- Terraform\n- Docker experience.\n"
        ),
        REF,
    )
    report = service.engine.match(cv, job, REF)
    assert skill(report, "skill:python").status is S.CONFIRMED
    assert skill(report, "skill:terraform").status is S.INSUFFICIENT_INFORMATION
    assert skill(report, "skill:docker").status is S.NOT_EVIDENCED  # explicitly denied
    assert report.metadata.evidence_validation == "not_checked"


def test_invalid_evidence_is_dropped(service) -> None:  # type: ignore[no-untyped-def]
    from ats_engine.domain.job import JobDescriptionInput
    from tests.matching.conftest import REF

    cv = service.extraction.extract_cv_text("Skills\nPython, SQL\n", REF)
    text = "Engineer\n\nRequirements\n- Python\n"
    job = service.extraction.extract_job(JobDescriptionInput(text=text), REF)
    report = service.engine.match(cv, job, REF, cv_text="another document", job_text=text)
    m = skill(report, "skill:python")
    assert (m.status, m.cv_evidence) == (S.INSUFFICIENT_INFORMATION, [])
    assert "MAT-004" in {w.code for w in report.warnings}


def test_priorities_are_preserved_and_no_score_exists(service) -> None:  # type: ignore[no-untyped-def]
    from ats_engine.domain.job import JobDescriptionInput
    from tests.matching.conftest import REF

    job = "Engineer\n\nRequirements\n- Python\n\nNice to have\n- Docker experience.\n"
    report = service.analyze_text("Skills\nPython\n", JobDescriptionInput(text=job), REF)
    assert {m.canonical_skill_id: m.priority for m in report.requirement_matches} == {
        "skill:python": "required",
        "skill:docker": "preferred",
    }
    dumped = report.model_dump_json().lower()
    assert '"score"' not in dumped
    assert '"percentage"' not in dumped


def test_recommendations_are_conditional(analyze: Analyze) -> None:
    report = analyze("Skills\nPython\n", "- Experience with Terraform.")
    assert report.recommendations
    assert all(r.message.startswith("If ") for r in report.recommendations)
    assert "Do not add it otherwise" in report.recommendations[0].message


def test_components_are_versioned(analyze_historical: Analyze, analyze_active: Analyze) -> None:
    for run, version in (
        (analyze_historical, "1.1.0"),
        (analyze_active, ACTIVE["matching_config_version"]),
    ):
        parts = run("Skills\nPython\n", "- Python").metadata.components
        assert len({p.name for p in parts}) == len(parts) >= 13
        assert all(p.version and p.config_version == version for p in parts)


def test_undated_job_leaves_experience_undecided(analyze: Analyze) -> None:
    cv = "Experience\nSoftware Engineer | Alpha Ltd\n• Wrote code.\n"
    m = only(analyze(cv, "- 5+ years of experience in software development."), "work_experience")
    assert m.status is S.INSUFFICIENT_INFORMATION


def test_processing_timeout_is_enforced(service) -> None:  # type: ignore[no-untyped-def]
    from ats_engine.extraction.text import ExtractionTimeoutError
    from ats_engine.matching.engine import MatchingEngine
    from tests.matching.conftest import REF

    base = service.engine.config
    limits = base.limits.model_copy(update={"timeout_seconds": 1e-9})
    engine = MatchingEngine(base.model_copy(update={"limits": limits}), service.extraction.taxonomy)
    cv = service.extraction.extract_cv_text("Skills\nPython\n", REF)
    from ats_engine.domain.job import JobDescriptionInput

    text = "Engineer\n\nRequirements\n" + "- Python\n- Docker experience.\n- SQL\n"
    job = service.extraction.extract_job(JobDescriptionInput(text=text), REF)
    with pytest.raises(ExtractionTimeoutError):
        engine.match(cv, job, REF)
