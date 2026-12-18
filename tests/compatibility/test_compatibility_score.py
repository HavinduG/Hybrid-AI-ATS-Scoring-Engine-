"""Phase 7.2: the ATS compatibility score.

Expected numbers are calculated by hand from the weights of policy 2.1.0. A PDF without tables has
these criteria, with equal weights inside a category:

    text accessibility 0.30          2    0.15 each    (no diagrams, no notes: DOCX only)
    layout 0.25                      3    0.25 / 3     (no table)
    document integrity 0.20          7    0.20 / 7
    section structure 0.15           1    0.15
    information accessibility 0.10   3    0.10 / 3
"""

from __future__ import annotations

import math
import random
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from ats_engine.compatibility.analyzer import CompatibilityAnalyzer, _issues
from ats_engine.domain.compatibility import (
    ELIGIBILITY,
    PROBLEMS,
    ATSCompatibilityReport,
    CompatibilityEvidence,
    CompatibilityRuleResult,
    FindingKind,
    PageKind,
    RuleOutcome,
    UnsupportedCheck,
)
from ats_engine.domain.scoring import CriterionState, ScoreResult, ScoreStatus
from ats_engine.scoring import load_scoring_policy
from ats_engine.scoring.compatibility import POLICY_VERSION, CompatibilityScorer
from ats_engine.scoring.policy import ScoringPolicy
from tests.compatibility.cases import (
    CASES,
    CV,
    chart,
    docx,
    dots,
    drawing,
    full_page,
    pdf,
    photo_page,
    scan_page,
    scanned_cv,
    swap,
    table,
    two_columns,
    with_page,
)

DIR = Path(__file__).resolve().parents[2] / "config" / "scoring"
RAW = yaml.safe_load((DIR / f"v{POLICY_VERSION}.yaml").read_text(encoding="utf-8"))
POLICY = load_scoring_policy(DIR, POLICY_VERSION)
COMPAT = yaml.safe_load((DIR.parent / "compatibility" / "v1.1.0.yaml").read_text(encoding="utf-8"))
CAUSES = list(RAW["compatibility"]["scoring"]["criteria"])
Analyze = Callable[..., ATSCompatibilityReport]
S, R = CriterionState, RuleOutcome
CLOSE = 1e-9


def score(report: ATSCompatibilityReport, policy: ScoringPolicy = POLICY) -> ScoreResult:
    return CompatibilityScorer().score(report, policy)


def states(result: ScoreResult) -> dict[str, str]:
    return {c.criterion.criterion_id: c.criterion.state.value for c in result.contributions}


def numbers(result: ScoreResult) -> tuple[Any, ...]:
    """Everything of the calculation, without places in the text."""
    c = result.coverage
    return (result.value, result.status, c, result.bounds, states(result))


@pytest.fixture(scope="module")
def change(analyzer: CompatibilityAnalyzer) -> Callable[..., ATSCompatibilityReport]:
    """A report with other outcomes. The analyzer groups the issues, as in a real report."""

    def build(
        report: ATSCompatibilityReport, outcomes: dict[str, RuleOutcome], pages: int = 1
    ) -> ATSCompatibilityReport:
        rules = []
        for old in report.rules:
            if old.rule_id not in outcomes:
                rules.append(old)
                continue
            outcome = outcomes[old.rule_id]
            policy = analyzer.config.rules[old.rule_id]
            values: dict[str, Any] = {
                "rule_id": old.rule_id, "rule_version": "1", "name": old.name,
                "category": old.category, "outcome": outcome, "severity": "informational",
                "message": "Changed by a test.", "kind": outcome.value,
            }  # fmt: skip
            if outcome is R.PASS:
                values["kind"] = FindingKind.NO_PROBLEM_SEEN
            elif outcome in PROBLEMS:
                note = CompatibilityEvidence(observation="Seen.", source="test")
                cause = next(
                    k for k, v in RAW["compatibility"]["scoring"]["criteria"].items()
                    if old.rule_id in v["rules"]
                )  # fmt: skip
                values |= {
                    "severity": getattr(policy.severity, outcome.value),
                    "kind": getattr(policy.kind, outcome.value),
                    "evidence": [note], "evidence_total": pages, "root_cause_id": cause,
                }  # fmt: skip
            rules.append(CompatibilityRuleResult.model_validate(values))
        where: dict[str, set[int]] = {r.rule_id: set() for r in rules}
        return report.model_copy(
            update={"rules": rules, "issues": _issues(rules, where, readable=True)}
        )

    return build


