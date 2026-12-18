"""Sections, contact details and dates. Judges whether they can be read, never their content."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Final

from ats_engine.compatibility.context import (
    Context,
    Finding,
    compact,
    fail,
    note,
    ok,
    skip,
    unknown,
    warn,
)
from ats_engine.compatibility.registry import rule
from ats_engine.compatibility.rules.layout import ORDER
from ats_engine.domain.compatibility import CompatibilityCategory as C
from ats_engine.domain.compatibility import CompatibilityEvidence
from ats_engine.domain.cv import CVSection, CVSectionType, EducationRecord, EmploymentRecord
from ats_engine.domain.document import BlockType, TextBlock
from ats_engine.domain.extraction import DateRange, DateRangeStatus
from ats_engine.extraction.dates import DateMatch, find_dates

_NOT_ENGLISH: Final = "The text does not look English. The rules for this check are English only."


def _cannot_judge(ctx: Context) -> Finding | None:
    """Absence proves nothing when pages are unread or the language is not supported."""
    if ctx.blocked:
        return unknown("Part of the document could not be read.", blocked_by=ctx.blocked)
    if ctx.likely_english is False:
        return unknown(_NOT_ENGLISH)
    return None


# ---------------------------------------------------------------------- sections
@rule(
    "STR-001",
    C.STRUCTURE,
    "Section headings are recognised",
    can="w",
    cause="section_headings",
    limits="Compared with a list of common English headings.",
)
def headings(ctx: Context) -> Finding:
    """At least one common heading. Which sections a CV has is not judged."""
    found = [s for s in ctx.sections if s.heading]
    if found:
        return ok(f"{len(found)} section heading(s) were recognised.")
    if blocked := _cannot_judge(ctx):
        return blocked
    if len(ctx.words) < ctx.limits.min_words_for_structure:
        return unknown("There is too little text to judge.")
    return warn(
        "No common section heading was recognised.",
        [note(f"{len(ctx.words)} words without a recognised heading.", "extraction:sections")],
        inferred=True,
    )


def _like(block: TextBlock, peers: list[TextBlock]) -> bool:
    """Same heading level as the known section headings or, without levels, the same font."""
    levels = {b.heading_level for b in peers if b.heading_level}
    if block.heading_level or levels:
        return block.heading_level in levels
    sizes = [b.font.size for b in peers if b.font and b.font.size]
    upper = any(b.normalized_text.isupper() for b in peers)
    return bool(
        block.font
        and block.font.size
        and sizes
        and abs(block.font.size - min(sizes)) < 0.25
        and block.font.bold in {b.font.bold for b in peers if b.font}
        and (block.normalized_text.isupper() or not upper)
    )


@rule(
    "STR-002",
    C.STRUCTURE,
    "Headings have common names",
    can="w",
    cause="section_headings",
    limits="Headings are told from job titles by style or size, which can be wrong.",
)
def uncommon_headings(ctx: Context) -> Finding:
    """Lines formatted like the recognised section headings that have no known meaning."""
    starts = {s.char_start for s in ctx.sections if s.heading}
    peers = [b for b in ctx.body if b.norm_start in starts and b.block_type is BlockType.HEADING]
    if not peers:
        return skip("There is no recognised heading to compare with.")
    first = min(b.norm_start for b in peers)
    odd = [
        b
        for b in ctx.body
        if b.block_type is BlockType.HEADING
        and b.norm_start > first
        and b.norm_start not in starts
        and not find_dates(b.normalized_text)
        and _like(b, peers)
    ]
    if not odd:
        return ok("Every line with the format of a section heading was recognised.")
    if ctx.likely_english is False:
        return unknown(_NOT_ENGLISH)
    what = "Formatted like a section heading, but not recognised."
    return warn(
        f"{len(odd)} heading(s) have no common name.",
        [ctx.block(b, what, "parser:headings") for b in odd],
        inferred=True,
    )


@rule("STR-003", C.STRUCTURE, "Headings are followed by content", can="w", cause="section_headings")
def empty_sections(ctx: Context) -> Finding:
    """Recognised headings with no text before the next heading."""
    if not any(s.heading for s in ctx.sections):
        return skip("No section heading was recognised, see STR-001.")
    text = ctx.document.normalized_text
    empty: list[CVSection] = []
    following: list[CVSection | None] = [*ctx.sections[1:], None]
    for s, after in zip(ctx.sections, following, strict=True):
        if not s.heading or s.section_type is CVSectionType.REFERENCES:
            continue
        has_child = after is not None and after.parent_section_id == s.section_id
        if not has_child and compact(text[s.char_start : s.char_end]).strip(":") == compact(
            s.heading
        ).strip(":"):
            empty.append(s)
    if not empty:
        return ok("Every recognised heading has content.")
    return warn(
        f"{len(empty)} heading(s) have no content.",
        [
            ctx.span(
                s.char_start,
                s.char_start + len(text[s.char_start : s.char_end].rstrip()),
                "No text follows this heading.",
                "extraction:sections",
            )
            for s in empty
        ],
        inferred=True,
        root_cause=ORDER if ctx.had_problem("ORD-001", "ORD-003") else None,
    )


@rule(
    "STR-004",
    C.STRUCTURE,
    "Language is supported",
    limits="Judged by the share of common English words.",
)
def language(ctx: Context) -> Finding:
    """Another language is not a defect. It only limits what this engine can say."""
    if ctx.likely_english is None:
        return unknown("There is too little text to tell the language.")
    return ok("The text looks English.") if ctx.likely_english else unknown(_NOT_ENGLISH)


# ---------------------------------------------------------------------- contact
# Written so that people understand it but software does not.
_BROKEN_EMAIL_RE: Final = re.compile(
    r"[\w.+\-]{2,64}\s?[(\[{]\s?at\s?[)\]}]\s?[\w\-]{2,63}"
    r"|[\w.+\-]{2,64}(?:\s@\s?|@\s)[\w\-]{2,63}\s?\.\s?[a-z]{2,10}\b",
    re.I,
)


@rule(
    "CON-001",
    C.CONTACT,
    "Contact details are readable",
    can="wf",
    cause="contact_details",
    limits="A phone number is only looked for near the top and next to a label.",
)
def contact(ctx: Context) -> Finding:
    """An e-mail address or a phone number. No other personal detail is expected."""
    found = ctx.cv.contact
    if found and (found.emails or found.phones):
        return ok("An e-mail address or a phone number was read.")
    what = "Looks like an e-mail address that software cannot use."
    broken = [
        ctx.span(m.start(), m.end(), what, "extraction:contact", withhold=True)
        for m in _BROKEN_EMAIL_RE.finditer(ctx.document.normalized_text)
    ]
    if broken:
        return fail("An e-mail address is written in a form that cannot be read.", broken)
    if ctx.blocked:
        return unknown("Part of the document could not be read.", blocked_by=ctx.blocked)
    return warn(
        "No e-mail address or phone number was found. This is a practical hint, not a "
        "technical problem.",
        [note(f"Neither was found in {len(ctx.words)} words.", "extraction:contact")],
    )


_PROFILE_RE: Final = re.compile(r"^(?:https?://)?(?:www\.)?((?:linkedin|github)\.com/[^?#]+)", re.I)


def _contact_link(uri: str) -> tuple[str, str] | None:
    """(kind, what the visible text should contain)"""
    low = uri.strip().lower()
    if low.startswith("mailto:"):
        return "e-mail address", low[7:].split("?")[0]
    if low.startswith("tel:"):
        return "phone number", re.sub(r"\D", "", low)
    if profile := _PROFILE_RE.match(low):
        return "profile link", profile[1].rstrip("/")
    return None


@rule(
    "CON-002",
    C.CONTACT,
    "Contact links are visible as text",
    can="w",
    cause="contact_links",
    limits="Only e-mail, phone, LinkedIn and GitHub links. No link is opened.",
)
def contact_links(ctx: Context) -> Finding:
    """Addresses that exist only behind a word such as "LinkedIn"."""
    links = [(h, c) for h in ctx.document.hyperlinks if (c := _contact_link(h.uri))]
    if not links:
        return skip("There are no contact or profile links.")
    text = compact(ctx.document.normalized_text).lower()
    digits = re.sub(r"\D", "", text)
    hidden = [
        note(
            f"A {kind} is only in the link target.",
            "parser:hyperlinks",
            page_number=h.page_number,
            block_id=h.block_id,
            snippet_withheld=True,
        )
        for h, (kind, value) in links
        # The national form of a number has no country code, so the last digits decide.
        if value and (value[-7:] not in digits if kind == "phone number" else value not in text)
    ]
    if not hidden:
        return ok("The address of every contact link is also visible as text.")
    return warn(f"{len(hidden)} of {len(links)} contact link(s) show no address.", hidden)


# ---------------------------------------------------------------------- dates
DATES: Final = "extraction:dates"
_DATED: Final = frozenset(
    {CVSectionType.EXPERIENCE, CVSectionType.INTERNSHIPS, CVSectionType.EDUCATION}
)
_SHORT_PERIOD_RE: Final = re.compile(
    r"(?<![\w/.'’])(?:(?:[A-Za-z]{3,9}\.? )?['’]\d\d|\d{1,2}[/.]\d\d)\s*(?:-|–|—|to)\s*"
    r"(?:(?:[A-Za-z]{3,9}\.? )?['’]\d\d|\d{1,2}[/.]\d\d|present|now|current)(?![\w/.])",
    re.I,
)


def _records(ctx: Context) -> list[EmploymentRecord | EducationRecord]:
    return [*ctx.cv.profile.employment, *ctx.cv.profile.education]


def _ambiguous(period: DateRange) -> bool:
    return any(d is not None and d.ambiguous for d in (period.start, period.end))


def _reversed(period: DateRange) -> bool:
    return period.status is DateRangeStatus.REVERSED


def _periods(
    ctx: Context, test: Callable[[DateRange], bool], what: str
) -> list[CompatibilityEvidence]:
    out = []
    for record in _records(ctx):
        if record.period is None or not test(record.period):
            continue
        wanted = record.period.original_text
        starts = [e.span.start for e in record.evidence if e.span]
        at = ctx.document.normalized_text.find(wanted, min(starts, default=0))
        if at < 0:
            out.append(note(what, DATES))
        else:
            out.append(ctx.span(at, at + len(wanted), what, DATES))
    return out


def _date_rule(
    ctx: Context, test: Callable[[DateRange], bool], what: str, message: str, good: str
) -> Finding:
    if not any(r.period for r in _records(ctx)):
        return _cannot_judge(ctx) or skip("No dated entries were found.")
    hits = _periods(ctx, test, what)
    return warn(f"{len(hits)} {message}", hits) if hits else ok(good)


def _dated_lines(ctx: Context) -> Iterator[tuple[int, int, CVSection]]:
    """Lines of the sections that usually have periods."""
    text = ctx.document.normalized_text
    for b in ctx.document.blocks:
        section = ctx.section_at(b.norm_start)
        if section is None or section.section_type not in _DATED:
            continue
        at = b.norm_start
        for line in text[b.norm_start : b.norm_end].split("\n"):
            yield at, at + len(line), section
            at += len(line) + 1


@rule(
    "DAT-001",
    C.DATES,
    "Periods can be read",
    can="w",
    cause="date_format",
    limits="Looks for shortened years such as '19 - '21 in experience and education.",
)
def unreadable_dates(ctx: Context) -> Finding:
    """Periods in a form that the date reader does not understand. Years alone are fine."""
    text = ctx.document.normalized_text
    lines = list(_dated_lines(ctx))
    if not lines:
        return _cannot_judge(ctx) or skip("There is no experience or education section.")
    hits = [
        (a + m.start(), a + m.end())
        for a, b, _ in lines
        for m in _SHORT_PERIOD_RE.finditer(text[a:b])
        if not find_dates(m[0])
    ]
    if not hits:
        return ok("No unreadable period was found.")
    return warn(
        f"{len(hits)} period(s) could not be read.",
        [ctx.span(a, b, "The year has only two digits.", DATES) for a, b in hits],
    )


@rule("DAT-002", C.DATES, "Dates have one meaning", can="w", cause="date_format")
def ambiguous_dates(ctx: Context) -> Finding:
    """Numeric dates such as 03/04/2023. They are not wrong, only unclear."""
    return _date_rule(
        ctx,
        _ambiguous,
        "Day and month can be exchanged.",
        "period(s) can be read in two ways.",
        "Every period that was read has one meaning.",
    )


@rule("DAT-003", C.DATES, "Periods run forward", can="w", cause="date_order")
def reversed_dates(ctx: Context) -> Finding:
    """Periods whose end was read as earlier than the start. Gaps are not judged."""
    return _date_rule(
        ctx,
        _reversed,
        "The end is earlier than the start.",
        "period(s) end before they start.",
        "No period ends before it starts.",
    )


@rule(
    "DAT-004",
    C.DATES,
    "Dates stand with their entries",
    can="f",
    cause="detached_dates",
    limits="Needs several periods in a row. A single lost period is not reported.",
)
def detached_dates(ctx: Context) -> Finding:
    """Several periods directly below each other while entries have none."""
    jobs = ctx.cv.profile.employment
    if not jobs:
        return _cannot_judge(ctx) or skip("No employment entries were found.")
    without = [j for j in jobs if j.period is None]
    used = {compact(r.period.original_text) for r in _records(ctx) if r.period}
    text = ctx.document.normalized_text
    clusters: list[list[DateMatch]] = []  # periods with nothing but space between them
    for a, b, section in _dated_lines(ctx):
        if section.section_type is CVSectionType.EDUCATION:
            continue
        for found in find_dates(text[a:b], a):
            if clusters and not text[clusters[-1][-1].end : found.start].strip():
                clusters[-1].append(found)
            else:
                clusters.append([found])
    loose = [
        d
        for cluster in clusters
        if len(cluster) >= ctx.limits.detached_date_cluster
        for d in cluster
        if compact(d.range.original_text) not in used
    ]
    if not without or not loose:
        return ok("No period stands apart from its entry.")
    return fail(
        f"{len(loose)} periods stand apart, and {len(without)} entries have none.",
        [ctx.span(d.start, d.end, "This period belongs to no entry.", DATES) for d in loose],
        root_cause=ORDER if ctx.had_problem("ORD-001", "ORD-003") else None,
    )
