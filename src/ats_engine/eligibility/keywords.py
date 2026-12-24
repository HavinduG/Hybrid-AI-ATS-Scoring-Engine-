"""Keyword collections: skill names that are listed without saying anything about them.

Two measured patterns, and only outside the sections where lists are normal (skills, languages,
certifications):

* a section whose heading announces keywords ("Keywords", "Tags", "ATS keywords");
* a run of at least N skill names on one line, separated by spaces only: no comma, bullet,
  slash or other word between them. A list written as a list ("Python, Docker, AWS") is a
  statement of the candidate and is judged as such; a run of bare names is not.

A long skills section is never a keyword collection: having many skills is not penalised.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.cv import CVSection, CVSectionType, SkillEntity
from ats_engine.matching.base import words
from ats_engine.matching.config import KeywordCollectionConfig

_GAP_RE: Final = re.compile(r"^\s+$")


@dataclass(frozen=True)
class KeywordRegion:
    start: int
    end: int
    reason: str  # "heading" | "run"
    section: str | None
    skills: int


def _section_at(sections: Sequence[CVSection], at: int) -> CVSection | None:
    found = [s for s in sections if s.char_start <= at < s.char_end]
    return min(found, key=lambda s: s.char_end - s.char_start) if found else None


def _label(label_re: re.Pattern[str], line: str) -> int | None:
    """Where a keyword label starts in ``line``: at its start, or capitalised after other text."""
    lead = len(line) - len(line.lstrip(" \t\u2022-*"))
    for m in label_re.finditer(line):
        if m.start() <= lead or line[m.start()].isupper():
            return m.start()
    return None


def keyword_collections(
    text: str,
    sections: Sequence[CVSection],
    skills: Sequence[SkillEntity],
    cfg: KeywordCollectionConfig,
) -> list[KeywordRegion]:
    exempt = {CVSectionType(s) for s in cfg.exempt_sections}
    headings = {tuple(words(h)) for h in cfg.headings}
    names = "|".join(re.escape(h) for h in sorted(cfg.headings, key=len, reverse=True))
    # "Keywords: Python Docker …", also where the parser joined it to the line before.
    label_re = re.compile(rf"(?<![\w-])({names})\s*:\s*\S", re.IGNORECASE)
    out: list[KeywordRegion] = []
    starts = sorted({s.char_start for s in sections})
    pos = 0
    for raw in text.split("\n"):
        start, pos = pos, pos + len(raw) + 1
        tokens = tuple(words(raw))
        if tokens and tokens in headings:
            # A heading of its own: up to the next section the extractor found, or the end.
            end = next((a for a in starts if a > start + len(raw)), len(text))
        elif (label := _label(label_re, raw)) is not None:
            start, end = start + label, start + len(raw)
        else:
            continue
        section = _section_at(sections, start)
        out.append(
            KeywordRegion(start, end, "heading", section.section_type.value if section else None, 0)
        )
    spans = sorted(
        {
            (o.evidence.span.start, o.evidence.span.end)
            for skill in skills
            for o in skill.occurrences
            if o.evidence.span is not None
        }
    )
    run: list[tuple[int, int]] = []

    def close() -> None:
        if len(run) >= cfg.min_run_skills:
            section = _section_at(sections, run[0][0])
            if section is None or section.section_type not in exempt:
                # The whole line: repetitions beyond the stored mentions belong to it too.
                end = text.find("\n", run[-1][1])
                out.append(
                    KeywordRegion(
                        text.rfind("\n", 0, run[0][0]) + 1,
                        len(text) if end < 0 else end,
                        "run",
                        section.section_type.value if section else None,
                        len(run),
                    )
                )

    for a, b in spans:
        gap = text[run[-1][1] : a] if run else ""
        if run and a >= run[-1][1] and _GAP_RE.match(gap) and "\n" not in gap:
            run.append((a, b))
            continue
        close()
        run = [(a, b)]
    close()
    return out