Change = Callable[..., ATSCompatibilityReport]


# --------------------------------------------------------- hand-calculated reference cases
def test_a_everything_passed(analyze: Analyze) -> None:
    result = score(analyze(pdf()))
    assert (result.value, result.status) == (100, ScoreStatus.COMPUTED)
    assert result.coverage and result.coverage.ratio == 1 and result.coverage.complete
    assert result.bounds and (result.bounds.lower, result.bounds.upper) == (100, 100)
    evaluated = [c for c in result.contributions if c.criterion.state is S.EVALUATED]
    assert len(evaluated) == 2 + 3 + 7 + 1 + 3


def test_b_one_failure(analyze: Analyze) -> None:
    broken = next(c for c in CASES if c.name == "broken e-mail")
    result = score(analyze(broken.content()))
    assert result.value == pytest.approx(100 * (1 - 0.10 / 3), abs=CLOSE)  # 96.667
    assert result.status is ScoreStatus.COMPUTED


def test_c_several_rules_with_one_cause(analyze: Analyze, change: Change) -> None:
    clean = analyze(pdf())
    expected = pytest.approx(100 * (1 - 0.25 / 3), abs=CLOSE)  # 91.667
    once = score(change(clean, {"ORD-001": R.FAIL}))
    twice = score(change(clean, {"ORD-001": R.FAIL, "ORD-003": R.FAIL}))
    often = score(change(clean, {"ORD-001": R.FAIL, "ORD-003": R.FAIL}, pages=40))
    assert once.value == expected and twice.value == expected and often.value == expected
    (hit,) = [c.criterion for c in often.contributions if c.criterion.credit == 0]
    assert hit.rule_ids == ["ORD-001", "ORD-003"] and hit.occurrences == 80  # shown, not counted


def test_d_independent_failures_add_up(analyze: Analyze, change: Change) -> None:
    result = score(change(analyze(pdf()), {"TYP-002": R.FAIL, "CON-001": R.FAIL}))
    assert result.value == pytest.approx(100 * (1 - 0.20 / 7 - 0.10 / 3), abs=CLOSE)  # 93.810


def test_e_unknown_and_failure(analyze: Analyze, change: Change) -> None:
    result = score(change(analyze(pdf()), {"LYT-002": R.UNKNOWN, "CON-001": R.FAIL}))
    open_, lost = 0.25 / 3, 0.10 / 3
    assert result.coverage and result.bounds
    assert result.coverage.ratio == pytest.approx(1 - open_)  # 91.667 %
    assert result.value == pytest.approx(100 * (1 - open_ - lost) / (1 - open_))  # 96.364
    assert result.bounds.lower == pytest.approx(100 * (1 - open_ - lost))  # 88.333
    assert result.bounds.upper == pytest.approx(100 * (1 - lost))  # 96.667
    assert result.status is ScoreStatus.INCOMPLETE


def test_f_everything_open(analyze: Analyze, change: Change) -> None:
    report = analyze(pdf())
    rules = {r for c in POLICY.compatibility.scoring.criteria.values() for r in c.rules}  # type: ignore[union-attr]
    result = score(change(report, dict.fromkeys(rules, R.UNKNOWN)))
    assert result.value is None and result.status is ScoreStatus.INSUFFICIENT_INFORMATION
    assert result.coverage and result.coverage.ratio == 0
    assert result.bounds and (result.bounds.lower, result.bounds.upper) == (0, 100)


def test_g_full_scan_without_ocr(analyze: Analyze) -> None:
    result = score(analyze(scanned_cv()))
    assert result.value is None and result.rounded_value is None and result.bounds is None
    assert result.status is ScoreStatus.INSUFFICIENT_INFORMATION
    by_id = {c.criterion.criterion_id: c.criterion for c in result.contributions}
    assert by_id["scanned_pages"].credit == 0 and "ocr" in by_id["scanned_pages"].requires
    assert by_id["column_order"].state is S.UNKNOWN
    missing = {p.prerequisite_id for p in result.prerequisites if not p.met}
    assert missing == {"TEXT-001", "minimum_words", "maximum_unread_page_share"}
    assert result.recommendations[0].basis == "prerequisite"
    assert all(c.points == 0 for c in result.contributions)


