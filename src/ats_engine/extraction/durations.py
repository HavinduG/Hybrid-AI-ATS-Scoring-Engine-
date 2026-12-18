"""Overlap-aware experience durations with explicit precision bounds.

Months are counted inclusively at month precision: January 2022 – December 2023 is 24
months. A year-only end point spans January..December of that year, so its duration is
reported as an interval ``[months_min, months_max]``. ``months_estimate`` uses the middle
month (June) of a year-only end point. Periods are merged before summing, so
overlapping jobs are never counted twice. Open-ended periods without a "present" marker
have no duration (``None``), never zero.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Final

from ats_engine.domain.cv import EmploymentRecord, EmploymentType
from ats_engine.domain.extraction import (
    DatePrecision,
    DateRange,
    DateRangeStatus,
    DurationPrecision,
    ExperienceDuration,
    PartialDate,
)

COMPONENT: Final = "duration_calculator"
VERSION: Final = "1.0.0"

Interval = tuple[int, int]  # inclusive month indices (year * 12 + month - 1)


def _bounds(d: PartialDate) -> tuple[int, int, int]:
    """(earliest, middle, latest) month index of a partial date."""
    if d.precision is DatePrecision.YEAR or d.month is None:
        return d.year * 12, d.year * 12 + 5, d.year * 12 + 11
    idx = d.year * 12 + d.month - 1
    return idx, idx, idx


def period_intervals(
    period: DateRange, reference: date
) -> tuple[Interval, Interval, Interval] | None:
    """(min, estimate, max) intervals, or None when the length is unknown."""
    if period.start is None or period.status in {DateRangeStatus.REVERSED, DateRangeStatus.INVALID}:
        return None
    s_lo, s_mid, s_hi = _bounds(period.start)
    ref = reference.year * 12 + reference.month - 1
    if period.is_current:
        e_lo = e_mid = e_hi = ref
    elif period.end is not None and not period.is_expected:
        e_lo, e_mid, e_hi = _bounds(period.end)
        e_lo, e_mid, e_hi = min(e_lo, ref), min(e_mid, ref), min(e_hi, ref)
    else:
        return None
    if e_hi < s_lo:
        return None
    return (s_hi, e_lo), (s_mid, max(e_mid, s_mid)), (s_lo, e_hi)


def _union_length(intervals: Iterable[Interval]) -> int:
    merged: list[list[int]] = []
    for a, b in sorted(i for i in intervals if i[1] >= i[0]):
        if merged and a <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return sum(b - a + 1 for a, b in merged)


def _precision(periods: list[DateRange]) -> DurationPrecision:
    exact = all(
        p.start is not None
        and p.start.precision is not DatePrecision.YEAR
        and (p.is_current or (p.end is not None and p.end.precision is not DatePrecision.YEAR))
        for p in periods
    )
    return DurationPrecision.MONTH if exact else DurationPrecision.APPROXIMATE


def single_duration(
    period: DateRange | None, reference: date, basis: str, record_id: str | None = None
) -> ExperienceDuration:
    ids = [record_id] if record_id else []
    if period is None:
        return ExperienceDuration(
            precision=DurationPrecision.UNKNOWN, basis=basis, record_ids=ids, notes=["no dates"]
        )
    iv = period_intervals(period, reference)
    if iv is None:
        return ExperienceDuration(
            precision=DurationPrecision.UNKNOWN,
            basis=basis,
            record_ids=ids,
            notes=["start or end unknown, expected, or reversed"],
        )
    lo, mid, hi = iv
    return ExperienceDuration(
        months_estimate=_union_length([mid]),
        months_min=_union_length([lo]),
        months_max=_union_length([hi]),
        precision=_precision([period]),
        basis=basis,
        record_ids=ids,
    )


def union_duration(
    records: list[tuple[str, DateRange]], reference: date, basis: str
) -> ExperienceDuration:
    """Calendar time covered by the periods, overlaps counted once."""
    usable: list[tuple[str, DateRange, tuple[Interval, Interval, Interval]]] = []
    skipped: list[str] = []
    for rid, period in records:
        iv = period_intervals(period, reference)
        if iv is None:
            skipped.append(rid)
        else:
            usable.append((rid, period, iv))
    notes = [f"{len(skipped)} record(s) without a usable period excluded"] if skipped else []
    if not usable:
        return ExperienceDuration(
            precision=DurationPrecision.UNKNOWN,
            basis=basis,
            record_ids=[],
            notes=notes or ["no records"],
        )
    total_naive = sum(_union_length([iv[1]]) for _, _, iv in usable)
    est = _union_length(iv[1] for _, _, iv in usable)
    if est < total_naive:
        notes.append(f"overlapping periods counted once ({total_naive - est} month(s) of overlap)")
    return ExperienceDuration(
        months_estimate=est,
        months_min=_union_length(iv[0] for _, _, iv in usable),
        months_max=_union_length(iv[2] for _, _, iv in usable),
        precision=_precision([p for _, p, _ in usable]),
        basis=basis,
        record_ids=[rid for rid, _, _ in usable],
        notes=notes,
    )


# Employment types counted in "total documented employment". Volunteer roles are reported
# separately and are not employment.
_EMPLOYMENT_TYPES: Final = frozenset(EmploymentType) - {EmploymentType.VOLUNTEER}


def employment_durations(
    records: list[EmploymentRecord], reference: date
) -> list[ExperienceDuration]:
    def pick(types: frozenset[EmploymentType]) -> list[tuple[str, DateRange]]:
        return [
            (r.record_id, r.period)
            for r in records
            if r.period is not None and r.employment_type in types
        ]

    out = [
        union_duration(pick(_EMPLOYMENT_TYPES), reference, "total_documented_employment"),
        union_duration(
            pick(frozenset({EmploymentType.FULL_TIME})), reference, "explicit_full_time"
        ),
        union_duration(
            pick(frozenset({EmploymentType.UNSPECIFIED})), reference, "employment_type_unspecified"
        ),
        union_duration(pick(frozenset({EmploymentType.PART_TIME})), reference, "part_time"),
        union_duration(pick(frozenset({EmploymentType.INTERNSHIP})), reference, "internship"),
        union_duration(
            pick(
                frozenset(
                    {
                        EmploymentType.CONTRACT,
                        EmploymentType.FREELANCE,
                        EmploymentType.SELF_EMPLOYED,
                    }
                )
            ),
            reference,
            "contract_freelance_self_employed",
        ),
        union_duration(pick(frozenset({EmploymentType.VOLUNTEER})), reference, "volunteer"),
    ]
    return out
