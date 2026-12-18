"""Measurable achievement extraction.

A number is an achievement only inside a recognised metric construction: a before/after
change, a percentage or amount next to a change verb, a team size, or a count governed by
an action verb. Dates, phone numbers, versions ("Python 3.11", "ISO 27001"), grades and
years of experience are excluded. Figures are reported as written and never verified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.cv import AchievementRecord, CVSection, CVSectionType, MetricType
from ats_engine.extraction.dates import find_dates
from ats_engine.extraction.text import Deadline, ExtractionText, clauses

COMPONENT: Final = "achievement_extractor"
VERSION: Final = "1.0.0"

_SKIP_SECTIONS: Final = frozenset(
    {
        CVSectionType.CONTACT, CVSectionType.EDUCATION, CVSectionType.SKILLS,
        CVSectionType.SOFT_SKILLS, CVSectionType.CERTIFICATIONS, CVSectionType.LANGUAGES,
        CVSectionType.REFERENCES, CVSectionType.INTERESTS, CVSectionType.TRAINING,
        CVSectionType.PUBLICATIONS,
    }
)  # fmt: skip
# Anchored to the start of a digit run and bounded, so a long digit run is scanned once
# (no quadratic backtracking on adversarial input).
_NUM = r"(?<![\d.,])(?:\d{1,3}(?:,\d{3}){1,5}(?:\.\d{1,4})?|\d{1,12}(?:\.\d{1,4})?)(?![\d])"
_WORDNUM = r"two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|fifty|hundred"
_WORD_VALUES: Final = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30,
    "fifty": 50, "hundred": 100,
}  # fmt: skip
_CHANGE_VERBS = (
    r"increas\w*|reduc\w*|decreas\w*|improv\w*|cut|cutting|boost\w*|grew|grow\w*|rais\w*|"
    r"lower\w*|sav\w*|accelerat\w*|lift\w*|achiev\w*|exceed\w*|surpass\w*|shorten\w*|"
    r"minimi[sz]\w*|maximi[sz]\w*|enhanc\w*|expand\w*|doubl\w*|tripl\w*|drove|driv\w*|"
    r"generat\w*|deliver\w*|speed\w*|sped|halv\w*|uplift\w*|climb\w*|rose"
)
_ACTION_VERBS = (
    r"automat\w*|process\w*|handl\w*|train\w*|onboard\w*|deliver\w*|launch\w*|built|build\w*|"
    r"serv\w*|manag\w*|resolv\w*|recruit\w*|hir\w*|closed|clos\w*|generat\w*|complet\w*|"
    r"publish\w*|deploy\w*|migrat\w*|supervis\w*|led|lead\w*|mentor\w*|coordinat\w*|"
    r"organi[sz]\w*|creat\w*|develop\w*|design\w*|implement\w*|taught|teach\w*|treat\w*|"
    r"administer\w*|audit\w*|reconcil\w*|negotiat\w*|secur\w*|won|sold|answer\w*|"
    r"interview\w*|placed|plac\w*|schedul\w*|dispatch\w*|ship\w*|catered|cater\w*|"
    r"host\w*|prepar\w*|review\w*|wrote|writ\w*|analy[sz]\w*|support\w*|maintain\w*|ran|run\w*"
)
_PCT_RE: Final = re.compile(rf"(?P<v>{_NUM})\s?(?:%|per ?cent\b)", re.I)
_BEFORE_AFTER_RE: Final = re.compile(
    rf"\bfrom\s+(?P<a>{_NUM})\s?(?P<au>%|per ?cent|[a-z]{{1,10}})?\s+to\s+(?P<v>{_NUM})\s?(?P<u>%|per ?cent|[a-z]{{1,10}})?",
    re.I,
)
_CURRENCY_RE: Final = re.compile(
    rf"(?P<cur>\$|USD|LKR|Rs\.?|€|£|EUR|GBP|AUD|SGD)\s?(?P<v>{_NUM})\s?(?P<mag>[kKmMbB]n?\b|million\b|billion\b|thousand\b)?"
    rf"|(?P<v2>{_NUM})\s?(?P<mag2>million|billion|thousand|[mM]n)\s?(?P<cur2>LKR|USD|rupees|dollars|euros|pounds)?",
)
# Money is a reportable figure only with a change verb or a scope noun ("budget of").
_MONEY_SCOPE_RE: Final = re.compile(
    r"\b(?:budgets?|revenue|sales|savings|saved|portfolio|funding|raised|contracts?|deals?|worth|valued|turnover|spend|cost)\b",
    re.I,
)
_TEAM_RE: Final = re.compile(
    rf"\b(?:team|group|staff|department|crew|unit) of (?P<v>{_NUM}|{_WORDNUM})\b"
    rf"|\b(?P<v2>{_NUM}|{_WORDNUM})[- ](?:member|person|people|strong)\b",
    re.I,
)
_COUNT_RE: Final = re.compile(
    rf"\b(?P<verb>{_ACTION_VERBS})\b(?:\s+(?:over|more than|approximately|around|about|nearly|up to|an average of|a portfolio of|a caseload of|a total of))?\s+(?P<v>{_NUM}|{_WORDNUM})\+?\s+(?P<u>[a-zA-Z][\w-]*(?:\s[a-zA-Z][\w-]*)?)",
    re.I,
)
_CHANGE_RE: Final = re.compile(rf"\b(?:{_CHANGE_VERBS})\b", re.I)
_EXCLUDE_UNIT_RE: Final = re.compile(r"^(?:years?|yrs?|months?|year-old|a\.m|p\.m|am|pm)\b", re.I)
_VERSION_CTX_RE: Final = re.compile(
    r"(?:\b(?:version|v|iso|level|grade|python|java|windows|ios|android|nvq|gpa|cgpa|ielts|php|html|css)\s?)$",
    re.I,
)


@dataclass(slots=True)
class _Hit:
    start: int  # absolute span of the number
    end: int
    value: float
    value_text: str
    unit: str | None
    metric: MetricType


def _num(value: str) -> float:
    low = value.lower()
    if low in _WORD_VALUES:
        return float(_WORD_VALUES[low])
    return float(value.replace(",", ""))


class AchievementExtractor:
    def __init__(self) -> None:
        self._counter = 0

    def _hits(self, clause: str, base: int) -> list[_Hit]:
        hits: list[_Hit] = []
        date_spans = [(m.start - base, m.end - base) for m in find_dates(clause, base)]

        def blocked(a: int, b: int) -> bool:
            if any(not (b <= s or a >= e) for s, e in date_spans):
                return True
            if any(not (b <= h.start - base or a >= h.end - base) for h in hits):
                return True
            return bool(_VERSION_CTX_RE.search(clause[:a]))

        has_change = bool(_CHANGE_RE.search(clause))
        for m in _BEFORE_AFTER_RE.finditer(clause):
            if blocked(m.start("v"), m.end("v")):
                continue
            unit = m.group("u") or m.group("au")
            hits.append(
                _Hit(
                    base + m.start(),
                    base + m.end(),
                    _num(m.group("v")),
                    m.group(),
                    unit,
                    MetricType.BEFORE_AFTER,
                )
            )
        for m in _PCT_RE.finditer(clause):
            if not has_change or blocked(m.start(), m.end()):
                continue
            hits.append(
                _Hit(
                    base + m.start(),
                    base + m.end(),
                    _num(m.group("v")),
                    m.group(),
                    "%",
                    MetricType.PERCENTAGE_CHANGE,
                )
            )
        for m in _CURRENCY_RE.finditer(clause):
            v = m.group("v") or m.group("v2")
            scoped = has_change or _COUNT_RE.search(clause) or _MONEY_SCOPE_RE.search(clause)
            if not scoped or blocked(m.start(), m.end()):
                continue
            unit = " ".join(
                x
                for x in (m.group("cur") or m.group("cur2"), m.group("mag") or m.group("mag2"))
                if x
            )
            hits.append(
                _Hit(
                    base + m.start(),
                    base + m.end(),
                    _num(v),
                    m.group().strip(),
                    unit or None,
                    MetricType.CURRENCY,
                )
            )
        for m in _TEAM_RE.finditer(clause):
            v = m.group("v") or m.group("v2")
            if blocked(m.start(), m.end()):
                continue
            hits.append(
                _Hit(base + m.start(), base + m.end(), _num(v), v, "people", MetricType.TEAM_SIZE)
            )
        for m in _COUNT_RE.finditer(clause):
            unit = m.group("u")
            if _EXCLUDE_UNIT_RE.match(unit) or blocked(m.start("v"), m.end("v")):
                continue
            if unit.split()[0].lower() in {"to", "of", "and", "in", "for", "per", "%", "percent"}:
                continue
            hits.append(
                _Hit(
                    base + m.start("v"),
                    base + m.end("v"),
                    _num(m.group("v")),
                    m.group("v"),
                    unit,
                    MetricType.COUNT,
                )
            )
        return hits

    def extract(
        self,
        text: ExtractionText,
        sections: list[CVSection],
        parent_of: dict[tuple[int, int], str],
        deadline: Deadline | None = None,
    ) -> list[AchievementRecord]:
        out: list[AchievementRecord] = []
        for section in sections:
            if section.section_type in _SKIP_SECTIONS:
                continue
            if deadline is not None:
                deadline.check()
            for line in text.lines_between(section.char_start, section.char_end):
                content = line.text[line.bullet_offset :]
                for a, b in clauses(content, line.start + line.bullet_offset):
                    clause_text = text.text[a:b]
                    for hit in self._hits(clause_text, a):
                        self._counter += 1
                        parent = next(
                            (rid for (s, e), rid in parent_of.items() if s <= a < e + 1), None
                        )
                        out.append(
                            AchievementRecord(
                                record_id=f"ach-{self._counter:03d}",
                                text=clause_text.strip(),
                                value=hit.value,
                                value_text=hit.value_text,
                                unit=hit.unit,
                                metric_type=hit.metric,
                                parent_record_id=parent,
                                evidence=text.evidence(
                                    a, b, method="metric_pattern", extractor=COMPONENT,
                                    version=VERSION, rule_id=f"ACH-{hit.metric.value}",
                                    section=section.section_type.value, section_id=section.section_id,
                                ),
                            )
                        )  # fmt: skip
        return out
