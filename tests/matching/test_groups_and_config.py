"""Logical groups (nesting, cycles, unknowns) and strict configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from ats_engine.core.errors import ConfigurationError
from ats_engine.domain.evidence import EvidenceOrigin
from ats_engine.domain.extraction import EvidenceTextBasis, SourceEvidence
from ats_engine.domain.job import GroupRelation, RequirementGroup, RequirementPriority
from ats_engine.domain.matching import MatchStatus
from ats_engine.matching.config import load_matching_config
from ats_engine.matching.groups import LogicalGroupEvaluator, all_of, any_of

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config" / "matching"
S = MatchStatus
C, P, R, N, X, U, A, NA = (
    S.CONFIRMED, S.PARTIAL, S.RELATED, S.NOT_EVIDENCED, S.CONTRADICTION,
    S.INSUFFICIENT_INFORMATION, S.AMBIGUOUS, S.NOT_APPLICABLE,
)  # fmt: skip
EV = SourceEvidence(
    origin=EvidenceOrigin.JOB_DESCRIPTION, snippet="x", extraction_method="t", extractor="t",
    extractor_version="1", text_basis=EvidenceTextBasis.JOB_DESCRIPTION_TEXT,
)  # fmt: skip


def group(gid: str, relation: GroupRelation, members: list[str], n: int | None = None) -> Any:
    return RequirementGroup(
        group_id=gid, relation=relation, member_ids=members, min_count=n, basis="test",
        priority=RequirementPriority.REQUIRED, evidence=[EV],
    )  # fmt: skip


@pytest.fixture(scope="module")
def evaluator() -> LogicalGroupEvaluator:
    return LogicalGroupEvaluator(load_matching_config(CONFIG_DIR, "1.0.0"))


@pytest.mark.parametrize(
    ("members", "expected"),
    [([C, C], C), ([C, N], P), ([N, N], N), ([C, U], U), ([C, A], A), ([N, U], U), ([C, N, U], P),
     ([R, N], R), ([X, N], X), ([C, NA], C), ([NA, NA], NA)],
)  # fmt: skip
def test_all_of(members: list[MatchStatus], expected: MatchStatus) -> None:
    assert all_of(members) is expected
    assert all_of(members[::-1]) is expected


@pytest.mark.parametrize(
    ("members", "need", "expected"),
    [([C, N], 1, C), ([N, N], 1, N), ([N, U], 1, U), ([P, N], 1, P), ([R, N], 1, R),
     ([C, N, N], 2, P), ([C, C, N], 2, C), ([C, U, N], 2, U), ([NA, C], 1, C)],
)  # fmt: skip
def test_any_of(members: list[MatchStatus], need: int, expected: MatchStatus) -> None:
    assert any_of(members, need) is expected
    assert any_of(members[::-1], need) is expected


def test_nested_groups(evaluator: LogicalGroupEvaluator) -> None:
    groups = [
        group("g1", GroupRelation.ALL_OF, ["r1", "g2"]),
        group("g2", GroupRelation.ANY_OF, ["r2", "r3"], 1),
    ]
    out = {g.group_id: g.status for g in evaluator.evaluate(groups, {"r1": C, "r2": N, "r3": C})}
    assert out == {"g1": C, "g2": C}


def test_cycles_are_rejected_not_followed(evaluator: LogicalGroupEvaluator) -> None:
    groups = [
        group("g1", GroupRelation.ALL_OF, ["r1", "g2"]),
        group("g2", GroupRelation.ANY_OF, ["r1", "g1"], 1),
        group("g3", GroupRelation.ALL_OF, ["r1", "r1b"]),
    ]
    out = {g.group_id: g for g in evaluator.evaluate(groups, {"r1": C, "r1b": C})}
    assert out["g1"].status is out["g2"].status is A
    assert out["g1"].warnings
    assert out["g3"].status is C


def test_too_deep_nesting_is_ambiguous(evaluator: LogicalGroupEvaluator) -> None:
    groups = [group(f"g{i}", GroupRelation.ALL_OF, ["r1", f"g{i + 1}"]) for i in range(12)]
    groups.append(group("g12", GroupRelation.ALL_OF, ["r1", "r2"]))
    out = evaluator.evaluate(groups, {"r1": C, "r2": C})
    assert out[0].status is A


def test_redundant_alternative_is_counted_once(evaluator: LogicalGroupEvaluator) -> None:
    g = [group("g1", GroupRelation.ANY_OF, ["r1", "r2", "r3"], 2)]
    keys = {"r1": "skill:python", "r2": "skill:python", "r3": "skill:go"}
    out = evaluator.evaluate(g, {"r1": C, "r2": C, "r3": N}, keys)[0]
    assert (out.status, out.distinct_satisfied) == (P, 1)
    assert out.warnings


def test_ambiguous_relation_is_resolved_only_when_readings_agree(
    evaluator: LogicalGroupEvaluator,
) -> None:
    g = [group("g1", GroupRelation.AMBIGUOUS, ["r1", "r2"])]
    assert evaluator.evaluate(g, {"r1": C, "r2": C})[0].status is C
    assert evaluator.evaluate(g, {"r1": C, "r2": N})[0].status is A


# ---------------------------------------------------------------- configuration
def _write(tmp_path: Path, change: Any) -> None:
    raw = yaml.safe_load((CONFIG_DIR / "v1.0.0.yaml").read_text(encoding="utf-8"))
    change(raw)
    (tmp_path / "v1.0.0.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")


@pytest.mark.parametrize(
    "change",
    [
        lambda c: c.update(weights={"skills": 1}),
        lambda c: c.update(calibrated=True),
        lambda c: c["skills"]["technical"].update(listed="excellent"),
        lambda c: c["skills"]["technical"].pop("listed"),
        lambda c: c["certifications"]["status_policy"].pop("expired"),
        lambda c: c["education"]["level_order"].append("bachelor"),
        lambda c: c["education"]["field_families"]["health"].append("marketing"),
        lambda c: c.update(config_version="2.0.0"),
    ],
)
def test_invalid_config_is_rejected(tmp_path: Path, change: Any) -> None:
    _write(tmp_path, change)
    with pytest.raises(ConfigurationError):
        load_matching_config(tmp_path, "1.0.0")


def test_unknown_version_and_path_tricks_are_rejected() -> None:
    for version in ("9.9.9", "../extraction/v1.0.0", "latest"):
        with pytest.raises(ConfigurationError):
            load_matching_config(CONFIG_DIR, version)
