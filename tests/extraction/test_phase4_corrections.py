"""Phase 4 corrections to Phase 3 extraction (development fixtures, synthetic text).

The four defect patterns were first seen on the Phase 3 held-out split, which is
therefore *exposed*. These fixtures use new wording, so the rules stay general.
"""

from __future__ import annotations

import pytest

from ats_engine.domain.cv import CertificationStatus, CVSectionType, SkillEvidenceStatus
from ats_engine.domain.job import GroupRelation, JobDescriptionInput, RequirementCategory
from ats_engine.extraction.cv_extractor import CVExtractor
from ats_engine.extraction.jd_extractor import JobRequirementExtractor
from ats_engine.extraction.sections import lookup_heading
from tests.extraction.conftest import REF


# 1. Compound headings: the credential type wins whatever the word order.
@pytest.mark.parametrize(
    ("heading", "kind"),
    [
        ("Courses & Certifications", CVSectionType.CERTIFICATIONS),
        ("Certifications and Courses", CVSectionType.CERTIFICATIONS),
        ("Training / Licences", CVSectionType.CERTIFICATIONS),
        ("Education & Training", CVSectionType.EDUCATION),
        ("Skills & Interests", CVSectionType.SKILLS),
    ],
)
def test_compound_heading_precedence(heading: str, kind: CVSectionType) -> None:
    found = lookup_heading(heading)
    assert found is not None
    assert found[0] is kind


def test_courses_and_certifications_section_keeps_both_kinds(cv_extractor: CVExtractor) -> None:
    cv = (
        "Workshops & Certifications\n"
        "Example Certified Data Engineer | Example Cloud | 2022\n"
        "Introduction to Tableau (online course), Example Academy, 2023\n"
    )
    p = cv_extractor.extract_text(cv, REF).profile
    assert p.sections[0].section_type is CVSectionType.CERTIFICATIONS
    statuses = {c.name: c.certification_status for c in p.certifications}
    assert statuses["Example Certified Data Engineer"] is CertificationStatus.COMPLETED
    assert statuses["Introduction to Tableau"] is CertificationStatus.TRAINING_COURSE


# 2. AND relationships between soft skills.
@pytest.mark.parametrize(
    "line",
    [
        "- Strong negotiation and leadership skills.",
        "- Excellent time management and problem-solving abilities.",
    ],
)
def test_soft_skill_and_pair_is_all_of(jd_extractor: JobRequirementExtractor, line: str) -> None:
    jd = f"Coordinator\n\nRequirements\n{line}\n"
    prof = jd_extractor.extract(JobDescriptionInput(text=jd), REF).profile
    soft = [
        r.requirement_id for r in prof.requirements if r.category is RequirementCategory.SOFT_SKILL
    ]
    assert len(soft) == 2
    assert any(
        g.relation is GroupRelation.ALL_OF and sorted(g.member_ids) == sorted(soft)
        for g in prof.groups
    )


def test_soft_and_technical_skills_are_not_grouped_together(
    jd_extractor: JobRequirementExtractor,
) -> None:
    jd = "Analyst\n\nRequirements\n- Excel and communication.\n"
    prof = jd_extractor.extract(JobDescriptionInput(text=jd), REF).profile
    assert prof.groups == []


# 3. Negated exposure is negation, not uncertainty.
@pytest.mark.parametrize(
    "sentence",
    [
        "No practical familiarity with Tableau.",
        "Never any professional exposure to Tableau.",
        "No exposure to Tableau so far.",
    ],
)
def test_negator_before_weaker_cue_is_negation(cv_extractor: CVExtractor, sentence: str) -> None:
    p = cv_extractor.extract_text(f"Summary\nAnalyst.\n{sentence}\n", REF).profile
    assert {s.skill_id: s.evidence_status for s in p.skills}["skill:tableau"] is (
        SkillEvidenceStatus.NEGATED_ONLY
    )


def test_plain_exposure_stays_uncertain(cv_extractor: CVExtractor) -> None:
    p = cv_extractor.extract_text("Summary\nAnalyst.\nSome exposure to Tableau.\n", REF).profile
    assert {s.skill_id: s.evidence_status for s in p.skills}["skill:tableau"] is (
        SkillEvidenceStatus.UNCERTAIN
    )


# 4. Skill-specific duration requirements.
@pytest.mark.parametrize(
    ("line", "skill"),
    [
        ("- 4+ years of experience in Vue.js.", "skill:vue"),
        ("- 3 years of Node.js development.", "skill:nodejs"),
        ("- Two years of Python programming.", "skill:python"),
    ],
)
def test_skill_specific_experience(
    jd_extractor: JobRequirementExtractor, line: str, skill: str
) -> None:
    jd = f"Developer\n\nRequirements\n{line}\n"
    prof = jd_extractor.extract(JobDescriptionInput(text=jd), REF).profile
    exp = [r.experience for r in prof.requirements if r.experience is not None]
    assert exp
    assert exp[0].experience_type == "skill_specific"
    assert exp[0].associated_skill_ids == [skill]


def test_general_experience_stays_general(jd_extractor: JobRequirementExtractor) -> None:
    jd = "Developer\n\nRequirements\n- 3+ years of experience in software development.\n"
    prof = jd_extractor.extract(JobDescriptionInput(text=jd), REF).profile
    exp = [r.experience for r in prof.requirements if r.experience is not None]
    assert exp[0].experience_type == "general"


# 5. An ambiguous name that is a whole bullet is a skill; prose use is not.
def test_lone_bullet_ambiguous_skill(jd_extractor: JobRequirementExtractor) -> None:
    jd = "Developer\n\nNice to have\n- React\n- Ability to react quickly to incidents\n"
    prof = jd_extractor.extract(JobDescriptionInput(text=jd), REF).profile
    assert [r.canonical_skill_id for r in prof.requirements if r.canonical_skill_id] == [
        "skill:react"
    ]
