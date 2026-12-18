"""Phase 7.1: reference cases and properties of the shared scoring arithmetic.

``hypothesis`` is not a dependency. The property tests use seeded random criteria instead, so a
failure can be repeated with its seed.
"""

from __future__ import annotations

import math
import random
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ats_engine.domain.scoring import (
    CriterionState,
    ScoreCriterion,
    ScoreResult,
    ScoreStatus,
    ScoreType,
)
from ats_engine.scoring.aggregation import calculate_score, empty_score, round_for_display
from ats_engine.scoring.policy import load_scoring_policy

ROOT = Path(__file__).resolve().parents[2]
POLICY = load_scoring_policy(ROOT / "config" / "scoring", "2.0.0")
S = CriterionState
COMPAT, JOB = ScoreType.ATS_COMPATIBILITY, ScoreType.JOB_MATCH
CATEGORIES = [c.value for c in POLICY.compatibility.categories]
SEEDS = pytest.mark.parametrize("seed", range(200))
CLOSE = 1e-9


def one(
    name: str, category: str, credit: float | None = None, state: S | None = None, **more: Any
) -> ScoreCriterion:
    state = state or (S.UNKNOWN if credit is None else S.EVALUATED)
    values = {"criterion_id": name, "category": category, "reason": "test", **more}
    return ScoreCriterion(credit=credit, state=state, **values)


def weighted(*parts: tuple[float, float | None]) -> ScoreResult:
    """One criterion per category, so that the category weights are the criterion weights."""
    names = {f"c{i}": w for i, (w, _) in enumerate(parts)}
    items = [one(f"x{i}", f"c{i}", credit) for i, (_, credit) in enumerate(parts)]
    return calculate_score(COMPAT, items, POLICY, category_weights=names)


def some(rng: random.Random, **fixed: Any) -> list[ScoreCriterion]:
    out = []
    for i in range(rng.randint(1, 25)):
        state = fixed.get("state") or rng.choice(list(S))
        credit = fixed.get("credit", rng.choice([0.0, 1.0, rng.random()]))
        weight = rng.choice([0.0, 1.0, rng.random() * 10])
        out.append(
            one(f"x{i}", rng.choice(CATEGORIES), credit if state is S.EVALUATED else None, state,
                weight=weight)
        )  # fmt: skip
    return out


def score(items: list[ScoreCriterion], **more: Any) -> ScoreResult:
    return calculate_score(COMPAT, items, POLICY, **more)


def replaced(items: list[ScoreCriterion], i: int, **change: Any) -> list[ScoreCriterion]:
    new = ScoreCriterion.model_validate({**items[i].model_dump(), **change})
    return [*items[:i], new, *items[i + 1 :]]


# ------------------------------------------------------------------- reference cases
def test_reference_a_equal_weights() -> None:
    result = weighted((0.5, 1), (0.5, 0))
    assert (result.value, result.status) == (50, ScoreStatus.COMPUTED)


def test_reference_b_weighted_contributions() -> None:
    result = weighted((0.5, 1), (0.3, 0.5), (0.2, 0))
    assert result.value == pytest.approx(65, abs=CLOSE)
    assert [c.points for c in result.contributions] == pytest.approx([50, 15, 0])


def test_reference_c_missing_information() -> None:
    result = weighted((0.7, 1), (0.1, 0), (0.2, None))
    assert result.coverage and result.bounds
    assert result.value == pytest.approx(87.5, abs=CLOSE)
    assert result.coverage.ratio == pytest.approx(0.8, abs=CLOSE)
    assert (result.bounds.lower, result.bounds.upper) == pytest.approx((70, 90), abs=CLOSE)
    assert result.status is ScoreStatus.INCOMPLETE and result.missing_information


def test_reference_d_no_job_description() -> None:
    result = empty_score(JOB, ScoreStatus.NOT_APPLICABLE, "No job description.", POLICY)
    assert result.value is None and result.status is ScoreStatus.NOT_APPLICABLE


def test_reference_e_everything_unknown() -> None:
    result = weighted((0.6, None), (0.4, None))
    assert result.coverage and result.bounds
    assert result.value is None and result.rounded_value is None
    assert result.coverage.ratio == 0
    assert result.status is ScoreStatus.INSUFFICIENT_INFORMATION
    assert (result.bounds.lower, result.bounds.upper) == pytest.approx((0, 100))


