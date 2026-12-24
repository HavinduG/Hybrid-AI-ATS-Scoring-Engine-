"""Date and date-range extraction with explicit precision and ambiguity.

Supported forms: "January 2023", "Jan 2023", "Sept. 2021", "01/2023", "2023-01",
"2023", "2023–2025", "2019–21", "Jan 2023 – Dec 2025", "March 2024 – Present",
"2022 – Current", "Since 2021", "Ongoing", "Expected 2027", "(expected June 2027)",
"03/04/2023" (day-level, ambiguous when both numbers are <= 12 and differ).

Inside ``extended_dates()`` (extraction 1.2.0 and later) also: "15 March 2021", "March 15, 2021",
"Mar-2021", "Jan – Jun 2021", "2005-2008" without spaces, "03/21 – 06/23" (month/year when the second number cannot be a
month), "Q1 2021 – Q3 2022" (kept at year precision) and "Jan 2021 –" (a start without an end).

Nothing is guessed: a year stays a year, an ambiguous numeric date keeps both
readings, and a reversed range is kept and flagged rather than corrected.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.extraction import DatePrecision, DateRange, DateRangeStatus, PartialDate

COMPONENT: Final = "date_parser"
VERSION: Final = "1.0.0"

_MONTHS: Final = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4,
    "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11,
    "november": 11, "dec": 12, "december": 12,
}  # fmt: skip
_MON = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_YEAR = r"(?:19[5-9]\d|20[0-4]\d)"

# Single dates, most specific first. All patterns are linear.
_DATE_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("iso_day", re.compile(rf"\b(?P<y>{_YEAR})-(?P<m>0[1-9]|1[0-2])-(?P<d>0[1-9]|[12]\d|3[01])\b")),
    (
        "num_day",
        re.compile(rf"\b(?P<a>[0-3]?\d)[/.](?P<b>[01]?\d)[/.](?P<y>{_YEAR})\b"),
    ),
    (
        "month_year",
        re.compile(rf"\b(?P<mon>{_MON})\.?,?\s+(?:'(?P<yy>\d\d)\b|(?P<y>{_YEAR})\b)", re.I),
    ),
    ("iso_month", re.compile(rf"\b(?P<y>{_YEAR})[-/.](?P<m>0[1-9]|1[0-2])\b(?![-/.]\d)")),
    ("num_month", re.compile(rf"\b(?P<m>0?[1-9]|1[0-2])[/.\-](?P<y>{_YEAR})\b")),
    ("year", re.compile(rf"(?<![\w.,/\-]){_YEAR}(?![\w%]|[.,]\d)")),
)
_EXTENDED: ContextVar[bool] = ContextVar("extended_dates", default=False)
_DAY = r"(?:0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?"
_EXTENDED_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    (
        "day_month",
        re.compile(rf"\b(?P<d>{_DAY})\s+(?:of\s+)?(?P<mon>{_MON})\.?,?\s+(?P<y>{_YEAR})\b", re.I),
    ),
    (
        "day_month",
        re.compile(rf"\b(?P<mon>{_MON})\.?\s+(?P<d>{_DAY}),?\s+(?P<y>{_YEAR})\b", re.I),
    ),
    ("month_year", re.compile(rf"\b(?P<mon>{_MON})\.?[-/](?P<y>{_YEAR})\b", re.I)),
)
# "Jan – Jun 2021": both months belong to the year that follows.
_SHARED_YEAR_RE: Final = re.compile(
    rf"\b(?P<a>{_MON})\.?\s*(?:[-–—]|to)\s*(?={_MON}\.?,?\s+(?P<y>{_YEAR})\b)", re.I
)
# "03/21 – 06/23": a second number above 12 can only be a year.
_SHORT_RANGE_RE: Final = re.compile(
    r"(?<![\d/.-])(?P<m1>0?[1-9]|1[0-2])/(?P<y1>1[3-9]|[2-4]\d)\s*(?:[-–—]|to)\s*"
    r"(?:(?P<m2>0?[1-9]|1[0-2])/(?P<y2>1[3-9]|[2-4]\d)(?![\d/.])|(?P<now>present|current|now)\b)",
    re.I,
)
# "2005-2008" without spaces: the general patterns read only the first year.
_TIGHT_YEARS_RE: Final = re.compile(
    rf"(?<![\w.,/\-])(?P<y1>{_YEAR})[-–—](?P<y2>{_YEAR})(?![\w%/\-]|[.,]\d)"
)
_PART_OF_YEAR = r"(?:q[1-4]|spring|summer|autumn|fall|winter|early|mid|late)"
_PART_RANGE_SEP_RE: Final = re.compile(rf"^\s*(?:[-–—]|to)\s*{_PART_OF_YEAR}[ -]?\s*$", re.I)
_LEFT_OPEN_RE: Final = re.compile(r"^\s*[-–—]\s*(?:$|[|)\]])")
_PRESENT_RE: Final = re.compile(
    r"\b(?:present|current(?:ly)?|now|today|ongoing|to date|till date|date)\b", re.I
)
_RANGE_SEP_RE: Final = re.compile(r"^\s*(?:[-–—‐‑]{1,2}|to|until|till|through|thru)\s*$", re.I)
_SHORT_YEAR_RE: Final = re.compile(r"^\s*[-–—]\s*(\d\d)\b")
_CTX: Final = 40  # characters of context considered around a date
_SINCE_RE: Final = re.compile(r"\b(?:since|from)\s*$", re.I)
_EXPECTED_RE: Final = re.compile(
    r"\b(?:expected|exp\.|anticipated|expected graduation|expected completion|graduating)"
    r"\s*(?:in|on|by|:)?\s*$",
    re.I,
)
_EXPECTED_AFTER_RE: Final = re.compile(r"^\s*\(?\s*(?:expected|anticipated)\b", re.I)
_ONGOING_ONLY_RE: Final = re.compile(
    r"\b(?:ongoing|in progress|currently pursuing|pursuing)\b", re.I
)


@dataclass(frozen=True, slots=True)
class DateMatch:
    """A date expression found in a line. Offsets are absolute."""

    start: int
    end: int
    range: DateRange
    is_range: bool  # two ends (or start + present marker)


@dataclass(frozen=True, slots=True)
class _Single:
    start: int
    end: int
    date: PartialDate | None  # None = a "present" marker


@contextlib.contextmanager
def extended_dates(on: bool = True) -> Iterator[None]:
    """Read the additional date forms; every caller of ``find_dates`` inside is affected."""
    token = _EXTENDED.set(on)
    try:
        yield
    finally:
        _EXTENDED.reset(token)


def _single_dates(text: str) -> list[_Single]:
    occupied = bytearray(len(text) + 1)  # O(match length) overlap checks
    found: list[_Single] = []

    def free(a: int, b: int) -> bool:
        return not any(occupied[a:b])

    patterns = (*_EXTENDED_PATTERNS, *_DATE_PATTERNS) if _EXTENDED.get() else _DATE_PATTERNS
    for kind, pattern in patterns:
        for m in pattern.finditer(text):
            if not free(m.start(), m.end()):
                continue
            raw = m.group()
            date: PartialDate | None
            if kind == "day_month":
                date = PartialDate(
                    year=int(m["y"]), month=_MONTHS[m["mon"].lower()],
                    day=int(re.sub(r"\D", "", m["d"])), precision=DatePrecision.DAY,
                    original_text=raw,
                )  # fmt: skip
            elif kind == "iso_day":
                date = PartialDate(
                    year=int(m["y"]), month=int(m["m"]), day=int(m["d"]),
                    precision=DatePrecision.DAY, original_text=raw,
                )  # fmt: skip
            elif kind == "num_day":
                a, b, y = int(m["a"]), int(m["b"]), int(m["y"])
                readings = []
                if 1 <= a <= 31 and 1 <= b <= 12:
                    readings.append((a, b))  # day/month
                if 1 <= b <= 31 and 1 <= a <= 12 and a != b:
                    readings.append((b, a))  # month/day
                if not readings:
                    continue
                day, month = readings[0]
                ambiguous = len(readings) > 1
                date = PartialDate(
                    year=y,
                    month=month if not ambiguous else None,
                    precision=DatePrecision.YEAR if ambiguous else DatePrecision.DAY,
                    day=day if not ambiguous else None,
                    original_text=raw,
                    ambiguous=ambiguous,
                    alternatives=[f"{y:04d}-{mo:02d}-{d:02d}" for d, mo in readings]
                    if ambiguous
                    else [],
                )
            elif kind == "month_year":
                if m["y"]:
                    year = int(m["y"])
                else:
                    yy = int(m["yy"])
                    year = 2000 + yy if yy < 50 else 1900 + yy
                month = _MONTHS[m["mon"].lower().rstrip(".")]
                date = PartialDate(
                    year=year, month=month, precision=DatePrecision.MONTH, original_text=raw
                )
            elif kind in {"iso_month", "num_month"}:
                date = PartialDate(
                    year=int(m["y"]), month=int(m["m"]), precision=DatePrecision.MONTH,
                    original_text=raw,
                )  # fmt: skip
            else:
                date = PartialDate(year=int(raw), precision=DatePrecision.YEAR, original_text=raw)
            occupied[m.start() : m.end()] = b"\x01" * (m.end() - m.start())
            found.append(_Single(m.start(), m.end(), date))
    for m in _PRESENT_RE.finditer(text):
        if free(m.start(), m.end()):
            found.append(_Single(m.start(), m.end(), None))
    found.sort(key=lambda s: s.start)
    return found


def _status(
    start: PartialDate | None, end: PartialDate | None
) -> tuple[DateRangeStatus, list[str]]:
    notes: list[str] = []
    if start is not None and end is not None:
        s = (start.year, start.month or 0)
        e = (end.year, end.month or 13)
        if (start.precision is DatePrecision.YEAR or end.precision is DatePrecision.YEAR) and (
            start.year <= end.year
        ):
            return DateRangeStatus.VALID, notes
        if e < s:
            notes.append("end precedes start; kept as written")
            return DateRangeStatus.REVERSED, notes
    if (start and start.ambiguous) or (end and end.ambiguous):
        notes.append("numeric date with two possible readings")
        return DateRangeStatus.AMBIGUOUS, notes
    return DateRangeStatus.VALID, notes


def _short_ranges(line: str, offset: int) -> tuple[str, list[DateMatch]]:
    """ "03/21 – 06/23" and "Jan – Jun 2021"; the text they stand in is blanked."""
    out: list[DateMatch] = []

    def point(month: int, year: int, raw: str) -> PartialDate:
        return PartialDate(year=year, month=month, precision=DatePrecision.MONTH, original_text=raw)

    def short(m: re.Match[str]) -> str:
        start = point(int(m["m1"]), 2000 + int(m["y1"]), f"{m['m1']}/{m['y1']}")
        end = point(int(m["m2"]), 2000 + int(m["y2"]), f"{m['m2']}/{m['y2']}") if m["m2"] else None
        status, notes = _status(start, end)
        rng = DateRange(
            start=start, end=end, is_current=end is None, original_text=m.group(),
            status=status, notes=notes,
        )  # fmt: skip
        out.append(DateMatch(offset + m.start(), offset + m.end(), rng, True))
        return " " * len(m.group())

    def years(m: re.Match[str]) -> str:
        start, end = (
            PartialDate(year=int(m[k]), precision=DatePrecision.YEAR, original_text=m[k])
            for k in ("y1", "y2")
        )
        status, notes = _status(start, end)
        rng = DateRange(start=start, end=end, original_text=m.group(), status=status, notes=notes)
        out.append(DateMatch(offset + m.start(), offset + m.end(), rng, True))
        return " " * len(m.group())

    line = _TIGHT_YEARS_RE.sub(years, _SHORT_RANGE_RE.sub(short, line))
    for m in _SHARED_YEAR_RE.finditer(line):
        tail = _DATE_PATTERNS[2][1].match(line, m.end())
        first = _MONTHS[m["a"].lower()]
        if tail is None or first > _MONTHS[tail["mon"].lower()]:
            continue  # "Nov – Feb 2021": the first year is not stated
        year = int(m["y"])
        rng = DateRange(
            start=point(first, year, m["a"]),
            end=point(_MONTHS[tail["mon"].lower()], year, tail.group()),
            original_text=line[m.start() : tail.end()],
        )
        out.append(DateMatch(offset + m.start(), offset + tail.end(), rng, True))
        line = line[: m.start()] + " " * (tail.end() - m.start()) + line[tail.end() :]
    return line, out


def find_dates(line: str, offset: int = 0) -> list[DateMatch]:
    """Find date ranges and single dates in one line (absolute offsets)."""
    extended = _EXTENDED.get()
    out: list[DateMatch] = []
    if extended:
        line, out = _short_ranges(line, offset)
    found = _pair_dates(line, offset, extended)
    return sorted([*out, *found], key=lambda m: m.start) if out else found


def _pair_dates(line: str, offset: int, extended: bool) -> list[DateMatch]:
    singles = _single_dates(line)
    out: list[DateMatch] = []
    i = 0
    while i < len(singles):
        cur = singles[i]
        nxt = singles[i + 1] if i + 1 < len(singles) else None
        if (
            cur.date is not None
            and nxt is not None
            and (
                _RANGE_SEP_RE.match(line[cur.end : nxt.start])
                or (extended and _PART_RANGE_SEP_RE.match(line[cur.end : nxt.start]))
                # "June 2023 to date": the "to" belongs to the word for an ongoing period.
                or (
                    extended
                    and line[nxt.start : nxt.end].lower() == "to date"
                    and not line[cur.end : nxt.start].strip()
                )
            )
        ):
            start_d, end_d = cur.date, nxt.date
            text = line[cur.start : nxt.end]
            if end_d is None:
                rng = DateRange(start=start_d, is_current=True, original_text=text)
            else:
                status, notes = _status(start_d, end_d)
                rng = DateRange(
                    start=start_d, end=end_d, original_text=text, status=status, notes=notes
                )
            out.append(DateMatch(offset + cur.start, offset + nxt.end, rng, True))
            i += 2
            continue
        if cur.date is not None and cur.date.precision is DatePrecision.YEAR:
            short = _SHORT_YEAR_RE.match(line[cur.end : cur.end + _CTX])
            if short:
                year = cur.date.year // 100 * 100 + int(short.group(1))
                if year > cur.date.year:
                    end_text = short.group(1)
                    end_d = PartialDate(
                        year=year, precision=DatePrecision.YEAR, original_text=end_text
                    )
                    stop = cur.end + short.end()
                    out.append(
                        DateMatch(
                            offset + cur.start,
                            offset + stop,
                            DateRange(
                                start=cur.date, end=end_d, original_text=line[cur.start : stop]
                            ),
                            True,
                        )
                    )
                    i += 1
                    continue
        if cur.date is None:
            # A lone "present"/"ongoing" counts only when it is the whole value.
            word = line[cur.start : cur.end].lower()
            if word in {"ongoing", "present", "current"} and _ONGOING_ONLY_RE.search(word):
                rng = DateRange(is_current=True, original_text=line[cur.start : cur.end])
                out.append(DateMatch(offset + cur.start, offset + cur.end, rng, False))
            i += 1
            continue
        # Local context only: whole-line slices per date would be quadratic.
        ctx_start = max(0, cur.start - _CTX)
        before = line[ctx_start : cur.start]
        after = line[cur.end : cur.end + _CTX]
        m = _SINCE_RE.search(before)
        if m is not None:
            is_since = m.group().lower().startswith("since")
            start_at = ctx_start + m.start()
            rng = DateRange(
                start=cur.date,
                is_current=is_since,
                original_text=line[start_at : cur.end],
                status=DateRangeStatus.VALID if is_since else DateRangeStatus.OPEN_ENDED,
            )
            out.append(DateMatch(offset + start_at, offset + cur.end, rng, True))
        elif _EXPECTED_RE.search(before) or _EXPECTED_AFTER_RE.match(after):
            m_before = _EXPECTED_RE.search(before)
            start_at = ctx_start + m_before.start() if m_before else cur.start
            rng = DateRange(end=cur.date, is_expected=True, original_text=line[start_at : cur.end])
            out.append(DateMatch(offset + start_at, offset + cur.end, rng, False))
        elif extended and _LEFT_OPEN_RE.match(after):
            rng = DateRange(
                start=cur.date,
                original_text=line[cur.start : cur.end],
                status=DateRangeStatus.OPEN_ENDED,
                notes=["no end date is written after the dash"],
            )
            out.append(DateMatch(offset + cur.start, offset + cur.end, rng, True))
        else:
            rng = DateRange(
                end=cur.date,
                original_text=line[cur.start : cur.end],
                status=DateRangeStatus.AMBIGUOUS if cur.date.ambiguous else DateRangeStatus.VALID,
            )
            out.append(DateMatch(offset + cur.start, offset + cur.end, rng, False))
        i += 1
    return out
