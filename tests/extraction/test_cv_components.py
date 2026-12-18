"""Component behaviour of CV extraction on small synthetic CVs."""

from __future__ import annotations

import pytest

from ats_engine.domain.cv import (
    CertificationStatus,
    CompletionStatus,
    CVExtractionResult,
    CVSectionType,
    EmploymentType,
    MetricType,
    SkillContext,
    SkillEntity,
    SkillEvidenceStatus,
)
from ats_engine.extraction.cv_extractor import CVExtractor
from tests.extraction.conftest import REF


def run(ex: CVExtractor, text: str) -> CVExtractionResult:
    return ex.extract_text(text, REF)


def skill(result: CVExtractionResult, skill_id: str) -> SkillEntity | None:
    return next((s for s in result.profile.skills if s.skill_id == skill_id), None)


# --------------------------------------------------------------------------- sections
@pytest.mark.parametrize(
    ("heading", "expected"),
    [
        ("WORK EXPERIENCE", CVSectionType.EXPERIENCE),
        ("Professional Experience", CVSectionType.EXPERIENCE),
        ("Employment History:", CVSectionType.EXPERIENCE),
        ("Academic Background", CVSectionType.EDUCATION),
        ("Licenses & Certifications", CVSectionType.CERTIFICATIONS),
        ("Technical Skills", CVSectionType.SKILLS),
        ("Personal Projects", CVSectionType.PROJECTS),
        ("Volunteer Work", CVSectionType.VOLUNTEERING),
        ("Internships", CVSectionType.INTERNSHIPS),
    ],
)
def test_section_headings(cv_extractor: CVExtractor, heading: str, expected: CVSectionType) -> None:
    r = run(cv_extractor, f"Alex Example\n\n{heading}\nSome content line here\n")
    assert expected in {s.section_type for s in r.profile.sections}


