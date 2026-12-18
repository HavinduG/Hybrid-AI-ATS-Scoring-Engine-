"""Phase 7.1: the versioned scoring policy and what it must refuse."""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from ats_engine.compatibility.registry import RULES
from ats_engine.core.errors import ConfigurationError
from ats_engine.core.privacy import EXCLUDED_PERSONAL_CHARACTERISTICS
from ats_engine.domain.job import RequirementCategory, RequirementPriority
from ats_engine.domain.matching import MatchStatus
from ats_engine.domain.scoring import CalibrationMetadata, ScoreCriterion
from ats_engine.scoring import load_scoring_config, load_scoring_policy
from ats_engine.scoring.policy import CreditTreatment, ScoringPolicy
from ats_engine.scoring.requirements import credit_treatment

DIR = Path(__file__).resolve().parents[2] / "config" / "scoring"
RAW: dict[str, Any] = yaml.safe_load((DIR / "v2.0.0.yaml").read_text(encoding="utf-8"))
POLICY = load_scoring_policy(DIR, "2.0.0")
T = CreditTreatment


def changed(path: str, value: Any) -> dict[str, Any]:
    raw = copy.deepcopy(RAW)
    *parents, last = path.split("/")
    node = raw
    for key in parents:
        node = node[key]
    if value is None:
        del node[last]
    else:
        node[last] = value
    return raw


def test_proposed_weights() -> None:
    def weights(part: Any) -> dict[str, float]:
        return {k.value: c.weight for k, c in part.categories.items()}

    assert weights(POLICY.compatibility) == {
        "text_accessibility": 0.30,
        "layout_reading_order": 0.25,
        "document_integrity": 0.20,
        "section_structure": 0.15,
        "information_accessibility": 0.10,
    }
    assert weights(POLICY.job_match) == {
        "skills": 0.40,
        "experience": 0.30,
        "education": 0.10,
        "certifications": 0.10,
        "other_requirements": 0.10,
    }


def test_the_old_version_is_kept_and_the_schemas_do_not_mix() -> None:
    assert load_scoring_config(DIR, "1.0.0").config_version == "1.0.0"
    with pytest.raises(ConfigurationError):
        load_scoring_policy(DIR, "1.0.0")
    with pytest.raises(ConfigurationError):
        load_scoring_config(DIR, "2.0.0")


def test_every_rule_and_cause_has_exactly_one_category() -> None:
    part = POLICY.compatibility
    assert sorted(i for ids in part.rule_categories.values() for i in ids) == sorted(RULES)
    causes = {r.root_cause for r in RULES.values() if r.problems}
    assert {i for ids in part.root_cause_categories.values() for i in ids} == causes
    # A rule and its own cause agree, except where the cause says better what is wrong.
    moved = {
        r.rule_id
        for r in RULES.values()
        if r.problems and part.category_of_rule(r.rule_id) != part.category_of_cause(r.root_cause)
    }
    assert moved == set()
    with pytest.raises(ValueError, match="no scoring category"):
        part.category_of_cause("something_new")


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("compatibility/categories/text_accessibility/weight", 0.31),  # sum is not 1
        ("compatibility/categories/text_accessibility/weight", -0.3),
        ("compatibility/categories/text_accessibility/weight", math.nan),
        ("job_match/categories/skills/weight", math.inf),
        ("compatibility/categories/text_accessibility", None),
        ("compatibility/categories/style", {"weight": 0.0, "rationale": "x"}),
        ("compatibility/minimum_coverage", 0.0),
        ("compatibility/minimum_coverage", 1.5),
        ("compatibility/needs_policy_findings", "deduct"),
        ("compatibility/rule_categories/section_structure", ["TEXT-001"]),  # two categories
        ("compatibility/deductions", {"no_text": 30}),  # not in this version
        ("job_match/requirement_categories/language", None),
        ("job_match/requirement_categories/language", "charisma"),
        ("job_match/requirement_categories/hobby", "skills"),
        ("job_match/priority_importance/not_required", 0.1),
        ("job_match/priority_importance/optional", 0.9),
        ("job_match/priority_importance/unspecified", 1.0),  # would invent a requirement
        ("job_match/priority_importance/required", None),
        ("job_match/status_credit/partial", "full"),
        ("job_match/status_credit/partial", 0.5),
        ("job_match/status_credit/related", "full"),
        ("job_match/status_credit/not_evidenced", "none"),
        ("job_match/status_credit/ambiguous", "none"),
        ("job_match/status_credit/insufficient_information", "full"),
        ("job_match/status_credit/not_applicable", "full"),
        ("job_match/logical_groups/weighting", "every_member"),
        ("job_match/mandatory_gaps", "reject"),
        ("shared/unresolved_criteria", "ignore"),
        ("shared/display_decimals", 12),
        ("shared/combined_score", True),
        ("config_version", "2.0"),
        ("algorithm_version", "latest"),
        ("calibration/status", "calibrated"),
        ("calibration/limitations", []),
        ("excluded_attributes", ["age"]),
    ],
)
def test_invalid_policies_are_rejected(path: str, value: Any) -> None:
    with pytest.raises(ValidationError):
        ScoringPolicy.model_validate(changed(path, value))


