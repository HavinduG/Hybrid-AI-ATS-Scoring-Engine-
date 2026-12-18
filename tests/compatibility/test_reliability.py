"""Phase 6.1: what may count for a later score, what may not, and what stays unknown."""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from time import perf_counter
from typing import Any
from zipfile import ZipFile

import pytest
from pydantic import ValidationError
from reportlab.lib.colors import Color, black

from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.compatibility.probe import covered_letters, text_rows
from ats_engine.compatibility.registry import RULES
from ats_engine.domain.compatibility import (
    ATSCompatibilityReport,
    CompatibilityIssue,
    FindingKind,
    RuleOutcome,
    UnsupportedCheck,
    scoring_input,
)
from tests.compatibility.cases import (
    CASES,
    CV,
    TEXT,
    Case,
    chart,
    docx,
    dots,
    draw_cv,
    drawing,
    full_page,
    pdf,
    photo_page,
    scan_page,
    scanned_cv,
    swap,
    white_on_gradient,
    with_page,
)
from tests.parsing.builders import pdf_bytes, text_at

Analyze = Callable[..., ATSCompatibilityReport]
OPEN = {"unknown", "not_applicable", "not_evaluated"}


def outcomes(report: ATSCompatibilityReport) -> dict[str, str]:
    return {r.rule_id: r.outcome.value for r in report.rules}


def failures(report: ATSCompatibilityReport) -> list[str]:
    return [r.rule_id for r in report.rules if r.outcome is RuleOutcome.FAIL]


def coverage(report: ATSCompatibilityReport) -> dict[str, str]:
    return {c.check_id: c.outcome.value for c in report.coverage.unsupported}


# ---------------------------------------------------------------------- pages without text
@pytest.mark.parametrize("page", [full_page(chart), full_page(dots), photo_page, drawing])
def test_picture_pages_are_unknown_and_not_a_failure(analyze: Analyze, page: Any) -> None:
    report = analyze(with_page(page))
    assert failures(report) == [] and report.issues == []
    # Not a success either: the page was not read, and the report says so.
    assert report.analysis_status == "incomplete"
    assert any("[2]" in u for u in report.uncertainty)
    assert "unknown" in (outcomes(report)["TEXT-002"], outcomes(report)["TEXT-003"])
    # What the readable page shows is still reported.
    assert outcomes(report)["CON-001"] == outcomes(report)["STR-001"] == "pass"


def test_page_kinds(analyze: Analyze) -> None:
    def kinds(*pages: Any) -> list[str]:
        facts = analyze(pdf_bytes(*pages)).characteristics
        assert facts is not None
        return [k.value for k in facts.page_kinds.values()]

    blank = kinds(draw_cv, lambda c: None)
    assert blank == ["text", "empty"]
    assert kinds(scan_page, photo_page, full_page(chart), drawing) == [
        "scan",
        "picture",
        "picture",
        "drawing",
    ]


def test_scan_with_text_layer_and_large_picture_behind_text(analyze: Analyze) -> None:
    def layered(c: Any) -> None:
        scan_page(c)
        text = c.beginText(60, 780)
        text.setFont("Helvetica", 10)
        text.setTextRenderMode(3)
        for line in TEXT:
            text.textLine(line)
        c.drawText(text)

    def background(c: Any) -> None:
        photo_page(c)
        draw_cv(c)

    report = analyze(pdf_bytes(layered))
    assert report.characteristics is not None
    assert report.characteristics.page_kinds == {1: "scan_with_text_layer"}
    assert failures(report) == [] and outcomes(report)["LYT-003"] == "pass"
    assert coverage(report)["ocr_quality"] == "not_evaluated"
    report = analyze(pdf_bytes(background))
    assert report.characteristics is not None
    assert report.characteristics.page_kinds == {1: "text_and_picture"}
    assert report.issues == [] and outcomes(report)["HID-001"] == "unknown"


def test_patterns_and_odd_pictures_are_not_text() -> None:
    line = bytes([0] * 3 + [255] * 5) * 75
    pattern = (bytes([255]) * 6000 + line * 10) * 20  # the same marks in every row
    assert text_rows(600, 400, pattern).rows == 0
    assert text_rows(600, 400, bytes(600 * 400)).rows == 0
    assert text_rows(3, 2, bytes(6)).rows == 0


# ---------------------------------------------------------------------- overlap
def test_covered_letters() -> None:
    low, high = (0.0, 0.0, 10.0, 10.0), (0.0, 7.0, 10.0, 17.0)
    assert len(covered_letters([(low, 0, "a"), (high, 7, "b")], 0.2)) == 1
    assert covered_letters([(low, 0, "a"), (high, 7, "b")], 0.4) == []
    beside = (7.0, 0.0, 17.0, 10.0)  # kerning: the same line
    assert covered_letters([(low, 0, "a"), (beside, 0, "b")], 0.2) == []
    assert covered_letters([(low, 0, "a"), ((0.3, 0, 10.3, 10), 0, "a")], 0.2) == []  # bold
    assert covered_letters([(low, 0, "a"), ((0, 0, 60, 60), 0, "b")], 0.2) == []  # background


