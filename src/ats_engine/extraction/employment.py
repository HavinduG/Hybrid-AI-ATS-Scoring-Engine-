"""Employment history extraction (experience, internship and volunteering sections).

For each entry the header lines are split into fields. Dates are taken from the header
only. Title and employer come from cue words (job-title nouns, organisation suffixes);
when only position can decide, the record says so in ``uncertainty``. An entry with
several titles and dates that cannot be paired line by line is marked ``ambiguous``
rather than paired by proximity.

Headless CVs (no experience heading): unclassified regions are scanned for entries
whose header has a date range and a title or organisation cue (status ``partial``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Final

from ats_engine.domain.cv import CVSection, CVSectionType, EmploymentRecord, EmploymentType
from ats_engine.domain.extraction import DateRange, ExtractionStatus, SourceEvidence
from ats_engine.extraction.dates import DateMatch, find_dates
from ats_engine.extraction.durations import single_duration
from ats_engine.extraction.segments import (
    Entry,
    Segment,
    employment_type_of,
    group_entries,
    is_location,
    org_score,
    split_fields,
    title_score,
)
from ats_engine.extraction.text import Deadline, ExtractionText, Line

COMPONENT: Final = "employment_extractor"
VERSION: Final = "1.0.0"

_SECTION_DEFAULT_TYPE: Final = {
    CVSectionType.INTERNSHIPS: EmploymentType.INTERNSHIP,
    CVSectionType.VOLUNTEERING: EmploymentType.VOLUNTEER,
}
EMPLOYMENT_SECTIONS: Final = frozenset(
    {CVSectionType.EXPERIENCE, CVSectionType.INTERNSHIPS, CVSectionType.VOLUNTEERING}
)


@dataclass(slots=True)
class EmploymentSpan:
    """A record and the text range it covers (used to attach skills/achievements)."""

    record: EmploymentRecord
    start: int
    end: int
    body: list[Line] = field(default_factory=list)


def _period(header: list[Line]) -> tuple[DateMatch | None, list[DateMatch]]:
    found = [m for ln in header for m in find_dates(ln.text, ln.start)]
    ranges = [m for m in found if m.is_range or m.range.is_current]
    if ranges:
        return ranges[0], found
    return None, found


_BRACKETED_RE: Final = re.compile(r"(?<=\w)\s*\([^()]{1,40}\)$")
# Headless CVs only: dated lines naming a qualification or credential are not jobs.
_QUALIFICATION_HINT_RE: Final = re.compile(
    r"\b(?:BSc|BA|BBA|BEng|MSc|MBA|MA|PhD|HND|NVQ|GCE|Bachelor|Master|Diploma|Degree|Certificate|"
    r"Certification|Certified|University|College|Institute|School|Academy)\b"
)


class EmploymentExtractor:
    def __init__(self, reference_date: date, bracketed_types: bool = False) -> None:
        self.reference_date = reference_date
        self.bracketed_types = bracketed_types  # extraction 1.2.0: "Accountant (part-time), Firm"
        self._counter = 0

    def _new_id(self) -> str:
        self._counter += 1
        return f"emp-{self._counter:03d}"

    def _ev(
        self, text: ExtractionText, start: int, end: int, rule: str, section: CVSection
    ) -> SourceEvidence:
        return text.evidence(
            start, end, method="entry_rule", extractor=COMPONENT, version=VERSION, rule_id=rule,
            section=section.section_type.value, section_id=section.section_id,
        )  # fmt: skip

    def _entry_to_record(
        self,
        text: ExtractionText,
        entry: Entry,
        section: CVSection,
        inherited_employer: str | None,
        headless: bool,
    ) -> tuple[EmploymentRecord | None, str | None]:
        """Returns (record, employer to inherit for following entries)."""
        if not entry.header:
            return None, inherited_employer
        period_match, all_dates = _period(entry.header)
        remove = [(m.start, m.end) for m in all_dates]
        segments: list[Segment] = []
        for line in entry.header:
            segments += split_fields(line, remove)
        uncertainty: list[str] = []
        title: Segment | None = None
        employer: Segment | None = None
        location: Segment | None = None
        department: Segment | None = None
        unknown: list[Segment] = []
        emp_type: str | None = None
        for field_ in segments:
            seg, kind = field_, employment_type_of(field_.text)
            if self.bracketed_types and kind and (m := _BRACKETED_RE.search(seg.text)):
                emp_type = emp_type or kind
                seg = Segment(seg.text[: m.start()], seg.start, seg.start + m.start())
                kind = None
            lowered = seg.text.casefold()
            if kind and len(seg.text.split()) <= 3 and title_score(seg.text) < 3:
                emp_type = emp_type or kind
                continue
            if is_location(seg.text):
                location = location or seg
                continue
            if lowered.startswith(("department of", "dept. of", "dept of")) or lowered.endswith(
                (" department", " team", " division", " unit")
            ):
                department = department or seg
                continue
            t, o = title_score(seg.text), org_score(seg.text)
            if t > o and t >= 1 and title is None:
                title = seg
            elif o > t and o >= 1 and employer is None:
                employer = seg
            else:
                unknown.append(seg)
            if kind and emp_type is None:
                emp_type = kind
        for seg in unknown:
            if title is None and title_score(seg.text) >= 1:
                title = seg
            elif employer is None and org_score(seg.text) == 0 and title is not None:
                employer = seg
                uncertainty.append("employer identified by position only (no organisation cue)")
            elif title is None and employer is not None:
                title = seg
                uncertainty.append("job title identified by position only (no title cue)")
            elif employer is None:
                employer = seg
                uncertainty.append("employer identified by position only (no organisation cue)")
            else:
                uncertainty.append("unclassified header text kept in evidence only")
        # An organisation line with no title and no dates heads the following positions.
        if title is None and period_match is None and employer is not None and not entry.body:
            return None, employer.text
        employer_text = employer.text if employer else None
        if employer_text is None and inherited_employer is not None and title is not None:
            employer_text = inherited_employer
            uncertainty.append("employer taken from the preceding organisation line")
        if title is None and employer_text is None:
            return None, inherited_employer
        ranges = [m for m in all_dates if m.is_range or m.range.is_current]
        titles = sum(1 for s in segments if title_score(s.text) >= 3)
        status = ExtractionStatus.CLEAR
        if len(ranges) > 1 or titles > 1:
            status = ExtractionStatus.AMBIGUOUS
            uncertainty.append("several titles or periods in one header; pairing not certain")
        elif period_match is None or title is None or employer_text is None:
            status = ExtractionStatus.PARTIAL
            if period_match is None:
                uncertainty.append("no employment period found")
        if headless:
            status = ExtractionStatus.PARTIAL if status is ExtractionStatus.CLEAR else status
            uncertainty.append("found outside an experience section")
        emp = (
            EmploymentType(emp_type)
            if emp_type
            else _SECTION_DEFAULT_TYPE.get(section.section_type, EmploymentType.UNSPECIFIED)
        )
        period: DateRange | None = period_match.range if period_match else None
        record_id = self._new_id()
        evidence = [self._ev(text, entry.header[0].start, entry.header[-1].end, "EMP-001", section)]
        is_remote = None
        if location is not None and location.text.casefold() in {"remote", "work from home", "wfh"}:
            is_remote = True
        responsibilities = [ln.content for ln in entry.body if ln.content]
        record = EmploymentRecord(
            record_id=record_id,
            job_title=title.text if title else None,
            employer=employer_text,
            department=department.text if department else None,
            location=location.text if location else None,
            is_remote=is_remote,
            period=period,
            is_current=period.is_current if period else None,
            employment_type=emp,
            responsibilities=responsibilities,
            duration=single_duration(period, self.reference_date, "role_duration", record_id),
            section_id=section.section_id,
            evidence=evidence,
            status=status,
            uncertainty=uncertainty,
        )
        if employer is None:
            return record, inherited_employer
        # An employer written on a line of its own heads later positions without one
        # (promotions, several roles at one organisation).
        alone = [
            ln for ln in entry.header
            if ln.start <= employer.start < ln.end + 1
            and not any(s is not employer and ln.start <= s.start <= ln.end for s in segments)
            and not find_dates(ln.text)
        ]  # fmt: skip
        return record, employer.text if alone else None

    def extract(
        self,
        text: ExtractionText,
        sections: list[CVSection],
        deadline: Deadline | None = None,
    ) -> list[EmploymentSpan]:
        targets = [s for s in sections if s.section_type in EMPLOYMENT_SECTIONS]
        headless = not targets
        if headless:
            targets = [s for s in sections if s.section_type is CVSectionType.UNCLASSIFIED]
        out: list[EmploymentSpan] = []
        for section in targets:
            if deadline is not None:
                deadline.check()
            lines = [
                ln
                for ln in text.lines_between(section.char_start, section.char_end)
                if not (section.evidence and ln.start == section.char_start)
            ]
            inherited: str | None = None
            for entry in group_entries(lines, repeats=self.bracketed_types):
                if headless and (
                    not any(
                        m.is_range or m.range.is_current
                        for ln in entry.header
                        for m in find_dates(ln.text)
                    )
                    or any(_QUALIFICATION_HINT_RE.search(ln.text) for ln in entry.header)
                ):
                    continue  # without headings, a dated degree/course line is not a job
                record, inherited = self._entry_to_record(text, entry, section, inherited, headless)
                if record is not None:
                    out.append(EmploymentSpan(record, entry.start, entry.end, entry.body))
        return out