# ---------------------------------------------------------------- nothing to calculate
def test_no_criterion_is_never_a_hundred() -> None:
    assert score([]).status is ScoreStatus.NOT_APPLICABLE
    absent = [one("a", CATEGORIES[0], state=S.NOT_APPLICABLE)]
    assert score(absent).status is ScoreStatus.NOT_APPLICABLE
    weightless = score([one("a", CATEGORIES[0], 1.0, weight=0.0)])
    assert weightless.status is ScoreStatus.UNAVAILABLE
    assert score([], gaps=["Not read."]).status is ScoreStatus.UNAVAILABLE
    for result in (score([]), score(absent), weightless):
        assert result.value is None and result.bounds is None


def test_coverage_below_the_minimum_gives_no_number() -> None:
    assert weighted((0.5, 1), (0.5, None)).value == 100  # exactly the minimum
    low = weighted((0.49, 1), (0.51, None))
    assert low.value is None and low.status is ScoreStatus.INSUFFICIENT_INFORMATION
    assert low.bounds and low.bounds.lower == pytest.approx(49)
    assert all(c.points == 0 for c in low.contributions)  # no part of a value either
    assert all(c.weighted_points is None for c in low.components)


def test_coverage_of_exactly_the_minimum_survives_floating_point() -> None:
    for n in range(1, 60):
        items = [one(f"x{i:03}", CATEGORIES[0], 1.0 if i < n else None) for i in range(2 * n)]
        for weight in (0.1, 0.3, 0.7):
            same = [c.model_copy(update={"weight": weight}) for c in items]
            assert score(same).value is not None
    parts = [(0.1, 1.0), (0.1, 1.0), (0.1, 1.0), (0.2, 1.0), (0.5, None)]
    assert weighted(*parts).value is not None
    shared = [one(f"x{i}", CATEGORIES[0], 1.0 if i < 3 else None, weight=w)
              for i, w in enumerate((0.7, 0.1, 0.1, 0.9))]  # fmt: skip
    assert score(shared).value is not None


def test_incomplete_is_never_shown_as_complete() -> None:
    items = [one(f"x{n}", n, 1.0) for n in CATEGORIES]
    assert score(items).status is ScoreStatus.COMPUTED
    for more in ({"gaps": ["A picture was not read."]}, {"uncertain_categories": CATEGORIES[:1]}):
        result = score(items, **more)
        assert result.status is ScoreStatus.INCOMPLETE and result.missing_information
        with pytest.raises(ValidationError, match="incomplete"):
            ScoreResult.model_validate({**result.model_dump(), "status": ScoreStatus.COMPUTED})


@pytest.mark.parametrize("state", [S.UNKNOWN, S.NOT_EVALUATED, S.UNSUPPORTED])
def test_open_criteria_lower_the_coverage(state: S) -> None:
    result = score([one("a", CATEGORIES[0], 1.0), one("b", CATEGORIES[0], state=state)])
    assert result.coverage and result.coverage.ratio == pytest.approx(0.5)


@pytest.mark.parametrize("state", [S.NOT_APPLICABLE, S.DISABLED])
def test_criteria_that_do_not_apply_leave_the_denominator(state: S) -> None:
    result = score([one("a", CATEGORIES[0], 1.0), one("b", CATEGORIES[0], state=state)])
    assert result.status is ScoreStatus.COMPUTED
    assert [c.applied_weight for c in result.contributions] == [1, 0]
    assert result.coverage and result.coverage.states[state] == 1  # but stays visible


def test_uncertain_category_is_not_an_absent_one() -> None:
    known = [one("a", CATEGORIES[0], 1.0), one("b", CATEGORIES[1], 1.0)]
    absent = score(known)
    uncertain = score(known, uncertain_categories=[CATEGORIES[2]])
    assert absent.coverage and absent.coverage.ratio == 1 and absent.bounds
    assert uncertain.coverage and uncertain.coverage.ratio == pytest.approx(0.55 / 0.75)
    assert uncertain.bounds is None  # nothing is known about what is missing
    assert [c.status for c in uncertain.components][2] is ScoreStatus.INSUFFICIENT_INFORMATION


