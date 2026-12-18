"""Regression tests for fixes made while analysing the dev/val splits (synthetic text only).

Each test pins one engine behaviour, written as a general rule with new wording, not
copied from the dataset.
"""

from __future__ import annotations

from ats_engine.domain.cv import (
    CertificationStatus,
    CompletionStatus,
    CVSectionType,
    SkillEvidenceStatus,
)
from ats_engine.domain.job import JobDescriptionInput, RequirementCategory, RequirementPriority
from ats_engine.extraction.cv_extractor import CVExtractor
from ats_engine.extraction.jd_extractor import JobRequirementExtractor
from ats_engine.extraction.segments import _strip_field
from tests.extraction.conftest import REF


def _skills(result) -> dict[str, SkillEvidenceStatus]:  # type: ignore[no-untyped-def]
    return {s.skill_id: s.evidence_status for s in result.profile.skills}


def test_pipe_header_with_many_words_is_still_a_header(cv_extractor: CVExtractor) -> None:
    cv = (
        "Experience\n"
        "Senior Site Reliability Engineer | Example Cloud Hosting Services | Jan 2021 – Present\n"
        "• Ran on-call rotations.\n"
    )
    jobs = cv_extractor.extract_text(cv, REF).profile.employment
    assert [(j.job_title, j.employer) for j in jobs] == [
        ("Senior Site Reliability Engineer", "Example Cloud Hosting Services")
    ]


def test_header_ending_in_company_abbreviation_is_not_a_sentence(
    cv_extractor: CVExtractor,
) -> None:
    cv = "Experience\nJunior Analyst, Example Data Co.\nMarch 2022 – Present\n• Built reports.\n"
    jobs = cv_extractor.extract_text(cv, REF).profile.employment
    assert len(jobs) == 1
    assert jobs[0].job_title == "Junior Analyst"


def test_parenthesised_dates_leave_no_bracket_in_employer(cv_extractor: CVExtractor) -> None:
    cv = "Experience\nAnalyst at Example Traders (Pvt) Ltd (2021-03 – 2023-04)\n• Did work.\n"
    jobs = cv_extractor.extract_text(cv, REF).profile.employment
    assert jobs[0].employer == "Example Traders (Pvt) Ltd"


def test_strip_field_keeps_balanced_brackets() -> None:
    assert (
        _strip_field("Certified Example Professional (CEP)")
        == "Certified Example Professional (CEP)"
    )
    assert _strip_field("Example Ltd (") == "Example Ltd"
    assert _strip_field("(Remote)") == "Remote"
    assert _strip_field("Name (ABC") == "Name (ABC"


def test_headless_cv_infers_education_and_certifications(cv_extractor: CVExtractor) -> None:
    cv = (
        "Alex Example\nalex@example.com\n\n"
        "Data Analyst, Example Insights Ltd\nJanuary 2022 – Present\n• Built dashboards.\n\n"
        "SQL, Python, Tableau, Excel, statistics\n\n"
        "BSc in Statistics | Example University | 2017 – 2021\n\n"
        "Example Cloud Certified Practitioner | Example Cloud | 2023\n\n"
        "English (Native), French (B1)\n"
    )
    result = cv_extractor.extract_text(cv, REF)
    p = result.profile
    inferred = {s.section_type for s in p.sections if "SEC-030" in s.detection_rules}
    assert {CVSectionType.EDUCATION, CVSectionType.CERTIFICATIONS} <= inferred
    assert all(s.heading is None for s in p.sections if "SEC-030" in s.detection_rules)
    assert [e.institution for e in p.education] == ["Example University"]
    assert p.education[0].completion_status is CompletionStatus.COMPLETED
    assert [c.name for c in p.certifications] == ["Example Cloud Certified Practitioner"]
    # the degree line is not misread as a job
    assert [j.job_title for j in p.employment] == ["Data Analyst"]
    assert any(w.code == "EXT-004" for w in result.warnings)


def test_dated_certification_listing_is_completed_with_note(cv_extractor: CVExtractor) -> None:
    cv = "Certifications\nExampleSec Plus | ExampleSec | 2022\n"
    cert = cv_extractor.extract_text(cv, REF).profile.certifications[0]
    assert cert.certification_status is CertificationStatus.COMPLETED
    assert cert.uncertainty  # the completion was read from the listing, and says so


def test_comma_inside_piped_credential_name_is_kept(cv_extractor: CVExtractor) -> None:
    cv = "Certifications\nExample Certified Professional, Java SE Developer | Example Corp | 2023\n"
    cert = cv_extractor.extract_text(cv, REF).profile.certifications[0]
    assert cert.name == "Example Certified Professional, Java SE Developer"


