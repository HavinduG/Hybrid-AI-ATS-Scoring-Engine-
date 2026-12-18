"""Phase 7.1: only independent demonstrated failures can reach a compatibility calculation."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from ats_engine.domain.compatibility import ATSCompatibilityReport, scoring_input
from ats_engine.scoring.eligibility import EligibleCause, group_root_causes
from ats_engine.scoring.policy import load_scoring_policy
from tests.compatibility.cases import CASES, Case, photo_page, scan_page, scanned_cv, with_page

Analyze = Callable[..., ATSCompatibilityReport]
POLICY = load_scoring_policy(
    Path(__file__).resolve().parents[2] / "config" / "scoring", "2.0.0"
).compatibility


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.rule_id}-{c.name}")
def test_every_issue_goes_to_one_side_once(analyze: Analyze, case: Case) -> None:
    data = scoring_input(analyze(case.content(), f"cv{case.suffix}"))
    causes = group_root_causes(data, POLICY)
    assert sorted(c.root_cause_id for c in causes.eligible) == sorted(data.eligible)
    assert sorted(c.root_cause_id for c in causes.withheld) == sorted(
        data.needs_policy + data.excluded
    )
    for cause in (*causes.eligible, *causes.withheld):
        assert cause.evidence and {e.source_id for e in cause.evidence} <= set(cause.rule_ids)
    # The order of the issues does not matter.
    turned = data.model_copy(update={"issues": data.issues[::-1]})
    assert [c.root_cause_id for c in group_root_causes(turned, POLICY).eligible] == [
        c.root_cause_id for c in causes.eligible
    ]


def test_several_rules_with_one_cause_are_one_entry(analyze: Analyze) -> None:
    (cause,) = group_root_causes(scoring_input(analyze(scanned_cv())), POLICY).eligible
    assert cause.root_cause_id == "scanned_pages" and len(cause.rule_ids) > 1
    assert cause.category == "text_accessibility"


def test_a_photo_page_costs_nothing(analyze: Analyze) -> None:
    assert group_root_causes(scoring_input(analyze(with_page(photo_page))), POLICY).eligible == []


def test_wrong_input_is_refused(analyze: Analyze) -> None:
    data = scoring_input(analyze(with_page(scan_page)))
    with pytest.raises(ValueError, match="disagrees"):
        group_root_causes(data.model_copy(update={"eligible": []}), POLICY)
    with pytest.raises(ValueError, match="more than one issue"):
        group_root_causes(data.model_copy(update={"issues": data.issues * 2}), POLICY)
    values = group_root_causes(data, POLICY).eligible[0].model_dump()
    with pytest.raises(ValidationError):
        EligibleCause.model_validate({**values, "eligibility": "needs_policy"})


def test_the_breakdown_holds_places_but_no_text_of_the_cv(analyze: Analyze) -> None:
    for case in CASES:
        causes = group_root_causes(
            scoring_input(analyze(case.content(), f"cv{case.suffix}")), POLICY
        )
        dumped = causes.model_dump_json()
        assert "snippet" not in dumped and "observation" not in dumped