# ------------------------------------------------------------------------ properties
@SEEDS
def test_results_stay_in_range_and_add_up(seed: int) -> None:
    result = score(some(random.Random(seed)))
    coverage, bounds = result.coverage, result.bounds
    assert coverage is not None
    if coverage.ratio is None:
        assert result.value is None and bounds is None
        return
    assert bounds and 0 <= bounds.lower <= bounds.upper <= 100
    assert sum(c.applied_weight for c in result.contributions) == pytest.approx(1)
    if result.value is None:
        return
    assert 0 <= result.value <= 100
    assert bounds.lower - CLOSE <= result.value <= bounds.upper + CLOSE
    assert math.fsum(c.points for c in result.contributions) == pytest.approx(result.value)
    assert math.fsum(c.weighted_points or 0 for c in result.components) == pytest.approx(
        result.value
    )
    if coverage.complete:
        assert bounds.lower == pytest.approx(bounds.upper) == pytest.approx(result.value)


@SEEDS
def test_order_and_repetition_change_nothing(seed: int) -> None:
    rng = random.Random(seed)
    items = some(rng)
    first = score(items)
    rng.shuffle(items)
    assert score(items) == first


@SEEDS
def test_credit_is_monotonic(seed: int) -> None:
    rng = random.Random(seed)
    items = some(rng, state=S.EVALUATED)
    i = rng.randrange(len(items))
    values = [score(replaced(items, i, credit=c)).value for c in (0.0, 0.3, 0.8, 1.0)]
    if values[0] is None:
        assert values == [None] * 4  # no weight
    else:
        known = [v for v in values if v is not None]
        assert len(known) == 4
        assert all(b >= a - CLOSE for a, b in pairwise(known))


@SEEDS
def test_unknown_is_neither_success_nor_failure(seed: int) -> None:
    rng = random.Random(seed)
    items = some(rng, state=S.EVALUATED)
    i = rng.randrange(len(items))
    opened = score(replaced(items, i, state=S.UNKNOWN, credit=None))
    passed, failed = (score(replaced(items, i, credit=c)) for c in (1.0, 0.0))
    if opened.value is not None and passed.value is not None and failed.value is not None:
        assert failed.value - CLOSE <= opened.value <= passed.value + CLOSE
        # However it is decided, the result lies within the bounds.
        assert opened.bounds and opened.bounds.lower == pytest.approx(failed.value, abs=CLOSE)
        assert opened.bounds.upper == pytest.approx(passed.value, abs=CLOSE)


@SEEDS
def test_what_does_not_apply_changes_nothing(seed: int) -> None:
    items = some(random.Random(seed))
    before = score(items)
    after = score([*items, one("new", CATEGORIES[0], state=S.NOT_APPLICABLE, weight=9.0)])
    assert (after.value, after.bounds, after.status) == (before.value, before.bounds, before.status)


def test_all_satisfied_and_all_unsatisfied() -> None:
    for credit, expected in ((1.0, 100), (0.0, 0)):
        items = some(random.Random(1), state=S.EVALUATED, credit=credit)
        assert score(items).value == pytest.approx(expected)


def test_denominator_effects() -> None:
    """Documented in SCORING_MATHEMATICS.md: a weight that leaves goes to the others."""
    passed, failed = one("a", CATEGORIES[0], 1.0), one("b", CATEGORIES[1], 0.0)
    both = score([passed, failed])
    assert both.value == pytest.approx(100 * 0.30 / 0.55)
    assert [c.weight for c in both.components][:3] == pytest.approx([0.30 / 0.55, 0.25 / 0.55, 0])
    assert [c.configured_weight for c in both.components] == [0.30, 0.25, 0.20, 0.15, 0.10]
    without = score([passed, one("b", CATEGORIES[1], state=S.NOT_APPLICABLE)])
    assert without.value == 100


def test_many_criteria_do_not_make_a_category_heavier() -> None:
    other = one("z", CATEGORIES[1], 0.0)
    few = score([one("a", CATEGORIES[0], 1.0), other])
    many = score([*(one(f"a{i}", CATEGORIES[0], 1.0) for i in range(50)), other])
    assert many.value == pytest.approx(few.value)


