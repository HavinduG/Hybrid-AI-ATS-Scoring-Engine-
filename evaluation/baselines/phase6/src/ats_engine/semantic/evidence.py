"""CV passages to search, and the merging of everything that was found for a requirement.

A unit is one line, bullet or paragraph of the CV, with its wrapped lines joined. It never spans
two blocks, so it never mixes two jobs. Contact details, personal data, interests and references
are left out. Text over the model limit is split between sentences or words, never cut off.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.cv import (
    CertificationRecord,
    CVExtractionResult,
    CVSectionType,
    EducationRecord,
    EmploymentRecord,
    ProjectRecord,
    SkillContext,
)
from ats_engine.domain.evidence import EvidenceOrigin, TextSpan
from ats_engine.domain.matching import MatchEvidence, MatchStatus, RequirementMatch
from ats_engine.domain.semantic import (
    EvidenceState,
    RetrievalSource,
    SemanticEvidenceCandidate,
)
from ats_engine.extraction.contact import EMAIL_RE
from ats_engine.extraction.sections import lookup_heading, section_for
from ats_engine.extraction.text import ExtractionText, Line
from ats_engine.semantic.segments import Offsets, Span, contains_negator, segment

State = EvidenceState
_LEFT_OUT: Final = frozenset(
    {CVSectionType.CONTACT, CVSectionType.INTERESTS, CVSectionType.REFERENCES}
)
# Labelled personal data must not influence anything, wherever it stands in the CV.
_PERSONAL_RE: Final = re.compile(
    r"\W*(?:(?:full )?name|(?:home |postal |permanent )?address|age|d\.?o\.?b\.?|date of birth|"
    r"place of birth|gender|sex|nationality|citizenship|race|ethnicity|religion|marital status|"
    r"civil status|family status|children|disability|passport(?: no\.?| number)?|"
    r"nic(?: no\.?| number)?|national id(?:entity)?(?: card)?(?: no\.?| number)?|photo|height|"
    r"weight|blood (?:group|type)|political (?:views?|affiliation)|sexual orientation|pronouns|"
    r"ethnic origin)(?:\s*[:\t]|\s+[-–]\s)",
    re.I,
)
# Unlabelled personal data with a form of its own. A line is only left out when the form is certain.
# shortcut: misses names, beliefs and family details in free sentences; needs real CVs first.
_PERSONAL_ANYWHERE_RE: Final = re.compile(
    r"(?<![\w/])(?:\+\d|\(?0\d)[\d ()\-.]{7,16}\d(?![\w/])"  # phone number
    r"|\b\d{9}[VvXx]\b|\b\d{3}-\d{2}-\d{4}\b"  # national identity numbers
    r"|\b[A-Z]{2} ?\d{2} ?\d{2} ?\d{2} ?[A-D]\b"
    r"|\b(?:[Pp]assport|PASSPORT)\W+(?:[Nn]o\W+|[Nn]umber\W+)?[A-Z]{0,2}\d{6,9}\b"
    r"|\b[Bb]orn (?:on|in)\b"
)
_PERSONAL_LINE_RE: Final = re.compile(
    r"\W*(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|(?:19|20)\d{10}"  # a lone date or identity number
    r"|\d{1,5}[a-z]?,? (?:[\w'’.]+ ){1,3}(?:street|st|road|rd|avenue|ave|lane|ln|drive|close|"
    r"crescent|terrace)\.?(?:,.*)?"
    r"|(?:i am |i'm |i’m |aged? )?\d{2} years old"
    r"|(?:i am |i'm |i’m )?(?:(?:happily )?married|single|divorced|widowed|unmarried)"
    r"(?: with (?:\w+ )?(?:child|children|kids))?"
    r"|(?:fe)?male|he/him|she/her|they/them|non-smoker|\w+ (?:citizen|national)|height \d.*"
    r"|(?:(?:practi[sc]ing|devout) )?(?:buddhist|christian|catholic|protestant|muslim|hindu|jewish|"
    r"sikh|atheist))\W*",
    re.I,
)
# A wrapped line goes on when it starts in lower case or the line before it cannot end there.
# shortcut: other wrapped lines that start with a capital stay apart, revisit with real PDF CVs.
_OPEN_END_RE: Final = re.compile(
    r"(?:[,&/(]|\b(?:and|or|nor|with|using|in|of|for|to|the|a|an|from|by|on|at|as|than))\s*\Z", re.I
)
_WEAK_CONTEXTS: Final = frozenset(
    c.value for c in (SkillContext.THIRD_PARTY, SkillContext.LEARNING, SkillContext.UNCERTAIN)
)
_STRONGEST_FIRST: Final = tuple(State)


@dataclass(frozen=True, slots=True)
class EvidenceUnit:
    id: str
    text: str
    start: int
    end: int
    page: int | None = None
    section: str | None = None
    record_id: str | None = None
    block_id: str | None = None
    cautions: tuple[str, ...] = ()


# ---------------------------------------------------------------------- units
def evidence_units(
    text: ExtractionText, cv: CVExtractionResult, offsets: Offsets, max_tokens: int, overlap: int
) -> list[EvidenceUnit]:
    groups = _groups(text, cv)
    spans = [(g[0].content_start, g[-1].content_start + len(g[-1].content)) for g in groups]
    p = cv.profile
    records: list[EmploymentRecord | ProjectRecord | EducationRecord | CertificationRecord]
    records = [*p.employment, *p.projects, *p.education, *p.certifications]
    starts = sorted((e.span.start, r.record_id) for r in records for e in r.evidence[:1] if e.span)
    out = []
    parts = segment(text.text, offsets, max_tokens, records=spans, overlap=overlap)
    for n, part in enumerate(parts, start=1):
        line = groups[part.record][0]
        section = section_for(p.sections, part.start)
        # The last record that starts before this unit, as long as the section is the same.
        own = [r for at, r in starts if at < part.end and section_for(p.sections, at) == section]
        cautions = []
        if contains_negator(part.text):
            cautions.append("the text contains a negation")
        if part.negated_by:
            cautions.append("the text before it contains a negation")
        if part.context != (part.start, part.end):
            cautions.append("part of a longer sentence")
        out.append(
            EvidenceUnit(
                id=f"cv-{n:04}",
                text=part.text,
                start=part.start,
                end=part.end,
                page=line.page_number,
                section=section.section_type.value if section else None,
                record_id=own[-1] if own else None,
                block_id=line.block_id,
                cautions=tuple(cautions),
            )
        )
    return out


def _is_personal(line: str) -> bool:
    return bool(
        _PERSONAL_RE.match(line)
        or _PERSONAL_LINE_RE.fullmatch(line)
        or _PERSONAL_ANYWHERE_RE.search(line)
        or EMAIL_RE.search(line)
    )


def _groups(text: ExtractionText, cv: CVExtractionResult) -> list[list[Line]]:
    """Lines that form one statement, without headings and personal data."""
    sections = cv.profile.sections
    headings = [e.span for s in sections for e in s.evidence if e.span]
    contact = [e.span for e in (cv.contact.evidence if cv.contact else []) if e.span]
    out: list[list[Line]] = []
    previous: Line | None = None
    for line in text.lines:
        section = section_for(sections, line.start)
        kind = section.section_type if section else CVSectionType.UNCLASSIFIED
        private = sum(max(0, min(s.end, line.end) - max(s.start, line.start)) for s in contact)
        if (
            not line.content
            or kind in _LEFT_OUT
            or lookup_heading(line.text) is not None
            or any(h.start < line.end and line.start < h.end for h in headings)
            or _is_personal(line.text)
            # A name or address block; a link inside a project description may stay.
            or (private and (kind is CVSectionType.UNCLASSIFIED or 2 * private > len(line.content)))
        ):
            previous = None
            continue
        goes_on = (
            previous is not None
            and previous.block_id == line.block_id
            and not line.has_bullet
            and not (line.block_id is None and line.blank_before)
            and (line.content[0].islower() or _OPEN_END_RE.search(previous.text) is not None)
        )
        if goes_on:
            out[-1].append(line)
        else:
            out.append([line])
        previous = line
    return out


def within_limits(
    units: Sequence[EvidenceUnit], max_units: int, max_chars: int
) -> list[EvidenceUnit]:
    """The first units, in CV order, that fit both limits."""
    out: list[EvidenceUnit] = []
    for u in units[:max_units]:
        max_chars -= len(u.text)
        if max_chars < 0:
            break
        out.append(u)
    return out


# ---------------------------------------------------------------------- merging
def representatives(units: Sequence[EvidenceUnit]) -> list[int]:
    """For every unit the first one with the same text: repeated text is searched once."""
    first: dict[str, int] = {}
    return [first.setdefault(" ".join(u.text.casefold().split()), i) for i, u in enumerate(units)]


def drop_overlapping(order: Iterable[int], units: Sequence[EvidenceUnit]) -> Iterable[int]:
    """Best first. Leaves out a unit that repeats part of one already given."""
    kept: list[Span] = []
    for i in order:
        u = units[i]
        if not any(u.start < b and a < u.end for a, b in kept):
            kept.append((u.start, u.end))
            yield i


@dataclass(frozen=True, slots=True)
class Hit:
    score: float
    rank: int


def merge(
    match: RequirementMatch,
    units: Sequence[EvidenceUnit],
    same: Sequence[int],
    semantic: Mapping[int, Hit],
    lexical: Mapping[int, Hit],
    similarity: Sequence[float] | None,
) -> list[SemanticEvidenceCandidate]:
    """One candidate per passage: what the rules found first, then the retrieved ones.

    Everything the deterministic engine quoted is kept, also when its similarity is low.
    """
    states: dict[int, list[EvidenceState]] = {}
    outside: dict[str, tuple[EvidenceUnit, EvidenceState]] = {}
    supports = State.RELATED if match.status is MatchStatus.RELATED else State.DETERMINISTIC_SUPPORT
    quoted = [(e, supports) for e in match.cv_evidence]
    quoted += [(e, _observed(e, match)) for e in match.observations]
    for e, state in quoted:
        if e.span is None:
            continue
        at = [i for i, u in enumerate(units) if u.start < e.span.end and e.span.start < u.end]
        for i in at:
            states.setdefault(same[i], []).append(state)
        if not at:  # a part of the CV that is not searched
            name = f"cv-x{e.span.start}"
            unit = EvidenceUnit(
                name, e.snippet, e.span.start, e.span.end, e.page_number, e.section, e.record_id
            )
            outside.setdefault(name, (unit, state))
    out = []
    for i in {**dict.fromkeys(states), **dict.fromkeys(semantic), **dict.fromkeys(lexical)}:
        s, x = semantic.get(i), lexical.get(i)
        found = [(RetrievalSource.DETERMINISTIC, states.get(i)), (RetrievalSource.LEXICAL, x)]
        found.append((RetrievalSource.SEMANTIC, s))
        retrieved = State.SEMANTIC_CANDIDATE if s else State.LEXICAL_CANDIDATE
        candidate = _candidate(
            units[i],
            min(states.get(i, [retrieved]), key=_STRONGEST_FIRST.index),
            [source for source, hit in found if hit],
        )
        again = [u for j, u in enumerate(units) if same[j] == i and j != i]
        out.append(
            candidate.model_copy(
                update={
                    "similarity": similarity[i] if similarity is not None else None,
                    "semantic_rank": s.rank if s else None,
                    "lexical_score": x.score if x else None,
                    "lexical_rank": x.rank if x else None,
                    "repeated_at": [TextSpan(start=u.start, end=u.end) for u in again],
                }
            )
        )
    return out + [
        _candidate(u, state, [RetrievalSource.DETERMINISTIC]) for u, state in outside.values()
    ]


def _observed(e: MatchEvidence, match: RequirementMatch) -> EvidenceState:
    """The state of a passage that the engine noted but did not accept as support."""
    if e.context == SkillContext.NEGATED.value or "MAT-SG-003" in match.rule_ids:
        return State.DETERMINISTIC_CONTRADICTION
    if e.context in _WEAK_CONTEXTS:
        return State.INSUFFICIENT_INFORMATION
    return State.UNCLASSIFIED


def _candidate(
    u: EvidenceUnit, state: EvidenceState, sources: list[RetrievalSource]
) -> SemanticEvidenceCandidate:
    return SemanticEvidenceCandidate(
        origin=EvidenceOrigin.CV,
        snippet=u.text,
        span=TextSpan(start=u.start, end=u.end),
        page_number=u.page,
        section=u.section,
        evidence_id=u.id,
        state=state,
        sources=sources,
        record_id=u.record_id,
        block_id=u.block_id,
        cautions=list(u.cautions),
    )