def test_in_progress_credential_is_learning_not_training(cv_extractor: CVExtractor) -> None:
    cv = (
        "Skills\nPower BI, SQL, Excel, Python\n\n"
        "Certifications\nExample Power BI Analyst Certificate (in progress)\n"
    )
    skills = _skills(cv_extractor.extract_text(cv, REF))
    assert skills["skill:power_bi"] is SkillEvidenceStatus.LISTED


def test_job_title_alone_is_not_demonstrated(cv_extractor: CVExtractor) -> None:
    cv = "Experience\nDevOps Engineer | Example Hosting | Jan 2020 – Dec 2022\n• Wrote runbooks.\n"
    skills = _skills(cv_extractor.extract_text(cv, REF))
    assert skills.get("skill:devops") is SkillEvidenceStatus.LISTED


def test_agent_noun_title_is_not_fuzzy_matched_to_activity(cv_extractor: CVExtractor) -> None:
    cv = "Experience\nOffice Administrator | Example Holdings | Jan 2020 – Dec 2022\n• Filed records.\n"
    skills = _skills(cv_extractor.extract_text(cv, REF))
    assert "skill:office_administration" not in skills


def test_company_suffix_is_not_a_skill(cv_extractor: CVExtractor) -> None:
    cv = (
        "Experience\nSecurity Engineer | Example Bank PLC | Jan 2020 – Dec 2022\n"
        "• Hardened Linux servers and ran Nmap scans.\n"
    )
    skills = _skills(cv_extractor.extract_text(cv, REF))
    assert "skill:plc_programming" not in skills


def test_have_not_yet_worked_with_is_negation(cv_extractor: CVExtractor) -> None:
    cv = "Summary\nAnalyst.\nHave not yet worked with Tableau.\n"
    skills = _skills(cv_extractor.extract_text(cv, REF))
    assert skills["skill:tableau"] is SkillEvidenceStatus.NEGATED_ONLY


def test_unheaded_list_after_lead_in_is_a_requirement_section(
    jd_extractor: JobRequirementExtractor,
) -> None:
    jd = "Analyst\n\nThe ideal candidate will have:\n- Experience with SQL.\n- Knowledge of Python.\n"
    result = jd_extractor.extract(JobDescriptionInput(text=jd), REF)
    skills = {r.canonical_skill_id for r in result.profile.requirements if r.is_explicit}
    assert {"skill:sql", "skill:python"} <= skills


def test_heading_with_apostrophe_is_recognised(jd_extractor: JobRequirementExtractor) -> None:
    jd = "Analyst\n\nWhat We're Looking For\n- Experience with SQL.\n"
    result = jd_extractor.extract(JobDescriptionInput(text=jd), REF)
    assert any(s.heading == "What We're Looking For" for s in result.profile.sections)


def test_whole_clause_credential_is_one_requirement(jd_extractor: JobRequirementExtractor) -> None:
    jd = "Analyst\n\nNice to Have\n- Example Level 5 Diploma in People Management certification.\n"
    result = jd_extractor.extract(JobDescriptionInput(text=jd), REF)
    certs = [
        r for r in result.profile.requirements if r.category is RequirementCategory.CERTIFICATION
    ]
    assert [c.certification for c in certs] == ["Example Level 5 Diploma in People Management"]
    assert not any(r.category is RequirementCategory.EDUCATION for r in result.profile.requirements)


def test_degree_field_with_and_stays_in_degree(jd_extractor: JobRequirementExtractor) -> None:
    jd = "Officer\n\nRequirements\n- A degree in Logistics and Supply Chain Management is required.\n"
    result = jd_extractor.extract(JobDescriptionInput(text=jd), REF)
    assert not any(
        r.canonical_skill_id == "skill:supply_chain_management" for r in result.profile.requirements
    )
    assert any(r.category is RequirementCategory.EDUCATION for r in result.profile.requirements)


def test_ms_office_is_not_a_masters_degree(jd_extractor: JobRequirementExtractor) -> None:
    jd = "Clerk\n\nRequirements\n- Proficiency in MS Office.\n"
    result = jd_extractor.extract(JobDescriptionInput(text=jd), REF)
    assert not any(r.category is RequirementCategory.EDUCATION for r in result.profile.requirements)


def test_no_experience_required_is_not_a_required_cue(
    jd_extractor: JobRequirementExtractor,
) -> None:
    jd = "Trainee\n\nAbout You\n- No previous banking experience is required.\n"
    result = jd_extractor.extract(JobDescriptionInput(text=jd), REF)
    exp = [
        r for r in result.profile.requirements if r.category is RequirementCategory.WORK_EXPERIENCE
    ]
    assert exp
    assert all(r.priority is not RequirementPriority.REQUIRED for r in exp)
