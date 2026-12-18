"""Date and date-range extraction with explicit precision and ambiguity.

Supported forms: "January 2023", "Jan 2023", "Sept. 2021", "01/2023", "2023-01",
"2023", "2023–2025", "2019–21", "Jan 2023 – Dec 2025", "March 2024 – Present",
"2022 – Current", "Since 2021", "Ongoing", "Expected 2027", "(expected June 2027)",
"03/04/2023" (day-level, ambiguous when both numbers are <= 12 and differ).

Nothing is guessed: a year stays a year, an ambiguous numeric date keeps both
readings, and a reversed range is kept and flagged rather than corrected.
"""

from __future__ import annotations

import re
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


def _single_dates(text: str) -> list[_Single]:
    occupied = bytearray(len(text) + 1)  # O(match length) overlap checks
    found: list[_Single] = []

    def free(a: int, b: int) -> bool:
        return not any(occupied[a:b])

    for kind, pattern in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            if not free(m.start(), m.end()):
                continue
            raw = m.group()
            date: PartialDate | None
            if kind == "iso_day":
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


def find_dates(line: str, offset: int = 0) -> list[DateMatch]:
    """Find date ranges and single dates in one line (absolute offsets)."""
    singles = _single_dates(line)
    out: list[DateMatch] = []
    i = 0
    while i < len(singles):
        cur = singles[i]
        nxt = singles[i + 1] if i + 1 < len(singles) else None
        if (
            cur.date is not None
            and nxt is not None
            and _RANGE_SEP_RE.match(line[cur.end : nxt.start])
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
        else:
            rng = DateRange(
                end=cur.date,
                original_text=line[cur.start : cur.end],
                status=DateRangeStatus.AMBIGUOUS if cur.date.ambiguous else DateRangeStatus.VALID,
            )
            out.append(DateMatch(offset + cur.start, offset + cur.end, rng, False))
        i += 1
    return out
