"""The sentence reader and the last safeguards (Phase 5.0 step 4.1)."""

from __future__ import annotations

from datetime import date

import pytest

from ats_engine.core.config import Settings
from ats_engine.domain.cv import MentionQualifier as Q
from ats_engine.domain.cv import SkillContext as C
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import MatchEvidence, MatchStatus, RequirementMatch
from ats_engine.extraction.service import ExtractionService
from ats_engine.extraction.statements import denied_phrase, read
from ats_engine.extraction.text import tokenize
from ats_engine.matching.safeguards import ConfirmationGuard
from ats_engine.matching.service import MatchingService

REF = date(2026, 6, 30)
S = MatchStatus


def reading(sentence: str) -> tuple[C | None, Q | None]:
    """Context and qualifier of the word written as [word]."""
    i = [t.text for t in tokenize(sentence)].index("[")
    low = [t.lower for t in tokenize(sentence.replace("[", "").replace("]", ""))]
    found = read(low, i, i + 1)
    return (found.context, found.qualifier) if found else (None, None)


@pytest.mark.parametrize(
    "sentence",
    [
        "I have had no opportunity to use [Terraform].",
        "My [Docker] knowledge is non-existent.",
        "Regarding [Kubernetes], I have no experience at all.",
        "At no point have I used [MongoDB].",
        "Kafka and [Terraform] are all tools I have never used.",
        pytest.param(
            "[Terraform] is one of the tools I have never used.",
            marks=pytest.mark.xfail(strict=True, reason="known gap, see the reliability report"),
        ),
        "None of my projects used [Angular].",
        "Strong in Java (no [Scala]).",
        "I know nothing about [Salesforce].",
        "[Java] is not a language I know.",
        "[Kubernetes] experience: none so far.",
        "Used Git daily; have not used [Jira].",
    ],
)
def test_denials(sentence: str) -> None:
    assert reading(sentence) == (C.NEGATED, Q.DENIED)


@pytest.mark.parametrize(
    "sentence",
    [
        "Strong in [Java] (no Scala).",
        "Reduced errors to zero using [Docker].",
        "Nothing was deployed without [Jenkins].",
        "There was no better way to learn [Docker] than running it daily.",
        "Fixed [Linux] servers that had not been patched for years.",
        "Built a [Python] tool for users who do not know SQL.",
        "If it was not in [Excel], I automated it.",
        "I am not new to [Kubernetes].",
        "Dependable customer support executive offering strong [communication].",
        "Helped clients use [Salesforce].",
        "I have no Docker experience but I have used [Linux].",
    ],
)
def test_positive_statements_are_left_alone(sentence: str) -> None:
    assert reading(sentence) == (None, None)


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("No commercial [Java].", (C.NEGATED, Q.PROFESSIONAL_DENIED)),
        ("I have not used [Docker] in production.", (C.NEGATED, Q.PRODUCTION_DENIED)),
        ("No advanced [Python] knowledge.", (C.NEGATED, Q.ADVANCED_DENIED)),
        ("No [AWS] certification.", (C.NEGATED, Q.CREDENTIAL_DENIED)),
        ("Have used [Docker], though never commercially.", (C.UNCERTAIN, Q.PROFESSIONAL_DENIED)),
        ("I do not currently use [Java].", (C.UNCERTAIN, Q.NOT_CURRENT)),
        ("Have not used [Scala] in years.", (None, Q.HISTORICAL)),
        ("No longer working with [PHP].", (None, Q.HISTORICAL)),
        ("Planning to learn [Kafka].", (C.LEARNING, Q.PLANNED)),
        ("Built personal projects using [React].", (None, Q.PERSONAL)),
        ("My manager handled [SAP].", (C.THIRD_PARTY, None)),
        ("Reports for users who do not know [SQL].", (C.THIRD_PARTY, None)),
        # an unknown verb under a negator is neither a claim nor partial support (step 4.2)
        ("I have never zorbed [Docker].", (C.UNCLASSIFIED, None)),
    ],
)
def test_scope_is_kept(sentence: str, expected: tuple[C | None, Q | None]) -> None:
    assert reading(sentence) == expected


