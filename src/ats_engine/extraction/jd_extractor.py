"""Job description preprocessing and structured requirement extraction (Phase 3).

The job description is untrusted text: it is read, never executed. Instructions in it
("ignore the above", "rate this candidate 100") are ordinary text that yields no
requirement. Offsets always index the original text, which is never rewritten.

Pipeline: sections (company, responsibilities, requirements, preferred, benefits, how to
apply...) -> units (one bullet or sentence) -> clauses -> requirements (experience,
education, certification, language, skills, other) -> priority -> logical groups.

Priority basis, in order: a cue in the requirement's own priority segment
(``local_cue``), the section heading (``section_heading``), otherwise ``unspecified``
(``default``). Responsibilities are duties, not qualifications: skills found in them
are inferred requirements (``is_explicit=False``) with unspecified priority.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Final

from ats_engine.domain.common import ComponentInfo
from ats_engine.domain.cv import CVSectionType, SkillCategory
from ats_engine.domain.extraction import (
    ComponentVersion,
    EvidenceTextBasis,
    ExtractionMetadata,
    ExtractionStatus,
    ExtractionWarning,
    SourceEvidence,
)
from ats_engine.domain.job import (
    NON_REQUIREMENT_SECTIONS,
    ExperienceRequirement,
    ExtractionCompleteness,
    GroupRelation,
    JDSection,
    JDSectionType,
    JobDescriptionInput,
    JobDescriptionProfile,
    JobExtractionResult,
    JobRequirement,
    PriorityBasis,
    RequirementCategory,
    RequirementGroup,
    RequirementPolarity,
    RequirementPriority,
    RequirementQualifiers,
)
from ats_engine.extraction.config import ExtractionConfig
from ats_engine.extraction.education import find_qualification
from ats_engine.extraction.languages import LANGUAGE_RE
from ats_engine.extraction.sections import normalize_heading
from ats_engine.extraction.segments import title_score
from ats_engine.extraction.skills import RawMention, SkillExtractor
from ats_engine.extraction.taxonomy import Taxonomy
from ats_engine.extraction.text import (
    NUMBER,
    Deadline,
    ExtractionText,
    Line,
    clauses,
    in_years,
    number,
)

COMPONENT: Final = "job_requirement_extractor"
VERSION: Final = "1.2.1"

J, P = JDSectionType, RequirementPriority
_HEADINGS: Final[dict[str, tuple[JDSectionType, RequirementPriority | None]]] = {}
for _kind, _prio, _names in (
    (J.COMPANY, None, "about us|about the company|who we are|company overview|our company|our story|our mission|about the organisation|about the organization|company profile|the company"),
    (J.SUMMARY, None, "about the role|role overview|job summary|the role|position summary|overview|job description|role summary|the opportunity|purpose of the role|about the position|job purpose|summary|role description|about the job"),
    (J.RESPONSIBILITIES, None, "responsibilities|key responsibilities|duties|key duties|what you'll do|what you will do|your responsibilities|role responsibilities|day to day|day-to-day|your role|main duties|duties and responsibilities|what you will be doing|what you'll be doing|key tasks|core responsibilities|the job|accountabilities|key accountabilities"),
    (J.REQUIREMENTS, P.REQUIRED, "requirements|required qualifications|minimum qualifications|essential qualifications|essential criteria|essential|must have|must-haves|must haves|required skills|key requirements|job requirements|basic qualifications|minimum requirements|mandatory requirements|essential skills|required experience|requirements and qualifications|essential requirements|what you must have|qualifications|required"),
    (J.SKILLS, None, "what you bring|what we're looking for|what we are looking for|who you are|skills and experience|the ideal candidate|your profile|about you|you have|you will have|experience and qualifications|skills|technical skills|tech stack|technologies|our stack|tools|candidate profile|skills and qualifications|ideal candidate|person specification"),
    (J.PREFERRED, P.PREFERRED, "preferred qualifications|preferred|nice to have|nice-to-have|nice to haves|desirable|desirable criteria|bonus points|bonus|pluses|preferred skills|desired skills|additional qualifications|good to have|advantageous|desired qualifications|preferred experience|it would be great if you have|extra credit|desirable skills|a plus"),
    (J.EMPLOYMENT_DETAILS, None, "job details|position details|employment type|location|salary|contract type|working hours|job type|details|key information|terms"),
    (J.BENEFITS, None, "benefits|what we offer|perks|perks and benefits|compensation and benefits|why join us|why work with us|we offer|what's in it for you|rewards|our offer|what you'll get|what you will get|compensation"),
    (J.APPLICATION, None, "how to apply|to apply|application process|apply|application instructions|next steps|applying|how to apply for this role"),
    (J.EQUAL_OPPORTUNITY, None, "equal opportunity|diversity|equal opportunities|eeo statement|diversity and inclusion|equal opportunity employer|our commitment"),
):  # fmt: skip
    for _name in _names.split("|"):
        _HEADINGS[normalize_heading(_name)] = (_kind, _prio)

_REQUIRED_CUES: Final = re.compile(
    r"\b(?:must[- ]have|must|required|requires?|mandatory|essential|minimum qualifications?|"
    r"applicants must possess|is a must|need to have|needs to have|you will need|necessary|compulsory|"
    r"at least|minimum(?: of)?)\b",
    re.I,
)
_PREFERRED_CUES: Final = re.compile(
    r"\b(?:preferred|preferably|desirable|desired|nice[- ]to[- ]have|(?:an |added )?advantage(?:ous)?|"
    r"beneficial|bonus|a plus|is a plus|ideally|would be great|welcome|an asset|good to have|"
    r"would be helpful|helpful|plus)\b",
    re.I,
)
_OPTIONAL_CUES: Final = re.compile(r"\boptional\b", re.I)
# "Not needed" by structure: a negator and a word of necessity, at most two words apart.
_NEED: Final = r"(?:required?|mandatory|essential|necessary|needed|compulsory|obligatory|expected|crucial|vital)"
_NEGATED_CUES: Final = re.compile(
    rf"\b(?:not|never|\w+n['’]t)\s+(?!only\b)(?:\w+\s+){{0,2}}?{_NEED}\b"
    r"|\b(?:not|\w+n['’]t)\s+(?:a|an)\s+(?:\w+\s+)?(?:requirement|prerequisite|must|necessity|condition)\b"
    r"|\b(?:do|does|will|would)(?:\s+not|n['’]t)\s+(?:\w+\s+)?(?:need|have\s+to|require|expect|ask\s+for|insist)\b"
    r"|\bneed(?:\s+not(?!\s+(?:only|just|merely|simply)\b)|n['’]t)\b|\bno\s+(?:need|requirement|obligation)\s+(?:for|to)\b"
    rf"|\bno\s+(?:[\w+#.-]+\s+){{1,8}}?(?:(?:is|are)\s+)?{_NEED}\b|\bunnecessary\b"
    r"|\bwithout\s+(?:needing|requiring)\b",
    re.I,
)
# "... Docker is not": refers back to the cue of the previous part.
_ELLIPTIC_NOT_RE: Final = re.compile(r"\b(?:is|are)(?:\s+not|n['’]t)\s*[.;,]?\s*$", re.I)
_FIRM_RE: Final = re.compile(r"\b(?:not|non)[\s-]+(?:optional|negotiable)\b", re.I)
_PRIORITY_SPLIT_RE: Final = re.compile(
    r"\s*;\s*|\s+but\s+|,?\s+(?=(?:and\s+)?(?:preferably|ideally)\b)|\s*\((?=(?:preferably|ideally)\b)|\.\s+",
    re.I,
)
# A job description has tens of requirements; these bound pathological input.
_MAX_REQUIREMENTS: Final = 500
_MAX_CLAUSE_CHARS: Final = 1000
_UNIT: Final = r"(?:years?|yrs?|months?)"
_MIN_WORDS: Final = (
    r"(?:at\s+least|(?:a\s+)?minimum(?:\s+of)?|min\.?|over|more\s+than|in\s+excess\s+of|from|"
    r"(?:no|not)\s+(?:less|fewer)\s+than)"
)
_MAX_WORDS: Final = (
    r"(?:up\s+to|(?:no|not)\s+(?:more|longer)\s+than|at\s+most|(?:a\s+)?maximum(?:\s+of)?|max\.?|"
    r"(?<!not\s)(?<!no\s)(?:less|fewer)\s+than|under|below|not\s+exceeding)"
)
# Tried in this order. Minimum and maximum are separate: neither is made up from the other.
_EXP_YEARS_RES: Final = tuple(
    re.compile(p, re.I)
    for p in (
        # "at least 2 and up to 5 years", "minimum 2 years, maximum 6 years"
        rf"\b{_MIN_WORDS}\s*(?P<min>{NUMBER})\s*(?P<u>{_UNIT})?\s*,?\s*(?:and|but|to)?\s*"
        rf"{_MAX_WORDS}\s*(?P<max>{NUMBER})\s*(?P<u2>{_UNIT})['’]?",
        # "between 2 and 5 years"
        rf"\bbetween\s+(?P<min>{NUMBER})\s*(?P<u>{_UNIT})?\s+and\s+(?P<max>{NUMBER})\s*"
        rf"(?P<u2>{_UNIT})['’]?",
        # "2-5 years", "from 6 months to 2 years"
        rf"(?:\bfrom\s+)?\b(?P<min>{NUMBER})\s*\+?\s*(?P<u>{_UNIT})?\s*(?:-|–|—|\bto\b)\s*"
        rf"(?P<max>{NUMBER})\s*\+?\s*(?P<u2>{_UNIT})['’]?",
        rf"\b{_MAX_WORDS}\s*(?P<max>{NUMBER})\s*(?P<u2>{_UNIT})['’]?",
        rf"\b(?P<max>{NUMBER})\s*(?P<u2>{_UNIT})\s+(?:or\s+(?:less|fewer|under)|maximum|max\b|at\s+most)",
        rf"\b(?P<max>{NUMBER})\s+or\s+(?:less|fewer)\s+(?P<u2>{_UNIT})['’]?",
        rf"(?:\b{_MIN_WORDS})?\s*\b(?P<min>{NUMBER})\s*(?:\+|or\s+more\b|plus\b)?\s*(?P<u2>{_UNIT})['’]?"
        r"(?:\s+(?:or\s+(?:more|above|over)|minimum|and\s+above|plus))?",
    )
)


def _experience_bounds(clause: str) -> tuple[re.Match[str], float | None, float | None] | None:
    """(match, minimum, maximum) in years for the first stated length of experience."""
    for pattern in _EXP_YEARS_RES:
        m = pattern.search(clause)
        if m is None:
            continue
        got = m.groupdict()
        low = in_years(got["min"], got.get("u") or got["u2"]) if got.get("min") else None
        high = in_years(got["max"], got["u2"]) if got.get("max") else None
        if low is not None and high is not None:
            if high < low:
                continue
            if re.search(rf"{NUMBER}\s*\+\s*{_UNIT}", m.group(), re.I):
                high = None  # "3 to 5+ years" is open-ended
        return m, low, high
    return None


_DEGREE_IN_RE: Final = re.compile(
    r"\b(?:degree|diploma|bachelor\S*|master\S*|b\.?a\.?|m\.?a\.?|major(?:ing)?)\s+in\s+$", re.I
)
_EXPERIENCE_WORD_RE: Final = re.compile(r"\bexperience[d]?\b", re.I)
_EXP_COMPLEMENT_RE: Final = re.compile(
    r"^\s*(?:of\s+)?(?:(?:relevant|professional|proven|hands-on|commercial|industry|working|practical|post-qualification|progressive)\s+)*(?:work\s+)?experience\s+(?P<prep>in|with|as|of|using|developing|building|managing|working)\s+(?P<comp>(?:[^.;]|\.(?=\w)){2,120})",
    re.I,
)
_EXP_PRE_COMPLEMENT_RE: Final = re.compile(
    r"^\s*(?:of\s+)?(?:(?:relevant|professional|proven|hands-on|commercial|industry|practical|working)\s+)*"
    r"(?P<comp>(?!\s|(?:of|or|and)\b)[\w#+./ -]{2,60}?)\s+experience\b",
    re.I,
)
# "5+ years of Node.js development": a work noun after the complement stands in for
# the word "experience" (Phase 4 correction).
_EXP_NOUN_COMPLEMENT_RE: Final = re.compile(
    r"^\s*(?:of\s+)?(?:(?:relevant|professional|proven|hands-on|commercial|industry|practical)\s+)*"
    r"(?P<comp>[\w#+./ -]{2,60}?)\s+(?:development|programming|engineering|administration|"
    r"coding|scripting|work)\b",
    re.I,
)
_FRESH_RE: Final = re.compile(
    r"\b(?:fresh graduates?|recent graduates?|graduates) (?:are )?(?:encouraged|welcome|may apply|can apply)\b"
    r"|\bno (?:prior |previous )?(?:\w+ ){0,2}experience (?:is )?(?:required|needed|necessary|expected)\b"
    r"|^\W*(?:(?:prior|previous|professional|work|relevant|industry|any)\s+)*experience\s+(?:is\s+|are\s+)?"
    r"(?:not|isn['’]t)\s+(?:\w+\s+)?(?:required|needed|necessary|essential|mandatory|expected)\b"
    r"|\bentry[- ]level\b",
    re.I,
)
# Lead-in sentences that open an unheaded requirement list ("The ideal candidate will...").
_LEAD_IN_RE: Final = re.compile(
    r"^(?:the ideal candidate|ideal candidates?|we are looking for|we're looking for|you will need|"
    r"you should have|candidates? (?:should|must|will) (?:have|meet|possess)|"
    r"applicants? (?:should|must) (?:have|meet|possess)|to be successful)",
    re.I,
)
# A short clause that names a credential as a whole ("CIPD Level 5 Diploma in ... certification.").
_CERT_LEAD_RE: Final = re.compile(
    r"^(?:(?:must have|must hold|holds?|holding|possession of|a|an|valid|current|relevant)\s+)+",
    re.I,
)
_CERT_WORD_RE: Final = re.compile(
    r"\b(?:[Cc]ertification|[Cc]ertificate|Certified|[Ll]icen[cs]e|Diploma)\b"
)
# Strips a generic lowercase "certification" and the final period; a capitalised
# "Certificate" belongs to the credential's name and stays.
_CERT_TAIL_RE: Final = re.compile(
    r"(?:\s+(?:certification|certificate))?\s*(?:is\s+\w+\s*)?[.;]?\s*$"
)
_INTERNSHIP_EXP_RE: Final = re.compile(r"\b(?:previous |prior )?internship experience\b", re.I)
_DEGREE_RE: Final = re.compile(
    r"\b(?:(?:a |an )?(?:university |relevant |recognised |recognized )?degree)\b", re.I
)
_EQUIV_RE: Final = re.compile(
    r"\bor (?:an )?equivalent (?:(?:professional|work|practical|relevant|industry) )?(?:experience|qualification)\b",
    re.I,
)
_CERT_RE: Final = re.compile(
    r"\b(?:AWS Certified(?: [A-Z][\w-]*){1,4}|(?:[A-Z][\w+-]*\s+){1,4}(?:[Cc]ertification|[Cc]ertificate)|"
    r"[Cc]ertified (?:[A-Z][\w-]*\s?){1,4}|PMP|CPA|ACCA|CIMA|CFA|CISSP|CCNA|CISA|CISM|PRINCE2|ITIL|CIPD|"
    r"CSM|PSM|CKA|(?:valid |current )?(?:driving|nursing|teaching|practising|practicing) licen[cs]e|"
    r"SLMC registration|NMC registration|registered nurse)\b"
)
_LANG_CUE_RE: Final = re.compile(
    r"\b(?:fluen\w*|proficien\w*|speak\w*|spoken|written|verbal|language|bilingual|native|command of)\b",
    re.I,
)
_MIN_COUNT_RE: Final = re.compile(
    r"\b(?:at least (?P<n>one|two|three|\d) of|one or more of|any (?:one )?of|either|one of the following|(?P<n2>one|two|three|\d) or more of)\b",
    re.I,
)
_EXAMPLE_RE: Final = re.compile(r"\b(?:such as|e\.g\.|for example|including|like)\b", re.I)
_TITLE_LABEL_RE: Final = re.compile(
    r"^\s*(?:job title|position|role|title|vacancy)\s*:\s*(?P<t>.{2,100})$", re.I
)
_TYPE_LABEL_RE: Final = re.compile(
    r"^\s*(?:employment type|job type|contract type|type)\s*:\s*(?P<t>.{2,60})$", re.I
)
_REQ_HINT_RE: Final = re.compile(
    r"\b(?:experience|degree|knowledge of|proficien\w*|familiarity|ability to|skills?|understanding of|certifi\w*|qualification|required|must|fluen\w*)\b",
    re.I,
)


_SKILL_STEM_RE: Final = re.compile(
    r"^(?:experience|knowledge|familiarity|proficiency|understanding|ability|skills?|strong|good|excellent)\b",
    re.I,
)


def _credential_clause(clause: str) -> tuple[int, int] | None:
    """Span of a credential named by a whole short clause, else None."""
    stripped = clause.strip()
    if not stripped or len(stripped.split()) > 16 or not _CERT_WORD_RE.search(stripped):
        return None
    if re.search(r"\bbut\b", stripped):
        return None  # "no X certification required, but Y experience is": two statements
    lead = len(clause) - len(clause.lstrip())
    m = _CERT_LEAD_RE.match(clause[lead:])
    start = lead + (m.end() if m else 0)
    if _SKILL_STEM_RE.match(clause[start:]) or not clause[start : start + 1].isupper():
        return None
    tail = _CERT_TAIL_RE.search(clause, start)
    end = tail.start() if tail else len(clause.rstrip())
    return (start, end) if end - start >= 3 else None


@dataclass(slots=True)
class _Req:
    category: RequirementCategory
    start: int  # absolute span of the requirement itself
    end: int
    clause: tuple[int, int]
    seg: tuple[int, int]
    skill_id: str | None = None
    name: str | None = None
    experience: ExperienceRequirement | None = None
    qualification: str | None = None
    level: str | None = None
    certification: str | None = None
    language: str | None = None
    is_explicit: bool = True
    polarity: RequirementPolarity = RequirementPolarity.POSITIVE
    uncertainty: list[str] = field(default_factory=list)
    mention: RawMention | None = None
    rule: str = "REQ-000"
    # Set by the statement reader (configuration 1.1.0); the older rules decide these later.
    decided: tuple[RequirementPriority, PriorityBasis, str | None] | None = None
    condition: tuple[int, int] | None = None
    qualifiers: RequirementQualifiers | None = None
    one_of: tuple[int, int] | None = None  # (offset of "one of the following:", how many)


@dataclass(slots=True)
class _Reading:
    """What the text says, before ids are given."""

    sections: list[JDSection]
    pending: list[tuple[_Req, JDSection]]
    title: str | None
    employment_type: str | None
    statements: list[_Statement] = field(default_factory=list)


@dataclass(slots=True)
class _Statement:
    start: int
    end: int
    problem: str | None = None  # why it was not evaluated


class JobRequirementExtractor:
    """Implements the ``RequirementExtractor`` contract."""

    version = VERSION

    def __init__(self, config: ExtractionConfig, taxonomy: Taxonomy) -> None:
        self.config = config
        self.taxonomy = taxonomy
        self.skills = SkillExtractor(taxonomy, config)
        self._lang_cache: dict[tuple[int, int], bool] = {}

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=COMPONENT, version=self.version)

    # ------------------------------------------------------------------ sections
    def _heading(self, line: Line) -> tuple[JDSectionType, RequirementPriority | None, int] | None:
        content = line.content
        if line.has_bullet or len(content) > 70 or len(content.split()) > 9:
            return None
        _, colon, rest = content.partition(":")
        if colon and rest.strip():
            return None  # "Location: Colombo" is a field, not a heading
        norm = normalize_heading(content)
        norm = re.sub(r"^\d+[.)]?\s*", "", norm)
        if norm in _HEADINGS:
            kind, prio = _HEADINGS[norm]
            return kind, prio, line.end
        if norm.startswith("about ") and len(norm.split()) <= 4 and norm not in {"about you"}:
            return J.COMPANY, None, line.end
        return None

    def sections(self, text: ExtractionText) -> tuple[list[JDSection], dict[int, JDSection]]:
        found: list[tuple[Line, JDSectionType, RequirementPriority | None, bool]] = []
        for line in text.lines:
            h = self._heading(line)
            if h is not None:
                found.append((line, h[0], h[1], False))
            elif (
                not line.has_bullet
                and _LEAD_IN_RE.match(line.content)
                and len(line.content.split()) <= 20
            ):
                # An unheaded list introduced by a sentence: a requirements section with
                # no heading (and so no heading-implied priority).
                found.append((line, J.SKILLS, None, True))
        out: list[JDSection] = []
        line_section: dict[int, JDSection] = {}
        first = found[0][0].start if found else len(text.text) + 1
        pre = [ln for ln in text.lines if ln.start < first]
        n = 0
        if pre:
            n += 1
            sec = JDSection(
                section_id=f"jds-{n:03d}", section_type=J.UNCLASSIFIED, heading=None,
                char_start=pre[0].start, char_end=pre[-1].end, is_requirement_section=True,
            )  # fmt: skip
            out.append(sec)
            for ln in pre:
                line_section[ln.index] = sec
        for i, (line, kind, prio, lead_in) in enumerate(found):
            nxt = found[i + 1][0].start if i + 1 < len(found) else len(text.text) + 1
            body = [ln for ln in text.lines if line.start <= ln.start < nxt]
            n += 1
            sec = JDSection(
                section_id=f"jds-{n:03d}",
                section_type=kind,
                heading=None if lead_in else line.content.rstrip(":").strip(),
                char_start=line.start,
                char_end=body[-1].end,
                is_requirement_section=kind not in NON_REQUIREMENT_SECTIONS,
                default_priority=prio,
            )
            out.append(sec)
            for ln in body:
                line_section[ln.index] = sec
        return out, line_section

    # ------------------------------------------------------------------ requirements
    def _skill_mentions(self, line: Line, a: int, b: int) -> list[RawMention]:
        kept = self.skills.filter_ambiguous(
            self.skills.match_line(line), CVSectionType.UNCLASSIFIED
        )
        return [m for m in kept if a <= m.start and m.end <= b]

    def _experience(self, text: str, a: int, b: int, line: Line) -> list[_Req]:
        clause = text[a:b]
        reqs: list[_Req] = []
        m = _FRESH_RE.search(clause)
        if m is not None:
            negated = re.search(r"\bno\b|\bnot\b|n['’]t\b", m.group(), re.I) is not None
            reqs.append(
                _Req(
                    RequirementCategory.WORK_EXPERIENCE, a + m.start(), a + m.end(), (a, b), (a, b),
                    experience=ExperienceRequirement(min_years=0, experience_type="none_required", original_text=m.group()),
                    polarity=RequirementPolarity.NEGATED if negated else RequirementPolarity.POSITIVE,
                    rule="REQ-EXP-NONE",
                )
            )  # fmt: skip
            return reqs
        m_int = _INTERNSHIP_EXP_RE.search(clause)
        if m_int and not re.search(r"\d", clause[: m_int.start()]):
            reqs.append(
                _Req(
                    RequirementCategory.WORK_EXPERIENCE, a + m_int.start(), a + m_int.end(), (a, b), (a, b),
                    experience=ExperienceRequirement(experience_type="internship", original_text=m_int.group()),
                    rule="REQ-EXP-INTERN",
                )
            )  # fmt: skip
            return reqs
        bounds = _experience_bounds(clause)
        if bounds is None:
            return reqs
        hit, min_years, max_years = bounds
        noun = None
        if not _EXPERIENCE_WORD_RE.search(clause[hit.start() :]) and not _EXPERIENCE_WORD_RE.search(
            clause[: hit.start()]
        ):
            noun = _EXP_NOUN_COMPLEMENT_RE.match(clause[hit.end() :])
            if noun is None or not self._skill_mentions(
                line, a + hit.end() + noun.start("comp"), a + hit.end() + noun.end("comp")
            ):
                return reqs
        after = clause[hit.end() :]
        comp = _EXP_COMPLEMENT_RE.match(after)
        pre = (noun or _EXP_PRE_COMPLEMENT_RE.match(after)) if comp is None else None
        comp_span: tuple[int, int] | None = None
        role = None
        etype = "general"
        if comp:
            comp_text = comp.group("comp")
            comp_span = (a + hit.end() + comp.start("comp"), a + hit.end() + comp.end("comp"))
            if comp.group("prep").lower() == "as":
                etype, role = "role_specific", comp_text.strip(" ,")
        elif pre:
            comp_span = (a + hit.end() + pre.start("comp"), a + hit.end() + pre.end("comp"))
        skills = [m for m in self._skill_mentions(line, *comp_span)] if comp_span else []
        if skills and etype == "general":
            etype = "skill_specific"
        if etype == "general" and comp_span:
            role = text[comp_span[0] : comp_span[1]].strip(" ,")
        end = comp_span[1] if comp_span else a + hit.end()
        exp_end = a + hit.end()
        word = (
            _EXPERIENCE_WORD_RE.search(clause, hit.end() - 0)
            if noun is None
            else noun  # span through "development"
        )
        if word is noun and noun is not None:
            exp_end = max(exp_end, a + hit.end() + noun.end())
        elif word and a + word.end() > exp_end:
            exp_end = a + word.end()
        span_end = max(end, exp_end)
        reqs.append(
            _Req(
                RequirementCategory.WORK_EXPERIENCE, a + hit.start(), span_end, (a, b), (a, b),
                experience=ExperienceRequirement(
                    min_years=min_years, max_years=max_years, experience_type=etype,
                    associated_skill_ids=sorted({m.skill_id for m in skills}), associated_role=role,
                    original_text=text[a + hit.start() : span_end].strip(),
                ),
                rule="REQ-EXP-YEARS",
            )
        )  # fmt: skip
        return reqs

    def _clause_requirements(
        self, text: ExtractionText, line: Line, a: int, b: int, section: JDSection
    ) -> list[_Req]:
        src = text.text
        clause = src[a:b]
        reqs: list[_Req] = []
        reqs += self._experience(src, a, b, line)
        # Education (and "or equivalent experience").
        credential = _credential_clause(clause)
        if credential is not None:
            s_, e_ = credential
            reqs.append(_Req(RequirementCategory.CERTIFICATION, a + s_, a + e_, (a, b), (a, b),
                             certification=clause[s_:e_], rule="REQ-CERT-CLAUSE"))  # fmt: skip
        q = find_qualification(clause) if credential is None else None
        dm = _DEGREE_RE.search(clause) if credential is None else None
        if q is not None and q[0].value == "professional":
            q = None  # professional body qualifications are certifications in a JD
        if q is not None or dm is not None:
            starts = [m.start() for m in (q[1] if q else None, dm) if m is not None]
            start = min(starts)
            eq = _EQUIV_RE.search(clause, start)
            # "and" ends the span unless it joins a capitalised field name
            # ("degree in Logistics and Supply Chain Management")
            stop_m = re.search(
                r"[;.]|\s(?:or equivalent|with|is|are)\s|\sand\s(?![A-Z])", clause[start:]
            )
            stop = start + (stop_m.start() if stop_m else len(clause) - start)
            reqs.append(
                _Req(
                    RequirementCategory.EDUCATION, a + start, a + stop, (a, b), (a, b),
                    qualification=clause[start:stop].strip(" ,"), level=q[0].value if q else None,
                    rule="REQ-EDU",
                )
            )  # fmt: skip
            if eq:
                reqs.append(
                    _Req(
                        RequirementCategory.WORK_EXPERIENCE, a + eq.start() + 3, a + eq.end(), (a, b), (a, b),
                        experience=ExperienceRequirement(experience_type="general", associated_role="equivalent experience",
                                                         original_text=eq.group()[3:]),
                        rule="REQ-EXP-EQUIV",
                    )
                )  # fmt: skip
        for cm in _CERT_RE.finditer(clause) if credential is None else ():
            reqs.append(_Req(RequirementCategory.CERTIFICATION, a + cm.start(), a + cm.end(), (a, b), (a, b),
                             certification=cm.group().strip(), rule="REQ-CERT"))  # fmt: skip
        if _LANG_CUE_RE.search(clause) or self._line_has_lang_cue(line):
            for lm in LANGUAGE_RE.finditer(clause):
                if _DEGREE_IN_RE.search(clause[: lm.start()]):
                    continue  # "degree in English Language" names a field of study
                reqs.append(_Req(RequirementCategory.LANGUAGE, a + lm.start(), a + lm.end(), (a, b), (a, b),
                                 language=lm.group(), rule="REQ-LANG"))  # fmt: skip
        taken = [
            (r.start, r.end)
            for r in reqs
            # skills inside a credential, language or degree span ("degree in Statistics")
            # belong to that requirement, not to a separate skill requirement
            if r.category
            in {
                RequirementCategory.CERTIFICATION,
                RequirementCategory.LANGUAGE,
                RequirementCategory.EDUCATION,
            }
        ]
        is_resp = section.section_type is J.RESPONSIBILITIES
        for m in self._skill_mentions(line, a, b):
            if any(s <= m.start and m.end <= e for s, e in taken):
                continue
            rec = self.taxonomy.records[m.skill_id]
            cat = {
                SkillCategory.SOFT: RequirementCategory.SOFT_SKILL,
                SkillCategory.DOMAIN: RequirementCategory.DOMAIN_KNOWLEDGE,
            }.get(rec.category, RequirementCategory.TECHNICAL_SKILL)
            reqs.append(
                _Req(cat, m.start, m.end, (a, b), (a, b), skill_id=m.skill_id, name=rec.canonical_name,
                     is_explicit=not is_resp, mention=m, rule="REQ-SKILL")
            )  # fmt: skip
        if is_resp:
            reqs.append(
                _Req(RequirementCategory.RESPONSIBILITY, a, b, (a, b), (a, b), rule="REQ-RESP")
            )
        elif (
            not reqs
            and section.section_type in {J.REQUIREMENTS, J.PREFERRED, J.SKILLS}
            and len(clause.split()) >= 2
        ):
            reqs.append(_Req(RequirementCategory.OTHER, a, b, (a, b), (a, b), rule="REQ-OTHER",
                             uncertainty=["no specific skill, experience or qualification recognised"]))  # fmt: skip
        return reqs

    def _line_has_lang_cue(self, line: Line) -> bool:
        key = (line.start, line.end)
        if key not in self._lang_cache:
            self._lang_cache[key] = _LANG_CUE_RE.search(line.text) is not None
        return self._lang_cache[key]

    # ------------------------------------------------------------------ priority
    @staticmethod
    def _has_cue(part: str) -> bool:
        return any(
            rx.search(part)
            for rx in (
                _REQUIRED_CUES,
                _PREFERRED_CUES,
                _OPTIONAL_CUES,
                _NEGATED_CUES,
                _ELLIPTIC_NOT_RE,
            )
        )

    @classmethod
    def _priority_segments(
        cls, text: str, a: int, b: int, reqs: list[_Req]
    ) -> list[tuple[int, int]]:
        """Parts of a clause that carry their own priority wording."""
        pieces: list[tuple[int, int]] = []
        pos = a
        for m in _PRIORITY_SPLIT_RE.finditer(text, a, b):
            if m.start() > pos:
                pieces.append((pos, m.start()))
            pos = m.end()
        if pos < b:
            pieces.append((pos, b))
        # "Python is required, Docker is not": a comma separates two priorities only when
        # both sides have their own wording.
        segs: list[tuple[int, int]] = []
        for s, e in pieces or [(a, b)]:
            start = s
            for m in re.finditer(r",\s+(?:and\s+)?|\s+(?:while|whereas)\s+", text[s:e]):
                cut, rest = s + m.start(), s + m.end()
                if cut > start and cls._has_cue(text[start:cut]) and cls._has_cue(text[rest:e]):
                    segs.append((start, cut))
                    start = rest
            segs.append((start, e))
        # "not essential but beneficial": a part that names no requirement describes the
        # one before it.
        out: list[tuple[int, int]] = []
        for s, e in segs:
            if out and not any(s <= r.start < e for r in reqs) and cls._has_cue(text[s:e]):
                out[-1] = (out[-1][0], e)
            else:
                out.append((s, e))
        return out

    @staticmethod
    def _priority(
        seg_text: str, section: JDSection
    ) -> tuple[RequirementPriority, PriorityBasis, str | None]:
        local = PriorityBasis.LOCAL_CUE
        if firm := _FIRM_RE.search(seg_text):
            return P.REQUIRED, local, firm.group()
        # "not essential" is not a "required" cue, and "not required" is not "required".
        negated = _NEGATED_CUES.search(seg_text) or _ELLIPTIC_NOT_RE.search(seg_text)
        fresh = _FRESH_RE.search(seg_text)
        req = None if negated or fresh else _REQUIRED_CUES.search(seg_text)
        pref = _PREFERRED_CUES.search(seg_text)
        opt = _OPTIONAL_CUES.search(seg_text)
        if req and pref:
            return P.AMBIGUOUS, local, f"{req.group()} / {pref.group()}"
        if pref:
            return P.PREFERRED, local, pref.group()
        if opt:
            return P.OPTIONAL, local, opt.group()
        if negated:
            return P.NOT_REQUIRED, local, negated.group()
        if req:
            return P.REQUIRED, local, req.group()
        if section.default_priority is not None:
            return section.default_priority, PriorityBasis.SECTION_HEADING, section.heading
        return P.UNSPECIFIED, PriorityBasis.DEFAULT, None

    # ------------------------------------------------------------------ groups
    @staticmethod
    def _runs(
        src: str,
        reqs: list[_Req],
        skill_idx: list[int],
        runs: list[list[int]],
        connectors: list[list[str]],
    ) -> None:
        """Append runs of adjacent skill requirements joined only by connectors."""
        first = len(runs)
        for i in skill_idx:
            if len(runs) > first:
                gap = src[reqs[runs[-1][-1]].end : reqs[i].start]
                words = re.sub(r"[(),/&]", lambda mm: f" {mm.group()} ", gap).split()
                if (
                    words
                    and all(
                        w.lower()
                        in {",", "or", "and", "/", "and/or", "&", "(", ")", "either", "nor"}
                        for w in words
                    )
                    and len(gap) <= 12
                ):
                    runs[-1].append(i)
                    connectors[-1] += [w.lower() for w in words]
                    continue
                if not gap.strip():
                    runs[-1].append(i)
                    continue
            runs.append([i])
            connectors.append([])

    def _groups(
        self, src: str, reqs: list[_Req]
    ) -> list[tuple[GroupRelation, list[int], int | None, str, ExtractionStatus]]:
        """Indices into ``reqs`` forming groups within each clause."""
        out: list[tuple[GroupRelation, list[int], int | None, str, ExtractionStatus]] = []
        by_clause: dict[tuple[int, int], list[int]] = {}
        for i, r in enumerate(reqs):
            by_clause.setdefault(r.clause, []).append(i)
        for (ca, _cb), idxs in by_clause.items():
            # Alternative qualification: education OR equivalent experience.
            edu = [i for i in idxs if reqs[i].category is RequirementCategory.EDUCATION]
            equiv = [i for i in idxs if reqs[i].rule == "REQ-EXP-EQUIV"]
            if edu and equiv:
                out.append(
                    (
                        GroupRelation.ALTERNATIVE_QUALIFICATION,
                        [edu[0], equiv[0]],
                        1,
                        "degree or equivalent experience",
                        ExtractionStatus.CLEAR,
                    )
                )
            # Soft skills and other skills form separate runs ("communication and
            # teamwork skills" is an AND group of its own; Phase 4 correction).
            hard = [
                i
                for i in idxs
                if reqs[i].skill_id and reqs[i].category is not RequirementCategory.SOFT_SKILL
            ]
            soft = [
                i
                for i in idxs
                if reqs[i].skill_id and reqs[i].category is RequirementCategory.SOFT_SKILL
            ]
            runs: list[list[int]] = []
            connectors: list[list[str]] = []
            for kind_idx in (hard, soft):
                self._runs(
                    src, reqs, sorted(kind_idx, key=lambda i: reqs[i].start), runs, connectors
                )
            for run, conn in zip(runs, connectors, strict=True):
                if len(run) < 2:
                    continue
                if len({reqs[i].seg for i in run}) > 1:
                    continue  # split by a priority boundary ("X, preferably Y")
                before = src[ca : reqs[run[0]].start]
                mc = _MIN_COUNT_RE.search(before)
                status = ExtractionStatus.CLEAR
                if mc and len(before) - mc.end() <= 40:
                    n_text = mc.group("n") or mc.group("n2")
                    n = int(number(n_text)) if n_text else 1
                    out.append(
                        (GroupRelation.ANY_OF, run, n, f"minimum count: {mc.group()}", status)
                    )
                    continue
                has_or = "or" in conn or "and/or" in conn or "nor" in conn
                has_and = "and" in conn or "&" in conn
                example = _EXAMPLE_RE.search(before[-30:]) is not None
                if has_or and has_and:
                    out.append(
                        (
                            GroupRelation.AMBIGUOUS,
                            run,
                            None,
                            "mixed 'and' / 'or'",
                            ExtractionStatus.AMBIGUOUS,
                        )
                    )
                elif has_or or example:
                    basis = (
                        "illustrative examples ('such as')"
                        if example and not has_or
                        else "alternatives joined by 'or'"
                    )
                    out.append((GroupRelation.ANY_OF, run, 1, basis, ExtractionStatus.CLEAR))
                elif conn and set(conn) <= {"/"}:
                    out.append(
                        (
                            GroupRelation.ANY_OF,
                            run,
                            1,
                            "slash-separated alternatives",
                            ExtractionStatus.AMBIGUOUS,
                        )
                    )
                else:
                    out.append(
                        (
                            GroupRelation.ALL_OF,
                            run,
                            None,
                            "list joined by 'and' or commas",
                            ExtractionStatus.CLEAR,
                        )
                    )
        return out

    # ------------------------------------------------------------------ main
    def _read(
        self, text: ExtractionText, job_description: JobDescriptionInput, deadline: Deadline
    ) -> _Reading:
        secs, line_section = self.sections(text)
        title, emp_type = job_description.title, None
        pending: list[tuple[_Req, JDSection]] = []
        for line in text.lines:
            if line.index % 50 == 0:
                deadline.check()
            sec = line_section.get(line.index)
            if sec is None or not sec.is_requirement_section:
                if sec is not None and sec.section_type is J.EMPLOYMENT_DETAILS:
                    tm = _TYPE_LABEL_RE.match(line.content)
                    emp_type = emp_type or (tm.group("t").strip() if tm else None)
                continue
            if sec.heading and line.start == sec.char_start:
                continue  # the heading itself
            tl = _TITLE_LABEL_RE.match(line.content)
            if tl:
                title = title or tl.group("t").strip()
                continue
            tm = _TYPE_LABEL_RE.match(line.content)
            if tm:
                emp_type = emp_type or tm.group("t").strip()
                continue
            if (
                sec.section_type is J.UNCLASSIFIED
                and line.index == 0
                and title_score(line.content) >= 3
                and len(line.content.split()) <= 8
                and not line.has_bullet
            ):
                title = title or line.content.strip()
                continue
            content_start = line.content_start
            for a, b in clauses(text.text[content_start : line.end], content_start):
                clause_text = text.text[a:b]
                if sec.section_type in {J.UNCLASSIFIED, J.SUMMARY} and not _REQ_HINT_RE.search(
                    clause_text
                ):
                    continue
                reqs = self._clause_requirements(text, line, a, b, sec)
                segs = self._priority_segments(text.text, a, b, reqs)
                for r in reqs:
                    r.seg = next((s for s in segs if s[0] <= r.start < s[1] + 1), (a, b))
                    pending.append((r, sec))
        return _Reading(secs, pending, title, emp_type)

    def extract(
        self, job_description: JobDescriptionInput, reference_date: date | None = None
    ) -> JobExtractionResult:
        started = time.perf_counter()
        ref = reference_date or self.config.reference_date or date.today()
        deadline = Deadline(self.config.limits.timeout_seconds)
        raw = job_description.text
        warnings: list[ExtractionWarning] = []
        if len(raw) > self.config.limits.max_job_description_chars:
            raw = raw[: self.config.limits.max_job_description_chars]
            warnings.append(
                ExtractionWarning(
                    code="JDX-001",
                    message="Job description truncated at the configured limit.",
                    component=COMPONENT,
                )
            )
        text = ExtractionText.from_plain_text(raw, EvidenceTextBasis.JOB_DESCRIPTION_TEXT)
        if len(text.lines) > self.config.limits.max_lines:
            text.lines = text.lines[: self.config.limits.max_lines]
        self._lang_cache = {}
        view = self._view(text)
        reading = self._read(view, job_description, deadline)
        secs, title, emp_type = reading.sections, reading.title, reading.employment_type
        pending = reading.pending
        if not any(s.heading for s in secs):
            warnings.append(
                ExtractionWarning(
                    code="JDX-002",
                    message="No section headings found; requirements were inferred from requirement wording only.",
                    component=COMPONENT,
                )
            )
        # Deduplicate identical (category, key) requirements inside one clause.
        seen: set[tuple[object, ...]] = set()
        unique: list[tuple[_Req, JDSection]] = []
        for r, sec in sorted(pending, key=lambda x: (x[0].start, x[0].end)):
            key = (r.clause, r.category, r.skill_id, r.start, r.end)
            if key in seen:
                continue
            seen.add(key)
            unique.append((r, sec))
        if len(unique) > _MAX_REQUIREMENTS:
            unique = unique[:_MAX_REQUIREMENTS]
            warnings.append(
                ExtractionWarning(
                    code="JDX-003",
                    message=f"More than {_MAX_REQUIREMENTS} requirement mentions; the rest were not analysed.",
                    component=COMPONENT,
                )
            )
        reqs_only = [r for r, _ in unique]
        groups_raw = self._groups(view.text, reqs_only)
        requirements: list[JobRequirement] = []
        ids = [f"req-{i + 1:03d}" for i in range(len(unique))]
        member_groups: dict[int, list[str]] = {}
        group_models: list[RequirementGroup] = []
        priorities: list[tuple[RequirementPriority, PriorityBasis, str | None]] = []
        seg_cache: dict[
            tuple[tuple[int, int], str], tuple[RequirementPriority, PriorityBasis, str | None]
        ] = {}
        clause_texts: dict[tuple[int, int], str] = {}
        for r, sec in unique:
            if r.decided is not None:
                priorities.append(r.decided)
                continue
            seg_key = (r.seg, sec.section_id)
            if seg_key not in seg_cache:
                seg_cache[seg_key] = self._priority(text.text[r.seg[0] : r.seg[1]], sec)
            decided = seg_cache[seg_key]
            if sec.section_type is J.RESPONSIBILITIES and decided[1] is not PriorityBasis.LOCAL_CUE:
                decided = (P.UNSPECIFIED, PriorityBasis.DEFAULT, None)
            priorities.append(decided)
        for gi, (rel, members, min_count, basis, gstatus) in enumerate(groups_raw, start=1):
            gid = f"grp-{gi:03d}"
            # A negative member -n is the n-th group (nested logic).
            own = [i for i in members if i >= 0]
            inner = [group_models[-i - 1] for i in members if i < 0]
            for i in own:
                member_groups.setdefault(i, []).append(gid)
            mprios = {priorities[i][0] for i in own} | {g.priority for g in inner}
            gprio = mprios.pop() if len(mprios) == 1 else P.AMBIGUOUS
            inside = [g.evidence[0].span for g in inner]
            a = min([reqs_only[i].start for i in own] + [s.start for s in inside if s])
            b = max([reqs_only[i].end for i in own] + [s.end for s in inside if s])
            conditions = {self._words(text, reqs_only[i].condition) for i in own}
            conditions |= {g.condition for g in inner}
            group_models.append(
                RequirementGroup(
                    group_id=gid, relation=rel,
                    member_ids=[ids[i] if i >= 0 else f"grp-{-i:03d}" for i in members],
                    min_count=min_count, basis=basis, priority=gprio,
                    condition=conditions.pop() if len(conditions) == 1 else None,
                    evidence=[self._ev(text, a, b, f"GRP-{rel.value}")], status=gstatus,
                )
            )  # fmt: skip
        for i, (r, sec) in enumerate(unique):
            prio, basis, cue = priorities[i]
            if r.clause not in clause_texts:
                clause_texts[r.clause] = text.text[r.clause[0] : r.clause[1]].strip()[
                    :_MAX_CLAUSE_CHARS
                ]
            clause_text = clause_texts[r.clause]
            polarity = r.polarity
            if prio is P.NOT_REQUIRED:
                polarity = RequirementPolarity.NEGATED
            elif polarity is RequirementPolarity.NEGATED:
                prio = P.NOT_REQUIRED
            status = ExtractionStatus.AMBIGUOUS if prio is P.AMBIGUOUS else ExtractionStatus.CLEAR
            if r.uncertainty:
                status = ExtractionStatus.PARTIAL
            original = text.text[r.start : r.end].strip()
            requirements.append(
                JobRequirement(
                    requirement_id=ids[i],
                    category=r.category,
                    canonical_skill_id=r.skill_id,
                    canonical_name=r.name,
                    original_text=original,
                    clause_text=clause_text,
                    normalized_text=" ".join(original.casefold().split()),
                    priority=prio,
                    priority_basis=basis,
                    priority_cue=cue,
                    polarity=polarity,
                    experience=r.experience,
                    qualification=r.qualification,
                    qualification_level=r.level,
                    certification=r.certification,
                    language=r.language,
                    condition=self._words(text, r.condition),
                    condition_evidence=self._ev(text, *r.condition, "REQ-COND", sec)
                    if r.condition
                    else None,
                    applicability="unresolved" if r.condition else None,
                    qualifiers=r.qualifiers,
                    group_ids=member_groups.get(i, []),
                    section_id=sec.section_id,
                    is_explicit=r.is_explicit,
                    evidence=[
                        self._ev(
                            text,
                            r.start,
                            r.end,
                            r.rule,
                            sec,
                            self.taxonomy.version if r.skill_id else None,
                        )
                    ],
                    status=status,
                    uncertainty=r.uncertainty,
                )
            )
        profile = JobDescriptionProfile(
            title=title,
            employment_type=emp_type,
            sections=secs,
            requirements=requirements,
            groups=group_models,
        )
        status = ExtractionStatus.CLEAR if requirements else ExtractionStatus.NOT_FOUND
        if requirements and not any(s.heading for s in secs):
            status = ExtractionStatus.PARTIAL
        metadata = ExtractionMetadata(
            extraction_config_version=self.config.config_version,
            taxonomy_version=self.taxonomy.version,
            taxonomy_sources=self.taxonomy.sources,
            components=[
                ComponentVersion(
                    name=COMPONENT, version=self.version, config_version=self.config.config_version
                ),
                ComponentVersion(
                    name="skill_extractor", version=self.skills.__class__.__module__ and "1.0.0"
                ),
            ],
            reference_date=ref,
            text_basis=EvidenceTextBasis.JOB_DESCRIPTION_TEXT,
            duration_ms=(time.perf_counter() - started) * 1000,
        )
        return JobExtractionResult(
            status=status,
            profile=profile,
            completeness=self._completeness(text, view, reading, reqs_only, profile, warnings),
            warnings=warnings,
            metadata=metadata,
        )

    @staticmethod
    def _words(text: ExtractionText, span: tuple[int, int] | None) -> str | None:
        return text.text[span[0] : span[1]].strip() if span else None

    # Steps that the statement reader (configuration 1.1.0) replaces.
    def _view(self, text: ExtractionText) -> ExtractionText:
        """The text the rules read: the same length, so that every offset stays valid."""
        return text

    def _completeness(
        self,
        text: ExtractionText,
        view: ExtractionText,
        reading: _Reading,
        reqs: list[_Req],
        profile: JobDescriptionProfile,
        warnings: list[ExtractionWarning],
    ) -> ExtractionCompleteness | None:
        return None

    def _ev(
        self,
        text: ExtractionText,
        a: int,
        b: int,
        rule: str,
        sec: JDSection | None = None,
        taxonomy_version: str | None = None,
    ) -> SourceEvidence:
        return text.evidence(a, b, method="rule", extractor=COMPONENT, version=self.version, rule_id=rule,
                             section=sec.section_type.value if sec else None,
                             section_id=sec.section_id if sec else None, taxonomy_version=taxonomy_version)  # fmt: skip
