"""Units of evidence eligibility: policy files, region lookup, masking, report contract."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from ats_engine.core.config import PROJECT_ROOT
from ats_engine.domain.eligibility import (
    EligibilityState,
    EvidenceClass,
    EvidenceEligibility,
    ExcludedRegion,
)
from ats_engine.domain.evidence import TextSpan
from ats_engine.eligibility import EligibilityMap, mask_text
from ats_engine.matching.config import HiddenTextConfig, load_matching_config

CONFIG_DIR = PROJECT_ROOT / "config" / "matching"


def region(rid: str, start: int, end: int, state: EligibilityState) -> ExcludedRegion:
    return ExcludedRegion(
        region_id=rid,
        state=state,
        evidence_class=EvidenceClass.HIDDEN_TEXT,
        reason_code="ELG-HID-002",
        explanation="Same colour as the background.",
        located=True,
        span=TextSpan(start=start, end=end),
    )


def test_old_policies_have_no_eligibility() -> None:
    for version in ("1.0.0", "1.1.0"):
        assert load_matching_config(CONFIG_DIR, version).eligibility is None


def test_policy_1_2_0_is_1_1_0_plus_eligibility() -> None:
    old = load_matching_config(CONFIG_DIR, "1.1.0").model_dump(
        exclude={"config_version", "eligibility"}
    )
    new = load_matching_config(CONFIG_DIR, "1.2.0")
    assert new.model_dump(exclude={"config_version", "eligibility"}) == old
    assert new.eligibility is not None
    hidden = new.eligibility.hidden_text
    assert set(hidden.ineligible_kinds) == {"invisible", "same_colour"}
    assert set(hidden.uncertain_kinds) == {"low_contrast", "tiny"}


def test_a_kind_cannot_be_both_ineligible_and_uncertain() -> None:
    cfg = load_matching_config(CONFIG_DIR, "1.2.0").eligibility
    assert cfg is not None
    raw = cfg.hidden_text.model_dump()
    raw["uncertain_kinds"] = [*raw["uncertain_kinds"], "invisible"]
    with pytest.raises(ValidationError):
        HiddenTextConfig.model_validate(raw)


def test_region_lookup_needs_most_of_the_span() -> None:
    emap = EligibilityMap(
        "1.2.0", 0.5, True, [region("elg-001", 10, 20, EligibilityState.INELIGIBLE)]
    )
    assert emap.region_of(TextSpan(start=12, end=18)) is not None
    assert emap.region_of(TextSpan(start=15, end=24)) is not None  # 5 of 9 characters
    assert emap.region_of(TextSpan(start=17, end=27)) is None  # 3 of 10 characters
    assert emap.region_of(TextSpan(start=0, end=10)) is None  # touching is not overlapping
    assert emap.region_of(None) is None


def test_ineligible_wins_over_uncertain() -> None:
    emap = EligibilityMap(
        "1.2.0",
        0.5,
        True,
        [
            region("elg-001", 0, 20, EligibilityState.UNCERTAIN),
            region("elg-002", 5, 15, EligibilityState.INELIGIBLE),
        ],
    )
    found = emap.region_of(TextSpan(start=6, end=14))
    assert found is not None and found.region_id == "elg-002"


def test_report_counts_by_reason_and_hides_text() -> None:
    r = region("elg-001", 0, 4, EligibilityState.INELIGIBLE).model_copy(update={"snippet": "abcd"})
    report = EligibilityMap("1.2.0", 0.5, True, [r]).report(2, ["r2", "r1", "r1"])
    assert report.by_reason == {"ELG-HID-002": 1}
    assert report.affected_requirement_ids == ["r1", "r2"]
    assert report.without_text().regions[0].snippet is None
    assert report.regions[0].snippet == "abcd"  # the original is not changed


def test_masking_keeps_offsets_and_line_breaks() -> None:
    text = "keep\nhide this\nkeep"
    masked = mask_text(text, [region("elg-001", 5, 14, EligibilityState.INELIGIBLE)])
    assert len(masked) == len(text)
    assert masked.splitlines() == ["keep", " " * 9, "keep"]


def test_reason_codes_are_checked() -> None:
    with pytest.raises(ValidationError):
        EvidenceEligibility(
            state=EligibilityState.ELIGIBLE,
            evidence_class=EvidenceClass.SELF_REPORTED_SKILL,
            reason_code="hidden",
            explanation="x",
        )
