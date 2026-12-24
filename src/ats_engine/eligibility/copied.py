"""CV lines that repeat the job description word for word.

A line is compared with the whole job description (so a line break in a different place does not
hide a copy): the longest run of its words that also occurs, in the same order, in the job
description. A line counts as copied when that run covers nearly all of it and

* it is long enough to be a copy on its own, or
* it reads like a requirement list ("required", "nice to have" …), or
* it stands next to a copied line (a pasted block: short lines and headings come with it).

A line that starts like the candidate's own statement ("Built …", "I …") and lines inside a dated
job, project or education entry are not judged by length or position, only by the requirement
markers: tailored wording of one's own work stays eligible. Everything here is word-for-word
comparison; a paraphrase is not detected (docs/SCORE_MANIPULATION_PROTECTION.md).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from ats_engine.extraction.text import Line
from ats_engine.matching.base import words
from ats_engine.matching.config import CopiedTextConfig

_BULLET_RE: Final = re.compile("^[\\s\u2022\\-*\u2013\u2014\u00b7]+")
_N: Final = 3  # index length; shorter runs are found by a direct scan


@dataclass(frozen=True)
class CopiedLine:
    start: int
    end: int
    shared: int  # words of the longest run shared with the job description
    words: int


def _longest_run(tokens: list[str], jd: list[str], index: dict[tuple[str, ...], list[int]]) -> int:
    """Length of the longest run of ``tokens`` that occurs contiguously in ``jd``.

    Runs shorter than the index length only matter for lines that short (all or nothing)."""
    if len(tokens) < _N:
        n = len(tokens)
        return n if any(jd[i : i + n] == tokens for i in range(len(jd) - n + 1)) else 0
    best = 0
    for i in range(len(tokens) - _N + 1):
        for p in index.get(tuple(tokens[i : i + _N]), ()):
            k = _N
            while i + k < len(tokens) and p + k < len(jd) and tokens[i + k] == jd[p + k]:
                k += 1
            best = max(best, k)
    return best


def _has_phrase(tokens: list[str], phrases: Sequence[list[str]]) -> bool:
    return any(
        len(p) <= len(tokens) and any(tokens[i : i + len(p)] == p for i in range(len(tokens)))
        for p in phrases
    )


def copied_lines(
    lines: Sequence[Line],
    job_text: str,
    cfg: CopiedTextConfig,
    inside_records: Sequence[tuple[int, int]] = (),
) -> list[CopiedLine]:
    jd = words(job_text)
    if not jd:
        return []
    index: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for i in range(len(jd) - _N + 1):
        index[tuple(jd[i : i + _N])].append(i)
    markers = [words(m) for m in cfg.requirement_markers]
    owners = set(cfg.ownership_words)

    rows: list[tuple[Line, list[str], int]] = []
    for line in lines:
        tokens = words(_BULLET_RE.sub("", line.text))
        if tokens:
            rows.append((line, tokens, _longest_run(tokens, jd, index)))

    def in_record(line: Line) -> bool:
        return any(a <= line.start < b for a, b in inside_records)

    def full(tokens: list[str], shared: int) -> bool:
        return shared >= cfg.min_shared_share * len(tokens)

    flagged = [False] * len(rows)
    for k, (line, tokens, shared) in enumerate(rows):
        if not full(tokens, shared) or len(tokens) < cfg.min_line_words:
            continue
        marked = _has_phrase(tokens, markers)
        own = tokens[0] in owners or in_record(line)
        if marked or (not own and len(tokens) >= cfg.min_long_line_words):
            flagged[k] = True
    # A pasted block: neighbours that are copies too, including short lines and headings.
    changed = True
    while changed:
        changed = False
        for k, (line, tokens, shared) in enumerate(rows):
            if flagged[k] or not full(tokens, shared) or tokens[0] in owners or in_record(line):
                continue
            if (k > 0 and flagged[k - 1]) or (k + 1 < len(rows) and flagged[k + 1]):
                flagged[k] = changed = True
    return [
        CopiedLine(start=line.start, end=line.end, shared=shared, words=len(tokens))
        for (line, tokens, shared), f in zip(rows, flagged, strict=True)
        if f
    ]
