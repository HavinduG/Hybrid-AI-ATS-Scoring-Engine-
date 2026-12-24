"""CV wording read with extraction configuration 1.1.0 (step 8.5)."""

from __future__ import annotations

import pytest

from ats_engine.domain.cv import CandidateProfile
from ats_engine.extraction.service import ExtractionService
from tests.extraction.conftest import REF
from tests.extraction.test_statements import service_for


@pytest.fixture(scope="module")
def service() -> ExtractionService:
    return service_for("1.1.0")


def read(service: ExtractionService, heading: str, text: str) -> CandidateProfile:
    return service.extract_cv_text(f"Jo Example\n{heading}\n{text}\n", REF).profile


@pytest.mark.parametrize(
    ("line", "skill", "level"),
    [
        ("Python: Advanced", "Python", "Advanced"),
        ("React \u2013 Intermediate", "React", "Intermediate"),
        ("Python | Advanced", "Python", "Advanced"),
        ("Power BI (intermediate level)", "Power BI", "intermediate level"),
        ("Docker: Familiar", "Docker", "Familiar"),
        ("Java \u2014 Working knowledge", "Java", "Working knowledge"),
        ("Python\nAdvanced", "Python", "Advanced"),
        ("Advanced: Python, SQL", "SQL", "Advanced"),
        ("Python: advanced, SQL: basic, Excel", "SQL", "basic"),
        ("Python (5 years)", "Python", "5 years"),
        # no level of the skill
        ("Python - advanced data pipelines", "Python", None),
        ("Docker: used daily in production", "Docker", None),
        ("Databases: MySQL, PostgreSQL", "MySQL", None),
        ("Python: advanced, SQL: basic, Excel", "Microsoft Excel", None),
    ],
)
def test_skill_levels(service: ExtractionService, line: str, skill: str, level: str | None) -> None:
    text = f"Jo Example\nSkills\n{line}\n"
    found = {s.canonical_name: s for s in read(service, "Skills", line).skills}
    assert found[skill].self_reported_proficiency == ([level] if level else [])
    if level and level != "5 years":  # a length has no span of its own
        span = next(o.proficiency_span for o in found[skill].occurrences if o.proficiency_text)
        assert span is not None and text[span.start : span.end] == level


def test_familiar_and_learning_are_no_practical_use(service: ExtractionService) -> None:
    skills = read(service, "Skills", "Cloud: AWS (familiar), Azure (learning)\nExcel: none").skills
    assert {s.canonical_name: s.evidence_status.value for s in skills} == {
        "AWS": "uncertain",
        "Microsoft Azure": "learning_only",
        "Microsoft Excel": "negated_only",
    }


@pytest.mark.parametrize(
    ("entry", "kind", "field", "institution", "status"),
    [
        ("BSc Computer Science, Southmere University, 2012 - 2015",
         "bachelor", "Computer Science", "Southmere University", "completed"),
        ("Computer Science BSc (Hons) - Southmere University 2012 - 2015",
         "bachelor", "Computer Science", "Southmere University", "completed"),
        ("Bachelor of Science in Information Technology\nNorthfield University",
         "bachelor", "Information Technology", "Northfield University", "unknown"),
        ("Civil Engineering, HND, City College",
         "higher_diploma", "Civil Engineering", "City College", "unknown"),
        ("2012 - 2015 Mathematics BSc, Southmere University",
         "bachelor", "Mathematics", "Southmere University", "completed"),
        ("Southmere University - BA English Literature - 2015",
         "bachelor", "English Literature", "Southmere University", "completed"),
        ("Master of Business Administration, City College, 2010",
         "master", "Business Administration", "City College", "completed"),
        ("BSc Physics\nExpected graduation December 2027", "bachelor", "Physics", None, "expected"),
        ("Currently pursuing a bachelor's degree", "bachelor", None, None, "ongoing"),
        # interpretation_v1, step 8.4 (exposed): given up, although two years are stated
        ("Computer Science BSc (Hons) - Southmere University, left after second year (2013 - 2015)",
         "bachelor", "Computer Science", "Southmere University", "incomplete"),
        ("Higher National Diploma", "higher_diploma", None, None, "unknown"),
    ],
)  # fmt: skip
def test_education(
    service: ExtractionService,
    entry: str,
    kind: str,
    field: str | None,
    institution: str | None,
    status: str,
) -> None:
    (r,) = read(service, "Education", entry).education
    assert (r.qualification_type.value, r.field_of_study) == (kind, field)
    assert (r.institution, r.completion_status.value) == (institution, status)


@pytest.mark.parametrize(
    ("line", "status", "exam"),
    [
        ("AWS Certified Solutions Architect - Associate", "completed", None),
        ("CCNA, valid until March 2028", "completed", None),
        ("Two of three certification papers passed", "in_progress", "partial"),
        ("ACCA (part-qualified)", "in_progress", "partial"),
        ("CIMA: all four papers passed", "unknown", "passed"),  # the exam is not the certificate
        ("Passed the PMP exam", "unknown", "passed"),
        ("Failed the CPA exam in 2020", "unknown", "failed"),
        ("PMP - valid until March 2024", "expired", None),
        ("First aid certificate (no longer valid)", "expired", None),
        ("Studying for the CISSP", "in_progress", None),
        ("AWS Cloud Practitioner training course completed 2022", "training_course", None),
    ],
)
def test_certificates(service: ExtractionService, line: str, status: str, exam: str | None) -> None:
    (r,) = read(service, "Certifications", line).certifications
    assert (r.certification_status.value, r.exam_result) == (status, exam)


def test_certificates_in_sentences(service: ExtractionService) -> None:
    held = read(service, "Summary", "I am a Certified Public Accountant with ten years in audit.")
    assert [c.name for c in held.certifications] == ["Certified Public Accountant"]
    for text in (
        "I do not hold the CIMA certification.",
        "Prepared clients for the ISO 9001 certification.",
        "Completed 20 licence renewals for clients.",
        "Passed all safety audits.",
    ):
        assert not read(service, "Summary", text).certifications, text


def test_the_old_configuration_reads_as_before() -> None:
    old = service_for("1.0.0")
    (record,) = read(old, "Certifications", "Two of three certification papers passed").certifications  # fmt: skip
    assert record.certification_status.value == "completed" and record.exam_result is None
    assert not read(old, "Skills", "Python: Advanced").skills