@pytest.mark.parametrize("page", [full_page(chart), full_page(dots), photo_page, drawing])
def test_h_decorative_page(analyze: Analyze, page: Callable[[Any], None]) -> None:
    result = score(analyze(with_page(page)))
    assert result.coverage and result.bounds
    assert result.value == 100 and result.status is ScoreStatus.INCOMPLETE
    assert not [c for c in result.contributions if c.criterion.credit == 0]
    assert result.coverage.ratio == pytest.approx(0.85)
    assert (result.bounds.lower, result.bounds.upper) == pytest.approx((85, 100))


def test_i_no_work_experience(analyze: Analyze) -> None:
    def without(cv: list[tuple[str, int, bool]]) -> list[tuple[str, int, bool]]:
        texts = [t for t, _, _ in cv]
        start, end = texts.index("Experience"), texts.index("Education")
        more = ("Volunteer work at the local library and the repair cafe of the town hall", 10)
        return [*cv[:start], *cv[end:], ("Interests", 13, True), *[(*more, False)] * 3]

    result = score(analyze(pdf(without)))
    assert result.value == 100 and result.status is ScoreStatus.COMPUTED
    assert states(result)["detached_dates"] == "not_applicable"


def test_j_columns_and_tables_that_were_read(analyze: Analyze) -> None:
    columns = score(analyze(two_columns(40)))
    assert columns.value == 100 and columns.status is ScoreStatus.COMPUTED
    tables = score(analyze(docx(extra=table()), "cv.docx"))
    assert tables.value == 100 and states(tables)["table_text"] == "evaluated"
    # A DOCX has no page edges and overlaps before it is rendered: 2 of 3 layout criteria open.
    assert tables.coverage and tables.coverage.ratio == pytest.approx(0.75 + 0.25 / 3)


# ------------------------------------------------------------------------- availability
def test_files_that_cannot_be_read_have_no_number(analyze: Analyze) -> None:
    for content, name, cause in (
        (b"%PDF-1.4 nothing", "cv.pdf", "file_damaged"),
        (b"plain text", "cv.txt", "file_type"),
        (b"", "cv.pdf", "file_damaged"),
    ):
        result = score(analyze(content, name))
        assert result.value is None and result.status is ScoreStatus.UNAVAILABLE
        assert result.contributions == [] and result.bounds is None
        assert [e.root_cause_id for e in result.excluded_findings] == [cause]
        assert [r.basis for r in result.recommendations] == ["prerequisite"]
        assert result.missing_information


def test_a_prerequisite_wins_over_high_coverage(analyze: Analyze) -> None:
    short = analyze(pdf(lambda cv: cv[:3]))
    result = score(short)
    assert result.value is None and result.status is ScoreStatus.INSUFFICIENT_INFORMATION
    report = analyze(pdf())
    assert report.characteristics
    for facts in ({"word_count": 59}, {"page_kinds": {1: PageKind.SCAN}, "page_count": 1}):
        changed = report.characteristics.model_copy(update=facts)
        result = score(report.model_copy(update={"characteristics": changed}))
        assert result.value is None and result.coverage and result.coverage.ratio == 1
        assert result.status is ScoreStatus.INSUFFICIENT_INFORMATION
    with pytest.raises(ValidationError, match="prerequisite"):
        ScoreResult.model_validate({**result.model_dump(), "status": "incomplete", "value": 50})


def test_partly_scanned_document(analyze: Analyze) -> None:
    result = score(analyze(with_page(scan_page)))  # one text page, one scan
    assert result.value == pytest.approx(85) and result.status is ScoreStatus.INCOMPLETE
    assert result.bounds is None  # the unread page may have any other problem
    assert all(c.bounds is None for c in result.components)
    assert any("1 page(s) with text were not read" in m for m in result.missing_information)