def test_keyword_in_sentence_is_not_a_heading(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Summary\nI gained experience in education and skills training.\n")
    types = [s.section_type for s in r.profile.sections]
    assert CVSectionType.EXPERIENCE not in types
    assert CVSectionType.EDUCATION not in types


def test_headless_cv_is_partial_with_warning(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Alex Example\nI build web apps with Python and Django.\n")
    assert r.status.value == "partial"
    assert "EXT-004" in {w.code for w in r.warnings}
    assert skill(r, "skill:python") is not None


# --------------------------------------------------------------------------- skills
SKILLS_CV = """Alex Example

Skills
Languages: C#, C++, Python, Go
Frameworks: .NET, ASP.NET, Node.js

Experience
Software Engineer | Example Corp | Jan 2021 - Present
• Built services in C# and deployed them with Docker.
• Supported a team that used Java for billing.
• Currently learning TypeScript.
• No experience with Azure.
• Organised Go meetups for the community.
"""


def test_technical_tokens_are_kept_whole(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, SKILLS_CV)
    for sid in ("skill:csharp", "skill:cpp", "skill:dotnet", "skill:aspnet", "skill:nodejs"):
        assert skill(r, sid) is not None, sid
    assert skill(r, "skill:c") is None  # "C#" is not "C"


def test_skill_contexts(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, SKILLS_CV)
    csharp = skill(r, "skill:csharp")
    assert csharp is not None
    assert csharp.evidence_status is SkillEvidenceStatus.DEMONSTRATED
    assert {SkillContext.SKILL_LIST, SkillContext.WORK_EXPERIENCE} <= {
        o.context for o in csharp.occurrences
    }
    java = skill(r, "skill:java")
    assert java is not None and java.evidence_status is SkillEvidenceStatus.THIRD_PARTY_ONLY
    assert not java.is_asserted
    ts = skill(r, "skill:typescript")
    assert ts is not None and ts.evidence_status is SkillEvidenceStatus.LEARNING_ONLY
    azure = skill(r, "skill:azure")
    assert azure is not None and azure.evidence_status is SkillEvidenceStatus.NEGATED_ONLY
    assert not azure.is_asserted


def test_ambiguous_alias_needs_context(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Summary\nI like to go hiking and I am ready to go.\n")
    assert skill(r, "skill:go_lang") is None
    r2 = run(cv_extractor, SKILLS_CV)
    go = skill(r2, "skill:go_lang")
    assert go is not None  # listed in the skills section


def test_java_is_not_javascript(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Skills\nJavaScript, TypeScript\n")
    assert skill(r, "skill:javascript") is not None
    assert skill(r, "skill:java") is None


def test_no_invented_proficiency_or_skill_years(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, SKILLS_CV)
    docker = skill(r, "skill:docker")
    assert docker is not None
    assert docker.self_reported_proficiency == []
    assert docker.explicit_skill_duration is None
    # A role-associated statement may exist, but never as a skill duration.
    for st in docker.experience:
        assert st.kind == "role_associated"


def test_explicit_proficiency_and_years_are_quoted(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Skills\nPython (Advanced) - 5 years\n")
    py = skill(r, "skill:python")
    assert py is not None
    assert "Advanced" in py.self_reported_proficiency
    assert py.explicit_skill_duration is not None


def test_keyword_stuffing_warning(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Skills\nPython Python Python Python Python\n")
    assert "EXT-010" in {w.code for w in r.warnings}


def test_out_of_taxonomy_word_is_not_a_skill(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Skills\nQuuxlang, Frobnicator\n")
    assert r.profile.skills == []


def test_soft_skill_claim_vs_demonstrated(cv_extractor: CVExtractor) -> None:
    claim = run(cv_extractor, "Summary\nExcellent leadership skills.\n")
    lead = skill(claim, "skill:leadership")
    assert lead is not None and lead.evidence_status is SkillEvidenceStatus.LISTED
    shown = run(
        cv_extractor,
        "Experience\nManager | Example Ltd | 2020 - 2022\n• Led a team of 6 analysts.\n",
    )
    lead2 = skill(shown, "skill:leadership")
    assert lead2 is not None and lead2.evidence_status is SkillEvidenceStatus.DEMONSTRATED


# --------------------------------------------------------------------------- employment
EMP_CV = """Experience
Example Analytics (Pvt) Ltd
Senior Engineer | Jan 2022 – Present
• Developed APIs.
Engineer | March 2019 – Dec 2021
• Wrote tests.

Data Analyst Intern, Sample Bank PLC, Colombo
Jun 2018 - Dec 2018
• Built dashboards.

Volunteering
Tutor, Community Centre, 2016 - 2017
"""


def test_employment_records(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, EMP_CV)
    emp = r.profile.employment
    assert [e.job_title for e in emp] == [
        "Senior Engineer",
        "Engineer",
        "Data Analyst Intern",
        "Tutor",
    ]
    assert emp[0].employer == emp[1].employer == "Example Analytics (Pvt) Ltd"
    assert emp[0].is_current
    assert emp[2].employer == "Sample Bank PLC"
    assert emp[2].employment_type is EmploymentType.INTERNSHIP
    assert emp[3].employment_type is EmploymentType.VOLUNTEER


def test_missing_employer_is_not_invented(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Experience\nSoftware Engineer\n2019 - 2021\n• Built things.\n")
    assert len(r.profile.employment) == 1
    assert r.profile.employment[0].employer is None


# --------------------------------------------------------------------------- education
def test_education_status_and_fields(cv_extractor: CVExtractor) -> None:
    r = run(
        cv_extractor,
        "Education\nBSc (Hons) in Computer Science | University of Colombo | 2015 - 2019\n\n"
        "MSc Data Science, University of Moratuwa (Expected 2027)\n\n"
        "GCE Advanced Level, Royal College, 2014\n",
    )
    edu = r.profile.education
    assert [e.completion_status for e in edu][:2] == [
        CompletionStatus.COMPLETED,
        CompletionStatus.EXPECTED,
    ]
    assert edu[0].field_of_study == "Computer Science"
    assert edu[0].institution == "University of Colombo"
    assert edu[1].completion_status is not CompletionStatus.COMPLETED  # ongoing != completed
    assert any("Advanced Level" in e.qualification for e in edu)


# --------------------------------------------------------------------------- certifications
def test_certification_statuses_never_verified(cv_extractor: CVExtractor) -> None:
    r = run(
        cv_extractor,
        "Certifications\nAWS Certified Solutions Architect – Associate | Amazon Web Services | 2023\n"
        "Certified Kubernetes Administrator (CKA) (in progress)\n"
        "Docker Fundamentals Course, Udemy, 2021\n"
        "Scrum Master Certification (expired)\n",
    )
    certs = r.profile.certifications
    assert [c.certification_status for c in certs] == [
        CertificationStatus.COMPLETED,
        CertificationStatus.IN_PROGRESS,
        CertificationStatus.TRAINING_COURSE,
        CertificationStatus.EXPIRED,
    ]
    assert all(c.verified is False for c in certs)


# --------------------------------------------------------------------------- achievements
def test_achievements_exclude_dates_versions_and_phones(cv_extractor: CVExtractor) -> None:
    r = run(
        cv_extractor,
        "Experience\nEngineer | Example Ltd | 2019 - 2023\n"
        "• Reduced API latency by 30% in 2021 using Python 3.11.\n"
        "• Managed a budget of $50,000.\n"
        "• Call +94 77 555 0123 for references.\n",
    )
    ach = r.profile.achievements
    values = sorted(a.value for a in ach if a.value is not None)
    assert values == [30.0, 50000.0]
    assert {a.metric_type for a in ach} == {MetricType.PERCENTAGE_CHANGE, MetricType.CURRENCY}
    assert all(a.parent_record_id for a in ach)


def test_no_number_no_achievement_value(cv_extractor: CVExtractor) -> None:
    r = run(
        cv_extractor,
        "Experience\nEngineer | Example Ltd | 2019 - 2023\n• Greatly improved performance.\n",
    )
    assert all(a.value is None for a in r.profile.achievements)


# --------------------------------------------------------------------------- languages, contact
def test_languages_are_only_what_is_written(cv_extractor: CVExtractor) -> None:
    r = run(
        cv_extractor,
        "Nimal Example\nColombo, Sri Lanka\n\nLanguages\nEnglish – Fluent; Tamil – B2\n",
    )
    langs = {lang.language: lang.normalized_proficiency for lang in r.profile.languages}
    assert langs == {"English": "fluent", "Tamil": "B2"}  # Sinhala not inferred from name/location


def test_languages_label_with_programming_languages(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Skills\nLanguages: Python, Java\n")
    assert r.profile.languages == []
    assert skill(r, "skill:python") is not None


def test_contact_is_separate_from_profile(cv_extractor: CVExtractor) -> None:
    r = run(cv_extractor, "Alex Example\nalex@example.com | +1 555 010 0199\n\nSkills\nPython\n")
    assert r.contact is not None
    assert r.contact.emails == ["alex@example.com"]
    assert r.contact.name == "Alex Example"
    dumped = r.profile.model_dump_json()
    assert "alex@example.com" not in dumped
    assert "555 010" not in dumped