def test_small_rounding_of_weights_is_tolerated() -> None:
    raw = changed("compatibility/categories/text_accessibility/weight", 0.3000005)
    ScoringPolicy.model_validate(raw)


def test_a_category_written_twice_is_an_error(tmp_path: Path) -> None:
    text = (DIR / "v2.0.0.yaml").read_text(encoding="utf-8")
    twice = text.replace("    skills:\n", "    skills:\n      weight: 0.1\n    skills:\n", 1)
    assert twice != text
    (tmp_path / "v2.0.0.yaml").write_text(twice, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="could not be read"):
        load_scoring_policy(tmp_path, "2.0.0")


def test_calibrated_needs_human_review() -> None:
    values = POLICY.calibration.model_dump()
    with pytest.raises(ValidationError, match="human-reviewed"):
        CalibrationMetadata.model_validate(
            {**values, "status": "calibrated", "evaluation_dataset_version": "x-1"}
        )


def test_status_credit() -> None:
    def use(status: MatchStatus, *, analysed: bool = True, valid: bool = True) -> T:
        return credit_treatment(
            status, POLICY.job_match, cv_analysed=analysed, evidence_valid=valid
        )

    m = MatchStatus
    assert {s: use(s) for s in m} == {
        m.CONFIRMED: T.FULL,
        m.PARTIAL: T.MEASURED,  # never a fixed half
        m.RELATED: T.NONE,
        m.NOT_EVIDENCED: T.NONE,
        m.CONTRADICTION: T.NONE,
        m.INSUFFICIENT_INFORMATION: T.UNRESOLVED,
        m.AMBIGUOUS: T.UNRESOLVED,
        m.NOT_APPLICABLE: T.EXCLUDED,
    }
    assert use(m.NOT_EVIDENCED, analysed=False) is T.UNRESOLVED
    assert use(m.CONFIRMED, valid=False) is T.UNRESOLVED
    assert use(m.PARTIAL, valid=False) is T.UNRESOLVED


def test_only_required_is_mandatory_and_absent_things_weigh_nothing() -> None:
    importance = POLICY.job_match.priority_importance
    p = RequirementPriority
    assert importance[p.NOT_REQUIRED] == importance[p.OPTIONAL] == 0
    assert all(importance[x] < importance[p.REQUIRED] for x in p if x is not p.REQUIRED)


def test_no_personal_characteristic_can_be_a_criterion() -> None:
    assert POLICY.excluded_attributes >= EXCLUDED_PERSONAL_CHARACTERISTICS
    names = {
        *ScoreCriterion.model_fields,
        *(c.value for c in POLICY.job_match.categories),
        *(c.value for c in POLICY.compatibility.categories),
        *(c.value for c in RequirementCategory),
    }
    assert not names & POLICY.excluded_attributes
    words = {w for n in names for w in n.split("_")}
    assert not words & {"photo", "age", "gender", "employer", "institution", "prestige", "name"}