def test_low_coverage_gives_no_number(analyze: Analyze) -> None:
    raw = {**RAW, "compatibility": {**RAW["compatibility"], "minimum_coverage": 0.9}}
    strict = ScoringPolicy.model_validate(raw)
    report = analyze(with_page(photo_page))  # 85 %
    assert score(report).value == 100
    assert score(report, strict).value is None


# ------------------------------------------------------------------- states and findings
def test_the_universe_is_the_same_for_every_readable_document(analyze: Analyze) -> None:
    for case in CASES:
        report = analyze(case.content(), f"cv{case.suffix}")
        result = score(report)
        if report.analysis_status == "unavailable":
            continue
        assert sorted(states(result)) == sorted(CAUSES), case.name
        assert [c.configured_weight for c in result.components] == [0.30, 0.25, 0.20, 0.15, 0.10]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.rule_id}-{c.name}")
def test_only_eligible_causes_cost_something(analyze: Analyze, case: Any) -> None:
    report = analyze(case.content(), f"cv{case.suffix}")
    result = score(report)
    failed = {c.criterion.criterion_id for c in result.contributions if c.criterion.credit == 0}
    eligible = {i.root_cause_id for i in report.issues if i.scoring_eligibility == "eligible"}
    assert failed == eligible & set(CAUSES)
    # Every issue is somewhere: as a criterion or as an excluded finding with a reason.
    shown = {c.criterion.root_cause_id for c in result.contributions}
    assert {i.root_cause_id for i in report.issues} <= shown | {
        e.root_cause_id for e in result.excluded_findings
    }
    for c in result.contributions:
        if c.criterion.state is S.EVALUATED:
            assert c.criterion.rule_ids and (c.criterion.credit == 1 or c.criterion.evidence)
        elif c.criterion.state is not S.NOT_APPLICABLE:
            assert c.criterion.reason.count("Open") == 1 and c.applied_weight > 0


def test_a_warning_is_neither_a_failure_nor_a_pass(analyze: Analyze, change: Change) -> None:
    result = score(change(analyze(pdf()), {"LYT-002": R.WARNING}))
    assert result.value == 100 and states(result)["page_edge"] == "unknown"
    assert result.coverage and result.coverage.ratio < 1


def test_findings_outside_the_score_change_nothing(analyze: Analyze) -> None:
    clean = score(analyze(pdf()))
    for name in ("pale", "shuffled", "white on white", "copy restricted", "reversed"):
        case = next(c for c in CASES if c.name == name)
        result = score(analyze(case.content()))
        assert result.value == 100 and result.coverage == clean.coverage, name
        (excluded,) = result.excluded_findings
        assert excluded.reason and excluded.evidence
        assert [r.basis for r in result.recommendations] == ["not_scored"]


def test_missing_contact_details_cost_nothing(analyze: Analyze) -> None:
    result = score(analyze(pdf(lambda cv: [x for x in cv if "Email" not in x[0]])))
    assert result.value == 100 and states(result)["contact_details"] == "not_applicable"
    assert [e.root_cause_id for e in result.excluded_findings] == ["contact_details"]


def test_a_possible_consequence_is_open(analyze: Analyze, change: Change) -> None:
    # Missing spaces can hide the contact details, so only the first one costs something.
    result = score(change(analyze(pdf()), {"TYP-004": R.FAIL, "CON-001": R.FAIL}))
    assert states(result)["missing_spaces"] == "evaluated"
    assert states(result)["contact_details"] == "unknown"
    assert "consequence of missing_spaces" in result.model_dump_json()


def test_state_table(analyze: Analyze, change: Change) -> None:
    clean = analyze(pdf())
    for outcome, state in (
        (R.PASS, S.EVALUATED),
        (R.UNKNOWN, S.UNKNOWN),
        (R.NOT_EVALUATED, S.NOT_EVALUATED),
        (R.NOT_APPLICABLE, S.NOT_APPLICABLE),
    ):
        assert states(score(change(clean, {"LYT-002": outcome})))["page_edge"] == state
    word = states(score(analyze(docx(), "cv.docx")))
    assert word["page_edge"] == word["overlapping_text"] == "unsupported"
    # One open rule is enough: the other one does not prove the property.
    half = score(change(clean, {"ORD-003": R.UNKNOWN}))
    assert states(half)["column_order"] == "unknown"


