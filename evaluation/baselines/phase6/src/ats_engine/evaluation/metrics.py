"""Dependency-free evaluation metrics.

These are deliberately implemented in plain Python so evaluation works without the
optional ML stack; ``tests/unit/test_metrics.py`` checks them against hand-computed
values. Results are only meaningful on human-labelled data (see ``evaluation/``).
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Hashable, Iterable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PRF:
    precision: float
    recall: float
    f1: float
    true_positives: int
    false_positives: int
    false_negatives: int


def precision_recall_f1(tp: int, fp: int, fn: int, *, zero_division: float = 0.0) -> PRF:
    """Precision/recall/F1 from counts. ``zero_division`` is used for undefined ratios."""
    if min(tp, fp, fn) < 0:
        raise ValueError("counts must be non-negative")
    precision = tp / (tp + fp) if (tp + fp) else zero_division
    recall = tp / (tp + fn) if (tp + fn) else zero_division
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else zero_division
    return PRF(precision, recall, f1, tp, fp, fn)


def set_prf(predicted: Iterable[Hashable], gold: Iterable[Hashable]) -> PRF:
    """Set-based PRF, e.g. extracted skills vs. gold-standard skills for one CV."""
    p, g = set(predicted), set(gold)
    return precision_recall_f1(len(p & g), len(p - g), len(g - p))


def micro_prf(pairs: Iterable[tuple[Iterable[Hashable], Iterable[Hashable]]]) -> PRF:
    """Micro-averaged PRF over many (predicted, gold) item sets."""
    tp = fp = fn = 0
    for predicted, gold in pairs:
        r = set_prf(predicted, gold)
        tp, fp, fn = tp + r.true_positives, fp + r.false_positives, fn + r.false_negatives
    return precision_recall_f1(tp, fp, fn)


def _check_paired(y_true: Sequence[float], y_pred: Sequence[float]) -> None:
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have the same length")
    if not y_true:
        raise ValueError("at least one observation is required")


def mean_absolute_error(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    _check_paired(y_true, y_pred)
    return math.fsum(abs(t - p) for t, p in zip(y_true, y_pred, strict=True)) / len(y_true)


def root_mean_squared_error(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    _check_paired(y_true, y_pred)
    mse = math.fsum((t - p) ** 2 for t, p in zip(y_true, y_pred, strict=True)) / len(y_true)
    return math.sqrt(mse)


def _average_ranks(values: Sequence[float]) -> list[float]:
    """1-based ranks with ties receiving the mean of their positions."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        mean_rank = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = mean_rank
        i = j + 1
    return ranks


def spearman_rank_correlation(x: Sequence[float], y: Sequence[float]) -> float:
    """Spearman's rho (Pearson correlation of average ranks; tie-correct)."""
    _check_paired(x, y)
    if len(x) < 2:
        raise ValueError("at least two observations are required")
    rx, ry = _average_ranks(x), _average_ranks(y)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    cov = math.fsum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    vx = math.fsum((a - mx) ** 2 for a in rx)
    vy = math.fsum((b - my) ** 2 for b in ry)
    if vx == 0 or vy == 0:
        raise ValueError("correlation is undefined for constant input")
    return cov / math.sqrt(vx * vy)


@dataclass(frozen=True, slots=True)
class ConsistencyReport:
    runs: int
    max_abs_deviation: float
    std_dev: float
    is_deterministic: bool


def score_consistency(scores: Sequence[float], *, tolerance: float = 0.0) -> ConsistencyReport:
    """Consistency of repeated scoring runs on the *same* input."""
    if not scores:
        raise ValueError("at least one score is required")
    spread = max(scores) - min(scores)
    std = statistics.pstdev(scores) if len(scores) > 1 else 0.0
    return ConsistencyReport(len(scores), spread, std, spread <= tolerance)
