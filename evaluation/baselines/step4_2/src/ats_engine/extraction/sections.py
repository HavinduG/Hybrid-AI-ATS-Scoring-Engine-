"""CV section detection from heading text plus structural evidence.

Rules (ids appear in ``CVSection.detection_rules``):

* SEC-001 the whole line is a known heading (lexicon), on a line that looks like a
  heading (short, no bullet, no sentence punctuation, no date, no e-mail).
* SEC-002 the line contains a section keyword ("Relevant Work Experience") AND has
  structural evidence: a parser heading block, bold or larger font, all capitals, or a
  trailing colon. Capitals alone never make an unknown line a heading.
* SEC-003 inline heading "Skills: Python, SQL": the heading opens the section and the
  rest of the line is section content.
* SEC-004 compound heading ("Education & Certifications", "Courses & Certifications"):
  the part whose type has the higher record precedence is used (a credential list
  outranks a generic training list, whatever the word order) and the other type is
  recorded. Precedence: ``_COMPOUND_PRECEDENCE``.
* SEC-010 nested subsection: a heading of the parent's own type, or set in a smaller
  font than the parent heading, directly inside a section.
* SEC-020 headless top region with contact details -> ``contact``.
* SEC-021 content outside any confident section -> ``unclassified`` (kept, never dropped).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.common import ComponentInfo
from ats_engine.domain.cv import CVSection, CVSectionType
from ats_engine.domain.extraction import ExtractionStatus
from ats_engine.extraction.config import ExtractionConfig
from ats_engine.extraction.languages import LANGUAGE_RE
from ats_engine.extraction.text import Deadline, ExtractionText, Line

COMPONENT: Final = "cv_section_detector"
VERSION: Final = "1.1.0"

S = CVSectionType
_LEXICON: Final[dict[CVSectionType, tuple[str, ...]]] = {
    S.SUMMARY: (
        "summary", "professional summary", "personal profile", "profile", "career objective",
        "objective", "about me", "about", "career summary", "executive summary",
        "professional profile", "personal statement", "career profile", "overview",
        "profile summary", "summary of qualifications", "career overview",
    ),
    S.EXPERIENCE: (
        "experience", "work experience", "employment history", "professional experience",
        "career history", "employment", "employment background", "relevant experience",
        "work history", "professional background", "positions held", "industry experience",
        "employment experience", "professional history", "career experience",
        "relevant work experience", "experience history", "teaching experience",
        "clinical experience", "work experience and internships",
    ),
    S.INTERNSHIPS: (
        "internships", "internship", "internship experience", "industrial training",
        "placements", "work placements", "industrial placement", "internships and placements",
    ),
    S.EDUCATION: (
        "education", "academic qualifications", "educational qualifications",
        "academic background", "educational background", "academic history",
        "academic profile", "education and qualifications", "academic credentials",
        "qualifications and education", "academic record", "education history",
        # bare "Qualifications" on a CV most often heads the education list (val-informed)
        "qualifications",
    ),
    S.SKILLS: (
        "skills", "technical skills", "core competencies", "professional skills", "key skills",
        "technologies", "technical proficiencies", "technology stack", "tech stack",
        "areas of expertise", "expertise", "competencies", "tools", "tools and technologies",
        "skills and abilities", "technical expertise", "it skills", "computer skills",
        "skills summary", "key competencies", "core skills", "technical competencies",
        "skill set", "skillset", "software", "software skills", "specialisms",
        "technical toolkit", "toolkit", "capabilities",
    ),
    S.SOFT_SKILLS: (
        "soft skills", "interpersonal skills", "personal skills", "transferable skills",
        "personal attributes", "personal qualities",
    ),
    S.PROJECTS: (
        "projects", "academic projects", "selected projects", "personal projects",
        "key projects", "project experience", "notable projects", "research projects",
        "portfolio", "side projects", "open source contributions", "open source",
        "university projects", "relevant projects", "project highlights",
    ),
    S.CERTIFICATIONS: (
        "certifications", "certificates", "professional qualifications", "licences",
        "licenses", "licenses and certifications", "licences and certifications",
        "certifications and licences", "certifications and licenses", "accreditations",
        "credentials", "professional certifications", "certification",
        "professional credentials",
    ),
    S.TRAINING: (
        "training", "professional development", "courses", "continuing education",
        "training and development", "workshops", "short courses",
        "continuing professional development", "cpd", "training and courses",
        "courses and training", "additional training",
    ),
    S.AWARDS: (
        "awards", "achievements", "awards and achievements", "honours", "honors",
        "honours and awards", "honors and awards", "accomplishments", "key achievements",
        "recognition", "achievements and awards", "awards and recognition",
    ),
    S.PUBLICATIONS: ("publications", "research publications", "papers", "conference papers"),
    S.LANGUAGES: (
        "languages", "language skills", "language proficiency", "languages spoken",
        "spoken languages",
    ),
    S.VOLUNTEERING: (
        "volunteer experience", "volunteering", "volunteer work", "community involvement",
        "community service", "voluntary work", "volunteer activities", "volunteering experience",
        "extracurricular activities",
    ),
    S.MEMBERSHIPS: (
        "professional memberships", "memberships", "affiliations", "professional affiliations",
        "associations", "professional bodies",
    ),
    S.REFERENCES: ("references", "referees", "reference", "references available on request"),
    S.CONTACT: (
        "contact", "contact information", "contact details", "personal details",
        "personal information", "contact info",
    ),
    S.INTERESTS: ("interests", "hobbies", "hobbies and interests", "personal interests"),
}  # fmt: skip

# Keywords for SEC-002 (structural evidence required). Order: more specific first.
_KEYWORDS: Final[tuple[tuple[str, CVSectionType], ...]] = (
    ("soft skills", S.SOFT_SKILLS),
    ("internship", S.INTERNSHIPS),
    ("volunteer", S.VOLUNTEERING),
    ("experience", S.EXPERIENCE),
    ("employment", S.EXPERIENCE),
    ("education", S.EDUCATION),
    ("academic", S.EDUCATION),
    ("skills", S.SKILLS),
    ("competencies", S.SKILLS),
    ("technologies", S.SKILLS),
    ("projects", S.PROJECTS),
    ("certification", S.CERTIFICATIONS),
    ("licen", S.CERTIFICATIONS),
    ("training", S.TRAINING),
    ("courses", S.TRAINING),
    ("awards", S.AWARDS),
    ("achievements", S.AWARDS),
    ("publications", S.PUBLICATIONS),
    ("languages", S.LANGUAGES),
    ("references", S.REFERENCES),
    ("membership", S.MEMBERSHIPS),
)

_HEADING_LOOKUP: Final = {phrase: kind for kind, phrases in _LEXICON.items() for phrase in phrases}
_NORM_RE: Final = re.compile(r"[^\w&/+ ]+")
_SPACE_RE: Final = re.compile(r"\s+")
_DATE_HINT_RE: Final = re.compile(r"\b(?:19|20)\d{2}\b")
_CONTACT_HINT_RE: Final = re.compile(
    r"@|\+?\d[\d ()\-]{6,}\d|linkedin|github|https?://|www\.", re.I
)
_SPLIT_RE: Final = re.compile(r"\s*(?:&|\band\b|/|,|\|)\s*")
# Inline "Label: content" headings are accepted only for these labels: "Technologies:" or
# "Tools:" lines also occur inside project and job entries and must not open a section.
_INLINE_LABELS: Final = frozenset(
    {"skills", "technical skills", "key skills", "core skills", "soft skills", "languages",
     "language skills", "core competencies", "interpersonal skills"}
)  # fmt: skip


def normalize_heading(text: str) -> str:
    t = text.strip().rstrip(":").strip()
    t = _NORM_RE.sub(" ", t.casefold())
    return _SPACE_RE.sub(" ", t).strip()


def lookup_heading(text: str) -> tuple[CVSectionType, str | None] | None:
    """Exact lexicon lookup, with compound headings split on '&', 'and', '/'."""
    norm = normalize_heading(text)
    if norm in _HEADING_LOOKUP:
        return _HEADING_LOOKUP[norm], None
    norm_and = norm.replace("&", "and")
    if norm_and in _HEADING_LOOKUP:
        return _HEADING_LOOKUP[norm_and], None
    parts = [p for p in _SPLIT_RE.split(norm) if p]
    kinds = [_HEADING_LOOKUP[p] for p in parts if p in _HEADING_LOOKUP]
    if len(parts) >= 2 and len(kinds) == len(parts):
        ranked = sorted(dict.fromkeys(kinds), key=_compound_rank)
        second = ranked[1].value if len(ranked) > 1 else None
        return ranked[0], second
    return None


# Compound headings: types whose records carry more specific evidence win (Phase 4
# correction: "Courses & Certifications" was read as training). Unlisted types keep
# their order after these.
_COMPOUND_PRECEDENCE: Final = (
    CVSectionType.EXPERIENCE,
    CVSectionType.INTERNSHIPS,
    CVSectionType.EDUCATION,
    CVSectionType.CERTIFICATIONS,
    CVSectionType.PROJECTS,
    CVSectionType.SKILLS,
    CVSectionType.LANGUAGES,
)


def _compound_rank(kind: CVSectionType) -> int:
    try:
        return _COMPOUND_PRECEDENCE.index(kind)
    except ValueError:
        return len(_COMPOUND_PRECEDENCE)


@dataclass(slots=True)
class _Heading:
    line: Line
    kind: CVSectionType
    rules: list[str]
    inline_content_start: int | None  # SEC-003: content after "Heading:"
    heading_end: int
    font_size: float | None


class SectionDetector:
    """Implements the ``CVSectionClassifier`` contract on an ``ExtractionText``."""

    def __init__(self, config: ExtractionConfig) -> None:
        self.config = config

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=COMPONENT, version=VERSION)

    # ------------------------------------------------------------------ heading test
    def _looks_like_heading(self, line: Line) -> bool:
        text = line.content
        cfg = self.config.sections
        if not text or line.has_bullet or len(text) > cfg.max_heading_chars:
            return False
        if len(text.split()) > cfg.max_heading_words:
            return False
        if text[-1] in ".;,!?" or text[0].isdigit():
            return False
        return not (_DATE_HINT_RE.search(text) or _CONTACT_HINT_RE.search(text))

    @staticmethod
    def _structural(line: Line, body_size: float | None) -> bool:
        text = line.content
        letters = [c for c in text if c.isalpha()]
        caps = bool(letters) and all(c.isupper() for c in letters) and len(letters) >= 3
        bigger = (
            line.font_size is not None
            and body_size is not None
            and line.font_size > body_size * 1.08
        )
        return bool(line.is_heading_block or line.bold or caps or bigger or text.endswith(":"))

    def _heading(self, line: Line, body_size: float | None) -> _Heading | None:
        text = line.content
        # SEC-003: "Skills: Python, SQL" (label then content on the same line).
        if ":" in text and not text.endswith(":"):
            label, _, rest = text.partition(":")
            if rest.strip() and len(label.split()) <= 3:
                found = lookup_heading(label)
                is_lang = found is not None and found[0] is S.LANGUAGES
                if is_lang and not LANGUAGE_RE.search(rest):
                    return None  # "Languages: Python, Java" is a skill list line
                if found is not None and normalize_heading(label) in _INLINE_LABELS:
                    start = line.content_start
                    colon = start + len(label) + 1
                    rules = ["SEC-003"] + (["SEC-004"] if found[1] else [])
                    return _Heading(line, found[0], rules, colon, colon, line.font_size)
            return None
        if not self._looks_like_heading(line):
            return None
        found = lookup_heading(text)
        if found is not None:
            rules = ["SEC-001"] + (["SEC-004"] if found[1] else [])
            return _Heading(line, found[0], rules, None, line.end, line.font_size)
        if self._structural(line, body_size):
            norm = normalize_heading(text)
            for key, kind in _KEYWORDS:
                if key in norm:
                    return _Heading(line, kind, ["SEC-002"], None, line.end, line.font_size)
        return None

    # ------------------------------------------------------------------ detection
    def detect(self, text: ExtractionText, deadline: Deadline | None = None) -> list[CVSection]:
        sizes = sorted(ln.font_size for ln in text.lines if ln.font_size)
        body_size = sizes[len(sizes) // 2] if sizes else None
        headings: list[_Heading] = []
        for line in text.lines:
            if deadline is not None and line.index % 200 == 0:
                deadline.check()
            h = self._heading(line, body_size)
            if h is not None:
                headings.append(h)
        sections: list[CVSection] = []
        counter = 0

        def new_id() -> str:
            nonlocal counter
            counter += 1
            return f"sec-{counter:03d}"

        doc_end = len(text.text)
        first_start = headings[0].line.start if headings else doc_end
        top_lines = [ln for ln in text.lines if ln.end <= first_start]
        if top_lines:
            region = "\n".join(ln.text for ln in top_lines)
            is_contact = bool(_CONTACT_HINT_RE.search(region)) and headings
            sections.append(
                CVSection(
                    section_id=new_id(),
                    section_type=S.CONTACT if is_contact else S.UNCLASSIFIED,
                    char_start=top_lines[0].start,
                    char_end=top_lines[-1].end,
                    detection_rules=["SEC-020" if is_contact else "SEC-021"],
                    status=ExtractionStatus.CLEAR if is_contact else ExtractionStatus.UNKNOWN,
                )
            )
        parent: tuple[str, CVSectionType, float | None] | None = None
        for i, h in enumerate(headings):
            end_line = None
            nxt = headings[i + 1].line.start if i + 1 < len(headings) else doc_end
            content = [ln for ln in text.lines if h.line.start <= ln.start < nxt]
            end_line = content[-1].end if content else h.line.end
            parent_id: str | None = None
            rules = list(h.rules)
            if parent is not None:
                p_id, p_kind, p_size = parent
                smaller = (
                    h.font_size is not None and p_size is not None and h.font_size < p_size * 0.95
                )
                directly_after = (
                    sections
                    and sections[-1].section_id == p_id
                    and len(
                        [
                            ln
                            for ln in text.lines
                            if sections[-1].char_start <= ln.start < h.line.start
                        ]
                    )
                    == 1
                )
                if (h.kind is p_kind and directly_after) or (smaller and h.kind is not p_kind):
                    parent_id = p_id
                    rules.append("SEC-010")
            heading_text = text.text[h.line.content_start : h.heading_end].rstrip(": ")
            evidence = text.evidence(
                h.line.content_start,
                h.heading_end,
                method="heading_rule",
                extractor=COMPONENT,
                version=VERSION,
                rule_id=rules[0],
                section=h.kind.value,
            )
            section = CVSection(
                section_id=new_id(),
                section_type=h.kind,
                heading=heading_text or None,
                char_start=h.line.start,
                char_end=max(end_line, h.line.end),
                parent_section_id=parent_id,
                detection_rules=rules,
                status=ExtractionStatus.CLEAR,
                evidence=[evidence],
            )
            sections.append(section)
            if parent_id is None:
                parent = (section.section_id, h.kind, h.font_size)
        return sections


def section_for(sections: list[CVSection], offset: int) -> CVSection | None:
    """Innermost section containing ``offset``."""
    best: CVSection | None = None
    for s in sections:
        if s.char_start <= offset <= s.char_end and (
            best is None or s.char_start >= best.char_start
        ):
            best = s
    return best
