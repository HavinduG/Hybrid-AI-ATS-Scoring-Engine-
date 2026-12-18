"""Language and proficiency extraction (explicit statements only).

Languages come from a languages section, or from explicit phrases such as "fluent in
English and Sinhala". Nothing is inferred from names, locations or the CV's own
language. Proficiency is kept verbatim and normalised only through a fixed table.
"""

from __future__ import annotations

import re
from typing import Final

from ats_engine.domain.cv import CVSection, CVSectionType, LanguageRecord
from ats_engine.extraction.statements import denied_phrase
from ats_engine.extraction.text import Deadline, ExtractionText

COMPONENT: Final = "language_extractor"
VERSION: Final = "1.1.0"

LANGUAGES: Final = (
    "English", "Sinhala", "Sinhalese", "Tamil", "Hindi", "French", "German", "Spanish", "Arabic",
    "Mandarin", "Chinese", "Cantonese", "Japanese", "Korean", "Italian", "Portuguese", "Russian",
    "Dutch", "Malay", "Urdu", "Bengali", "Turkish", "Polish", "Swedish", "Norwegian", "Danish",
    "Finnish", "Greek", "Hebrew", "Thai", "Vietnamese", "Indonesian", "Tagalog", "Filipino",
    "Swahili", "Persian", "Farsi", "Punjabi", "Gujarati", "Marathi", "Telugu", "Kannada",
    "Malayalam", "Nepali", "Dhivehi", "British Sign Language", "American Sign Language",
)  # fmt: skip
LANGUAGE_RE: Final = re.compile(
    r"\b(?:" + "|".join(sorted(LANGUAGES, key=len, reverse=True)) + r")\b"
)
_LANG_RE: Final = LANGUAGE_RE
_LEVELS: Final[tuple[tuple[re.Pattern[str], str | None], ...]] = (
    (re.compile(r"\b([ABC][12])\b"), None),  # CEFR, kept as written
    (re.compile(r"\b(?:native|mother tongue|first language)\b", re.I), "native"),
    (re.compile(r"\bbilingual\b", re.I), "bilingual"),
    (re.compile(r"\b(?:full professional|professional working)\b", re.I), "professional_working"),
    (re.compile(r"\bupper[- ]intermediate\b", re.I), "upper_intermediate"),
    (re.compile(r"\bfluent|fluency\b", re.I), "fluent"),
    (re.compile(r"\bproficient\b", re.I), "proficient"),
    (re.compile(r"\b(?:intermediate|conversational)\b", re.I), "intermediate"),
    (re.compile(r"\blimited working\b", re.I), "limited_working"),
    (re.compile(r"\b(?:basic|elementary|beginner)\b", re.I), "basic"),
)
_LEVEL_TEXT_RE: Final = re.compile(
    r"\b(?:native(?: speaker)?|mother tongue|first language|bilingual|full professional(?: proficiency)?|"
    r"professional working(?: proficiency)?|upper[- ]intermediate|fluent|fluency|proficient|intermediate|"
    r"conversational|limited working(?: proficiency)?|basic|elementary|beginner|[ABC][12](?: \(CEFR\))?)\b",
    re.I,
)
_INLINE_RE: Final = re.compile(
    r"\b(?:fluent in|native speaker of|proficient in|speaks?|bilingual in)\s+(?P<list>(?:[A-Z][a-z]+)(?:(?:,\s*|\s+and\s+)[A-Z][a-z]+){0,4})"
)


def normalize_level(text: str) -> str | None:
    for pattern, label in _LEVELS:
        m = pattern.search(text)
        if m:
            return label or m.group(1)
    return None


class LanguageExtractor:
    def __init__(self) -> None:
        self._counter = 0

    def _new(
        self,
        language: str,
        level_text: str | None,
        ev_start: int,
        ev_end: int,
        text: ExtractionText,
        section: CVSection,
        rule: str,
    ) -> LanguageRecord:
        self._counter += 1
        return LanguageRecord(
            record_id=f"lang-{self._counter:03d}",
            language="Sinhala" if language == "Sinhalese" else language,
            proficiency_text=level_text,
            normalized_proficiency=normalize_level(level_text) if level_text else None,
            evidence=[text.evidence(ev_start, ev_end, method="lexicon", extractor=COMPONENT, version=VERSION,
                                    rule_id=rule, section=section.section_type.value, section_id=section.section_id)],
        )  # fmt: skip

    def extract(
        self, text: ExtractionText, sections: list[CVSection], deadline: Deadline | None = None
    ) -> list[LanguageRecord]:
        out: list[LanguageRecord] = []
        seen: set[str] = set()
        for section in sections:
            if deadline is not None:
                deadline.check()
            in_section = section.section_type is CVSectionType.LANGUAGES
            for line in text.lines_between(section.char_start, section.char_end):
                if in_section:
                    matches = list(_LANG_RE.finditer(line.text))
                    for i, m in enumerate(matches):
                        stop = matches[i + 1].start() if i + 1 < len(matches) else len(line.text)
                        tail = line.text[m.end() : stop]
                        lvl = _LEVEL_TEXT_RE.search(tail)
                        level_text = lvl.group() if lvl else None
                        end = m.end() + (lvl.end() if lvl else 0)
                        name = m.group()
                        if name in seen or denied_phrase(line.text, m.start(), m.end()):
                            continue
                        seen.add(name)
                        out.append(
                            self._new(
                                name,
                                level_text,
                                line.start + m.start(),
                                line.start + end,
                                text,
                                section,
                                "LNG-001",
                            )
                        )
                elif section.section_type not in {
                    CVSectionType.EDUCATION,
                    CVSectionType.CERTIFICATIONS,
                }:
                    for m in _INLINE_RE.finditer(line.text):
                        cue = m.group().split()[0]
                        for lm in _LANG_RE.finditer(m.group("list")):
                            name = lm.group()
                            at = m.start("list") + lm.start()
                            if name in seen or denied_phrase(line.text, at, at + len(name)):
                                continue
                            seen.add(name)
                            out.append(
                                self._new(
                                    name,
                                    cue if cue.lower() != "speaks" else None,
                                    line.start + m.start(),
                                    line.start + m.end(),
                                    text,
                                    section,
                                    "LNG-002",
                                )
                            )
        return out
