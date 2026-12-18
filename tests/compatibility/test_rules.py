"""Every rule against a document with the problem, and clean documents against every rule."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from ats_engine.compatibility.registry import RULES
from ats_engine.domain.compatibility import ATSCompatibilityReport
from tests.compatibility.cases import CASES, Case, docx, pdf

Analyze = Callable[..., ATSCompatibilityReport]
# These need a file that no builder here can make; see test_analyzer.py.
ELSEWHERE = {
    "OCR-001",
    "ORD-001",
    "FILE-001",
    "FILE-003",
    "FILE-004",
    "FILE-006",
    "FILE-007",
    "TAB-001",
}


def problems(report: ATSCompatibilityReport) -> list[str]:
    return [r.rule_id for r in report.rules if r.outcome in ("warning", "fail")]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.rule_id}-{c.name}")
def test_rule(analyze: Analyze, case: Case) -> None:
    report = analyze(case.content(), f"cv{case.suffix}")
    result = next(r for r in report.rules if r.rule_id == case.rule_id)
    assert result.outcome == case.outcome, result.message


@pytest.mark.parametrize(("content", "name"), [(pdf, "cv.pdf"), (docx, "cv.docx")])
def test_clean_documents_have_no_findings(
    analyze: Analyze, content: Callable[[], bytes], name: str
) -> None:
    report = analyze(content(), name)
    assert problems(report) == []
    assert report.recommendations == []
    assert report.analysis_status == "complete"


def test_every_problem_outcome_is_tested() -> None:
    tested = {(c.rule_id, c.outcome) for c in CASES}
    for rule in RULES.values():
        if rule.problems and rule.rule_id not in ELSEWHERE:
            assert any((rule.rule_id, o) in tested for o in rule.problems), rule.rule_id
