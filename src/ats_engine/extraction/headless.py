"""Content-based section inference for CVs that have no section headings.

Only runs when the section detector found no heading at all (warning EXT-004). The
unlabelled text is split into blank-line paragraphs, and a paragraph becomes a
section only when every line of it fits one narrow pattern:

* education      – every line names a recognised academic qualification;
* certifications – every line names a credential ("Certified", "Certificate",
                   "Diploma", "Licence", ...) and none is an academic degree;
* languages      – one short line made of natural-language names;
* skills         – an unbulleted, undated line of at least four short
                   comma-separated items.

Inferred sections have ``heading=None``, rule ``SEC-030`` and status ``unknown``
(the type is a reading of the content, not something the document states). They
are nested inside the headless region, so everything else is still searched there.
Employment is not inferred here: the employment extractor already handles dated
entries in unlabelled text.
"""

from __future__ import annotations

import re
from typing import Final

from ats_engine.domain.cv import CVSection, CVSectionType, QualificationType
from ats_engine.domain.extraction import ExtractionStatus
from ats_engine.extraction.dates import find_dates
from ats_engine.extraction.education import find_qualification
from ats_engine.extraction.languages import LANGUAGE_RE
from ats_engine.extraction.text import ExtractionText, Line

S = CVSectionType

_CREDENTIAL_RE: Final = re.compile(
    r"\b(?:Certified|Certification|Certificate|Licen[cs]e[d]?|Diploma|Chartered|Accredited)\b"
    r"|\((?:[A-Z][A-Za-z0-9+]*-?){1,3}\)"
)
_LEVEL_RE: Final = re.compile(
    r"^(?:native|fluent|basic|intermediate|advanced|proficient|conversational|elementary|"
    r"mother tongue|professional working|full professional|limited working|[ABC][12])(?: proficiency)?$",
    re.I,
)
_MAX_PARAGRAPH_LINES: Final = 12
_ACADEMIC: Final = frozenset({
    QualificationType.SCHOOL, QualificationType.BACHELOR, QualificationType.MASTER,
    QualificationType.DOCTORATE, QualificationType.POSTGRADUATE_DIPLOMA, QualificationType.ASSOCIATE,
})  # fmt: skip


def _paragraphs(text: ExtractionText, lines: list[Line]) -> list[list[Line]]:
    """Split lines into paragraphs at blank lines (the line list omits blank lines)."""
    out: list[list[Line]] = []
    cur: list[Line] = []
    for ln in lines:
        if not ln.content.strip():
            if cur:
                out.append(cur)
                cur = []
            continue
        if cur and text.text.count("\n", cur[-1].end, ln.start) >= 2:
            out.append(cur)
            cur = []
        cur.append(ln)
    if cur:
        out.append(cur)
    return out


def _is_language_line(text: str) -> bool:
    items = [i.strip() for i in re.split(r"[,;|]", text) if i.strip()]
    if not items or len(items) > 8:
        return False
    for item in items:
        m = LANGUAGE_RE.match(item)
        if m is None:
            return False
        rest = item[m.end() :].strip(" -–—:()")
        if rest and not _LEVEL_RE.match(rest.strip(" ()")):
            return False
    return True


def _is_skill_list(text: str) -> bool:
    if text.rstrip().endswith(".") or find_dates(text):
        return False
    items = [i.strip() for i in text.split(",") if i.strip()]
    return len(items) >= 4 and all(len(i.split()) <= 5 for i in items)


def _classify(par: list[Line]) -> CVSectionType | None:
    if len(par) > _MAX_PARAGRAPH_LINES or any(ln.has_bullet for ln in par):
        return None
    texts = [ln.content for ln in par]
    quals = [find_qualification(t) for t in texts]
    if len(par) == 1 and _is_language_line(texts[0]):
        return S.LANGUAGES
    if all(q is not None and q[0] is not QualificationType.PROFESSIONAL for q in quals):
        return S.EDUCATION
    credential_lines = sum(1 for t in texts if _CREDENTIAL_RE.search(t))
    if (
        credential_lines * 2 >= len(texts)
        and all(_CREDENTIAL_RE.search(t) or find_dates(t) for t in texts)
        and not any(q is not None and q[0] in _ACADEMIC for q in quals)
    ):
        # most lines name a credential; the rest are dated entries of the same list
        return S.CERTIFICATIONS
    if all(_is_skill_list(t) for t in texts):
        return S.SKILLS
    return None


def infer_headless_sections(text: ExtractionText, sections: list[CVSection]) -> list[CVSection]:
    """Return ``sections`` plus content-inferred subsections of headless regions."""
    if any(s.heading for s in sections):
        return sections
    out = list(sections)
    n = len(sections)
    for region in sections:
        if region.section_type is not S.UNCLASSIFIED:
            continue
        lines = text.lines_between(region.char_start, region.char_end)
        for par in _paragraphs(text, lines):
            kind = _classify(par)
            if kind is None:
                continue
            n += 1
            out.append(
                CVSection(
                    section_id=f"sec-{n:03d}",
                    section_type=kind,
                    heading=None,
                    char_start=par[0].start,
                    char_end=par[-1].end,
                    parent_section_id=region.section_id,
                    detection_rules=["SEC-030"],
                    status=ExtractionStatus.UNKNOWN,
                )
            )
    return out
