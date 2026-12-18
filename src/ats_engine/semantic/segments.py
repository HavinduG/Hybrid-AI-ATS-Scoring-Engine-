"""Split CV text into pieces that fit an embedding model, without losing text or context.

Every segment is an exact slice of the source. Segments never cross a ``record`` boundary
(one job, one paragraph, one bullet: the caller decides). A sentence is only cut when it does
not fit on its own; its pieces then overlap and point to the whole sentence. When a negator was
left behind ("No experience with A, B, ..." or "Never used:" above a list), ``negated_by`` says
so, because the piece alone would read as a positive statement.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import NamedTuple

Span = tuple[int, int]
Offsets = Callable[[str], list[Span]]  # text -> character range of each token

_PARAGRAPH_RE = re.compile(r"\S(?:.*?\S)??(?=\s*\n[ \t]*\n|\s*\Z)", re.S)
_BLANK_LINE_RE = re.compile(r"\n[ \t]*\n")
_LINE_RE = re.compile(r"\S(?:[^\n]*\S)?")
# A sentence ends at . ! ? followed by a space, or at the end of a line.
_SENTENCE_RE = re.compile(r"\S(?:[^\n]*?[.!?](?=\s|\Z)|[^\n]*\S|)")
_NEGATOR_RE = re.compile(
    r"\b(?:no|not|never|none|neither|nor|without|lack(?:s|ed|ing)?|cannot|\w+n['’]t)\b", re.I
)


class Sentence(NamedTuple):
    start: int
    end: int
    lead: str | None


@dataclass(frozen=True, slots=True)
class Segment:
    text: str
    start: int
    end: int
    tokens: int
    record: int  # index of the record it came from
    context: Span  # the whole sentence when this is a piece of one, else the segment itself
    negated_by: str | None = None


def contains_negator(text: str) -> bool:
    return _NEGATOR_RE.search(text) is not None


def paragraphs(text: str) -> list[Span]:
    return [m.span() for m in _PARAGRAPH_RE.finditer(text)]


def lines(text: str) -> list[Span]:
    return [m.span() for m in _LINE_RE.finditer(text)]


def segment(
    text: str,
    offsets: Offsets,
    max_tokens: int,
    *,
    records: Sequence[Span] | None = None,
    overlap: int = 32,
) -> list[Segment]:
    """``max_tokens`` excludes special tokens. ``overlap`` is an upper limit, in tokens."""
    if not 0 <= overlap < max_tokens:
        raise ValueError("overlap must be at least 0 and smaller than max_tokens")
    starts = [a for a, _ in offsets(text)]

    def count(a: int, b: int) -> int:
        return bisect_left(starts, b) - bisect_left(starts, a)

    def make(record: int, a: int, b: int, context: Span, negator: str | None) -> Segment:
        n = len(offsets(text[a:b]))  # counted on the piece itself: this is what the model sees
        if n > max_tokens:
            raise ValueError(f"segment at {a} has {n} tokens, limit {max_tokens}")
        return Segment(text[a:b], a, b, n, record, context, negator)

    out: list[Segment] = []
    lead: str | None = None  # negator of a line ending in ":", until the next blank line
    previous_end = 0
    for record, (a, b) in enumerate(paragraphs(text) if records is None else records):
        group: list[Sentence] = []
        for m in _SENTENCE_RE.finditer(text[a:b]):
            sa, sb = a + m.start(), a + m.end()
            if _BLANK_LINE_RE.search(text, previous_end, sa):
                lead = None
            previous_end = sb
            if group and count(group[0].start, sb) > max_tokens:
                first, last = group[0], group[-1]
                span = (first.start, last.end)
                out.append(make(record, *span, span, first.lead))
                # Repeat the last sentence when it is short enough and leaves room.
                fits = (
                    count(last.start, last.end) <= overlap and count(last.start, sb) <= max_tokens
                )
                group = [last] if fits else []
            if count(sa, sb) > max_tokens:
                for pa, pb in _pieces(text, sa, sb, starts, max_tokens, overlap):
                    before = _NEGATOR_RE.search(text, sa, pa)
                    out.append(make(record, pa, pb, (sa, sb), before.group() if before else lead))
            else:
                group.append(Sentence(sa, sb, lead))
            if text[sb - 1] == ":":
                found = _NEGATOR_RE.search(text, sa, sb)
                lead = found.group() if found else None
        if group:
            span = (group[0].start, group[-1].end)
            out.append(make(record, *span, span, group[0].lead))
    return out


def _pieces(
    text: str, a: int, b: int, starts: list[int], max_tokens: int, overlap: int
) -> Iterable[Span]:
    """Overlapping slices of one oversized sentence, cut between words."""
    stop = bisect_left(starts, b)
    words = [i for i in range(bisect_left(starts, a), stop) if text[starts[i] - 1].isspace()]
    i = bisect_left(starts, a)
    while True:
        if stop - i <= max_tokens:
            yield starts[i], b
            return
        # The last word start that fits; a single giant word is cut between tokens.
        k = bisect_left(words, i + max_tokens + 1) - 1
        cut = words[k] if k >= 0 and words[k] > i else i + max_tokens
        yield starts[i], starts[i] + len(text[starts[i] : starts[cut]].rstrip())
        k = bisect_left(words, cut - overlap)
        i = words[k] if k < len(words) and i < words[k] < cut else cut


def drop_overlapping(ranked: Iterable[Segment]) -> list[Segment]:
    """Best first. Drops a segment that repeats part of one already kept.

    Identical text from two different places is kept: those are two pieces of evidence.
    """
    kept: list[Segment] = []
    for s in ranked:
        if not any(s.start < k.end and k.start < s.end for k in kept):
            kept.append(s)
    return kept
