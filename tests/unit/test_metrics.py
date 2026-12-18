"""Metrics are checked against hand-computed reference values."""

from __future__ import annotations

import math

import pytest

from ats_engine.evaluation.metrics import (
    mean_absolute_error,
    micro_prf,
    precision_recall_f1,
    root_mean_squared_error,
    score_consistency,
    set_prf,
    spearman_rank_correlation,
)


def test_prf_from_counts() -> None:
    r = precision_recall_f1(tp=8, fp=2, fn=4)
    assert r.precision == pytest.approx(0.8)
    assert r.recall == pytest.approx(8 / 12)
    assert r.f1 == pytest.approx(2 * 0.8 * (8 / 12) / (0.8 + 8 / 12))


def test_prf_zero_division() -> None:
    r = precision_recall_f1(0, 0, 0)
    assert (r.precision, r.recall, r.f1) == (0.0, 0.0, 0.0)
    assert precision_recall_f1(0, 0, 0, zero_division=1.0).precision == 1.0
    with pytest.raises(ValueError, match="non-negative"):
        precision_recall_f1(-1, 0, 0)


def test_set_prf() -> None:
    r = set_prf({"python", "sql", "excel"}, {"python", "sql", "docker", "aws"})
    assert (r.true_positives, r.false_positives, r.false_negatives) == (2, 1, 2)
    assert r.precision == pytest.approx(2 / 3)
    assert r.recall == pytest.approx(0.5)


def test_micro_prf_pools_counts() -> None:
    r = micro_prf([({"a", "b"}, {"a"}), ({"c"}, {"c", "d"})])
    assert (r.true_positives, r.false_positives, r.false_negatives) == (2, 1, 1)


def test_mae_rmse() -> None:
    y_true, y_pred = [70.0, 50.0, 90.0], [60.0, 55.0, 90.0]
    assert mean_absolute_error(y_true, y_pred) == pytest.approx(5.0)
    assert root_mean_squared_error(y_true, y_pred) == pytest.approx(math.sqrt(125 / 3))


def test_regression_metrics_validate_input() -> None:
    with pytest.raises(ValueError, match="same length"):
        mean_absolute_error([1.0], [1.0, 2.0])
    with pytest.raises(ValueError, match="at least one"):
        root_mean_squared_error([], [])


def test_spearman_perfect_and_inverse() -> None:
    assert spearman_rank_correlation([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman_rank_correlation([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)


def test_spearman_with_ties_matches_reference() -> None:
    # Reference computed by hand: ranks x=[1,2.5,2.5,4], y=[1,3,2,4] -> rho = 0.9486833
    rho = spearman_rank_correlation([1, 2, 2, 3], [1, 3, 2, 4])
    assert rho == pytest.approx(0.9486833, abs=1e-6)


def test_spearman_undefined_cases() -> None:
    with pytest.raises(ValueError, match="constant"):
        spearman_rank_correlation([1, 1, 1], [1, 2, 3])
    with pytest.raises(ValueError, match="two observations"):
        spearman_rank_correlation([1], [1])


def test_score_consistency() -> None:
    assert score_consistency([72.5, 72.5, 72.5]).is_deterministic
    report = score_consistency([70.0, 72.0], tolerance=1.0)
    assert report.max_abs_deviation == pytest.approx(2.0)
    assert not report.is_deterministic