def test_stacked_letters_are_compared_in_bounded_time() -> None:
    stack = [((0.0, i % 7.0, 9.0, i % 7.0 + 9), i % 7.0, "a") for i in range(20_000)]
    started = perf_counter()
    covered_letters(stack, 0.1)
    assert perf_counter() - started < 20


# ---------------------------------------------------------------------- unsupported checks
def test_unsupported_checks_never_pass_or_fail(analyze: Analyze) -> None:
    for case in CASES:
        report = analyze(case.content(), f"cv{case.suffix}")
        assert {c.outcome.value for c in report.coverage.unsupported} <= OPEN
        assert coverage(report)["commercial_ats"] == "not_evaluated"
    for outcome in (RuleOutcome.PASS, RuleOutcome.WARNING, RuleOutcome.FAIL):
        with pytest.raises(ValidationError):
            UnsupportedCheck(check_id="x", description="x", outcome=outcome)


def test_a_pass_names_what_it_cannot_see(analyze: Analyze) -> None:
    report = analyze(pdf())
    rules = {r.rule_id: r for r in report.rules}
    assert rules["ORD-001"].outcome == "pass"
    assert rules["ORD-001"].open_checks == ["columns_stored_as_lines"]
    assert "lost_letters" in rules["TYP-001"].open_checks
    assert {"ORD-001", "TYP-001"} <= set(scoring_input(report).passed_with_open_checks)
    assert coverage(report)["word_page_geometry"] == "not_applicable"
    assert coverage(analyze(docx(), "cv.docx"))["word_page_geometry"] == "not_evaluated"
    assert coverage(analyze(pdf(extra=white_on_gradient)))["complex_contrast"] == "unknown"


def test_corrected_soft_hyphen_file(analyze: Analyze) -> None:
    """The Phase 6 file has no soft hyphen at all. It stays as it is, next to a corrected one."""
    data = Path(__file__).parents[2] / "evaluation" / "datasets"
    old = (data / "compatibility_v1/test/support-soft-hyphens.docx").read_bytes()
    new = data / "compatibility_v2/corrected/support-soft-hyphens-corrected-1.docx"

    def count(content: bytes) -> int:
        with ZipFile(BytesIO(content)) as z:
            return z.read("word/document.xml").decode("utf-8").count("\u00ad")

    assert (count(old), count(new.read_bytes())) == (0, 7)
    assert analyze(old, "cv.docx").issues == []
    (issue,) = analyze(new.read_bytes(), "cv.docx").issues
    assert (issue.root_cause_id, issue.outcome) == ("special_characters", "warning")
    assert issue.scoring_eligibility == "needs_policy"


# ---------------------------------------------------------------------- eligibility
def test_only_demonstrated_failures_are_eligible(analyze: Analyze) -> None:
    for case in CASES:
        report = analyze(case.content(), f"cv{case.suffix}")
        by_id = {r.rule_id: r for r in report.rules}
        for r in report.rules:
            if r.outcome.value in OPEN:
                assert r.kind.value == r.outcome.value
        for issue in report.issues:
            members = [by_id[i] for i in issue.rule_ids]
            failed = any(m.outcome is RuleOutcome.FAIL for m in members)
            assert (issue.kind is FindingKind.DEMONSTRATED_FAILURE) <= failed
            if issue.scoring_eligibility == "eligible":
                assert failed and not issue.possible_consequence_of, case.name
            if issue.kind in (FindingKind.PRACTICAL_ADVICE, FindingKind.DESCRIPTIVE):
                assert issue.scoring_eligibility == "excluded"


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.rule_id}-{c.name}")
def test_scoring_input_is_a_partition_without_numbers(analyze: Analyze, case: Case) -> None:
    data = scoring_input(analyze(case.content(), f"cv{case.suffix}"))
    causes = data.eligible + data.needs_policy + data.excluded
    assert sorted(causes) == sorted(i.root_cause_id for i in data.issues)
    assert len(causes) == len(set(causes))
    counted = {i for issue in data.issues for i in issue.rule_ids}
    assert not counted & {*data.unknown, *data.not_evaluated, *data.not_applicable, *data.passed}
    assert data.coverage.unsupported


def test_missing_phone_and_long_documents_cost_nothing(analyze: Analyze) -> None:
    without = analyze(pdf(lambda cv: [x for x in cv if "Email" not in x[0]]))
    assert [i.scoring_eligibility for i in without.issues] == ["excluded"]
    long = analyze(pdf_bytes(*[lambda c: draw_cv(c, CV[2:])] * 4, draw_cv))
    assert failures(long) == []
    assert scoring_input(long).eligible == []