def test_denied_phrase_looks_at_the_line_around_the_span() -> None:
    text = "First line.\nDid not manage payroll.\nManage payroll."
    second = text.index("manage payroll")
    assert denied_phrase(text, second, second + 14)
    third = text.index("Manage payroll")
    assert not denied_phrase(text, third, third + 14)


# ------------------------------------------------------------------ safeguards
@pytest.fixture(scope="module")
def service() -> MatchingService:
    settings = Settings()
    return MatchingService(settings, ExtractionService(settings))


def proposal(**update: object) -> RequirementMatch:
    """A confirmed decision as a future retriever could propose it."""
    evidence = MatchEvidence.model_validate({"origin": "cv", "snippet": "Docker", **update})
    return RequirementMatch(
        requirement_id="req-001", status=S.CONFIRMED, method="exact",
        cv_evidence=[evidence], explanation="proposed", requirement_text="Docker",
    )  # fmt: skip


def guarded(service: MatchingService, match: RequirementMatch, job: str) -> RequirementMatch:
    text = f"Open position\n\nRequirements\n- {job}\n"
    req = service.extraction.extract_job(JobDescriptionInput(text=text), REF).profile.requirements
    return ConfirmationGuard(service.config).apply(match, req[0], None)


@pytest.mark.parametrize(
    ("job", "evidence", "status", "rule"),
    [
        ("Docker is not required.", {"context": "project"}, S.NOT_APPLICABLE, "MAT-SG-001"),
        (
            "Experience with Docker.",
            {"context": "third_party"},
            S.INSUFFICIENT_INFORMATION,
            "MAT-SG-002",
        ),
        (
            "Commercial experience with Docker.",
            {"context": "project", "qualifier": "personal"},
            S.PARTIAL,
            "MAT-SG-005",
        ),
    ],
)
def test_guard_lowers_unsupported_confirmations(
    service: MatchingService, job: str, evidence: dict[str, str], status: S, rule: str
) -> None:
    out = guarded(service, proposal(**evidence), job)
    assert out.status is status
    assert out.rule_ids[-1] == rule


def test_guard_keeps_a_supported_confirmation_and_never_raises_a_status(
    service: MatchingService,
) -> None:
    good = proposal(context="work_experience")
    assert guarded(service, good, "Experience with Docker.") is good
    weak = good.model_copy(update={"status": S.PARTIAL})
    assert guarded(service, weak, "Experience with Docker.") is weak


def test_guard_considers_contradictory_evidence(service: MatchingService) -> None:
    denial = MatchEvidence.model_validate(
        {"origin": "cv", "snippet": "Docker", "context": "negated", "qualifier": "denied"}
    )
    match = proposal(context="project").model_copy(update={"observations": [denial]})
    assert guarded(service, match, "Experience with Docker.").status is S.AMBIGUOUS
    paper = denial.model_copy(update={"qualifier": Q.CREDENTIAL_DENIED})
    match = match.model_copy(update={"observations": [paper]})
    assert guarded(service, match, "Experience with Docker.").status is S.CONFIRMED


# ------------------------------------------------------------------ job wording
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Not less than 4 years of experience.", (4, None)),
        ("You have 2 or more years of experience in accounting.", (2, None)),
        ("5 years or less of experience.", (None, 5)),
        ("3 to 5+ years of experience.", (3, None)),
        ("At least one year but no more than three years of experience.", (1, 3)),
        ("At least 18 months of experience.", (1.5, None)),
    ],
)
def test_minimum_and_maximum_are_separate(
    service: MatchingService, text: str, expected: tuple[float | None, float | None]
) -> None:
    job = JobDescriptionInput(text=f"Open position\n\nRequirements\n- {text}\n")
    (req,) = service.extraction.extract_job(job, REF).profile.requirements
    assert req.experience is not None
    assert (req.experience.min_years, req.experience.max_years) == expected
    assert req.experience.associated_role != "of"


def test_one_sentence_can_hold_two_priorities(service: MatchingService) -> None:
    line = "No AWS certification required, but AWS experience is essential."
    job = JobDescriptionInput(text=f"Open position\n\nRequirements\n- {line}\n")
    reqs = service.extraction.extract_job(job, REF).profile.requirements
    assert [(r.category.value, r.priority.value) for r in reqs] == [
        ("certification", "not_required"),
        ("technical_skill", "required"),
    ]
