"""Phase 7.3: the job match score, from text to number.

The expected numbers of the reference cases are calculated by hand from the weights of policy
2.2.0: skills 0.4, experience 0.3, education, certifications and other requirements 0.1 each;
required 1, preferred, unspecified and ambiguous 0.5. The calculation stands next to each case.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import yaml
from pydantic import ValidationError

from ats_engine.core.config import Settings
from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult
from ats_engine.domain.matching import CandidateJobMatchReport, MatchStatus
from ats_engine.domain.scoring import (
    CriterionState,
    MandatoryState,
    MergeKind,
    ScoreResult,
    ScoreStatus,
)
from ats_engine.domain.semantic import HybridMatchReport, MatchingMode
from ats_engine.matching.service import MatchingService
from ats_engine.scoring.job_match import JobMatchScorer
from ats_engine.scoring.policy import ScoringPolicy, load_scoring_policy
from ats_engine.semantic.pipeline import HybridMatchingService
from tests.matching.conftest import REF
from tests.matching.test_scoring_units import grouped
from tests.semantic.test_pipeline import CONFIG, FakeModel
from tests.versions import ACTIVE

DIR = Path(__file__).resolve().parents[2] / "config" / "scoring"
# The policy of the run: weights, credits and formulas are the same from 2.2.0 on.
POLICY = load_scoring_policy(DIR, Settings().scoring_config_version)
POLICIES = {v: load_scoring_policy(DIR, v) for v in ("2.2.0", ACTIVE["scoring_config_version"])}
CV = """Jordan Example
jordan@example.com

Work Experience
Software Engineer, Example Ltd
January 2021 - January 2023
- Developed services in Python and PostgreSQL.

Education
BSc Computer Science, University of Examplia, 2016 - 2020

Certifications
AWS Certified Solutions Architect, 2022

Languages
English (fluent)