def test_a_disabled_rule_gives_no_credit(analyze: Analyze) -> None:
    report = analyze(pdf())
    less = report.model_copy(
        update={
            "rules": [r for r in report.rules if r.rule_id != "TYP-001"],
            "coverage": report.coverage.model_copy(update={"disabled_rules": ["TYP-001"]}),
        }
    )
    result = score(less)
    assert states(result)["unmapped_text"] == "disabled" and result.value == 100
    no_text_check = less.model_copy(
        update={
            "rules": [r for r in report.rules if r.rule_id != "TEXT-001"],
            "coverage": report.coverage.model_copy(update={"disabled_rules": ["TEXT-001"]}),
        }
    )
    assert score(no_text_check).value is None


def test_limits_of_the_engine_stay_visible(analyze: Analyze) -> None:
    result = score(analyze(pdf()))
    limits = {x.limitation_id: x.limits_criteria for x in result.limitations}
    assert limits["columns_stored_as_lines"] == ["column_order"]
    assert limits["lost_letters"] == ["unmapped_text"]
    assert "commercial_ats" in limits
    assert "word_page_geometry" not in limits  # not for a PDF
    assert result.calibration and result.calibration.status == "uncalibrated"
    assert any("commercial" in x for x in result.calibration.limitations)


# ----------------------------------------------------------------------- mathematics
def recomputed(result: ScoreResult) -> tuple[float, float]:
    """Score and coverage from the serialised breakdown alone, with the category weights."""
    data = result.model_dump(mode="json")
    weights = {c["name"]: c["configured_weight"] for c in data["components"]}
    applicable: dict[str, list[dict[str, Any]]] = {}
    for c in data["contributions"]:
        if c["criterion"]["state"] not in ("not_applicable", "disabled"):
            applicable.setdefault(c["criterion"]["category"], []).append(c["criterion"])
    total = sum(weights[k] for k in applicable)
    done = earned = 0.0
    for category, criteria in applicable.items():
        for criterion in criteria:
            if criterion["credit"] is not None:
                done += weights[category] / len(criteria)
                earned += weights[category] / len(criteria) * criterion["credit"]
    return 100 * earned / done, done / total


def test_the_breakdown_reproduces_the_result(analyze: Analyze) -> None:
    for case in CASES:
        result = score(analyze(case.content(), f"cv{case.suffix}"))
        if result.value is None:
            continue
        value, ratio = recomputed(result)
        assert result.coverage and result.coverage.ratio == pytest.approx(ratio), case.name
        assert result.value == pytest.approx(value), case.name
        c = result.coverage
        assert c.evaluated_weight + c.unresolved_weight == pytest.approx(c.total_weight)
        assert c.total_weight + c.excluded_weight == pytest.approx(1)


SCORED = sorted(r for v in RAW["compatibility"]["scoring"]["criteria"].values() for r in v["rules"])


def outcomes(report: ATSCompatibilityReport, rng: random.Random) -> dict[str, RuleOutcome]:
    """Any outcome that a rule can have."""
    out = {}
    for rule_id in SCORED:
        choice = [R.PASS, R.PASS, R.UNKNOWN, R.NOT_EVALUATED, R.NOT_APPLICABLE]
        if rule_id not in ("GRA-001", "GRA-004"):
            choice += [o for o in (R.WARNING, R.FAIL) if can(rule_id, o)]
        out[rule_id] = rng.choice(choice)
    return out


def can(rule_id: str, outcome: RuleOutcome) -> bool:
    return outcome.value in COMPAT["rules"][rule_id]["severity"]


