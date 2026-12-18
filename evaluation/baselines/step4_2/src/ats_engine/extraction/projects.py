"""Project extraction from project sections.

A non-bullet header line opens a project. Its first field is the name, and a field
with a job-title noun or "Role:" is the role. Bullets and sentences are description
and responsibilities. Technologies are the skills found inside the project's own text
(filled in by the orchestrator). Links are recorded, never fetched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.cv import CVSection, CVSectionType, ProjectRecord, ProjectType
from ats_engine.domain.extraction import ExtractionStatus
from ats_engine.extraction.dates import find_dates
from ats_engine.extraction.segments import group_entries, split_fields, title_score
from ats_engine.extraction.text import Deadline, ExtractionText, Line

COMPONENT: Final = "project_extractor"
VERSION: Final = "1.0.0"

URL_RE: Final = re.compile(
    r"\b(?:https?://|www\.)[^\s<>\"'()]{1,200}|\b(?:github|gitlab|bitbucket)\.com/[^\s<>\"'()]{1,200}",
    re.I,
)
_ROLE_RE: Final = re.compile(r"\brole\s*:\s*(?P<r>[^|;,]{2,60})", re.I)
_TECH_LABEL_RE: Final = re.compile(
    r"^(?:technologies|tech(?:nology)? stack|stack|tools|built with|tech|environment)\s*:", re.I
)
_TYPE_BY_HEADING: Final = (
    ("academic", ProjectType.ACADEMIC), ("university", ProjectType.ACADEMIC),
    ("research", ProjectType.RESEARCH), ("personal", ProjectType.PERSONAL),
    ("side", ProjectType.PERSONAL), ("open source", ProjectType.OPEN_SOURCE),
    ("freelance", ProjectType.FREELANCE),
)  # fmt: skip
_TYPE_BY_TEXT: Final = (
    (re.compile(r"\b(?:final[- ]year project|coursework|module project|university project|dissertation|capstone|undergraduate project)\b", re.I), ProjectType.ACADEMIC),
    (re.compile(r"\bresearch project\b", re.I), ProjectType.RESEARCH),
    (re.compile(r"\bopen[- ]source\b", re.I), ProjectType.OPEN_SOURCE),
    (re.compile(r"\bfreelance\b|\bclient project\b", re.I), ProjectType.FREELANCE),
    (re.compile(r"\bpersonal project\b|\bside project\b|\bhobby project\b", re.I), ProjectType.PERSONAL),
)  # fmt: skip


@dataclass(slots=True)
class ProjectSpan:
    record: ProjectRecord
    start: int
    end: int


class ProjectExtractor:
    def __init__(self) -> None:
        self._counter = 0

    def extract(
        self, text: ExtractionText, sections: list[CVSection], deadline: Deadline | None = None
    ) -> list[ProjectSpan]:
        out: list[ProjectSpan] = []
        for section in (s for s in sections if s.section_type is CVSectionType.PROJECTS):
            if deadline is not None:
                deadline.check()
            heading = (section.heading or "").casefold()
            default_type = next(
                (t for k, t in _TYPE_BY_HEADING if k in heading), ProjectType.UNSPECIFIED
            )
            lines = [
                ln for ln in text.lines_between(section.char_start, section.char_end)
                if not (section.evidence and ln.start == section.char_start)
            ]  # fmt: skip
            for entry in group_entries(lines):
                out.append(self._record(text, section, entry.header, entry.body, default_type))
        return out

    def _record(
        self,
        text: ExtractionText,
        section: CVSection,
        header: list[Line],
        body: list[Line],
        default_type: ProjectType,
    ) -> ProjectSpan:
        self._counter += 1
        rid = f"proj-{self._counter:03d}"
        all_lines = [*header, *body]
        joined = " ".join(ln.content for ln in all_lines)
        dates = [m for ln in header for m in find_dates(ln.text, ln.start)]
        remove = [(m.start, m.end) for m in dates]
        name = role = None
        uncertainty: list[str] = []
        if header:
            segs = split_fields(header[0], remove)
            if segs:
                name = segs[0].text
                if _TECH_LABEL_RE.match(name):
                    name = None
            for seg in [s for ln in header for s in split_fields(ln, remove)][1:]:
                if title_score(seg.text) >= 3 and role is None:
                    role = seg.text
        role_m = _ROLE_RE.search(joined)
        if role_m:
            role = role_m.group("r").strip()
        if name is None:
            uncertainty.append("no project name line")
        description_lines = [ln.content for ln in body if not _TECH_LABEL_RE.match(ln.content)]
        ptype = next((t for p, t in _TYPE_BY_TEXT if p.search(joined)), default_type)
        links = [m.group().rstrip(".,;") for m in URL_RE.finditer(joined)]
        period = (next((m for m in dates if m.is_range), dates[0])).range if dates else None
        record = ProjectRecord(
            record_id=rid,
            name=name,
            project_type=ptype,
            description=description_lines[0] if description_lines else None,
            role=role,
            responsibilities=description_lines,
            period=period,
            links=links,
            evidence=[
                text.evidence(
                    all_lines[0].start, all_lines[-1].end, method="entry_rule", extractor=COMPONENT,
                    version=VERSION, rule_id="PRJ-001", section=section.section_type.value,
                    section_id=section.section_id,
                )
            ],
            status=ExtractionStatus.CLEAR if name else ExtractionStatus.PARTIAL,
            uncertainty=uncertainty,
        )  # fmt: skip
        return ProjectSpan(record, all_lines[0].start, all_lines[-1].end)