Skills
Python (2 years), PostgreSQL, React
Currently learning Docker
"""
DEGREE = "Bachelor's degree in Computer Science"
AWS = "AWS Certified Solutions Architect certification"
TWO_YEARS = "2 years of software development experience is required"


def policy_with(**changes: Any) -> ScoringPolicy:
    """The policy of the run with other values in ``job_match.scoring``."""
    raw = POLICY.model_dump(mode="json")
    raw["job_match"]["scoring"] |= changes
    return ScoringPolicy.model_validate_json(json.dumps(raw))


def posting(requirements: str) -> JobDescriptionInput:
    return JobDescriptionInput(text=f"Software Engineer\n\nRequirements\n{requirements}\n")


def inputs(
    service: MatchingService, requirements: str, cv: str = CV
) -> tuple[JobExtractionResult, CandidateJobMatchReport]:
    job = posting(requirements)
    return service.extraction.extract_job(job, REF), service.analyze_text(cv, job, REF)


def score(
    service: MatchingService, requirements: str, cv: str = CV, policy: ScoringPolicy = POLICY
) -> ScoreResult:
    return JobMatchScorer().score(*inputs(service, requirements, cv), policy)


def lines(*texts: str) -> str:
    return "\n".join(f"- {t}" for t in texts)


def details(result: ScoreResult) -> list[Any]:
    return [c.criterion for c in result.contributions]


def criterion(result: ScoreResult, text: str) -> Any:
    found = [c for c in details(result) if text in c.job.identity]
    assert len(found) == 1, [c.job.identity for c in details(result)]
    return found[0]


def mandatory(result: ScoreResult) -> tuple[int, int, int]:
    """Satisfied, unsatisfied, unresolved."""
    if result.mandatory is None:
        return (0, 0, 0)
    return (
        len(result.mandatory.ids(MandatoryState.CONFIRMED)),
        len(result.mandatory.ids(MandatoryState.UNSATISFIED)),
        len(result.mandatory.ids(MandatoryState.UNRESOLVED)),
    )


class Case(NamedTuple):
    requirements: str
    value: float | None
    coverage: float
    bounds: tuple[float, float]
    required: tuple[int, int, int]


def full(
    requirements: str, value: float, satisfied: int, unsatisfied: int, unresolved: int = 0
) -> Case:
    """Everything could be evaluated: the bounds are the value."""
    return Case(requirements, value, 1, (value, value), (satisfied, unsatisfied, unresolved))


def check(result: ScoreResult, case: Case) -> None:
    assert result.value == (None if case.value is None else pytest.approx(case.value))
    assert result.coverage is not None
    assert (result.coverage.ratio or 0.0) == pytest.approx(case.coverage)
    assert result.bounds is not None
    assert (result.bounds.lower, result.bounds.upper) == pytest.approx(case.bounds)
    assert mandatory(result) == case.required


# ---------------------------------------------------------------- reference cases, from text
REFERENCE = {
    # 0.4 + 0.3 + 0.1 + 0.1 + 0.1 = 1
    "A all satisfied": full(
        lines(
            "Python is required",
            TWO_YEARS,
            f"{DEGREE} is required",
            f"{AWS} is required",
            "Fluent English is required",
        ),
        100, 5, 0,
    ),
    "B all unsatisfied": full(
        lines(
            "Java is required",
            "8 years of software development experience is required",
            "Master's degree in Computer Science is required",
            "PMP certification is required",
            "Fluent German is required",
        ),
        0, 0, 5,
    ),
    # skills 1/2 of 0.4, experience 0.3, education 0: 0.5 of 0.4 + 0.3 + 0.1
    "C mixed": full(
        lines(
            "Python is required",
            "Java is required",
            TWO_YEARS,
            "Master's degree in Computer Science is required",
        ),
        62.5, 2, 2,
    ),
    # (0.2 + 0.3) / 0.7: no education asked for, so nothing is gained or lost with it
    "D no education": full(
        lines("Python is required", "Java is required", TWO_YEARS), 100 * 0.5 / 0.7, 2, 1
    ),
    # (0 + 0.3 + 0.1 + 0.1) / 0.9
    "E no certification": full(
        lines("Java is required", TWO_YEARS, f"{DEGREE} is required", "Fluent English is required"),
        100 * 0.5 / 0.9, 3, 1,
    ),
    # Python once and Java once: 1/2, and not 2/3
    "F repeated skill": full(
        lines("Python is required", "Java is required", "Python is required"), 50, 1, 1
    ),
    # one experience unit (0.3) and Java (0): Python gets no second credit as a skill
    "G skill and its duration": full(
        lines("2 years of Python experience is required", "Java is required"),
        100 * 0.3 / 0.7, 1, 1,
    ),
    # PostgreSQL 0.4, eight years of development 0
    "H independent skill and experience": full(
        lines("PostgreSQL is required", "8 years of software development experience is required"),
        100 * 0.4 / 0.7, 1, 1,
    ),
    # 24 of 48 months: not met, so 0 under the binary default
    "I measured shortfall": full(
        lines("PostgreSQL is required", "4 years of Python experience is required"),
        100 * 0.4 / 0.7, 1, 1,
    ),
    # React is listed without a time: open. 0.4 of 0.7 evaluated; lowest (0.4 + 0) / 0.7
    "J unknown duration": Case(
        lines("PostgreSQL is required", "3 years of React experience is required"),
        100, 0.4 / 0.7, (100 * 0.4 / 0.7, 100), (1, 0, 1),
    ),
    # 1 / (1 + 0.5) and 0.5 / (1 + 0.5)
    "K required met": full(lines("Python is required", "Java is preferred"), 200 / 3, 1, 0),
    "K preferred met": full(lines("Java is required", "Python is preferred"), 100 / 3, 0, 1),
    "L optional and not required": full(
        lines("Python is required", "Java is optional", "No degree required"), 100, 1, 0
    ),
    # the pair is one unit and not satisfied, PostgreSQL is: 1/2
    "M and group": full(
        lines("Python and Java are required", "PostgreSQL is required"), 50, 1, 1
    ),
    "N or group": full(lines("React or Angular is required", "Java is required"), 50, 1, 1),
    "O minimum count reached": full(
        lines("At least two of Python, React and Java", "Kubernetes is required"), 50, 1, 1
    ),
    "O minimum count missed": full(
        lines("At least two of Python, Java and Kubernetes", "PostgreSQL is required"), 50, 1, 1
    ),
    # Kubernetes is open: 1 of 2 units evaluated
    "Q unknown condition": Case(
        lines("Python is required", "Kubernetes is required if working remotely"),
        100, 0.5, (50, 100), (1, 0, 1),
    ),
    # "learning" is no number: nothing evaluated, so no value
    "V all unresolved": Case(lines("Docker is required"), None, 0, (0, 100), (0, 0, 1)),
}  # fmt: skip


@pytest.mark.parametrize("name", REFERENCE)
def test_reference_case(service: MatchingService, name: str) -> None:
    case = REFERENCE[name]
    result = score(service, case.requirements)
    check(result, case)
    if case.value is None:
        assert result.status is ScoreStatus.INSUFFICIENT_INFORMATION
    else:
        complete = case.coverage == 1
        assert result.status is (ScoreStatus.COMPUTED if complete else ScoreStatus.INCOMPLETE)
    assert sum(c.applied_weight for c in result.contributions) == pytest.approx(1)


def test_p_nested_group(service: MatchingService) -> None:
    """(Python and Java) or PostgreSQL: satisfied. (Python and Java) and PostgreSQL: not."""
    job, report = inputs(service, lines("Python or Java or PostgreSQL or Kubernetes is required"))
    a, b, c, d = (r.requirement_id for r in job.profile.requirements)
    match = report.group_matches[0]

    def result(outer: str) -> ScoreResult:
        shape: dict[str, tuple[str, list[str], int | None]] = {
            "inner": ("all_of", [a, b], None),
            "outer": (outer, ["inner", c], None),
        }
        groups = [
            match.model_copy(
                update={"group_id": g, "relation": r, "member_ids": m, "member_statuses": {}}
            )
            for g, (r, m, _) in shape.items()
        ]
        return JobMatchScorer().score(
            job.model_copy(update={"profile": grouped(job.profile, shape)}),
            report.model_copy(update={"group_matches": groups}),
            POLICY,
        )

    # units: the outer group, and Kubernetes (not evidenced)
    check(result("any_of"), full("", 50, 1, 1))
    check(result("all_of"), full("", 0, 0, 2))
    outer = next(x for x in details(result("any_of")) if x.job.relation)
    assert outer.job.member_credits == {"inner": 0.0, c: 1.0}
    assert d not in outer.job.requirement_ids


def with_status(
    report: CandidateJobMatchReport, skill: str, status: MatchStatus
) -> CandidateJobMatchReport:
    template = next(m for m in report.requirement_matches if m.cv_evidence)
    found = status is not MatchStatus.NOT_EVIDENCED
    changed = [
        m.model_copy(
            update={
                "status": status,
                "cv_evidence": template.cv_evidence if found else [],
                "method": template.method if found else None,
            }
        )
        if m.canonical_skill_id == f"skill:{skill}"
        else m
        for m in report.requirement_matches
    ]
    return report.model_copy(update={"requirement_matches": changed})


@pytest.mark.parametrize(
    ("skills", "status"), [("Python, PostgreSQL", "contradiction"), ("PostgreSQL", "not_evidenced")]
)
def test_r_contradiction(service: MatchingService, skills: str, status: str) -> None:
    """Asserted and denied, or only denied: no credit, and marked as contradicted."""
    cv = f"Summary\nI have no experience with Python.\n\nSkills\n{skills}\n"
    result = score(service, lines("Python is required", "PostgreSQL is required"), cv)
    check(result, full("", 50, 1, 1))
    assert criterion(result, "python").job.match_status == status
    assert result.mandatory is not None
    assert [r.contradicted for r in result.mandatory.requirements] == [True, False]


def test_s_incomplete_cv(service: MatchingService) -> None:
    """Python was seen. Java may stand on the page that nobody could read."""
    job = service.extraction.extract_job(
        posting(lines("Python is required", "Java is required")), REF
    )
    cv = service.extraction.extract_cv_text(CV, REF).model_copy(update={"is_complete": False})
    report = service.engine.match(cv, job, REF, cv_text=CV)
    result = JobMatchScorer().score(job, report, POLICY)
    check(result, Case("", 100, 0.5, (50, 100), (1, 0, 1)))


def test_unreadable_cv_has_no_score_and_no_zero(service: MatchingService) -> None:
    result = score(service, lines("Python is required"), cv="\n \n")
    assert result.status is ScoreStatus.UNAVAILABLE and result.value is None
    assert any("could not be read" in m for m in result.missing_information)


def test_t_no_job_description(service: MatchingService) -> None:
    result = JobMatchScorer().score(None, None, POLICY)
    assert result.status is ScoreStatus.NOT_APPLICABLE and result.value is None
    job, _ = inputs(service, lines("Python is required"))
    assert JobMatchScorer().score(job, None, POLICY).status is ScoreStatus.UNAVAILABLE


@pytest.mark.parametrize("text", ["We are a friendly company.", "- Java is optional"])
def test_u_no_usable_requirement_is_not_100(service: MatchingService, text: str) -> None:
    result = score(service, text)
    assert result.status is ScoreStatus.INSUFFICIENT_INFORMATION and result.value is None


def test_w_semantic_advisory_changes_nothing(service: MatchingService) -> None:
    requirements = lines("Python is required", "Kubernetes is required", TWO_YEARS)
    job, report = inputs(service, requirements)
    settings = Settings(_env_file=None, semantic_matching_enabled=True)  # type: ignore[call-arg]
    # A model for which every text is identical to every other one.
    advisory = HybridMatchingService(settings, service, CONFIG, FakeModel(same=True))
    hybrid = advisory.analyze(CV, posting(requirements), REF, MatchingMode.SEMANTIC_ADVISORY)
    assert isinstance(hybrid, HybridMatchReport)
    scorer = JobMatchScorer()
    assert scorer.score(job, hybrid, POLICY) == scorer.score(job, report, POLICY)


# ------------------------------------------------------------------------- repetitions
def kinds(result: ScoreResult, text: str) -> list[MergeKind]:
    return [m.kind for m in criterion(result, text).job.merged]


def test_merged_statements_stay_visible(service: MatchingService) -> None:
    result = score(service, lines("Python is required", "Python is required"))
    (merged,) = criterion(result, "python").job.merged
    assert merged.kind is MergeKind.EXACT_DUPLICATE and merged.requirement_ids == ["req-002"]
    result = score(service, lines("PostgreSQL is required", "Postgres is required"))
    assert kinds(result, "postgresql") == [MergeKind.ALIAS_DUPLICATE]
    result = score(service, lines("2 years of Python experience is required"))
    assert kinds(result, "python") == [MergeKind.EXTRACTION_ARTIFACT]
    result = score(service, lines("2 years of Python experience is required", "Python is required"))
    assert sorted(kinds(result, "python")) == [MergeKind.EXTRACTION_ARTIFACT, MergeKind.SUBSUMED]


def test_repeated_certification_counts_once(service: MatchingService) -> None:
    result = score(service, lines(f"{AWS} is required", f"{AWS} is required"))
    assert len(result.contributions) == 1 and result.value == 100


@pytest.mark.parametrize(
    "pair",
    [
        ("Java is required", "JavaScript is required"),
        ("AWS is required", "Azure is required"),
        ("React is required", "Angular is required"),
        ("Git is required", "GitHub is required"),
        ("Python is required", "Python is required if working remotely"),
        ("Advanced Python is required", "2 years of Python experience is required"),
        ("2 years of Python experience is required", "2 years of Java experience is required"),
    ],
)
def test_different_requirements_stay_apart(service: MatchingService, pair: tuple[str, str]) -> None:
    result = score(service, lines(*pair))
    assert len(result.contributions) == 2, [c.job.identity for c in details(result)]


@pytest.mark.parametrize("years", [(2, 4), (4, 2)])
def test_the_longer_minimum_wins(service: MatchingService, years: tuple[int, int]) -> None:
    need = lines(*(f"{n} years of Python experience is required" for n in years))
    result = score(service, need)
    (only,) = details(result)
    assert only.job.required_months == 48 and result.value == 0


def test_the_higher_level_is_not_lost(service: MatchingService) -> None:
    """Counted once, as the stronger one, which the report cannot confirm."""
    result = score(service, lines("Python is required", "Advanced Python is required"))
    (only,) = details(result)
    assert "advanced" in only.job.identity and only.credit is None


def test_a_weaker_priority_never_hides_a_requirement(service: MatchingService) -> None:
    """4 years preferred does not absorb "Python is required"."""
    result = score(
        service, lines("Python is required", "4 years of Python experience is preferred")
    )
    assert mandatory(result) == (1, 0, 0) and len(result.contributions) == 2


def test_conflicting_priorities_are_ambiguous(service: MatchingService) -> None:
    result = score(service, lines("Python is required", "Python is preferred", "Java is required"))
    check(result, full("", 100 / 3, 0, 1))  # 0.5 / (0.5 + 1)
    assert criterion(result, "python").job.priority == "ambiguous"
    assert "SCO-101" in {w.code for w in result.warnings}


def test_duty_and_the_skill_in_it_are_one_unit(service: MatchingService) -> None:
    text = "Software Engineer\n\nResponsibilities\n- Design Python services for customers\n"
    job = JobDescriptionInput(text=text)
    result = JobMatchScorer().score(
        service.extraction.extract_job(job, REF), service.analyze_text(CV, job, REF), POLICY
    )
    assert len(result.contributions) == 1 and result.value == 100
    assert kinds(result, "python") == [MergeKind.EXTRACTION_ARTIFACT]


# ------------------------------------------------------------------------- conservative credit
@pytest.mark.parametrize(
    ("requirement", "reason"),
    [
        (f"Valid {AWS} is required", "validity"),
        ("Docker is required", "being learned"),
        ("Kubernetes is required if working remotely", "condition"),
        ("A driving licence is required for field assignments", "condition"),
        ("AWS certification is required for the cloud team", "condition"),
        ("Python is required only for the support position", "condition"),
        ("If working remotely, Python is required", "condition"),
        ("Weekend availability is required only for the support position", "condition"),
    ],
)
def test_open_and_not_credited(service: MatchingService, requirement: str, reason: str) -> None:
    found = details(score(service, lines(requirement)))
    assert any(reason in c.reason for c in found if c.credit is None), [
        (c.credit, c.reason) for c in found
    ]


@pytest.mark.parametrize(
    ("requirement", "historical", "active"),
    [
        # The policies withhold the credit for different reasons; neither gives it.
        ("Advanced Python is required", "level 'advanced'", "proficiency level is asked"),
        ("Python (expert) is required", "level 'expert'", "proficiency level is asked"),
        ("3+ years of Python or React", "members are met", "required: 3 year(s)"),
        ("Experience with PostgreSQL and 2 years of React", "meant for the skill", "React"),
    ],
)
def test_open_and_not_credited_by_version(
    historical_service: MatchingService,
    active_service: MatchingService,
    requirement: str,
    historical: str,
    active: str,
) -> None:
    for service, version, reason in (
        (historical_service, "2.2.0", historical),
        (active_service, ACTIVE["scoring_config_version"], active),
    ):
        found = details(score(service, lines(requirement), policy=POLICIES[version]))
        assert any(reason in c.reason for c in found if c.credit is None), [
            (version, c.credit, c.reason) for c in found
        ]


@pytest.mark.parametrize(
    "requirement", ["Python is required for this role", "Python is required for all candidates"]
)
def test_no_condition(service: MatchingService, requirement: str) -> None:
    assert score(service, lines(requirement)).value == 100


def test_known_conditions(service: MatchingService) -> None:
    job, report = inputs(
        service, lines("Python is required", "Kubernetes is required if working remotely")
    )
    scorer = JobMatchScorer()
    holds = scorer.score(job, report, POLICY, applicability={"req-002": True})
    check(holds, full("", 50, 1, 1))
    does_not = scorer.score(job, report, POLICY, applicability={"req-002": False})
    check(does_not, full("", 100, 1, 0))
    with pytest.raises(ValueError, match="unknown requirements"):
        scorer.score(job, report, POLICY, applicability={"req-9": True})


@pytest.mark.parametrize(("months", "credit"), [(3, 3 / 36), (12, 12 / 36), (24, 24 / 36), (36, 1)])
def test_proportional_is_an_option_and_hides_no_gap(
    service: MatchingService, months: int, credit: float
) -> None:
    cv = f"Skills\nPython ({months} months)\n"
    need = lines("3 years of Python experience is required")
    share = score(service, need, cv, policy_with(experience_credit="proportional"))
    binary = score(service, need, cv)
    assert share.value == pytest.approx(100 * credit)
    assert binary.value == (100 if months == 36 else 0)
    for result in (share, binary):
        assert mandatory(result) == ((1, 0, 0) if months == 36 else (0, 1, 0))
        assert result.mandatory is not None
        (entry,) = result.mandatory.requirements
        assert (entry.required_months, entry.evidenced_months) == (36, months)


def test_professional_years_need_a_job(service: MatchingService) -> None:
    need = lines("2 years of professional Python experience is required")
    assert score(service, need).value == 100  # used in a job
    result = score(service, need, "Skills\nPython (2 years)\n")
    assert result.value is None and mandatory(result) == (0, 0, 1)


def test_maximum(service: MatchingService) -> None:
    """The CV shows 25 months. A range is no exclusion; a stated maximum is one."""
    assert score(service, lines("1-2 years of software development experience")).value == 100
    assert score(service, lines("Up to 5 years of software development experience")).value == 100
    assert score(service, lines("Up to 1 year of software development experience")).value == 0


def test_degree_or_experience_is_one_unit_in_a_fixed_category(service: MatchingService) -> None:
    need = lines(f"{DEGREE} or equivalent experience is required")
    for cv in (CV, "Skills\nPython\n", CV.replace("BSc Computer Science", "Attended")):
        (unit,) = details(score(service, need, cv))
        assert unit.category == "education"


def test_study_in_progress_is_not_a_degree(service: MatchingService) -> None:
    cv = "Education\nBSc Computer Science, University of Examplia, 2024 - present\n"
    result = score(service, lines(f"{DEGREE} is required"), cv)
    assert result.value == 0 and mandatory(result) == (0, 1, 0)


@pytest.mark.parametrize(
    ("cv", "need"),
    [
        ("Summary\nWorked alongside Kubernetes developers.\n", "Kubernetes is required"),
        ("Skills\nPython (beginner)\n", "Advanced Python is required"),
        ("Summary\nCurrently learning Docker.\n", "Docker is required"),
        ("Summary\nManaged to avoid React entirely.\n", "React is required"),
        ("Skills\nPython (3 months)\n", "3 years of Python experience is required"),
    ],
)
def test_safeguards_give_no_credit(service: MatchingService, cv: str, need: str) -> None:
    assert not any(c.credit for c in details(score(service, lines(need), cv)))


@pytest.mark.parametrize(
    ("cv", "need"),
    [
        ("Summary\nReceived weekly Tableau reports.\n", "Tableau is required"),
        ("Summary\nMy cloud experience stops short of Azure.\n", "Azure is required"),
    ],
)
def test_known_false_confirmations_still_get_credit(
    historical_service: MatchingService, active_service: MatchingService, cv: str, need: str
) -> None:
    """A documented defect of matching policy 1.1.0, corrected in 1.3.0.

    The score cannot repair it. If the first half fails, the historical version changed.
    """
    result = score(historical_service, lines(need), cv, POLICIES["2.2.0"])
    assert result.value == 100
    assert "false_confirmations" in {x.limitation_id for x in result.limitations}
    now = score(active_service, lines(need), cv, POLICIES[ACTIVE["scoring_config_version"]])
    assert not now.value


def test_confirmation_without_valid_evidence_is_open(service: MatchingService) -> None:
    job, report = inputs(service, lines("Python is required"))
    bare = [
        m.model_copy(
            update={"cv_evidence": [e.model_copy(update={"valid": False}) for e in m.cv_evidence]}
        )
        for m in report.requirement_matches
    ]
    result = JobMatchScorer().score(
        job, report.model_copy(update={"requirement_matches": bare}), POLICY
    )
    assert result.value is None
    assert criterion(result, "python").job.match_status == "confirmed"  # the original decision


def test_a_statement_nobody_understood_removes_the_bounds(service: MatchingService) -> None:
    result = score(service, lines("Python is required", "Ability to work under pressure"))
    assert result.bounds is None
    assert result.value == 100 and result.status is ScoreStatus.INCOMPLETE


# ------------------------------------------------------------------------- invariants
POOL = [
    "Python is required", "Java is required", "Docker is required", "React is preferred",
    "PostgreSQL is preferred", "Kubernetes is required if working remotely", TWO_YEARS,
    "4 years of Python experience is required", "3 years of React experience is required",
    f"{DEGREE} is required", "Master's degree in Physics is preferred", f"{AWS} is required",
    "PMP certification is preferred", "Fluent English is required", "Fluent German is preferred",
    "React or Angular is required", "Python and Java are required", "Java is optional",
    "At least two of Python, React and Java", "Python is preferred",
]  # fmt: skip


def same(a: ScoreResult, b: ScoreResult) -> None:
    assert a.value == (None if b.value is None else pytest.approx(b.value))
    assert a.coverage is not None and b.coverage is not None
    assert (a.coverage.ratio or 0) == pytest.approx(b.coverage.ratio or 0)
    assert (a.bounds is None) == (b.bounds is None)
    if a.bounds and b.bounds:
        assert (a.bounds.lower, a.bounds.upper) == pytest.approx((b.bounds.lower, b.bounds.upper))
    assert mandatory(a) == mandatory(b)


@pytest.mark.parametrize("seed", range(40))
def test_invariants(service: MatchingService, seed: int) -> None:
    rng = random.Random(seed)
    chosen = rng.sample(POOL, rng.randint(1, 9))
    result = score(service, lines(*chosen))
    assert result == score(service, lines(*chosen))  # deterministic
    if result.value is not None:
        assert result.bounds is not None and 0 <= result.value <= 100
        assert result.bounds.lower - 1e-9 <= result.value <= result.bounds.upper + 1e-9
        if result.status is ScoreStatus.COMPUTED:
            assert result.bounds.lower == pytest.approx(result.bounds.upper)
    for c in result.contributions:
        if c.criterion.state is not CriterionState.EVALUATED:
            assert c.criterion.credit is None and c.points == 0

    same(score(service, lines(*rng.sample(chosen, len(chosen)))), result)  # other order
    same(score(service, lines(*chosen, rng.choice(chosen))), result)  # a repeated statement
    # repeated evidence, then other personal details and interests
    same(score(service, lines(*chosen), CV + "Python, " * 20 + "Python\n"), result)
    personal = CV.replace("Jordan Example", "Maria Beispiel, born 1961, married, Norwegian")
    same(score(service, lines(*chosen), personal + "\nInterests\nChess, sailing\n"), result)


@pytest.mark.parametrize("seed", range(20))
def test_one_more_satisfied_requirement_never_costs(service: MatchingService, seed: int) -> None:
    rng = random.Random(seed)
    skills = {"python": "Python", "java": "Java", "kubernetes": "Kubernetes", "react": "React"}
    need = [f"{n} is {rng.choice(['required', 'preferred'])}" for n in skills.values()]
    job, report = inputs(service, lines(*need, TWO_YEARS))
    for s in skills:
        status = rng.choice([MatchStatus.CONFIRMED, MatchStatus.NOT_EVIDENCED])
        report = with_status(report, s, status)
    before = JobMatchScorer().score(job, report, POLICY).value
    for s in skills:
        better = with_status(report, s, MatchStatus.CONFIRMED)
        after = JobMatchScorer().score(job, better, POLICY).value
        assert before is not None and after is not None and after >= before - 1e-9


def test_more_documented_months_never_cost(service: MatchingService) -> None:
    need = lines("3 years of Python experience is required", "React is required")
    for policy in (POLICY, policy_with(experience_credit="proportional")):
        values = [
            score(service, need, f"Skills\nPython ({m} months), React\n", policy).value or 0
            for m in (1, 6, 12, 24, 35, 36, 60)
        ]
        assert values == sorted(values) and values[-1] == 100


# ------------------------------------------------------------------------- policy and isolation
@pytest.mark.parametrize("version", ["2.0.0", "2.1.0"])
def test_older_policies_have_no_job_match_rules(service: MatchingService, version: str) -> None:
    job, report = inputs(service, lines("Python is required"))
    with pytest.raises(ValueError, match="no job match rules"):
        JobMatchScorer().score(job, report, load_scoring_policy(DIR, version))


def test_foreign_reports_are_refused(service: MatchingService) -> None:
    job, report = inputs(service, lines("Python is required"))
    meta = report.metadata.model_copy(update={"matching_config_version": "1.0.0"})
    with pytest.raises(ValueError, match=r"1\.0\.0"):
        JobMatchScorer().score(job, report.model_copy(update={"metadata": meta}), POLICY)
    _, other = inputs(service, lines("Java is required"))  # same ids, another job
    with pytest.raises(ValueError, match="does not belong"):
        JobMatchScorer().score(job, other, POLICY)


def test_only_the_job_match_rules_are_new() -> None:
    old, new = (
        yaml.safe_load((DIR / f"v{v}.yaml").read_text(encoding="utf-8")) for v in ("2.1.0", "2.2.0")
    )
    assert new["job_match"].pop("scoring")
    for part in (old, new):
        del part["config_version"], part["algorithm_version"]
    assert old == new


@pytest.mark.parametrize(
    "change",
    [
        {"experience_credit": "half"},
        {"qualitative_partial": 0.5},
        {"condition_patterns": ["("]},
        {"matching_versions": []},
        {"prerequisites": {"minimum_units": 0}},
        {"limitations": {}},
        {"learning_credit": 0.3},
    ],
)
def test_bad_policy_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        policy_with(**change)


def test_result_is_labelled_and_holds_no_personal_data(service: MatchingService) -> None:
    result = score(service, lines("Python is required", "Java is required"))
    assert result.config_version == POLICY.config_version and result.calibration is not None
    assert "uncalibrated" in result.calibration.model_dump_json()
    assert ScoreResult.model_validate_json(result.model_dump_json()) == result
    text = result.model_dump_json().casefold()
    assert "similarity" not in text and "jordan" not in text


def test_no_model_and_no_web_framework_is_loaded() -> None:
    code = (
        "import sys, ats_engine.scoring.job_match;"
        "print([m for m in ('torch','sentence_transformers','numpy','fastapi','pdfplumber',"
        "'ats_engine.semantic','ats_engine.parsing.service') if m in sys.modules])"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
