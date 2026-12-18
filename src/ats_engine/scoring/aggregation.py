"""The arithmetic of both scores: weights, coverage, bounds, availability and breakdown.

Pure functions over ``ScoreCriterion``. Nothing here knows a document, a requirement, a web
request or a model, and nothing here decides a credit: that is the work of steps 7.2 and 7.3.
Formulas and examples: docs/SCORING_MATHEMATICS.md.

Invalid input raises ``ValueError``. It is never clamped or repaired. ``math.fsum`` makes every
sum independent of the order of the criteria.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from ats_engine.domain.scoring import (
    UNRESOLVED,
    WITH_VALUE,
    CriterionContribution,
    CriterionState,
    ExcludedFinding,
    MandatorySummary,
    Prerequisite,
    ScoreBounds,
    ScoreComponent,
    ScoreCoverage,
    ScoreCriterion,
    ScoreLimitation,
    ScoreRecommendation,
    ScoreResult,
    ScoreStatus,
    ScoreType,
    ScoringWarning,
)
from ats_engine.scoring.config import check_weight_sum
from ats_engine.scoring.policy import ScoringPolicy

MAX_CRITERIA: Final = 10_000
_ROUNDING: Final = 1e-9  # 0.7 + 0.1 is a little less than 0.8
_APPLICABLE: Final = UNRESOLVED | {CriterionState.EVALUATED}


def round_for_display(value: float, decimals: int) -> float:
    """Half up, as people expect. Only for display: never feed the result into a calculation."""
    return float(Decimal(repr(value)).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP))


def applied_weights(
    criteria: Sequence[ScoreCriterion], categories: Mapping[str, float]
) -> dict[str, float]:
    """Criterion id -> weight in the whole score.

    A category's weight is divided among its applicable criteria, so a category does not gain
    influence by having many of them. A category without an applicable criterion has no weight.
    """
    members: dict[str, list[float]] = {name: [] for name in categories}
    for c in criteria:
        if c.state in _APPLICABLE:
            members[c.category].append(c.weight)
    sums = {name: math.fsum(weights) for name, weights in members.items()}
    return {
        c.criterion_id: categories[c.category] * (c.weight / sums[c.category])
        if c.state in _APPLICABLE and sums[c.category] > 0
        else 0.0
        for c in criteria
    }


def calculate_score(
    score_type: ScoreType,
    criteria: Iterable[ScoreCriterion],
    policy: ScoringPolicy,
    *,
    category_weights: Mapping[str, float] | None = None,
    uncertain_categories: Collection[str] = (),
    gaps: Sequence[str] = (),
    mandatory: MandatorySummary | None = None,
    warnings: Sequence[ScoringWarning] = (),
    withheld: tuple[ScoreStatus, Sequence[str]] | None = None,
    prerequisites: Sequence[Prerequisite] = (),
    excluded_findings: Sequence[ExcludedFinding] = (),
    recommendations: Sequence[ScoreRecommendation] = (),
    limitations: Sequence[ScoreLimitation] = (),
) -> ScoreResult:
    """Value, coverage, bounds and breakdown of criteria whose credits were already decided.

    ``category_weights`` replaces the weights of the policy, for a job-specific profile.
    ``uncertain_categories``: their requirements could not be extracted reliably. Without a known
    criterion such a category still lowers the coverage, instead of looking absent.
    ``gaps``: open points without a criterion. They make the score incomplete and withhold the
    bounds, which could not include them.
    ``withheld``: status and reasons if a prerequisite is missing. Then there is no value, whatever
    the coverage is, and no bounds, because the criteria do not describe such a document.
    """
    weights: dict[str, float]
    if score_type is ScoreType.ATS_COMPATIBILITY:
        weights = {k.value: c.weight for k, c in policy.compatibility.categories.items()}
        minimum = policy.compatibility.minimum_coverage
    else:
        weights = {k.value: c.weight for k, c in policy.job_match.categories.items()}
        minimum = policy.job_match.minimum_coverage
    if category_weights is not None:
        weights = dict(category_weights)
    place = {name: i for i, name in enumerate(weights)}
    items = sorted(criteria, key=lambda c: (place.get(c.category, len(place)), c.criterion_id))
    _validate(items, weights, uncertain_categories)

    share = applied_weights(items, weights)
    applicable = {c.category for c in items if c.state in _APPLICABLE}
    blank = [weights[n] for n in weights if n in uncertain_categories and n not in applicable]
    done = [c for c in items if c.state is CriterionState.EVALUATED]
    evaluated = math.fsum(share[c.criterion_id] for c in done)
    total = math.fsum([*share.values(), *blank])
    earned = math.fsum(share[c.criterion_id] * (c.credit or 0.0) for c in done)

    coverage = ScoreCoverage(
        total_weight=total,
        evaluated_weight=evaluated,
        unresolved_weight=math.fsum(
            [*(share[c.criterion_id] for c in items if c.state in UNRESOLVED), *blank]
        ),
        excluded_weight=math.fsum(weights[n] for n in weights if not _has_weight(n, items, share))
        - math.fsum(blank),
        ratio=evaluated / total if total > 0 else None,
        states=dict(sorted(Counter(c.state for c in items).items())),
        uncertain_categories=[n for n in weights if n in uncertain_categories],
        gaps=list(gaps),
    )
    status, reasons = _availability(coverage, minimum, has_criteria=bool(applicable))
    if withheld is not None:
        status, reasons = withheld[0], [*withheld[1], *reasons]
    value = 100.0 * (earned / evaluated) if status in WITH_VALUE else None
    # What has no criterion is in no bound: with such open points bounds would look too certain.
    bounded = withheld is None and not gaps
    base = evaluated if value is not None else 0.0  # without a value, no part of one is shown
    return ScoreResult(
        score_type=score_type,
        status=status,
        value=value,
        rounded_value=None
        if value is None
        else round_for_display(value, policy.shared.display_decimals),
        components=[
            _component(
                name,
                weights[name],
                items,
                share,
                base,
                uncertain=name in uncertain_categories,
                bounded=bounded and name not in uncertain_categories,
            )
            for name in weights
        ],
        contributions=[
            CriterionContribution(
                criterion=c,
                applied_weight=share[c.criterion_id] / total if total > 0 else 0.0,
                points=100.0 * (share[c.criterion_id] * (c.credit or 0.0) / base) if base else 0.0,
            )
            for c in items
        ],
        coverage=coverage,
        bounds=_bounds(items, share, total)
        if bounded and total > 0 and not uncertain_categories
        else None,
        mandatory=mandatory,
        warnings=list(warnings),
        prerequisites=list(prerequisites),
        excluded_findings=list(excluded_findings),
        recommendations=list(recommendations),
        limitations=list(limitations),
        missing_information=reasons,
        calibration=policy.calibration,
        algorithm_version=policy.algorithm_version,
        config_version=policy.config_version,
    )


def empty_score(
    score_type: ScoreType, status: ScoreStatus, reason: str, policy: ScoringPolicy
) -> ScoreResult:
    """No calculation took place: no job description, or a file that could not be read."""
    return ScoreResult(
        score_type=score_type,
        status=status,
        missing_information=[reason],
        calibration=policy.calibration,
        algorithm_version=policy.algorithm_version,
        config_version=policy.config_version,
    )


def _has_weight(name: str, items: Sequence[ScoreCriterion], share: Mapping[str, float]) -> bool:
    return any(c.category == name and share[c.criterion_id] > 0 for c in items)


def _validate(
    criteria: Sequence[ScoreCriterion],
    categories: Mapping[str, float],
    uncertain: Collection[str],
) -> None:
    if len(criteria) > MAX_CRITERIA:
        raise ValueError(f"more than {MAX_CRITERIA} criteria")
    if not all(math.isfinite(w) and w >= 0 for w in categories.values()):
        raise ValueError("category weights must be finite and not negative")
    check_weight_sum(categories.values(), "categories")
    if unknown := ({c.category for c in criteria} | set(uncertain)) - set(categories):
        raise ValueError(f"unknown categories: {sorted(unknown)}")
    for label, ids in (
        ("criterion ids", [c.criterion_id for c in criteria]),
        ("identities", [c.identity or c.criterion_id for c in criteria if c.state in _APPLICABLE]),
    ):
        if twice := sorted(i for i, n in Counter(ids).items() if n > 1):
            raise ValueError(f"{label} must be unique; counted more than once: {twice}")


def _availability(
    coverage: ScoreCoverage, minimum: float, *, has_criteria: bool
) -> tuple[ScoreStatus, list[str]]:
    reasons = [
        f"Criteria with the state {state.value}: {n}."
        for state, n in coverage.states.items()
        if state in UNRESOLVED
    ]
    reasons += [f"Requirements may be missing: {n}." for n in coverage.uncertain_categories]
    reasons += coverage.gaps
    if coverage.ratio is None:
        if coverage.complete and not has_criteria:
            return ScoreStatus.NOT_APPLICABLE, ["No criterion applies."]
        return ScoreStatus.UNAVAILABLE, [*reasons, "No applicable criterion carries weight."]
    if coverage.evaluated_weight == 0 or coverage.ratio < minimum - _ROUNDING:
        return ScoreStatus.INSUFFICIENT_INFORMATION, [
            *reasons,
            f"Evaluated share of the applicable weight: {coverage.ratio:.1%}; "
            f"provisional minimum: {minimum:.1%}.",
        ]
    return (ScoreStatus.COMPUTED if coverage.complete else ScoreStatus.INCOMPLETE), reasons


def _bounds(
    items: Sequence[ScoreCriterion], share: Mapping[str, float], total: float
) -> ScoreBounds:
    def result(*, best: bool) -> float:
        parts = []
        for c in items:
            credit = c.credit
            if credit is None:
                credit = c.max_credit if best else c.min_credit
            parts.append(share[c.criterion_id] * credit)
        return 100.0 * (math.fsum(parts) / total)

    return ScoreBounds(lower=result(best=False), upper=result(best=True))


def _component(
    name: str,
    configured: float,
    items: Sequence[ScoreCriterion],
    share: Mapping[str, float],
    base: float,
    *,
    uncertain: bool,
    bounded: bool,
) -> ScoreComponent:
    own = [c for c in items if c.category == name and c.state in _APPLICABLE]
    done = [c for c in own if c.state is CriterionState.EVALUATED]
    weight = math.fsum(share[c.criterion_id] for c in done)
    applicable = math.fsum(share[c.criterion_id] for c in own)
    text = f"{len(done)} of {len(own)} applicable criteria evaluated."
    raw = points = None
    if uncertain and not own:
        status = ScoreStatus.INSUFFICIENT_INFORMATION
        text = "It is not certain whether this category applies."
    elif not own:
        status, text = ScoreStatus.NOT_APPLICABLE, "No criterion of this category applies."
    elif applicable == 0:
        status, text = ScoreStatus.NOT_APPLICABLE, "The criteria of this category have no weight."
    elif weight == 0 or base == 0:
        status = ScoreStatus.INSUFFICIENT_INFORMATION
    else:
        whole = len(done) == len(own) and not uncertain
        status = ScoreStatus.COMPUTED if whole else ScoreStatus.INCOMPLETE
        raw = math.fsum(share[c.criterion_id] * (c.credit or 0.0) for c in done) / weight
        points = 100.0 * raw * (weight / base)
    return ScoreComponent(
        name=name,
        status=status,
        weight=0.0 if points is None else weight / base,
        configured_weight=configured,
        raw_value=raw,
        weighted_points=points,
        explanation=text,
        coverage=weight / applicable if applicable > 0 else None,
        bounds=_bounds(own, share, applicable) if applicable > 0 and bounded else None,
    )