def test_unreadable_files_have_no_assessment(analyze: Analyze) -> None:
    data = scoring_input(analyze(b"%PDF-1.4 nothing"))
    assert data.analysis_status == "unavailable" and data.eligible == []


def test_issue_contract_is_enforced(analyze: Analyze) -> None:
    (issue,) = analyze(scanned_cv()).issues
    assert issue.scoring_eligibility == "eligible"
    values = issue.model_dump()
    for change in (
        {"kind": "portability_risk"},
        {"possible_consequence_of": ["other"]},
    ):
        with pytest.raises(ValidationError):
            CompatibilityIssue.model_validate({**values, **change})


def test_old_configuration_still_works(analyzer: CompatibilityAnalyzer) -> None:
    old = analyzer.config_for("1.0.0")
    assert analyzer.config.config_version == "1.1.0"
    assert {k: v.severity for k, v in old.rules.items()} == {
        k: v.severity for k, v in analyzer.config.rules.items()
    }
    report = analyzer.analyze_upload("cv.pdf", scanned_cv(), old)
    assert report.metadata.config_version == "1.0.0" and len(report.issues) == 1


# ---------------------------------------------------------------------- root causes
def test_one_scan_is_one_problem(analyze: Analyze) -> None:
    report = analyze(with_page(scan_page))
    assert [i.root_cause_id for i in report.issues] == ["scanned_pages"]
    assert scoring_input(report).eligible == ["scanned_pages"]


def test_independent_problems_on_one_page_stay_separate(analyze: Analyze) -> None:
    def extra(c: Any) -> None:
        text_at(c, 60, 700, "Responsible for the bud�get and the rep�orts of it", 10)
        text_at(c, 60, 800, "Sm all notes", 3)

    edit = swap("Northwind Systems", "Northwind S y s t e m s")
    causes = {i.root_cause_id: i for i in analyze(pdf(edit, extra)).issues}
    assert len(causes) >= 2
    assert all(not i.possible_consequence_of for i in causes.values())


def test_consequence_needs_a_shared_page() -> None:
    from ats_engine.compatibility.analyzer import _causes

    class R:
        def __init__(self, rule_id: str) -> None:
            self.rule_id = rule_id

    groups: Any = {"column_order": [R("a")], "stored_order": [R("b")], "page_edge": [R("c")]}
    same = _causes(groups, {"a": {1}, "b": {1, 2}, "c": {1}})
    assert same == {"column_order": [], "stored_order": ["column_order"], "page_edge": []}
    assert _causes(groups, {"a": {1}, "b": {2}, "c": {1}})["stored_order"] == []
    assert _causes(groups, {"a": set(), "b": {2}, "c": {1}})["stored_order"] == ["column_order"]


# ---------------------------------------------------------------------- fairness
def _view(report: ATSCompatibilityReport) -> Any:
    return outcomes(report), [(i.root_cause_id, i.scoring_eligibility) for i in report.issues]


@pytest.mark.parametrize(
    "edit",
    [
        swap("Alex Example", "Oluwaseun Nguyen-Garcia"),
        swap("Northwind Systems", "Harrow Street Bakery"),
        swap("University of Examplia", "Evening College Westbrook"),
        swap("Software Engineer", "Trainee"),
        swap("Python, SQL, Docker, Linux, Git", "Python, SQL"),
    ],
)
def test_candidate_facts_do_not_change_eligibility(analyze: Analyze, edit: Any) -> None:
    assert _view(analyze(pdf(edit))) == _view(analyze(pdf()))


def test_decoration_does_not_cost_anything(analyze: Analyze) -> None:
    def colours(c: Any) -> None:
        c.setFillColor(Color(0.2, 0.5, 0.4))
        c.rect(0, 0, 30, 842, stroke=0, fill=1)
        c.setFillColor(black)

    def small_photo(c: Any) -> None:
        c.saveState()
        c.translate(450, 700)
        c.scale(0.12, 0.12)
        photo_page(c)
        c.restoreState()

    plain = analyze(pdf())
    for content in (pdf(extra=colours), pdf(extra=small_photo), with_page(photo_page)):
        report = analyze(content)
        assert [i.root_cause_id for i in report.issues] == []
        assert failures(report) == failures(plain) == []


def test_every_rule_kind_is_configured(analyzer: CompatibilityAnalyzer) -> None:
    assert set(analyzer.config.rules) == set(RULES)
    text = analyzer.config.rules
    for advice in ("CON-001", "DAT-002", "DAT-003", "INT-002"):
        assert text[advice].kind.warning is FindingKind.PRACTICAL_ADVICE
