from __future__ import annotations

from datetime import date

import pytest

from ats_engine.domain.cv import EmploymentRecord, EmploymentType
from ats_engine.domain.extraction import DatePrecision, DateRangeStatus
from ats_engine.extraction.dates import find_dates
from ats_engine.extraction.durations import employment_durations, single_duration, union_duration

REF = date(2026, 6, 1)


def one(text: str):  # type: ignore[no-untyped-def]
    found = find_dates(text)
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("Jan 2020 - Mar 2022", (2020, 1), (2022, 3)),
        ("January 2020 – March 2022", (2020, 1), (2022, 3)),
        ("2019 - 2021", (2019, None), (2021, None)),
        ("03/2018 - 11/2020", (2018, 3), (2020, 11)),
        ("2018-03 to 2020-11", (2018, 3), (2020, 11)),
        ("Sept 2017 until June 2019", (2017, 9), (2019, 6)),
        ("2019–21", (2019, None), (2021, None)),
    ],
)
def test_closed_ranges(
    text: str, start: tuple[int, int | None], end: tuple[int, int | None]
) -> None:
    m = one(text)
    assert m.is_range
    assert m.range.start is not None and m.range.end is not None
    assert (m.range.start.year, m.range.start.month) == start
    assert (m.range.end.year, m.range.end.month) == end
    assert m.range.status is DateRangeStatus.VALID


@pytest.mark.parametrize(
    "text", ["Jan 2022 - Present", "2021 – current", "Since March 2023", "March 2023 - now"]
)
def test_open_ranges_are_current(text: str) -> None:
    m = one(text)
    # Convention: a "present"/"since" range is valid and current, with no end date.
    assert m.range.is_current
    assert m.range.end is None
    assert m.range.status is DateRangeStatus.VALID


def test_from_without_end_is_open_ended() -> None:
    m = one("From March 2023")
    assert not m.range.is_current
    assert m.range.status is DateRangeStatus.OPEN_ENDED


def test_year_precision_is_recorded() -> None:
    m = one("2019 - 2021")
    assert m.range.start is not None
    assert m.range.start.precision is DatePrecision.YEAR


def test_reversed_range_is_flagged_not_swapped() -> None:
    m = one("2022 - 2019")
    assert m.range.status is DateRangeStatus.REVERSED
    assert m.range.start is not None and m.range.start.year == 2022


def test_ambiguous_day_month_order_is_not_guessed() -> None:
    m = one("04/05/2020")
    single = m.range.end  # a lone date is stored as the range end
    assert single is not None
    assert single.ambiguous
    assert single.month is None  # not silently resolved to April or May
    assert sorted(single.alternatives) == ["2020-04-05", "2020-05-04"]
    assert m.range.status is DateRangeStatus.AMBIGUOUS
    unambiguous = one("13/05/2020").range.end
    assert unambiguous is not None and (unambiguous.month, unambiguous.day) == (5, 13)


@pytest.mark.parametrize(
    "text", ["Python 3.11", "processed 2,000 orders", "ISO 9001", "+94 77 555 0123"]
)
def test_non_dates_are_not_dates(text: str) -> None:
    assert find_dates(text) == []


def test_expected_completion() -> None:
    m = one("Expected 2027")
    assert m.range.is_expected


def test_single_duration_inclusive_months() -> None:
    m = one("Jan 2022 - Dec 2023")
    d = single_duration(m.range, REF, "role")
    assert d.months_estimate == 24


def test_year_only_duration_is_a_range() -> None:
    d = single_duration(one("2019 - 2021").range, REF, "role")
    assert d.months_min is not None and d.months_max is not None
    assert d.months_min < d.months_estimate < d.months_max  # type: ignore[operator]


def test_present_uses_reference_date_not_system_clock() -> None:
    d = single_duration(one("Jan 2026 - Present").range, REF, "role")
    assert d.months_estimate == 6


def test_overlapping_periods_are_not_double_counted() -> None:
    a = one("Jan 2022 - Dec 2023").range
    b = one("Jan 2023 - Dec 2024").range
    d = union_duration([("a", a), ("b", b)], REF, "total")
    assert d.months_estimate == 36
    assert any("overlap" in n for n in d.notes)


def test_employment_durations_by_type() -> None:
    recs = [
        EmploymentRecord(record_id="emp-1", job_title="Engineer", period=one("Jan 2020 - Dec 2020").range,
                         employment_type=EmploymentType.FULL_TIME),
        EmploymentRecord(record_id="emp-2", job_title="Intern", period=one("Jan 2019 - Jun 2019").range,
                         employment_type=EmploymentType.INTERNSHIP),
        EmploymentRecord(record_id="emp-3", job_title="Volunteer", period=one("Jan 2018 - Dec 2018").range,
                         employment_type=EmploymentType.VOLUNTEER),
    ]  # fmt: skip
    by = {d.basis: d for d in employment_durations(recs, REF)}
    assert by["total_documented_employment"].months_estimate == 18  # volunteer excluded
    assert by["explicit_full_time"].months_estimate == 12
    assert by["internship"].months_estimate == 6
    assert by["volunteer"].months_estimate == 12
