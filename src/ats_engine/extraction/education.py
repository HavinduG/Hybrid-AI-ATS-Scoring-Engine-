"""Education extraction: qualifications, fields of study, institutions and status.

A line containing a qualification pattern opens a record. Following non-bullet lines
supply the institution and dates while the record lacks them. Qualification types are
recognised names only. Equivalence across education systems is never inferred, and an
ongoing degree is never reported as completed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Final

from ats_engine.domain.cv import (
    CompletionStatus,
    CVSection,
    CVSectionType,
    EducationRecord,
    QualificationType,
)
from ats_engine.domain.extraction import DateRange, ExtractionStatus
from ats_engine.extraction.cv_corrections import (
    degree_name_end,
    institution_in,
    subject_before,
    without_status,
)
from ats_engine.extraction.dates import find_dates
from ats_engine.extraction.segments import org_score, split_fields
from ats_engine.extraction.text import Deadline, ExtractionText, Line

COMPONENT: Final = "education_extractor"
VERSION: Final = "1.0.0"

Q = QualificationType
# (type, pattern). Case-sensitive patterns for short abbreviations (BA, MA, MS, BS).
_QUAL_PATTERNS: Final[tuple[tuple[QualificationType, re.Pattern[str]], ...]] = (
    (Q.DOCTORATE, re.compile(r"\b(?:Ph\.?\s?D\.?|DPhil|Doctor of [A-Z]\w+|Doctorate)(?!\w)", re.I)),
    (
        Q.POSTGRADUATE_DIPLOMA,
        re.compile(r"\b(?:Post[- ]?graduate Diploma|PG\s?Dip(?:loma)?|PGDip)\b", re.I),
    ),
    (
        Q.MASTER,
        re.compile(
            r"\b(?:M\.?Sc|M\.?Eng|MBA|M\.?Phil|M\.?Com|M\.?Ed|MPH|LLM|Master(?:'s|s)?(?: of| in|'s degree| degree)?)(?!\w)",
            re.I,
        ),
    ),
    # "MS Office", "MS Excel" are software, not a Master of Science.
    (
        Q.MASTER,
        re.compile(
            r"\b(?:MA|MS|M\.A\.|M\.S\.)(?=\s|,|$)(?!\s+(?:Office|Excel|Word|PowerPoint|Access|Outlook|Project|Teams|SQL|Dynamics|Visio)\b)"
        ),
    ),
    (
        Q.BACHELOR,
        re.compile(
            r"\b(?:B\.?Sc|B\.?Eng|B\.?Com|BBA|BBM|B\.?Ed|LLB|MBBS|B\.?Tech|BIT|Bachelor(?:'s|s)?(?: of| in|'s degree| degree)?)(?!\w)",
            re.I,
        ),
    ),
    (Q.BACHELOR, re.compile(r"\b(?:BA|BS|B\.A\.|B\.S\.)(?=\s|,|$)")),
    (
        Q.HIGHER_DIPLOMA,
        re.compile(r"\b(?:Higher National Diploma|HND|Higher Diploma|Advanced Diploma)\b", re.I),
    ),
    (Q.ASSOCIATE, re.compile(r"\bAssociate(?:'s)? (?:Degree|of (?:Arts|Science))\b", re.I)),
    (
        Q.VOCATIONAL,
        re.compile(
            r"\bNVQ\b|\bNational Vocational Qualification\b|\bCity (?:&|and) Guilds\b", re.I
        ),
    ),
    (Q.DIPLOMA, re.compile(r"\b(?:National Diploma|Diploma)\b", re.I)),
    (
        Q.SCHOOL,
        re.compile(
            r"\bG\.?\s?C\.?\s?E\.?\b|\b[AO]/L\b|\bA[- ]Levels?\b|\bGCSEs?\b|\bIGCSE\b|\bHigh School Diploma\b|\b(?:Advanced|Ordinary) Level\b",
            re.I,
        ),
    ),
    (
        Q.PROFESSIONAL,
        re.compile(
            r"\b(?:ACCA|CIMA|CA Sri Lanka|Chartered Accountant|CPA|CFA|ACA|CIPD Level \d|AAT|CIM)\b"
        ),
    ),
    (Q.CERTIFICATE, re.compile(r"\bCertificate (?:in|of)\b", re.I)),
)
_FIELD_AFTER_RE: Final = re.compile(
    r"\b(?:in|of)\s+(?P<f>[A-Z][\w&,'/ -]{2,80}?)(?=\s*(?:$|[|,(–—]|\s-\s|\s+at\s|\d))"
)
_HONS_RE: Final = re.compile(r"^\s*\((?:Hons|Honours|Honors)\)\s*", re.I)
_INSTITUTION_RE: Final = re.compile(
    r"\b(?:University|College|Institute|School|Academy|Polytechnic|Campus|Faculty|Conservatoire)\b",
    re.I,
)
_GRADE_RE: Final = re.compile(
    r"\b(?:C?GPA\s*[:\-]?\s*\d\.\d{1,2}(?:\s*/\s*\d(?:\.\d{1,2})?)?"
    r"|First Class(?: Honou?rs)?|Second Class (?:Upper|Lower)(?: Division)?|Upper Second(?: Class)?"
    r"|Lower Second(?: Class)?|Distinction|Merit|2:1|2:2"
    r"|\d A(?:'s| passes)|[ABCS](?:\s?,\s?[ABCS]){1,3} passes)\b",
    re.I,
)
_ONGOING_RE: Final = re.compile(
    r"\b(?:ongoing|in progress|currently (?:pursuing|reading|studying|enrolled)|reading for|pursuing|final[- ]year|undergraduate|year [1-4] student)\b",
    re.I,
)
_INCOMPLETE_RE: Final = re.compile(
    r"\b(?:incomplete|not completed|did not complete|discontinued|withdrew|withdrawn)\b", re.I
)
# Configuration 1.1.0: the course was given up. Years beside it say nothing about an award.
_LEFT_RE: Final = re.compile(
    r"\b(?:left (?:after|before|during|in|without)|dropped out|(?:did not|didn't|never) (?:finish|graduate|"
    r"complete)|not finished|unfinished|abandoned)\b",
    re.I,
)
_COMPLETED_RE: Final = re.compile(r"\b(?:graduated|completed|awarded|conferred)\b", re.I)


@dataclass(slots=True)
class EducationSpan:
    record: EducationRecord
    start: int
    end: int


def find_qualification(text: str) -> tuple[QualificationType, re.Match[str]] | None:
    best: tuple[QualificationType, re.Match[str]] | None = None
    for kind, pattern in _QUAL_PATTERNS:
        m = pattern.search(text)
        if m and (best is None or m.start() < best[1].start()):
            best = (kind, m)
    return best


def _field_of_study(segment: str, qual_match_end: int) -> str | None:
    rest = segment[qual_match_end:]
    rest = _HONS_RE.sub("", rest)
    m = _FIELD_AFTER_RE.search(" " + rest if not rest.startswith(" ") else rest)
    if m and m.start() < 4:
        value = m.group("f").strip(" ,-")
        return value or None
    # "BSc Computer Science": capitalised words directly after the abbreviation.
    m2 = re.match(
        r"\s*(?:\(Hons\)\s*)?([A-Z][A-Za-z&]*(?:\s+(?:and\s+|&\s+)?[A-Z][A-Za-z&]*){0,5})", rest
    )
    if m2:
        value = m2.group(1).strip()
        if value and not _INSTITUTION_RE.search(value) and value.lower() not in {"hons", "honours"}:
            return value
    return None


class EducationExtractor:
    def __init__(self, reference_date: date, corrected: bool = False) -> None:
        self.reference_date = reference_date
        self.corrected = corrected  # extraction configuration 1.1.0
        self._counter = 0

    def _status(self, line_text: str, period: DateRange | None) -> CompletionStatus:
        if _INCOMPLETE_RE.search(line_text) or (self.corrected and _LEFT_RE.search(line_text)):
            return CompletionStatus.INCOMPLETE
        if period is not None and period.is_expected:
            return CompletionStatus.EXPECTED
        if (period is not None and period.is_current) or _ONGOING_RE.search(line_text):
            return CompletionStatus.ONGOING
        if period is not None and period.end is not None:
            end = (period.end.year, period.end.month or 12)
            ref = (self.reference_date.year, self.reference_date.month)
            return CompletionStatus.EXPECTED if end > ref else CompletionStatus.COMPLETED
        if _COMPLETED_RE.search(line_text):
            return CompletionStatus.COMPLETED
        return CompletionStatus.UNKNOWN

    def extract(
        self, text: ExtractionText, sections: list[CVSection], deadline: Deadline | None = None
    ) -> list[EducationSpan]:
        out: list[EducationSpan] = []
        for section in (s for s in sections if s.section_type is CVSectionType.EDUCATION):
            if deadline is not None:
                deadline.check()
            lines = [
                ln for ln in text.lines_between(section.char_start, section.char_end)
                if not (section.evidence and ln.start == section.char_start)
            ]  # fmt: skip
            groups: list[list[Line]] = []
            for ln in lines:
                if find_qualification(ln.content) and not (
                    ln.has_bullet and groups and not _starts_record(ln)
                ):
                    groups.append([ln])
                elif groups:
                    groups[-1].append(ln)
            for group in groups:
                span = self._record(text, section, group)
                if span is not None:
                    out.append(span)
        return out

    def _record(
        self, text: ExtractionText, section: CVSection, group: list[Line]
    ) -> EducationSpan | None:
        self._counter += 1
        rid = f"edu-{self._counter:03d}"
        head = group[0]
        found = find_qualification(head.content)
        if found is None:
            return None
        qtype, qmatch = found
        dates = [
            m
            for ln in group
            if not ln.has_bullet or ln is head
            for m in find_dates(ln.text, ln.start)
        ]
        remove = [(m.start, m.end) for m in dates]
        segments = []
        for ln in group:
            if ln.has_bullet and ln is not head:
                continue
            segments += split_fields(ln, remove)
        qual_seg = next(
            (s for s in segments if s.start <= head.content_start + qmatch.start() < s.end + 1),
            None,
        )
        qualification = qual_seg.text if qual_seg else head.content
        field = None
        if qual_seg is not None:
            local_end = head.content_start + qmatch.end() - qual_seg.start
            local_end = max(local_end, 0)
            if self.corrected:
                local_end = degree_name_end(qual_seg.text, local_end)
            field = _field_of_study(qual_seg.text, local_end)
        institution = None
        subject_seg = None
        if self.corrected and qual_seg is not None:
            if field is None:
                # Subject first: "Computer Science BSc (Hons)", "Accounting and Finance, BA (Hons)"
                index = segments.index(qual_seg)
                earlier = segments[index - 1] if index else None
                if earlier is not None and (named := subject_before(earlier.text)):
                    field, subject_seg = named, earlier
                else:
                    lead = head.content_start + qmatch.start() - qual_seg.start
                    field = subject_before(qual_seg.text[: max(lead, 0)][-80:])
            institution = institution_in(qual_seg.text)
            if field and institution:  # "Nursing from Lakeside College"
                field = re.sub(
                    rf"\s+(?:at|from)\s+(?:the\s+)?{re.escape(institution)}.*", "", field
                )
        uncertainty: list[str] = []
        for seg in segments if institution is None else ():
            if seg is qual_seg or seg is subject_seg:
                continue
            if _INSTITUTION_RE.search(seg.text) or org_score(seg.text) >= 3:
                institution = seg.text
                break
        if institution is None:
            leftovers = [
                s for s in segments
                if s is not qual_seg and s is not subject_seg and not _GRADE_RE.search(s.text) and not _ONGOING_RE.search(s.text)
                and not _COMPLETED_RE.fullmatch(s.text.strip()) and len(s.text.split()) <= 8
            ]  # fmt: skip
            if leftovers:
                institution = leftovers[0].text
                uncertainty.append("institution identified by position only")
        if self.corrected and institution is not None:
            institution = without_status(institution)
        ranges = [m for m in dates if m.is_range or m.range.is_current]
        period = (ranges[0] if ranges else dates[0]).range if dates else None
        joined = " ".join(ln.content for ln in group)
        status_value = self._status(joined, period)
        grade_m = _GRADE_RE.search(joined)
        status = ExtractionStatus.CLEAR
        if institution is None or period is None:
            status = ExtractionStatus.PARTIAL
        if len(ranges) > 1:
            status = ExtractionStatus.AMBIGUOUS
            uncertainty.append("several periods in one entry")
        header_lines = [ln for ln in group if not ln.has_bullet or ln is head]
        evidence = [
            text.evidence(
                header_lines[0].start, header_lines[-1].end, method="entry_rule", extractor=COMPONENT,
                version=VERSION, rule_id="EDU-001", section=section.section_type.value,
                section_id=section.section_id,
            )
        ]  # fmt: skip
        record = EducationRecord(
            record_id=rid,
            qualification=qualification,
            qualification_type=qtype,
            field_of_study=field,
            institution=institution,
            period=period,
            completion_status=status_value,
            grade=grade_m.group() if grade_m else None,
            evidence=evidence,
            status=status,
            uncertainty=uncertainty,
        )
        return EducationSpan(record, group[0].start, group[-1].end)


def _starts_record(line: Line) -> bool:
    """A bulleted line opens a record only when it starts with the qualification."""
    found = find_qualification(line.content)
    return found is not None and found[1].start() <= 2
