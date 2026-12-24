"""Corrected reading of skill levels, degrees and certificates in CVs (step 8.5).

Used only with ``corrections.cv_records`` (extraction configuration 1.1.0). Wording is kept as
written: a level is never turned into a number, and passing one exam of three, or an exam whose
certificate is not mentioned, is never reported as a completed certificate.
Documentation: docs/CV_EXTRACTION_CORRECTIONS.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from ats_engine.domain.cv import CertificationStatus, SkillContext
from ats_engine.extraction.text import NUMBER, number

# ------------------------------------------------------------------------------- skill levels
_KNOWS: Final = r"(?:\s+(?:working\s+)?(?:knowledge|understanding|proficiency|skills?|user|level))?"
LEVEL: Final = (
    r"(?:currently\s+learning|still\s+learning|learning(?:\s+at\s+the\s+moment)?|familiar(?:ity)?|"
    r"(?:(?:very|highly|quite|fairly)\s+)?(?:beginner|novice|elementary|basics?|pre-intermediate|"
    r"(?:(?:upper|lower)[- ])?intermediate|competent|good|strong|solid|excellent|advanced|"
    r"proficient|expert|confident|fluent)" + _KNOWS + r"|working\s+knowledge)"
)
_AFTER_NAME_RE: Final = re.compile(
    rf"(?:\s+(?:skills?|proficiency))?(?:\s*[:|(\u2013\u2014-]|\t|\s{{2,}})\s*(?:at\s+)?(?:an?\s+)?"
    rf"(?P<l>{LEVEL})(?=\s*(?:[),.;|/\t]|$))",
    re.I,
)
_BEFORE_NAME_RE: Final = re.compile(
    rf"\b(?P<l>{LEVEL})\s+(?:(?:level|knowledge|understanding|user|command|skills?)\s+)?"
    r"(?:(?:of|in|with)\s+)?$",
    re.I,
)
_LABEL_RE: Final = re.compile(
    rf"\s*(?:[\u2022*-]\s*)?(?P<l>{LEVEL})\s*(?:with\s*)?[:|\u2013\u2014-]\s", re.I
)
_IN_NAME_RE: Final = re.compile(r"(?P<l>advanced|basic|intermediate)\s", re.I)
_ONLY_LEVEL_RE: Final = re.compile(rf"\s*[(\u2013\u2014-]?\s*(?P<l>{LEVEL})\s*[).]?\s*$", re.I)


@dataclass(slots=True)
class StatedLevel:
    text: str  # as written
    start: int
    end: int
    in_entry: bool  # stands in the list entry of the skill, not in a sentence

    @property
    def context(self) -> SkillContext | None:
        """ "Familiar" and "learning" say less than having the skill."""
        word = self.text.casefold()
        if "learning" in word:
            return SkillContext.LEARNING
        return SkillContext.UNCERTAIN if word.startswith("familiar") else None


def level_follows(rest: str) -> bool:
    """Is the text after "Jira:" a level, so that "Jira" is the skill and not a category?"""
    return _AFTER_NAME_RE.match(":" + rest) is not None


def stated_level(
    src: str, line: tuple[int, int], name: tuple[int, int], following: tuple[int, int] | None
) -> StatedLevel | None:
    """The level the CV states for the skill at ``name``: behind it, in the label of its line,
    in front of it, or alone on the next line."""
    after = _AFTER_NAME_RE.match(src, name[1], line[1])
    if after:
        return StatedLevel(after["l"], *after.span("l"), in_entry=True)
    label = _LABEL_RE.match(src, line[0], name[0])
    if label:
        return StatedLevel(label["l"], *label.span("l"), in_entry=True)
    if inside := _IN_NAME_RE.match(src, *name):  # "Advanced Excel" is an alias of Excel
        return StatedLevel(inside["l"], *inside.span("l"), in_entry=False)
    lead = max(line[0], name[0] - 60)
    before = _BEFORE_NAME_RE.search(src, lead, name[0])
    if before:
        return StatedLevel(before["l"], *before.span("l"), in_entry=False)
    alone = not src[line[0] : name[0]].strip(" *-\u2022") and not src[name[1] : line[1]].strip()
    below = _ONLY_LEVEL_RE.match(src, *following) if alone and following else None
    if below:
        return StatedLevel(below["l"], *below.span("l"), in_entry=True)
    return None


# ----------------------------------------------------------------------------------- degrees
_DEGREE_NAME_RE: Final = re.compile(
    r"\s*(?:Science|Arts|Engineering|Technology|Commerce|Education|Philosophy)"
    r"(?:\s*\((?:Hons|Honours|Honors)\))?\s+(?=in\s)|\s*\(?(?:[AO]/L|(?:Advanced|Ordinary) Level)\)?",
    re.I,
)
_SUBJECT_RE: Final = re.compile(
    r"[A-Z][A-Za-z&'-]*(?:\s+(?:and|&|of|in|with|[A-Z][A-Za-z&'-]*)){0,6}"
)
_NOT_SUBJECT_RE: Final = re.compile(
    r"\b(?:university|college|institute|school|academy|polytechnic|campus|currently|pursuing|"
    r"reading|studying|completed|expected|graduated|enrolled|part[- ]time|full[- ]time|degree|"
    r"first|second|honou?rs|my|the|a|an)\b",
    re.I,
)
_AT_RE: Final = re.compile(
    r"\b(?:at|from)\s+(?:the\s+)?(?P<i>[A-Z][\w&'. -]{2,80}?)(?=\s*(?:$|[,(|.;]))"
)


def without_status(text: str) -> str:
    """ "Southmere University (did not complete)" names the university."""
    return re.sub(r"\s*\([^()]{0,60}\)\s*$", "", text) or text


def degree_name_end(text: str, end: int) -> int:
    """ "Bachelor of | Science in Information Technology": the field stands behind "Science"."""
    m = _DEGREE_NAME_RE.match(text, end)
    return m.end() if m else end


def subject_before(text: str) -> str | None:
    """The subject in "Computer Science BSc (Hons)"."""
    value = text.strip(" ,-\u2013\u2014:|(")
    if _SUBJECT_RE.fullmatch(value) and not _NOT_SUBJECT_RE.search(value):
        return value
    return None


def institution_in(text: str) -> str | None:
    m = _AT_RE.search(text)
    return m["i"].strip() if m else None


# ------------------------------------------------------------------------------ certificates
ExamResult = Literal["passed", "partial", "failed"]
_PART: Final = r"(?:papers?|exams?|examinations?|modules?|units?|levels?|parts?|tests?)"
_SOME_OF_RE: Final = re.compile(
    rf"\b(?P<n>{NUMBER})\s+(?:out\s+)?of\s+(?:the\s+)?(?P<m>{NUMBER})\s+(?:[\w-]+\s+){{0,2}}{_PART}\b",
    re.I,
)
_PARTLY_RE: Final = re.compile(
    rf"\b(?:partly|partially)\s+(?:completed|qualified)\b|\bpart[- ]qualified\b|"
    rf"\b{_PART}\s+(?:remaining|outstanding|to\s+go)\b",
    re.I,
)
_PASSED_RE: Final = re.compile(
    rf"\bpass(?:ed)?\b.{{0,90}}\b{_PART}\b|\b{_PART}\s*(?:[:(\u2013\u2014-]\s*)?passed\b", re.I
)
_FAILED_RE: Final = re.compile(rf"\bfailed\b.{{0,90}}\b{_PART}\b|\b{_PART}\s+failed\b", re.I)
_LAPSED_RE: Final = re.compile(
    r"\b(?:expired|lapsed|no longer (?:valid|current|active)|not renewed|out of date)\b", re.I
)
_AWARDED_RE: Final = re.compile(
    r"\b(?:certified since|awarded|certificate (?:issued|received))\b", re.I
)
_STUDYING_RE: Final = re.compile(
    r"\b(?:currently (?:studying|preparing|pursuing|enrolled)|enrolled (?:in|on)|"
    r"work(?:ing)? towards?|(?:studying|preparing|sitting) for|booked for)\b",
    re.I,
)
_LEAD_RE: Final = re.compile(
    r"^(?:i\s+)?(?:(?:am|have|also|currently|recently|successfully|now)\s+)*"
    r"(?:passed|failed|preparing for|studying for|working towards?|pursuing|enrolled (?:in|on)|"
    r"completed|obtained|earned|achieved|gained|awarded|holds?|holding)\s+(?:(?:the|an?|my|all)\s+)?",
    re.I,
)
_TAIL_RE: Final = re.compile(
    r"\s*(?:(?:[,:(\u2013\u2014]|\s-)\s*(?:.*\b(?:papers?|exams?|modules?|lapsed|expired|valid|"
    r"renewed|passed)\b.*))$|\s+(?:exam(?:ination)?s?|qualification)(?:\s+(?:in|on))?\s*$",
    re.I,
)


def certificate_state(text: str) -> tuple[CertificationStatus, ExamResult | None] | None:
    """Status and exam result where the wording says more than "certified" or "in progress"."""
    if _LAPSED_RE.search(text):
        return CertificationStatus.EXPIRED, None
    if m := _SOME_OF_RE.search(text):
        if number(m["n"]) < number(m["m"]):
            return CertificationStatus.IN_PROGRESS, "partial"
        return CertificationStatus.UNKNOWN, "passed"
    if _PARTLY_RE.search(text):
        return CertificationStatus.IN_PROGRESS, "partial"
    if _STUDYING_RE.search(text):
        return CertificationStatus.IN_PROGRESS, None
    if _FAILED_RE.search(text):
        return CertificationStatus.UNKNOWN, "failed"
    if _PASSED_RE.search(text) and not _AWARDED_RE.search(text):
        return CertificationStatus.UNKNOWN, "passed"
    return None


def certificate_name(name: str) -> str:
    """Without "Passed the ... exam" or ": two of three papers passed" around it."""
    return _TAIL_RE.sub("", _LEAD_RE.sub("", name)).strip(" ,:-\u2013\u2014") or name


_WORD: Final = r"(?-i:[A-Z0-9])[\w+#./&'()-]*"
# A sentence of the candidate about an own certificate. "Hold the PMP certificate" without "I"
# may be a copied requirement, and "helped clients obtain ISO 27001" is about somebody else.
PROSE_CERT_RE: Final = re.compile(
    r"(?:(?:^|(?<=[.;:!?,]\s)|(?<=\band\s))(?:[\u2022*-]\s*)?"
    r"(?:(?:I(?:\s+am|\s+have|\s+also|\s+currently|\s+recently|\s+successfully|'m|'ve){0,3}\s+"
    r"(?:hold|holding|earned|obtained|achieved|gained|passed|completed|been\s+awarded|working\s+towards?|"
    r"studying\s+for|preparing\s+for|pursuing))|"
    r"(?:(?:currently|recently|successfully|also)\s+)?(?:holds|holding|earned|obtained|achieved|gained|"
    r"passed|completed|awarded|working\s+towards?|studying\s+for|preparing\s+for|pursuing)))"
    rf"\s+(?:(?:the|an?|my)\s+)?(?:(?:valid|current)\s+)?(?P<n>(?!\d){_WORD}(?:\s+(?:{_WORD}|of|in|for|and)){{0,7}}?)"
    r"\s+(?:certifications?|certificates?|qualification|licen[cs]e|accreditation|exam(?:ination)?)\b(?!\s+(?:renewals?|applications?|process\w*|audits?|holders?))"
    r"[^.;\n]{0,40}?(?=\s+and\s+|[.;,]|$)"
    rf"|\bI(?:'m|\s+am)\s+an?\s+(?P<t>(?:{_WORD}\s+)?(?-i:Certified|Chartered)(?:\s+{_WORD}){{1,4}})",
    re.I | re.M,
)