def test_one_thing_cannot_count_twice() -> None:
    first = one("python", "skills", 1.0, identity="skill:python")
    again = one("python-3-years", "experience", 1.0, identity="skill:python")
    with pytest.raises(ValueError, match="skill:python"):
        calculate_score(JOB, [first, again], POLICY)
    with pytest.raises(ValueError, match="criterion ids must be unique"):
        calculate_score(JOB, [first, first], POLICY)
    left_out = replaced([again], 0, state=S.NOT_APPLICABLE, credit=None)[0]
    assert calculate_score(JOB, [first, left_out], POLICY).value == 100


def test_configured_credit_range_sets_the_bounds() -> None:
    open_ = one("b", "b", min_credit=0.25, max_credit=0.75)
    weights = {"a": 0.5, "b": 0.5}
    result = calculate_score(COMPAT, [one("a", "a", 1.0), open_], POLICY, category_weights=weights)
    assert result.bounds and (result.bounds.lower, result.bounds.upper) == (62.5, 87.5)


# --------------------------------------------------------------------- invalid input
@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, -0.01, 1.01])
def test_invalid_credits_are_rejected(bad: float) -> None:
    with pytest.raises(ValidationError):
        one("a", CATEGORIES[0], bad)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -1.0, 1e300])
def test_invalid_criterion_weights_are_rejected(bad: float) -> None:
    with pytest.raises(ValidationError):
        one("a", CATEGORIES[0], 1.0, weight=bad)


@pytest.mark.parametrize(
    "weights", [{"a": math.nan}, {"a": math.inf}, {"a": 2.0, "b": -1.0}, {"a": 0.9}, {}]
)
def test_invalid_category_weights_are_rejected(weights: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="weights must"):
        score([one("a", "a", 1.0)], category_weights=weights)


def test_inconsistent_criteria_are_rejected() -> None:
    with pytest.raises(ValidationError, match="if, and only if"):
        one("a", CATEGORIES[0], 1.0, S.UNKNOWN)
    with pytest.raises(ValidationError, match="if, and only if"):
        one("a", CATEGORIES[0], None, S.EVALUATED)
    with pytest.raises(ValidationError, match="possible range"):
        one("a", CATEGORIES[0], 1.0, max_credit=0.5)
    with pytest.raises(ValidationError, match="above"):
        one("a", CATEGORIES[0], min_credit=0.6, max_credit=0.5)
    with pytest.raises(ValueError, match="unknown categories"):
        score([one("a", "skills", 1.0)])  # a job category in a compatibility score
    with pytest.raises(ValueError, match="more than"):
        score([one("a", CATEGORIES[0], 1.0)] * 10_001)


# ------------------------------------------------------------- precision and rounding
def test_rounding_is_only_for_display() -> None:
    result = weighted((0.5, 1 / 3), (0.5, 1 / 3))
    assert result.value == pytest.approx(100 / 3, abs=1e-12)
    assert result.rounded_value == 33.3
    assert round_for_display(0.25, 1) == 0.3  # round() would give 0.2
    assert round_for_display(99.95, 1) == 100.0


def test_many_small_weights_lose_nothing() -> None:
    items = [one(f"x{i}", CATEGORIES[0], 1.0, weight=0.1) for i in range(5_000)]
    assert score(items).value == 100
    mixed = [one("a", CATEGORIES[0], 1.0, weight=1e6), one("b", CATEGORIES[0], 0.0, weight=1e-6)]
    value = score(mixed).value
    assert value is not None and 99.999999 < value < 100


# ------------------------------------------------------------------------- metadata
def test_every_result_says_that_it_is_uncalibrated() -> None:
    for result in (
        weighted((1.0, 1)),
        empty_score(COMPAT, ScoreStatus.UNAVAILABLE, "The file could not be read.", POLICY),
    ):
        assert result.calibration
        assert result.calibration.status == "uncalibrated"
        assert not result.calibration.human_reviewed
        assert result.calibration.intended_use == (
            "Experimental CV self-assessment and improvement."
        )
        assert result.config_version == "2.0.0"


def test_scoring_loads_no_model_parser_or_web_framework() -> None:
    heavy = ("torch", "sentence_transformers", "transformers", "spacy", "sklearn", "numpy",
             "pdfplumber", "docx", "fastapi", "ats_engine.semantic", "ats_engine.parsing")  # fmt: skip
    code = (
        "import sys, ats_engine.scoring.aggregation, ats_engine.scoring.requirements,"
        "ats_engine.scoring.eligibility;"
        f"print(','.join(m for m in {heavy!r} if m in sys.modules))"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == ""
