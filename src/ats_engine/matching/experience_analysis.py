"""Experience calculation: dated periods by type, and dates stated for one skill (policy 1.4.0).

Everything is an interval of calendar months with a lower and an upper bound. The lower bound is
what the CV documents for certain; the upper bound is what its dates still allow. Overlapping
periods are merged before they are added up, so no month is counted twice. No hours or full-time
equivalents are derived.

A job shows that a skill was used, not for how long. Only these document the length of use:

* ``dated_statement`` a period stated for the skill ("since March 2022", "started using X in 2023");
* ``dated_project`` a project with dates that uses the skill;
* ``continuous_role`` a job whose text says that the use lasted ("throughout", "day-to-day"), or
  whose title names the skill and whose duties describe it.

A job that only names the skill is ``employment_associated``: it raises the upper bound alone.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise
from typing import Final

from ats_engine.domain.cv import (
    CandidateProfile,
    CVSectionType,
    EmploymentRecord,
    EmploymentType,
    ProjectType,
    SkillContext,
    SkillEntity,
    SkillOccurrence,
)
from ats_engine.domain.evidence import EvidenceOrigin, TextSpan
from ats_engine.domain.extraction import (
    DatePrecision,
    DateRange,
    DateRangeStatus,
    PartialDate,
    SourceEvidence,
)
from ats_engine.domain.matching import (
    EvidenceReading,
    ExperienceInterval,
    ExperienceTotal,
    MatchEvidence,
)
from ats_engine.extraction.dates import DateMatch, extended_dates, find_dates
from ats_engine.extraction.durations import Interval, period_intervals, union_months
from ats_engine.extraction.text import NUMBER, in_years
from ats_engine.matching.base import contains_phrase, words
from ats_engine.matching.interpretation import read_evidence

E, P = EmploymentType, ProjectType
PAID: Final = frozenset(
    {"employment", "part_time", "contract", "freelance"}
)  # what "professional experience" means here
STUDY: Final = frozenset({"academic_project", "volunteer"})  # possible, never documented, use
PROJECTS: Final = frozenset({"academic_project", "personal_project", "project"})
_JOB_KIND: Final = {
    E.PART_TIME: "part_time",
    E.CONTRACT: "contract",
    E.FREELANCE: "freelance",
    E.SELF_EMPLOYED: "freelance",
    E.INTERNSHIP: "internship",
    E.VOLUNTEER: "volunteer",
}  # everything else is "employment"
_PROJECT_KIND: Final = {
    P.ACADEMIC: "academic_project",
    P.RESEARCH: "academic_project",
    P.PERSONAL: "personal_project",
    P.OPEN_SOURCE: "personal_project",
    P.FREELANCE: "freelance",
}  # everything else is "project"
_OWN: Final = frozenset(
    {EvidenceReading.OWN_PRACTICE, EvidenceReading.OWN_STATEMENT, EvidenceReading.LISTED}
)
_USE: Final = frozenset({SkillContext.WORK_EXPERIENCE, SkillContext.PROJECT})
_CLAIM: Final = frozenset(
    {
        SkillContext.SKILL_LIST,
        SkillContext.SUMMARY_CLAIM,
        SkillContext.SELF_REPORTED_CLAIM,
        SkillContext.OTHER,
    }
)


@dataclass(slots=True)
class Span:
    """One period with its bounds; ``counts`` is False when it only raises the upper bound."""

    source: str
    kind: str
    low: Interval
    high: Interval
    record_id: str | None = None
    title: str | None = None
    evidence: MatchEvidence | None = None
    counts: bool = True


@dataclass(slots=True)
class Work:
    """The dated and undated records of a CV."""

    spans: list[Span] = field(default_factory=list)
    undated: dict[str, str] = field(default_factory=dict)  # record id -> reason
    excluded: dict[str, str] = field(default_factory=dict)  # can never count


def _iso(index: int) -> str:
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def bounds(spans: Iterable[Span]) -> tuple[int, int]:
    """(documented, possible) months covered by the periods, overlaps counted once."""
    items = list(spans)
    low = union_months(s.low for s in items if s.counts)
    return low, max(low, union_months(s.high for s in items))


def overlap_months(spans: Sequence[Span]) -> int:
    """Months a simple sum would count more than once (possible bounds)."""
    return sum(union_months([s.high]) for s in spans) - union_months(s.high for s in spans)


def interval(span: Span) -> ExperienceInterval:
    low, high = union_months([span.low]), union_months([span.high])
    return ExperienceInterval(
        source=span.source,
        experience_type=span.kind,
        record_id=span.record_id,
        title=span.title,
        start_earliest=_iso(span.high[0]),
        start_latest=_iso(max(span.high[0], span.low[0])),
        end_earliest=_iso(min(span.high[1], span.low[1])),
        end_latest=_iso(span.high[1]),
        months_min=low if span.counts else 0,
        months_max=max(low, high),
        evidence=span.evidence,
    )


def _source_evidence(items: list[SourceEvidence], record_id: str) -> MatchEvidence | None:
    if not items:
        return None
    e = items[0]
    return MatchEvidence(
        origin=e.origin, snippet=e.snippet, span=e.span, page_number=e.page_number,
        section=e.section, record_id=record_id, rule_id=e.rule_id, component="experience-matcher",
    )  # fmt: skip


def why_undated(period: DateRange | None, reference: date) -> tuple[str, bool]:
    """(reason, never counts) for a period without a usable length."""
    if period is None:
        return "no dates", False
    if period.status is DateRangeStatus.REVERSED:
        return "the end is before the start", False
    if period.start is None:
        return "no start date", False
    first = period.start.year * 12 + (period.start.month or 1) - 1
    if first > reference.year * 12 + reference.month - 1:
        return "starts after the reference date", True
    return "no end date", False


def documented_work(profile: CandidateProfile, reference: date) -> Work:
    """Every job and project once, with its type. A repeated entry is excluded."""
    out = Work()
    seen: dict[tuple[object, ...], str] = {}
    rows: list[tuple[str, str | None, str | None, DateRange | None, str, list[SourceEvidence]]] = [
        *((r.record_id, r.job_title, r.employer, r.period,
           _JOB_KIND.get(r.employment_type, "employment"), r.evidence) for r in profile.employment),
        *((p.record_id, p.name, None, p.period,
           _PROJECT_KIND.get(p.project_type, "project"), p.evidence) for p in profile.projects),
    ]  # fmt: skip
    for rid, title, place, period, kind, evidence in rows:
        found = period_intervals(period, reference) if period is not None else None
        if found is None or period is None:
            reason, never = why_undated(period, reference)
            (out.excluded if never else out.undated)[rid] = reason
            continue
        key = (*words(title or ""), "|", *words(place or ""), found)
        if (title or place) and key in seen:
            out.excluded[rid] = f"repeats {seen[key]}"
            continue
        seen[key] = rid
        project = rid.startswith("proj")
        out.spans.append(
            Span(
                "dated_project" if project else "dated_role", kind, found[0], found[2], rid, title,
                _source_evidence(evidence, rid),
            )
        )  # fmt: skip
    return out


def experience_totals(profile: CandidateProfile, reference: date) -> list[ExperienceTotal]:
    """Calendar time per type of experience. The types are never added to each other."""
    work = documented_work(profile, reference)
    jobs = {r.record_id: _JOB_KIND.get(r.employment_type, "employment") for r in profile.employment}
    kinds = jobs | {
        p.record_id: _PROJECT_KIND.get(p.project_type, "project") for p in profile.projects
    }
    groups: tuple[tuple[str, frozenset[str], bool], ...] = (
        ("total_documented_work", PAID | {"internship"}, True),
        ("professional", PAID, True),
        ("internship", frozenset({"internship"}), False),
        ("freelance", frozenset({"freelance"}), False),
        ("volunteer", frozenset({"volunteer"}), False),
        ("academic_project", frozenset({"academic_project"}), False),
        ("personal_project", frozenset({"personal_project"}), False),
        ("project_of_unstated_type", frozenset({"project"}), False),
    )
    out = []
    for name, wanted, jobs_only in groups:
        ids = {i for i, k in kinds.items() if k in wanted and (i in jobs or not jobs_only)}
        spans = [s for s in work.spans if s.record_id in ids]
        if not ids:
            continue
        low, high = bounds(spans)
        out.append(
            ExperienceTotal(
                experience_type=name,
                months_min=low,
                months_max=high,
                overlap_months=overlap_months(spans),
                intervals=[interval(s) for s in spans],
                undated_records={i: r for i, r in work.undated.items() if i in ids},
                excluded_records={i: r for i, r in work.excluded.items() if i in ids},
            )
        )
    return out


# ------------------------------------------------------------------------ dates stated for a skill
_MONTH_DOT_RE: Final = re.compile(r"\b(?:jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)$", re.I)
# A new activity between the skill and the date: the date is not about the skill.
_IRREGULAR = r"built|wrote|led|ran|began|took|made|taught|won|grew|drove|set|kept|held|oversaw"
_BOUNDARY_RE: Final = re.compile(
    rf"[;:]|\b(?:then|but|while|whereas|before|after|later|respectively)\b"
    rf"|(?:\band|,)\s+(?:\w+ly\s+)?(?:\w{{2,}}ed|using|{_IRREGULAR})\b",
    re.I,
)
_LIST_GAP_RE: Final = re.compile(r"[,;/&|]|\band\b", re.I)
_PREP_RE: Final = re.compile(r"\b(?:in|from|since|during|as of)\s*$", re.I)
_UNTIL_RE: Final = re.compile(r"\b(?:until|till|up to)\s*$", re.I)
_START_RE: Final = re.compile(
    r"\b(?:start(?:ed)?|began|begun|adopted|introduced|picked up|took up|first (?:used|tried))"
    r"(?:\s+[\w-]+){0,5}\s*$"
    r"|\b(?:switched|moved|migrated)\b[^;,.]{0,60}\bto\s+(?:[\w-]+\s+){0,2}$",
    re.I,
)
_START_AFTER_RE: Final = re.compile(r"\b(?:introduced|adopted|started)\s+(?:in|from)\s*$", re.I)
_STOP_RE: Final = re.compile(
    r"\b(?:until|till|retired|replaced|stopped|dropped|ended|phased out|moved (?:away|off))\b", re.I
)
_LASTING_RE: Final = re.compile(
    r"\bthroughout\b(?!\s+(?:the\s+)?(?:compan|organi[sz]|business|region|countr|team|department|"
    r"district|group|site|estate|hospital|school))"
    r"|\b(?:every day|day[- ]to[- ]day|on a daily basis|used daily|continuously)\b"
    r"|\b(?:for|during) the (?:whole|entire|full) (?:period|time|role|job|employment)\b",
    re.I,
)
_REACH: Final = 400
_JOIN_RE: Final = re.compile(r"^\s*(?:,|;|&|and|,\s*and)\s*$", re.I)
_OPENING_RE: Final = re.compile(r"^\W*(?:in|from|during|between)?\s*$", re.I)
_BETWEEN_RE: Final = re.compile(r"\bbetween\s+(?=\S)", re.I)


def _sentence(text: str, start: int, end: int) -> tuple[str, int]:
    """The sentence around ``text[start:end]``, over a wrapped line, and the offset in it."""
    # shortcut: at most 400 characters each side, so a huge line stays linear in its mentions.
    first = 0 if start <= _REACH else text.rfind(" ", 0, start - _REACH) + 1
    if end + _REACH < len(text):
        stop = text.find(" ", end + _REACH)
        text = text[: stop if 0 <= stop < end + 2 * _REACH else end + _REACH]
    text, start, end = text[first:], start - first, end - first
    a = text.rfind("\n", 0, start) + 1
    b = text.find("\n", end)
    b = len(text) if b < 0 else b
    if b < len(text) and not re.search(r"[.!?;:]\s*$", text[a:b]):
        stop = text.find("\n", b + 1)
        following = text[b + 1 : stop if stop >= 0 else len(text)]
        if re.match(r"[a-z0-9]", following):  # a wrapped line goes on in lower case or with a year
            b += 1 + len(following)
    ends = [
        a + m.start() + 1
        for m in re.finditer(r"[.!?](?=\s)", text[a:b])
        if not _MONTH_DOT_RE.search(text[a : a + m.start()])
    ]
    low = max((i for i in ends if i <= start), default=a)
    high = min((i for i in ends if i >= end), default=b)
    return text[low:high].replace("\n", " "), start - low


def _starts_here(sentence: str, pos: int, gap: str) -> bool:
    head = sentence[:pos]
    cut = max((m.end() for m in _BOUNDARY_RE.finditer(head)), default=0)
    # The boundary itself may hold the verb: ", and started using".
    lead = head[max(0, cut - 12) :]
    return bool(_START_RE.search(lead) or _START_AFTER_RE.search(gap))


def stated_periods(sentence: str, pos: int, end: int, *, listed: bool = False) -> list[DateRange]:
    """The periods the sentence gives for the thing named at ``sentence[pos:end]``."""
    # "between 2019 and 2021" is read as a range.
    text = sentence
    for m in _BETWEEN_RE.finditer(sentence):
        rest = re.sub(r"\band\b", " to", sentence[m.end() : m.end() + 40], count=1)
        text = text[: m.end()] + rest + text[m.end() + 40 :]
    with extended_dates():
        found = find_dates(text)
    after = [d for d in found if d.start >= end]
    if after:
        d = after[0]
        gap = re.sub(r"^\s*[:|]", "", text[end : d.start])  # "Rust: 2021 to present"
        bracket = gap.rstrip().endswith(("(", "["))
        if _BOUNDARY_RE.search(gap) or ((bracket or listed) and _LIST_GAP_RE.search(gap)):
            return []
        first = _read(d, text, pos, gap, after[1:])
        out = [first] if first is not None else []
        for a, b in pairwise(after):  # "Java 2015-2018, 2020-2022"
            if not (a.is_range and b.is_range and _JOIN_RE.match(text[a.end : b.start])):
                break
            out.append(b.range)
        return out
    before = [d for d in found if d.end <= pos]
    if len(before) == 1 and _OPENING_RE.match(text[: before[0].start]):
        d = before[0]
        if d.is_range and not _BOUNDARY_RE.search(re.sub(r"^\s*:", "", text[d.end : pos])):
            return [d.range]
    return []


def _read(d: DateMatch, text: str, pos: int, gap: str, later: list[DateMatch]) -> DateRange | None:
    r = d.range
    if d.is_range and r.start is not None and (r.end is not None or r.is_current):
        return r
    point = r.start or r.end
    if point is None:
        return None
    if _UNTIL_RE.search(gap):
        return DateRange(end=point, original_text=r.original_text)
    # "from 2021" is open-ended; "in 2021" is a start only after a word that says so.
    if d.is_range or (_PREP_RE.search(gap) and _starts_here(text, pos, gap)):
        stop = next(
            (x for x in later if _STOP_RE.search(text[d.end : x.start]) and not x.is_range), None
        )
        return DateRange(
            start=point,
            end=(stop.range.end if stop else None),
            original_text=r.original_text,
            status=DateRangeStatus.VALID if stop else DateRangeStatus.OPEN_ENDED,
        )
    return None


@dataclass(slots=True)
class SkillUse:
    """What the CV says about when a skill was used."""

    spans: list[Span] = field(default_factory=list)
    undated: bool = False  # used somewhere without any dates
    other_kinds: dict[str, str] = field(default_factory=dict)  # record id -> why it does not count
    first_use: int | None = None  # earliest month a stated first use allows
    kind: str = "listed_only"

    @property
    def dated(self) -> list[Span]:
        return [s for s in self.spans if s.counts]


_KIND_ORDER: Final = (
    "dated_statement", "dated_project", "continuous_role", "employment_associated",
)  # fmt: skip


def skill_use(  # noqa: PLR0912, PLR0915, PLR0917 - one branch per kind of statement
    skill: SkillEntity,
    profile: CandidateProfile,
    work: Work,
    reference: date,
    text: str | None,
    wanted: frozenset[str] | None,
) -> SkillUse:
    """Dated use of ``skill``. ``wanted`` limits the types of experience that may count."""
    out = SkillUse()
    records = {s.record_id: s for s in work.spans if s.record_id}
    jobs = {r.record_id: r for r in profile.employment}
    evidence = {r.record_id: r.evidence for r in profile.employment}
    evidence |= {p.record_id: p.evidence for p in profile.projects}
    now = reference.year * 12 + reference.month - 1
    stated: dict[str | None, list[Span]] = {}
    lasting: set[str] = set()
    used: dict[str, SkillOccurrence] = {}
    # "Python Developer" with described duties: the title says what the job was about.
    names = {tuple(words(o.surface_form)) for o in skill.occurrences}
    titled = {
        rid for rid, job in jobs.items()
        if any(contains_phrase(words(job.job_title or ""), list(n)) for n in names)
    }  # fmt: skip

    for o in skill.occurrences:
        span = o.evidence.span
        if o.context not in _USE | _CLAIM:
            continue
        rid = o.record_id if o.context in _USE else None
        if rid is not None and jobs.get(rid) is not None and _in_title(o, jobs[rid]):
            continue
        if text is not None and span is not None:
            reading, _ = read_evidence(text, span.start, span.end, o.context.value)
            if reading not in _OWN:
                continue
            sentence, pos = _sentence(text, span.start, span.end)
            size = span.end - span.start
            periods = stated_periods(
                sentence, pos, pos + size, listed=o.context is SkillContext.SKILL_LIST
            )
            for period in periods:
                s = _statement(period, records.get(rid or ""), rid, now, sentence, o)
                if s is not None:
                    stated.setdefault(rid, []).append(s)
                    if period.start is not None and (period.is_current or period.end is None):
                        out.first_use = min(s.high[0], out.first_use or s.high[0])
            if not periods and rid is not None:
                m = _LASTING_RE.search(sentence)
                if m and not _BOUNDARY_RE.search(
                    sentence[pos + size : m.start()] if m.start() > pos else sentence[m.end() : pos]
                ):
                    lasting.add(rid)
        if rid is not None:
            used.setdefault(rid, o)

    for rid in used:
        base = records.get(rid)
        if rid in stated:
            continue
        if rid in work.excluded:
            out.other_kinds[rid] = work.excluded[rid]
            continue
        if base is None:
            out.undated = True
            continue
        source = base.source
        if rid in jobs:
            source = "continuous_role" if rid in lasting | titled else "employment_associated"
        out.spans.append(
            Span(source, base.kind, base.low, base.high, rid, base.title,
                 _source_evidence(evidence[rid], rid), source != "employment_associated")
        )  # fmt: skip
    out.spans += [s for group in stated.values() for s in group]
    for s in out.spans:
        if wanted is not None and s.kind not in wanted:
            s.counts = False
            out.other_kinds[s.record_id or "statement"] = f"{s.kind.replace('_', ' ')} not counted"
        elif wanted is None and s.kind in STUDY:
            s.counts = False
            out.other_kinds[s.record_id or "statement"] = (
                f"{s.kind.replace('_', ' ')}: shows practice, not work experience"
            )
    kinds = {s.source for s in out.spans}
    out.kind = next(
        (k for k in _KIND_ORDER if k in kinds), "undated_use" if out.undated else "listed_only"
    )
    return out


def _in_title(o: SkillOccurrence, job: EmploymentRecord) -> bool:
    """The mention stands in the header of the job, inside its title."""
    span = o.evidence.span
    header = job.evidence[0].span if job.evidence else None
    return (
        span is not None
        and header is not None
        and header.start <= span.start < header.end
        and contains_phrase(words(job.job_title or ""), words(o.surface_form))
    )


def _statement(  # noqa: PLR0917
    period: DateRange,
    base: Span | None,
    rid: str | None,
    now: int,
    sentence: str,
    o: SkillOccurrence,
) -> Span | None:
    """The stated period as an interval; an open end closes with the job or project."""

    def edge(d: PartialDate, low: bool) -> int:
        if d.precision is DatePrecision.YEAR or d.month is None:
            return d.year * 12 + (0 if low else 11)
        return d.year * 12 + d.month - 1

    end_low, end_high = (base.low[1], base.high[1]) if base else (now, now)
    if period.end is not None:
        end_low, end_high = min(now, edge(period.end, True)), min(now, edge(period.end, False))
    if period.status is DateRangeStatus.REVERSED:
        return None
    if period.start is not None:
        first, last = edge(period.start, True), edge(period.start, False)
        counts = True
    elif base is not None:  # "until 2021" in a dated job: the start is not stated
        first, last, counts = base.high[0], base.high[0], False
    else:
        return None
    if first > min(now, end_high):
        return None
    evidence = o.evidence
    return Span(
        "dated_statement",
        base.kind if base else "statement",
        (last, end_low),
        (first, end_high),
        rid,
        base.title if base else None,
        MatchEvidence(
            origin=evidence.origin, snippet=sentence.strip()[:500], span=None,
            page_number=evidence.page_number, section=evidence.section, record_id=rid,
            context=o.context.value, component="experience-matcher",
        ) if evidence.span is None else MatchEvidence(
            origin=EvidenceOrigin.CV, snippet=evidence.snippet, span=evidence.span,
            page_number=evidence.page_number, section=evidence.section, record_id=rid,
            context=o.context.value, context_cue=period.original_text,
            component="experience-matcher",
        ),
        counts,
    )  # fmt: skip


def length_mention(skill: SkillEntity, text: str | None) -> SkillOccurrence | None:
    """The mention that states a length of use: "Python (4 years)", "Five years of Python"."""
    for o in skill.occurrences:
        span = o.evidence.span
        around = o.proficiency_text or ""
        if text is not None and span is not None:
            around += " " + _sentence(text, span.start, span.end)[0]
        if _LENGTH_RE.search(around):
            return o
    return None


# ------------------------------------------------------------------------------- stated totals
_LENGTH_RE: Final = re.compile(rf"\b{NUMBER}\s*\+?\s*(?:years?|yrs?|months?)\b", re.I)
_TOTAL_RE: Final = re.compile(
    rf"\b(?P<n>{NUMBER})\s*\+?\s*(?P<u>years?|yrs?|months?)(?:['\u2019]s?)?\s+(?:of\s+)?"
    r"(?:(?:professional|work|working|total|overall|combined|relevant|industry|commercial|"
    r"post[- ]qualification)\s+)*experience\b(?P<rest>[^.;\n]{0,80})",
    re.I,
)


def stated_total(
    profile: CandidateProfile, text: str | None, role: list[str] | None
) -> tuple[int, MatchEvidence] | None:
    """A total the candidate states in the summary ("ten years of experience as an accountant").

    With a ``role`` only a statement that names it counts; without one, only a statement that
    names nothing in particular.
    """
    if text is None:
        return None
    best: tuple[int, MatchEvidence] | None = None
    for section in profile.sections:
        if section.section_type not in {CVSectionType.SUMMARY, CVSectionType.UNCLASSIFIED}:
            continue
        for m in _TOTAL_RE.finditer(text, section.char_start, section.char_end):
            rest = words(m.group("rest"))
            if role is not None and not contains_phrase(rest, role):
                continue
            if role is None and rest[:1] and rest[0] in {"in", "with", "as", "using", "of"}:
                continue
            years = in_years(m.group("n"), m.group("u"))
            if years is None or (best is not None and best[0] >= round(years * 12)):
                continue
            best = (
                round(years * 12),
                MatchEvidence(
                    origin=EvidenceOrigin.CV, snippet=m.group(),
                    span=TextSpan(start=m.start(), end=m.end()),
                    section=section.section_type.value, component="experience-matcher",
                ),
            )  # fmt: skip
    return best