@pytest.mark.parametrize("seed", range(40))
def test_invariants_on_random_reports(analyze: Analyze, change: Change, seed: int) -> None:
    rng = random.Random(seed)
    clean = analyze(pdf())
    given = outcomes(clean, rng)
    report = change(clean, given)
    result = score(report)
    assert score(report) == result
    coverage, bounds = result.coverage, result.bounds
    assert coverage and coverage.ratio is not None and 0 <= coverage.ratio <= 1
    if given["FILE-007"] is R.FAIL:  # a page is missing, so nothing is known about its problems
        assert bounds is None and result.status is not ScoreStatus.COMPUTED
        return
    assert bounds and 0 <= bounds.lower <= bounds.upper <= 100
    if result.value is not None:
        assert bounds.lower - CLOSE <= result.value <= bounds.upper + CLOSE
        assert math.fsum(c.points for c in result.contributions) == pytest.approx(result.value)
    if coverage.complete:
        assert bounds.lower == pytest.approx(bounds.upper)

    # Neither the order of rules and issues nor a second finding of the same cause matters.
    turned = report.model_copy(update={"rules": report.rules[::-1], "issues": report.issues[::-1]})
    assert numbers(score(turned)) == numbers(result)
    failed = [r for r in SCORED if given[r] is R.FAIL]
    if "ORD-001" in failed:
        assert numbers(score(change(clean, {**given, "ORD-003": R.FAIL}))) == numbers(result)

    # One more open rule never raises the coverage and never adds credit.
    more = rng.choice([r for r in SCORED if given[r] is not R.NOT_APPLICABLE])
    opened = score(change(clean, {**given, more: R.UNKNOWN}))
    assert opened.coverage and opened.bounds and opened.coverage.ratio is not None
    if given[more] is R.PASS:
        assert opened.coverage.ratio <= coverage.ratio + CLOSE
        assert opened.bounds.lower <= bounds.lower + CLOSE
        assert opened.bounds.upper <= bounds.upper + CLOSE


def test_failed_to_unknown_raises_the_score_but_not_the_certainty(
    analyze: Analyze, change: Change
) -> None:
    clean = analyze(pdf())
    failed = score(change(clean, {"CON-001": R.FAIL}))
    opened = score(change(clean, {"CON-001": R.UNKNOWN}))
    assert failed.value and opened.value and failed.value < opened.value == 100
    assert failed.status is ScoreStatus.COMPUTED and opened.status is ScoreStatus.INCOMPLETE
    assert opened.coverage and opened.coverage.ratio == pytest.approx(1 - 0.10 / 3)
    assert opened.bounds and opened.bounds.lower == pytest.approx(failed.value)


# ------------------------------------------------------- what must not change the score
@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Alex Example", "Nkechi Oyelaran-Whitcombe"),
        ("Northwind Systems", "Harbour Street Bakery"),
        ("University of Examplia", "Evening College of Little Hampton"),
        ("alex.example@example.com", "n.oyelaran@example.org"),
        ("+44 20 7946 0123", "+1 555-0142"),
        ("Junior Developer", "Chief Technology Officer"),
        ("Mar 2017", "Mar 1994"),
        ("Python, SQL, Docker, Linux, Git", "Budgeting, Welding, Negotiation, First aid"),
        ("BSc Computer Science", "PhD Computer Science"),
    ],
)
@pytest.mark.parametrize("build", [pdf, docx])
def test_the_candidate_has_no_influence(
    analyze: Analyze, build: Callable[..., bytes], old: str, new: str
) -> None:
    name = f"cv.{build.__name__}"
    assert numbers(score(analyze(build(swap(old, new)), name))) == numbers(
        score(analyze(build(), name))
    )


def test_more_qualifications_and_decoration_have_no_influence(analyze: Analyze) -> None:
    plain = numbers(score(analyze(pdf())))
    more = [("Certifications", 13, True), ("First aid certificate, Red Cross, 2019", 10, False)]
    assert numbers(score(analyze(pdf(lambda cv: [*cv, *more])))) == plain

    def coloured(c: Any) -> None:
        c.setFillColorRGB(0.2, 0.4, 0.7)
        c.rect(0, 0, 30, 842, stroke=0, fill=1)

    def photo(c: Any) -> None:
        from PIL import Image
        from reportlab.lib.utils import ImageReader

        c.drawImage(ImageReader(Image.new("RGB", (90, 120), (150, 120, 100))), 470, 690, 80, 105)

    assert numbers(score(analyze(pdf(extra=coloured)))) == plain
    assert numbers(score(analyze(pdf(extra=photo)))) == plain


def test_no_private_text_in_the_result(analyze: Analyze) -> None:
    texts = [t for t, _, _ in CV if len(t) > 12]
    for case in CASES:
        dumped = score(analyze(case.content(), f"cv{case.suffix}")).model_dump_json()
        assert "snippet" not in dumped, case.name
        assert not [t for t in (*texts, "alex.example", "7946 0123") if t in dumped], case.name


