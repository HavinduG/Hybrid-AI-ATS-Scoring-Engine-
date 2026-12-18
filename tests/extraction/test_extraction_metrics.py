"""Unit tests for the Phase 3 extraction metrics (pure functions, hand-computed values)."""

from __future__ import annotations

import pytest

from ats_engine.domain.job import JobDescriptionInput
from ats_engine.evaluation.extraction_metrics import (
    PRF,
    Ratio,
    greedy_match,
    jd_prediction,
    multiset_prf,
    norm,
    set_prf,
    token_jaccard,
)
from ats_engine.extraction.jd_extractor import JobRequirementExtractor
from tests.extraction.conftest import REF


def test_prf_values() -> None:
    m = PRF(tp=8, fp=2, fn=4)
    assert m.precision == pytest.approx(0.8)
    assert m.recall == pytest.approx(8 / 12)
    assert m.f1 == pytest.approx(2 * 0.8 * (8 / 12) / (0.8 + 8 / 12))


def test_prf_undefined_is_none_not_zero() -> None:
    # No predictions and no gold: the metric is undefined, never reported as 100% or 0%.
    m = PRF()
    assert m.precision is None
    assert m.recall is None
    assert m.f1 is None
    assert PRF(tp=0, fp=3, fn=2).f1 == 0.0
    # gold exists but nothing predicted: precision undefined, F1 is 0 (not "n/a")
    assert PRF(tp=0, fp=0, fn=4).precision is None
    assert PRF(tp=0, fp=0, fn=4).f1 == 0.0
    # predictions but no gold: recall undefined, F1 undefined
    assert PRF(tp=0, fp=2, fn=0).f1 is None


def test_prf_add_is_micro_aggregation() -> None:
    total = PRF()
    total.add(PRF(1, 0, 1))
    total.add(PRF(3, 1, 0))
    assert (total.tp, total.fp, total.fn) == (4, 1, 1)


def test_set_and_multiset_prf() -> None:
    s = set_prf(["a", "b", "c"], ["b", "c", "d", "d"])
    assert (s.tp, s.fp, s.fn) == (2, 1, 1)
    m = multiset_prf(["x", "x", "y"], ["x", "y", "y"])
    assert (m.tp, m.fp, m.fn) == (2, 1, 1)


def test_ratio() -> None:
    r = Ratio()
    assert r.value is None
    r.add(True)
    r.add(False)
    assert r.value == pytest.approx(0.5)


def test_norm_and_jaccard() -> None:
    assert norm("  C# / .NET  ") == "c# net"
    assert token_jaccard("AWS Certified Developer", "aws certified developer") == 1.0
    assert token_jaccard("a b", "c d") == 0.0
    assert token_jaccard(None, None) == 0.0


def test_greedy_match_is_one_to_one_and_thresholded() -> None:
    gold = [{"v": "python developer"}, {"v": "data analyst"}]
    pred = [{"v": "python developer"}, {"v": "python developer"}, {"v": "chef"}]
    pairs = greedy_match(gold, pred, lambda g, p: token_jaccard(g["v"], p["v"]), 0.5)
    assert len(pairs) == 1
    assert pairs[0][0] == 0  # the unmatched gold item stays a false negative


def test_jd_prediction_keys_are_offset_free(jd_extractor: JobRequirementExtractor) -> None:
    text = "Data Analyst\n\nRequirements\n- Experience with SQL.\n- Knowledge of Python is an advantage.\n"
    shifted = "\n\n" + text.replace("Requirements", "Requirements ")
    a = jd_prediction(jd_extractor.extract(JobDescriptionInput(text=text), REF))
    b = jd_prediction(jd_extractor.extract(JobDescriptionInput(text=shifted), REF))
    keys_a = sorted((r["key"], r["priority"]) for r in a["requirements"])
    keys_b = sorted((r["key"], r["priority"]) for r in b["requirements"])
    assert keys_a == keys_b
    assert ("skill:sql", "required") in keys_a
    assert ("skill:python", "preferred") in keys_a