# ---------------------------------------------------------------- input and configuration
def test_wrong_input_is_refused(analyze: Analyze, analyzer: CompatibilityAnalyzer) -> None:
    report = analyze(pdf())
    with pytest.raises(ValueError, match="no compatibility criteria"):
        score(report, load_scoring_policy(DIR, "2.0.0"))
    old = analyzer.analyze_upload("cv.pdf", pdf(), analyzer.config_for("1.0.0"))
    with pytest.raises(ValueError, match=r"configuration 1\.0\.0 cannot be scored"):
        score(old)
    for rules in (report.rules[1:], [*report.rules, report.rules[0]]):
        with pytest.raises(ValueError, match="not the rules"):
            score(report.model_copy(update={"rules": rules}))


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("criteria/page_edge", None),  # a cause without a role
        ("criteria/page_edge/rules", ["LYT-002", "LYT-003"]),  # a rule with two roles
        ("criteria/page_edge/rules", []),
        ("criteria/charisma", {"property": "x", "rules": ["LYT-001"]}),
        ("descriptive_rules", []),
        ("credit", "severity"),
        ("warning_on_criterion", "deduct"),
        ("warning_on_criterion", "pass"),
        ("criterion_weighting", "by_findings"),
        ("prerequisites/minimum_words", 0),
        ("prerequisites/maximum_unread_page_share", 1.2),
        ("prerequisites/rules", ["FILE-001"]),
        ("compatibility_versions", []),
        ("penalties", {"page_edge": 5}),
    ],
)
def test_invalid_criteria_are_rejected(path: str, value: Any) -> None:
    raw = yaml.safe_load((DIR / f"v{POLICY_VERSION}.yaml").read_text(encoding="utf-8"))
    *parents, last = path.split("/")
    node = raw["compatibility"]["scoring"]
    for key in parents:
        node = node[key]
    if value is None:
        del node[last]
    else:
        node[last] = value
    with pytest.raises(ValidationError):
        ScoringPolicy.model_validate(raw)


def test_only_the_compatibility_part_is_new() -> None:
    old = load_scoring_policy(DIR, "2.0.0")
    assert POLICY.job_match == old.job_match and POLICY.shared == old.shared
    assert POLICY.compatibility.categories == old.compatibility.categories
    assert POLICY.compatibility.minimum_coverage == old.compatibility.minimum_coverage


def test_every_failure_that_may_count_is_a_criterion_or_a_prerequisite(
    analyzer: CompatibilityAnalyzer,
) -> None:
    from ats_engine.compatibility.registry import RULES

    assert POLICY.compatibility.scoring
    causes = {*CAUSES, *POLICY.compatibility.scoring.prerequisites.causes}
    for rule_id, rule in RULES.items():
        kinds = analyzer.config.rules[rule_id].kind
        if R.FAIL in rule.problems and kinds.fail is FindingKind.DEMONSTRATED_FAILURE:
            assert rule.root_cause in causes, rule_id
    assert ELIGIBILITY[FindingKind.DEMONSTRATED_FAILURE] == "eligible"


def test_unsupported_checks_are_no_successes(analyze: Analyze) -> None:
    report = analyze(pdf())
    more = UnsupportedCheck(check_id="new", description="New.", outcome=R.UNKNOWN)
    coverage = report.coverage.model_copy(
        update={"unsupported": [*report.coverage.unsupported, more]}
    )
    result = score(report.model_copy(update={"coverage": coverage}))
    assert result.limitations[-1].limitation_id == "new" and result.value == 100


def test_no_model_parser_or_web_framework_is_loaded() -> None:
    heavy = ("torch", "sentence_transformers", "spacy", "sklearn", "numpy", "pdfplumber", "docx",
             "fastapi", "ats_engine.semantic", "ats_engine.parsing", "ats_engine.matching",
             "ats_engine.extraction", "ats_engine.compatibility")  # fmt: skip
    code = (
        "import sys, ats_engine.scoring.compatibility;"
        f"print(','.join(m for m in {heavy!r} if m in sys.modules))"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == ""
