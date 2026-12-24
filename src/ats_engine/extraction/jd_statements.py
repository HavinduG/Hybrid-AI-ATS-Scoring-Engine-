"""Statement reader for job descriptions (extraction configuration 1.1.0, step 8.5).

It replaces four decisions of the older rules and keeps their requirement model:

* **where**: headings with or without markup, inline headings ("Nice to have: Docker"), numbered
  lists, wrapped lines, and sentences about the employer or its offer, which ask for nothing;
* **how important**: priority words of the statement, then the heading, then a quantity ("minimum
  three years" is a number first; it makes something required only if no heading says otherwise);
* **when**: a condition is cut out before the rest is read, so "where required by the project" is
  neither a priority nor a requirement;
* **together**: nested groups ("Docker and either AWS or Azure") and alternatives of
  certificates, degrees and lengths of experience.

What was not understood is reported in ``completeness`` and is never dropped silently. Every
pattern is bounded, like all others in this package. Documentation: docs/JD_EXTRACTION_ACCURACY.md.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Container, Iterable, Iterator
from itertools import pairwise
from typing import Final

from ats_engine.domain.cv import CVSectionType, SkillCategory
from ats_engine.domain.extraction import ExtractionStatus, ExtractionWarning
from ats_engine.domain.job import (
    NON_REQUIREMENT_SECTIONS,
    ExperienceRequirement,
    ExtractionCompleteness,
    GroupRelation,
    JDSection,
    JDSectionType,
    JobDescriptionInput,
    JobDescriptionProfile,
    PriorityBasis,
    RequirementCategory,
    RequirementPriority,
    RequirementQualifiers,
    UnresolvedStatement,
)
from ats_engine.extraction.education import find_qualification
from ats_engine.extraction.jd_extractor import (
    _DEGREE_IN_RE,
    _ELLIPTIC_NOT_RE,
    _EQUIV_RE,
    _EXAMPLE_RE,
    _FIRM_RE,
    _FRESH_RE,
    _HEADINGS,
    _INTERNSHIP_EXP_RE,
    _LANG_CUE_RE,
    _LEAD_IN_RE,
    _NEGATED_CUES,
    _OPTIONAL_CUES,
    _TITLE_LABEL_RE,
    _TYPE_LABEL_RE,
    COMPONENT,
    J,
    JobRequirementExtractor,
    P,
    _credential_clause,
    _experience_bounds,
    _Reading,
    _Req,
    _Statement,
)
from ats_engine.extraction.languages import LANGUAGE_RE
from ats_engine.extraction.sections import normalize_heading
from ats_engine.extraction.segments import title_score
from ats_engine.extraction.skills import RawMention
from ats_engine.extraction.text import (
    NUMBER,
    Deadline,
    ExtractionText,
    Line,
    clauses,
    number,
)

C = RequirementCategory
R = GroupRelation
Kind = tuple[JDSectionType, RequirementPriority | None]
Group = tuple[GroupRelation, list[int], int | None, str, ExtractionStatus]
_CLEAR: Final = ExtractionStatus.CLEAR
_ASKS: Final = frozenset({J.REQUIREMENTS, J.PREFERRED, J.SKILLS})
_OPEN: Final = frozenset({J.UNCLASSIFIED, J.SUMMARY})  # may hold requirements between other text

# ------------------------------------------------------------------------------------ headings
_NOUN: Final = (
    r"(?:qualifications?|skills?|requirements?|experience|criteria|knowledge|certifications?|"
    r"education|competenc(?:y|ies)|attributes|expertise|credentials|abilities|languages)"
)
_NOUNS: Final = rf"{_NOUN}(?:(?:,| and| &| /| or) {_NOUN}){{0,3}}"
_MUST: Final = r"(?:required|minimum|essential|mandatory|must[- ]haves?|basic|necessary)"
_LIKE: Final = (
    r"(?:preferred|desired|desirable|advantageous|beneficial|additional|bonus|"
    r"(?:nice|good)[- ]to[- ]haves?)"
)
_KIND_WORD: Final = r"(?: (?:technical|professional|personal|soft|academic|job|role))?"
# Whole normalised headings. Tried in order, after the word list of the older rules.
_HEADING_RULES: Final[tuple[tuple[re.Pattern[str], Kind], ...]] = tuple(
    (re.compile(rf"(?:{p})\Z"), kind)
    for p, kind in (
        (rf"(?:the |our |your )?{_MUST}(?: (?:and|&) {_MUST})?{_KIND_WORD}(?: {_NOUNS})?", (J.REQUIREMENTS, P.REQUIRED)),
        (rf"(?:the |our |your )?{_LIKE}{_KIND_WORD}(?: {_NOUNS})?", (J.PREFERRED, P.PREFERRED)),
        (rf"optional{_KIND_WORD}(?: {_NOUNS})?", (J.PREFERRED, P.OPTIONAL)),
        (rf"{_NOUNS} (?:required|needed)", (J.REQUIREMENTS, P.REQUIRED)),
        (rf"{_NOUNS} (?:preferred|desired)", (J.PREFERRED, P.PREFERRED)),
        (r"(?:\w+ ){1,2}requirements", (J.REQUIREMENTS, P.REQUIRED)),
        (r"(?:what )?(?:you'll|you will|you|we) (?:need|require)", (J.REQUIREMENTS, P.REQUIRED)),
        (rf"(?:key |core |your )?{_NOUNS}", (J.SKILLS, None)),
        (r"(?:our|the) (?:\w+ )?(?:stack|culture|values|team|clients|customers|products?|platform)", (J.COMPANY, None)),
        (r"(?:the )?(?:technologies|technology|tools|tech|stack) (?:that )?we (?:use|work with)", (J.COMPANY, None)),
        (r"what we (?:do|use|build|stand for)", (J.COMPANY, None)),
        (r"(?:our )?(?:benefits|perks|rewards|salary|remuneration)(?: (?:and|&) \w+| package)?", (J.BENEFITS, None)),
        (r"why (?:\w+ ){0,3}\w+", (J.BENEFITS, None)),
    )
)  # fmt: skip
_MARKUP_RE: Final = re.compile(r"\*{2,}|_{2,}|`")
_NUMBERING_RE: Final = re.compile(r"\s*(?:\(?\d{1,2}[.)]|\(?[a-z]\))\s+(?=\S)")
_LABEL_RE: Final = re.compile(r"\s*(?P<h>[^:.;]{2,60}?)\s*:\s+(?=\S)")
_HEAD_TRIM_RE: Final = re.compile(r"^[\s#*_>\-\u2013\u2014]+|[\s#*_:!?.\-\u2013\u2014]+$")


def heading_kind(text: str) -> Kind | None:
    """Section type and implied priority of a whole heading, or None."""
    norm = re.sub(r"\([^)]*\)", " ", text.casefold().replace("\u2019", "'"))
    norm = _HEAD_TRIM_RE.sub("", " ".join(norm.split()))
    norm = re.sub(r"^\d+[.)]\s*", "", norm)
    if not norm or len(norm) > 70 or len(norm.split()) > 9:
        return None
    if norm in {"our stack", "our tech stack"}:  # what the employer uses, not what it asks for
        return J.COMPANY, None
    if (known := normalize_heading(norm)) in _HEADINGS:
        return _HEADINGS[known]
    for pattern, kind in _HEADING_RULES:
        if pattern.match(norm):
            return kind
    if norm.startswith("about ") and len(norm.split()) <= 4 and norm != "about you":
        return J.COMPANY, None
    return None


# ----------------------------------------------------------------------------- kinds of sentences
# "We use Kafka", "Our clients...": about the employer, unless it says what the employer wants.
_EMPLOYER_RE: Final = re.compile(
    r"\s*(?:(?:at|with|here at) [\w& ]{2,40}, )?(?:we|we're|we've|our \w+|"
    r"the (?:company|team|platform|business|firm))\s(?!.{0,60}\b(?:needs?|requires?|expects?|wants?|"
    r"seeks?|seeking|look|looking|searching|asks?|insist|would|requirements|ideal|"
    r"consider)\b)",
    re.I,
)
_OFFER_RE: Final = re.compile(
    r"\b(?:you(?:'ll| will) (?:receive|enjoy|get|be offered|join a)|training (?:is |will be )?(?:provided|offered|given)|"
    r"(?:base|competitive|annual) salary|days of (?:annual )?leave|pension)\b",
    re.I,
)
_APPLY_RE: Final = re.compile(
    r"\s*(?:if (?:you|this)\b.{0,160}\b(?:apply|please|hear from you|get in touch|talk to you)\b|"
    r"(?:please )?(?:send|submit|email|apply|click)\b)",
    re.I,
)
_WANTS_RE: Final = re.compile(
    r"\b(?:experienced?|degree|knowledge|proficien\w*|familiar\w*|ability to|able to|skills?|"
    r"skilled|understanding|certifi\w*|qualifi\w*|requir\w*|must|need(?:s|ed)?|fluen\w*|"
    r"essential|mandatory|necessary|prefer\w*|desir\w*|advantage\w*|beneficial|a plus|ideally|"
    r"optional|bonus|welcome|useful|nice to have|an asset|licen[cs]e|looking for|seeking|speaks?)\b",
    re.I,
)

# ------------------------------------------------------------------------------------- priority
_REQUIRED_RE: Final = re.compile(
    r"\b(?:must(?:[- ]haves?)?|required|requires?|mandatory|essential|necessary|compulsory|"
    r"obligatory|needed|needs? to|you(?:'ll| will)? need|we (?:need|require|expect|insist)|"
    r"(?:is|are) (?:vital|crucial|expected|indispensable)|(?:a )?prerequisite)\b",
    re.I,
)
_PREFERRED_RE: Final = re.compile(
    r"\b(?:preferred|preferabl[ey]|desirable|desired|(?:nice|good)[- ]to[- ]have|"
    r"(?:an? |added )?advantage(?:ous)?|beneficial|(?:a|as a|your) (?:\w+ )?bonus|"
    r"bonus points?|an? (?:\w+ )?plus|ideally|would be (?:great|nice|good|helpful|ideal)|welcomed?|"
    r"an? (?:\w+ )?asset|helpful|helps|useful|valued|valuable)\b|\bplus\s*[.)]?\s*$",
    re.I,
)
_NOT_WANTED_RE: Final = re.compile(
    r"\b(?:not|n't)\s+(?:currently\s+)?(?:looking\s+for|seeking|after|searching\s+for|recruiting)\b"
    r"|\bneither\b.{1,80}\b(?:required|needed|necessary|essential|mandatory|expected)\b"
    r"|\b(?:won't|will not|don't|do not|needn't)\s+(?:need|require)\b"
    r"|\bby no means\s+(?:required|needed|necessary|essential|mandatory)\b",
    re.I,
)
# A quantity. It asks for something only where no heading gives a priority.
_QUANTITY_RE: Final = re.compile(
    r"\b(?:at least|(?:a )?minimum(?: of)?|no(?:t)? less than)\b", re.I
)
_ELLIPTIC_YES_RE: Final = re.compile(r"\b(?:is|are)\s*[.;,]?\s*$", re.I)
_CUE_RES: Final = (
    _REQUIRED_RE, _PREFERRED_RE, _OPTIONAL_CUES, _NEGATED_CUES, _NOT_WANTED_RE, _ELLIPTIC_NOT_RE,
)  # fmt: skip
_HARD_SPLIT_RE: Final = re.compile(
    r"\s*;\s*|,?\s+but\s+(?!also\b)|,?\s+(?=(?:and\s+)?(?:preferably|ideally)\b)|"
    r"\s*\((?=(?:preferably|ideally)\b)",
    re.I,
)
_SOFT_SPLIT_RE: Final = re.compile(
    r",\s+(?:and\s+)?|\s*\(|\s+(?:and|while|whereas|although|though)\s+", re.I
)
_LAST_ONLY_RE: Final = re.compile(r"(?:(?!\band\b|\bor\b)[^,;]){1,50}?\s(?:is|would be)\s", re.I)
_SLASH_RE: Final = re.compile(r"\s*/\s*")
_LAST_OR_RE: Final = re.compile(r"\s*,?\s*\bor\s+", re.I)
_OR_LIST_RE: Final = re.compile(r"\s*,\s*(?:or\s+)?|\s+or\s+", re.I)
# "SQL, Docker (preferred)": the bracket belongs to Docker alone.
_BRACKET_RE: Final = re.compile(
    r"\s*\((?P<cue>[^()]{0,30}?\b(?:required|mandatory|essential|preferred|desirable|optional|"
    r"must[- ]have|(?:nice|good)[- ]to[- ]have|advantage|bonus|a plus|not required)\b[^()]{0,20})\)",
    re.I,
)

# ----------------------------------------------------------------------------------- conditions
_WHERE: Final = r"(?:required|applicable|necessary|needed|appropriate|relevant)"
_NOT_KNOWN_RE: Final = re.compile(
    r"\b(?:determine|decide|check|assess|know|see|evaluate|verify|identify|ask|unsure)\s*$", re.I
)
_CONDITION_RES: Final = tuple(
    re.compile(p, re.I)
    for p in (
        r"\b(?:only\s+)?if\s+(?!any\b|you\s*(?:have|are|can|know|bring|possess|'re|'ve)\b)[^.;)]{3,160}",
        r"\bunless\s+[^.;)]{3,160}",
        r"\b(?:provided\s+(?:that|you|the)|in\s+case|on\s+condition\s+that)\s+[^.;)]{3,160}",
        rf"\b(?:where|when|whenever|as)\s+{_WHERE}(?:\s+(?:by|to|for|in|on)\b[^.;),]{{2,80}})?",
        r"\bwhere\s+[^.;),]{2,80}\b(?:part\s+of|required|needed|necessary|applicable|applies)\b"
        r"[^.;),]{0,40}",
        r"\b(?:when|whenever|while)\s+(?:working\s+(?:remotely|on|with|in|for|from)|assigned|"
        r"travelling|supporting|covering|the\s+(?:project|role|client|site|team))\b[^.;),]{0,100}",
        r"\bdepending\s+on\s+(?!experience|your|qualifications|skills)[^.;),]{3,100}",
        r"\bfor\s+(?:candidates|applicants|people|those|staff|employees|engineers|roles|positions)\s+"
        r"(?:who|with|working|applying|based|in|on|assigned|joining|that)\b[^.;),]{2,120}",
        r"\bfor\s+(?:the\s+)?(?:particular|certain|some|specific|selected|international|remote|"
        r"on-?site|client-facing)\b[^.;),]{0,60}\b(?:assignments?|projects?|roles?|clients?|"
        r"positions?|teams?|sites?|shifts?)\b",
        r"\bfor\s+[^.;),]{2,60}\s+only\b",
        r"\bonly\s+(?:for|when|in|on)\s+[^.;),]{3,100}",
    )
)

# -------------------------------------------------------------------------------- certifications
_CERT_NOUN: Final = r"(?:certifications?|certificates?|licen[cs]es?|accreditations?|registration)"
_CERT_WORD: Final = r"(?!(?i:or|and|a|an|the)\b)[A-Za-z0-9][\w+#./'-]*"
_CERT_NAMED_RE: Final = re.compile(
    rf"(?<![\w+#./'-])(?P<n>{_CERT_WORD}(?:\s+{_CERT_WORD}){{0,6}})\s+{_CERT_NOUN}\b"
)
_CERT_PAIR_RE: Final = re.compile(
    rf"(?P<a>(?:[A-Z][\w+#.-]*\s+){{0,4}}[A-Z][\w+#.-]*)(?P<sep>\s*/\s*|\s+or\s+)"
    rf"(?:an?\s+)?(?P<b>(?:[A-Z][\w+#.-]*\s+){{0,4}}[A-Z][\w+#.-]*)\s+(?i:{_CERT_NOUN})\b"
)
_CERT_IN_RE: Final = re.compile(
    r"\b(?:certifi(?:ed|cate|cation)\s+(?:in|as)\s+(?:an?\s+)?)(?P<n>[\w+#./ -]{2,50})", re.I
)
_CERT_TITLE_RE: Final = re.compile(
    r"\b(?:[A-Z][\w-]*\s+)?Certified:?(?:\s+[A-Z][\w-]*){1,5}(?:\s+[\u2013-]\s+[A-Z]\w+|\s*\([A-Z+]{2,8}\))?"
    r"|\b(?:PMP|CPA|ACCA|CIMA|CFA|ACA|AAT|CISSP|CCNA|CCNP|CISA|CISM|CEH|PRINCE2|ITIL|TOGAF|CIPD|CIPS|"
    r"CSM|PSM|CKAD?|ISTQB|NEBOSH|IOSH)\b(?:\s+(?:Foundation|Practitioner|Advanced|Level\s\d))?"
    r"|\b[Rr]egistered\s+(?:nurse|midwife|pharmacist)\b"
)
# Words around a credential that are no part of its name.
_NOT_NAME: Final = frozenset(
    [
        "a",
        "an",
        "the",
        "valid",
        "current",
        "currently",
        "relevant",
        "full",
        "any",
        "appropriate",
        "recognised",
        "recognized",
        "of",
        "in",
        "with",
        "or",
        "and",
        "hold",
        "holds",
        "holding",
        "have",
        "has",
        "must",
        "possess",
        "possession",
        "your",
        "our",
        "additional",
        "active",
        "unexpired",
        "official",
        "industry",
        "professional",
        "equivalent",
        "similar",
        "formal",
        "suitable",
        "as",
        "is",
        "for",
        "to",
        "completed",
        "obtain",
        "obtained",
        "possessing",
        "required",
    ]
)
# A whole line that is the name of one certificate, not a sentence about it.
_NOT_ONE_NAME_RE: Final = re.compile(
    r",|\b(?:or|is|are|will|would|must|with|experience|you|your|we|to|preferred|required|"
    r"desirable|certifi(?:ed|cation) in)\b",
    re.I,
)
_EXPERIENCE_OF_RE: Final = re.compile(
    r"\b(?:experience|knowledge|understanding|familiarity)\s+(?:of|with|in)\b", re.I
)

# --------------------------------------------------------------------------- education, experience
_DEGREE_RE: Final = re.compile(
    r"\b(?:an?\s+)?(?:(?!(?:a|an|the|in|of|with|or|and|no|your|is|high|some)\b)[a-z][\w']*\s+){0,3}degree\b"
    r"(?!\s+of\b)",
    re.I,
)
_EDU_STOP_RE: Final = re.compile(
    rf"[;.()]|\s(?:or equivalent|with|is|are|isn't|not|would|plus|preferred|required|desirable)\b|"
    rf"\s(?:or|and)\s(?={NUMBER}\b|(?:an?\s)?(?:relevant|equivalent|professional|current|valid|"
    r"proven|strong|good|excellent|experience|knowledge|at least)\b)|,\s(?=[^,]{0,40}\b(?:degree|diploma)\b)",
    re.I,
)
_LEVEL_PHRASE_RE: Final = re.compile(r"\b(?:advanced|ordinary) level\b")
_NO_JOB_TIME_RE: Final = re.compile(
    r"\b(?:contract|fixed[- ]term|visa|permit|probation\w*|old|warranty|founded|ago|internship)\b",
    re.I,
)
_AFTER_LENGTH_RE: Final = re.compile(
    r"['\u2019]?\s*(?:or (?:more|longer|over)\s+)?(?:(?:working|worked|employed)\s+)?(?P<prep>as|of|in|with|using|on|within)\s+(?P<comp>[^.;()]{2,100})",
    re.I,
)
_BEFORE_LENGTH_RE: Final = re.compile(r"(?:\b(?:for|of|over|during)|[(\u2013\u2014:,-])\s*$", re.I)
_ROLE_BEFORE_RE: Final = re.compile(
    r"\b(?:experience|worked|working|background|employed)\s+as\s+(?P<role>(?:an?\s+)?[\w /&+-]{3,60}?)\s+(?:for|of)\s*$",
    re.I,
)

# ------------------------------------------------------------------------------------- qualifiers
_DEPTHS: Final = tuple(
    (name, re.compile(rf"\b(?:{p})\b", re.I))
    for name, p in (
        ("familiarity", r"familiar(?:ity)?|exposure|awareness|acquainted|acquaintance|basic understanding"),
        ("knowledge", r"(?:working |basic |good |sound |strong )?knowledge|understanding|know|knows"),
        ("professional", r"(?:professional|commercial|industry|industrial|paid|production)(?:\s+[\w+#.]+){0,2}\s+(?:experience|use)"),
        ("practical", r"hands-on(?: experience)?|practical(?: \w+)?|practice|experienced?|managing|building|developing|using|track record"),
    )
)  # fmt: skip
_LEVEL_RE: Final = re.compile(
    r"\b(?:working knowledge|highly proficient|upper intermediate|beginner|basic|elementary|"
    r"intermediate|advanced|expert(?:[- ]level)?|proficient|fluent|fluency|native|in-depth|strong|"
    r"solid|sound|excellent|good|conversational|[ABC][12])\b",
    re.I,
)
_VALID_RE: Final = re.compile(
    r"\b(?:currently valid|valid|current|active|unexpired|in date)\b", re.I
)
_COMPLETE_RE: Final = re.compile(r"\b(?:completed|fully qualified|part-qualified)\b", re.I)

# ----------------------------------------------------------------------------------------- groups
_COUNT_RE: Final = re.compile(
    r"\b(?:(?P<n>one|two|three|four|five|\d)(?:\s+or\s+more)?|any|either)\s*(?:of\b|(?=\s*$))"
    r"(?:\s+(?:the\s+)?(?:following|these|below))?[^.;]{0,40}$",
    re.I,
)
_LINK: Final = frozenset({",", "/", "or", "and", "&", "(", ")", "either", "nor", "and/or", "both"})
_FILLER: Final = frozenset(
    [
        "experience",
        "knowledge",
        "skills",
        "of",
        "with",
        "in",
        "a",
        "an",
        "certification",
        "good",
        "strong",
    ]
)
_ALTERNATIVE_RE: Final = re.compile(r"\s*(?:\([ABC][12]\)\s*)?[\s,(]*or\b[\s\w'-]{0,24}")
_JOINED: Final = frozenset({C.EDUCATION, C.CERTIFICATION, C.WORK_EXPERIENCE, C.LANGUAGE})
_INTRO_COUNT_RE: Final = re.compile(
    r"\b(?P<n>one|two|three|four|five|\d|any)\b(?:\s+or\s+more)?(?:\s+of)?\b[^.;]{0,60}:\s*$", re.I
)

# ----------------------------------------------------------------------------------- completeness
_WORD_RE: Final = re.compile(r"[^\W_][\w+#./'-]*")
_PLAIN: Final = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "in",
        "on",
        "at",
        "to",
        "for",
        "with",
        "by",
        "as",
        "is",
        "are",
        "be",
        "been",
        "being",
        "will",
        "would",
        "should",
        "can",
        "could",
        "may",
        "must",
        "have",
        "has",
        "had",
        "having",
        "you",
        "your",
        "we",
        "our",
        "us",
        "their",
        "they",
        "it",
        "its",
        "this",
        "that",
        "these",
        "those",
        "who",
        "which",
        "if",
        "when",
        "where",
        "not",
        "no",
        "nor",
        "but",
        "also",
        "only",
        "either",
        "both",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "more",
        "less",
        "than",
        "least",
        "most",
        "minimum",
        "maximum",
        "up",
        "over",
        "under",
        "between",
        "any",
        "all",
        "some",
        "each",
        "other",
        "others",
        "etc",
        "such",
        "like",
        "including",
        "include",
        "includes",
        "e.g",
        "i.e",
        "following",
        "per",
        "year",
        "years",
        "month",
        "months",
        "experience",
        "experienced",
        "knowledge",
        "skill",
        "skills",
        "skilled",
        "ability",
        "abilities",
        "able",
        "understanding",
        "proficiency",
        "proficient",
        "familiar",
        "familiarity",
        "exposure",
        "expertise",
        "competence",
        "competent",
        "background",
        "working",
        "work",
        "works",
        "use",
        "using",
        "used",
        "hands-on",
        "practical",
        "professional",
        "commercial",
        "proven",
        "demonstrated",
        "relevant",
        "related",
        "similar",
        "equivalent",
        "strong",
        "solid",
        "good",
        "great",
        "excellent",
        "sound",
        "basic",
        "advanced",
        "intermediate",
        "expert",
        "level",
        "high",
        "highly",
        "very",
        "well",
        "deep",
        "in-depth",
        "thorough",
        "required",
        "preferred",
        "desirable",
        "desired",
        "essential",
        "mandatory",
        "necessary",
        "needed",
        "need",
        "needs",
        "optional",
        "advantage",
        "advantageous",
        "beneficial",
        "plus",
        "bonus",
        "welcome",
        "useful",
        "helpful",
        "asset",
        "ideally",
        "preferably",
        "nice",
        "requirement",
        "requirements",
        "candidate",
        "candidates",
        "applicant",
        "applicants",
        "person",
        "someone",
        "successful",
        "ideal",
        "role",
        "position",
        "job",
        "certification",
        "certificate",
        "certifications",
        "certificates",
        "certified",
        "licence",
        "license",
        "licensed",
        "valid",
        "current",
        "currently",
        "completed",
        "degree",
        "qualification",
        "qualifications",
        "field",
        "subject",
        "discipline",
        "hold",
        "holding",
        "held",
        "tools",
        "tool",
        "technologies",
        "technology",
        "systems",
        "system",
        "software",
        "language",
        "languages",
        "frameworks",
        "framework",
        "programming",
        "development",
        "developing",
        "building",
        "managing",
        "environment",
        "team",
        "teams",
        "written",
        "spoken",
        "verbal",
        "fluent",
        "fluency",
        "native",
        "speaker",
        "speak",
        "speaks",
        "command",
        "least",
        "about",
        "from",
        "into",
        "across",
        "within",
        "recent",
        "previous",
        "prior",
        "first",
        "new",
        "real",
        "plus",
        "so",
        "do",
        "does",
        "don't",
        "isn't",
        "aren't",
        "know",
        "look",
        "looking",
        "seek",
        "seeking",
        "want",
        "wants",
        "expect",
        "expected",
        "want",
        "then",
        "there",
        "here",
        "often",
        "always",
        "joining",
        "join",
        "comfortable",
        "confident",
        "prove",
        "shown",
        "show",
        "least",
        "longer",
        "duty",
        "duties",
        "task",
        "tasks",
        "clear",
    ]
)


class StatementRequirementExtractor(JobRequirementExtractor):
    """``JobRequirementExtractor`` with the statement reader."""

    version = "2.0.0"

    # -------------------------------------------------------------------------------- the text
    def _view(self, text: ExtractionText) -> ExtractionText:
        """Same length: markup, wrapped lines and "five (5) years" read as plain words."""

        def blank(m: re.Match[str]) -> str:
            return " " * len(m.group())

        t = _MARKUP_RE.sub(blank, text.text.replace("\r", " ").replace("\u2019", "'"))
        t = re.sub(
            r"(?<=\w) \(\d{1,2}(?:-\d{1,2})?\)(?=\s*\+?\s*(?:years?|months?)\b)",
            blank,
            t,
            flags=re.I,
        )
        t = re.sub(
            rf"\b({NUMBER})-(?=(?:years?|months?)\b)", lambda m: m.group(1) + " ", t, flags=re.I
        )
        lines = ExtractionText.from_plain_text(t).lines
        joined = list(t)
        for line, following in pairwise(lines):
            if self._wraps(line, following):
                joined[line.end] = " "
        out = ExtractionText.from_plain_text("".join(joined), text.basis)
        out.lines = out.lines[: self.config.limits.max_lines]
        return out

    @staticmethod
    def _wraps(line: Line, following: Line) -> bool:
        last = line.text.rstrip()
        return (
            not following.blank_before
            and not following.has_bullet
            and (following.content[:1].islower() or last.endswith((" and", " or", " with", " of")))
            and last[-1:] not in {".", "!", "?", ":", ";", ""}
            and (len(last.split()) >= 4 or last.endswith((",", " and", " or", " with", " of")))
            and heading_kind(last) is None
        )

    # ------------------------------------------------------------------------------- sections
    def _read(
        self, text: ExtractionText, job_description: JobDescriptionInput, deadline: Deadline
    ) -> _Reading:
        out = _Reading([], [], job_description.title, None)
        section: JDSection | None = None
        inline = False  # the section was opened by a label with its text in the same line
        one_of: tuple[int, int] | None = None

        def open_section(kind: Kind, start: int, heading: str | None) -> JDSection:
            nonlocal section
            section = JDSection(
                section_id=f"jds-{len(out.sections) + 1:03d}", section_type=kind[0],
                heading=heading, char_start=start, char_end=start,
                is_requirement_section=kind[0] not in NON_REQUIREMENT_SECTIONS,
                default_priority=kind[1],
            )  # fmt: skip
            out.sections.append(section)
            return section

        for line in text.lines:
            if line.index % 50 == 0:
                deadline.check()
            number_ = _NUMBERING_RE.match(line.text)
            listed = line.has_bullet or number_ is not None
            start = line.start + number_.end() if number_ else line.content_start
            content = text.text[start : line.end].strip()
            if not content:
                continue
            if (
                (section is None or section.section_type not in _ASKS)
                and not listed
                and _LEAD_IN_RE.match(content)
                and line.index + 1 < len(text.lines)
                and text.lines[line.index + 1].has_bullet
                and not self._skill_mentions(line, line.start, line.end)
            ):
                # "The ideal candidate will meet the points below." ends a list of duties.
                open_section((J.SKILLS, None), line.start, None)
                inline, one_of = False, None
                continue
            kind = None if line.has_bullet else self._heading_line(text, line, content, section)
            if kind is not None:
                heading = _HEAD_TRIM_RE.sub("", content) or content
                open_section(kind, line.start, heading)
                inline, one_of = False, None
                continue
            if section is None or (inline and not listed):
                open_section((J.UNCLASSIFIED, None), line.start, None)
                inline = False
            current = section
            assert current is not None  # noqa: S101 - set above
            if m := _INTRO_COUNT_RE.search(content):
                n = 1 if m["n"].lower() == "any" else int(number(m["n"]))
                one_of = (line.start, n)
            elif not listed:
                one_of = None
            if self._field(current, line, content, out):
                continue
            for begin, b in clauses(text.text[start : line.end], start):
                a = begin
                label = _LABEL_RE.match(text.text[a:b])
                kind = heading_kind(label["h"]) if label else None
                if label and kind is not None:
                    if kind[1] is None and kind[0] is J.SKILLS and current.section_type in _ASKS:
                        pass  # "Skills: Python" below "Requirements"
                    elif listed:
                        current = JDSection(**{
                            **current.model_dump(), "section_type": kind[0],
                            "default_priority": kind[1], "heading": label["h"].strip(),
                            "is_requirement_section": kind[0] not in NON_REQUIREMENT_SECTIONS,
                        })  # fmt: skip
                    else:
                        current, inline = open_section(kind, a, label["h"].strip()), True
                    a += label.end()
                self._statement(text, line, (a, b), current, out, one_of if listed else None)
            if content.endswith(":") and current.section_type in _OPEN and not listed:
                # "Candidates must have:" speaks for the list below it.
                wish, _, cue = self._cue(content, None)
                open_section((J.SKILLS, wish if cue else None), line.end, None)
        ends = [s.char_start for s in out.sections[1:]] + [len(text.text) + 1]
        out.sections = [
            s.model_copy(
                update={
                    "char_end": max(
                        [ln.end for ln in text.lines if s.char_start <= ln.start < end]
                        or [s.char_start]
                    )
                }
            )
            for s, end in zip(out.sections, ends, strict=True)
        ]
        return out

    def _heading_line(
        self, text: ExtractionText, line: Line, content: str, section: JDSection | None
    ) -> Kind | None:
        _, colon, rest = content.partition(":")
        if colon and rest.strip(" *_#"):
            return None
        kind = heading_kind(content)
        if kind is not None:
            # "Education" below "Requirements" is a part of it.
            inherits = section is not None and section.section_type in _ASKS
            bare = re.fullmatch(_NOUNS, _HEAD_TRIM_RE.sub("", content.casefold()))
            if section is not None and inherits and bare and section.default_priority is not None:
                return section.section_type, section.default_priority
            return kind
        if _LEAD_IN_RE.match(content):
            return None
        # A short line between two lists is a heading nobody taught the rules. The priority of the
        # list above does not go on: what the new one means is unknown.
        lines = text.lines
        before = lines[line.index - 1] if line.index else None
        after = lines[line.index + 1] if line.index + 1 < len(lines) else None
        if (
            before is not None
            and after is not None
            and before.has_bullet
            and after.has_bullet
            and len(content.split()) <= 10
            and content[:1].isupper()
            and content[-1] not in ".;,"
            and not _INTRO_COUNT_RE.search(content)
            and not self._skill_mentions(line, line.start, line.end)
            and _NUMBERING_RE.match(line.text) is None
        ):
            wish, _, cue = self._cue(content, None)  # "It would be nice if you also had"
            if cue:
                return J.SKILLS, wish
            return (J.UNCLASSIFIED, None) if len(content.split()) <= 7 else None
        return None

    @staticmethod
    def _field(section: JDSection, line: Line, content: str, out: _Reading) -> bool:
        """ "Job title: ...", "Job type: ..." and a title in the first line."""
        if m := _TYPE_LABEL_RE.match(content):
            out.employment_type = out.employment_type or m["t"].strip()
            return True
        if m := _TITLE_LABEL_RE.match(content):
            out.title = out.title or m["t"].strip()
            return True
        if (
            line.index == 0
            and section.section_type is J.UNCLASSIFIED
            and title_score(content) >= 3
            and len(content.split()) <= 8
            and content[-1] != "."
        ):
            out.title = out.title or _HEAD_TRIM_RE.sub("", content)
            return True
        return False

    # ------------------------------------------------------------------------------ statements
    def _statement(
        self,
        text: ExtractionText,
        line: Line,
        at: tuple[int, int],
        section: JDSection,
        out: _Reading,
        one_of: tuple[int, int] | None,
    ) -> None:
        a, b = at
        clause = text.text[a:b]
        if not section.is_requirement_section or not _WORD_RE.search(clause):
            return
        if (
            _EMPLOYER_RE.match(clause) or _OFFER_RE.search(clause) or _APPLY_RE.match(clause)
        ) and section.section_type is not J.RESPONSIBILITIES:
            if _WANTS_RE.search(clause) and self._skill_mentions(line, a, b):
                problem = "read as a statement about the employer or the application"
                out.statements.append(_Statement(a, b, problem))
            return
        if section.section_type in _OPEN:
            named = self._skill_mentions(line, a, b)
            if section.heading and line.has_bullet:
                pass  # a list below an unknown heading
            elif not _WANTS_RE.search(clause):
                if named and not (line.has_bullet and len(clause.split()) <= 6):
                    # The first line is a title more often than a wish.
                    if line.index:
                        out.statements.append(
                            _Statement(a, b, "names a skill, but does not say that it is wanted")
                        )
                    return
                if not named:
                    return
        conditions = self._conditions(clause, a)
        reqs: list[_Req] = []
        for x, y in _outside((a, b), [c for c, _ in conditions]):
            reqs += self._parts(text, line, x, y, section)
        if clause.rstrip().endswith(":") and all(r.category is C.OTHER for r in reqs):
            return  # "Experience with:" introduces the list below it
        for r in reqs:
            r.clause = (a, b)
            r.condition = next(
                (c for c, scope in conditions if scope[0] <= r.start < scope[1]), None
            )
            r.one_of = one_of
        # The whole statement stays the text of a duty and of what no rule knows.
        others = [r for r in reqs if r.category in {C.OTHER, C.RESPONSIBILITY}]
        if others and len(others) == len(reqs) and not conditions:
            others[0].start, others[0].end = a, b
        self._prioritise(text.text, (a, b), reqs, section)
        for r in reqs:
            r.qualifiers = self._qualifiers(text.text, r, reqs)
            out.pending.append((r, section))
        out.statements.append(_Statement(a, b))

    @staticmethod
    def _conditions(clause: str, offset: int) -> list[tuple[tuple[int, int], tuple[int, int]]]:
        """(span, scope) of every condition: a leading one governs what follows, a trailing one
        the item it stands behind."""
        found: list[tuple[int, int]] = []
        for pattern in _CONDITION_RES:
            for m in pattern.finditer(clause):
                start, end = m.span()
                if _NOT_KNOWN_RE.search(clause[:start]) or any(
                    s < end and start < e for s, e in found
                ):
                    continue
                cut = "," if not clause[:start].strip(" ,(*") else r",\s(?:or|and|but)\s"
                if short := re.search(cut, m.group()):
                    end = start + short.start()
                found.append((start, start + len(clause[start:end].rstrip(" ,.("))))
        out = []
        for start, end in sorted(found):
            before = clause[:start]
            if not before.strip(" ,(*"):
                rest = clause.find(";", end)
                scope = (end, rest if rest >= 0 else len(clause))
            else:
                last = max(
                    before.rfind(";"), *(before.rfind(f", {w} ") for w in ("and", "or", "plus"))
                )
                scope = (last + 1 if last > 0 else 0, start)
            out.append(((offset + start, offset + end), (offset + scope[0], offset + scope[1])))
        return out

    def _parts(
        self, text: ExtractionText, line: Line, a: int, b: int, section: JDSection
    ) -> list[_Req]:
        """Requirements in a stretch of a statement without its conditions."""
        a += len(text.text[a:b]) - len(text.text[a:b].lstrip(" ,"))
        clause = text.text[a:b]
        here = (a, b)
        if not _WORD_RE.search(clause):
            return []
        # "Five years of Java, three years of Python": one length in each part.
        cuts = [a]
        for m in re.finditer(r"[;,]\s+", clause):
            following = _experience_bounds(clause[m.end() :])
            if (
                following
                and following[1] is not None  # not "..., at most five years"
                and _experience_bounds(text.text[cuts[-1] : a + m.start()])
            ):
                cuts.append(a + m.end())
        reqs = [
            r
            for x, y in zip(cuts, [*cuts[1:], b], strict=True)
            for r in self._lengths(text.text, x, y, line)
        ]
        certs = [] if section.section_type is J.RESPONSIBILITIES else self._credentials(clause)
        reqs += [
            _Req(
                C.CERTIFICATION,
                a + s,
                a + e,
                here,
                here,
                certification=clause[s:e],
                rule="REQ-CERT",
            )
            for s, e in certs
        ]
        if section.section_type is not J.RESPONSIBILITIES:
            reqs += self._education(clause, a, here, certs)
        if _LANG_CUE_RE.search(clause) or section.section_type in _ASKS or _WANTS_RE.search(clause):
            reqs += [
                _Req(C.LANGUAGE, a + m.start(), a + m.end(), here, here, language=m.group(), rule="REQ-LANG")
                for m in LANGUAGE_RE.finditer(clause)
                if not _DEGREE_IN_RE.search(clause[: m.start()])
            ]  # fmt: skip
        taken = [
            (r.start, r.end)
            for r in reqs
            if r.category in {C.CERTIFICATION, C.LANGUAGE, C.EDUCATION}
            or (r.experience and r.experience.experience_type == "role_specific")
        ]
        duty = section.section_type is J.RESPONSIBILITIES
        for mention in self._skill_mentions(line, a, b):
            if any(s <= mention.start and mention.end <= e for s, e in taken):
                continue
            rec = self.taxonomy.records[mention.skill_id]
            category = {
                SkillCategory.SOFT: C.SOFT_SKILL,
                SkillCategory.DOMAIN: C.DOMAIN_KNOWLEDGE,
            }.get(rec.category, C.TECHNICAL_SKILL)
            reqs.append(
                _Req(category, mention.start, mention.end, here, here, skill_id=mention.skill_id,
                     name=rec.canonical_name, is_explicit=not duty, mention=mention, rule="REQ-SKILL")
            )  # fmt: skip
        if duty:
            reqs.append(_Req(C.RESPONSIBILITY, a, b, here, here, rule="REQ-RESP"))
        elif (
            section.section_type in _ASKS
            and not reqs
            and len(clause.split()) >= 2
            and re.search(r"[^\W\d_]{3}", clause)
        ):
            note = "no specific skill, experience or qualification recognised"
            reqs.append(_Req(C.OTHER, a, b, here, here, rule="REQ-OTHER", uncertainty=[note]))
        return reqs

    # ------------------------------------------------------------------------------ the parts
    def _skill_mentions(self, line: Line, a: int, b: int) -> list[RawMention]:
        """Also names like "React" or "Go" that stand as an item: "Knowledge of React"."""
        if line.names is None:
            found = self.skills.match_line(line)
            sure = self.skills.filter_ambiguous(found, CVSectionType.UNCLASSIFIED)
            line.names = (found, {id(m) for m in sure}, {m.token_start for m in found})
        found, sure_ids, name_starts = line.names
        tokens = line.tokens
        kept: list[RawMention] = []
        for m in found:
            if m.start < a or m.end > b:
                continue
            before = tokens[m.token_start - 1] if m.token_start else None
            first = before is None or before.start < a
            after = [t.text for t in tokens[m.token_end : m.token_end + 2] if t.end <= b]
            if id(m) in sure_ids:
                # "Swift and accurate data entry": an adjective that opens the sentence.
                adjective = (
                    first and m.alias is not None and m.alias.alias.ambiguous
                    and after[:1] == ["and"] and after[1:] and after[1].islower()
                    and m.token_end + 1 not in name_starts
                )  # fmt: skip
                if not adjective:
                    kept.append(m)
            elif _stands_as_item(
                line.text[m.start - line.start : m.end - line.start],
                None if first or before is None else before.text,
                after,
            ):
                kept.append(m)
        return kept

    def _lengths(self, src: str, a: int, b: int, line: Line) -> list[_Req]:
        """Lengths of experience, also without the word "experience": "Five years as a ..."."""
        reqs = self._experience(src, a, b, line)
        clause = src[a:b]
        bounds = _experience_bounds(clause)
        done = {"REQ-EXP-NONE", "REQ-EXP-INTERN"}
        if self.config.corrections is not None and self.config.corrections.experience:
            done.discard("REQ-EXP-INTERN")  # its length is read below
        if bounds is None or any(r.rule in done for r in reqs):
            return reqs
        hit, low, high = bounds
        fixes = self.config.corrections
        intern = _INTERNSHIP_EXP_RE.search(clause, hit.end())
        if intern and fixes is not None and fixes.experience:
            here = (a, b)
            return [
                _Req(
                    C.WORK_EXPERIENCE, a + hit.start(), a + intern.end(), here, here,
                    experience=ExperienceRequirement(
                        min_years=low, max_years=high, experience_type="internship",
                        original_text=clause[hit.start() : intern.end()],
                    ),
                    rule="REQ-EXP-INTERN",
                )
            ]  # fmt: skip
        before, after = clause[: hit.start()], clause[hit.end() :]
        if reqs:
            exp = reqs[0].experience
            if exp is None or exp.associated_skill_ids or exp.associated_role:
                return reqs
        elif _NO_JOB_TIME_RE.search(clause):
            return reqs
        kind, role, skills, start, end = "general", None, [], hit.start(), hit.end()
        if m := _ROLE_BEFORE_RE.search(before):
            kind, role, start = "role_specific", m["role"], m.start("role")
        elif (m := _AFTER_LENGTH_RE.match(after)) and not (
            reqs and m["comp"].lower().startswith("experience")
        ):
            comp = (a + hit.end() + m.start("comp"), a + hit.end() + m.end("comp"))
            end = comp[1] - a
            skills = [] if m["prep"].lower() == "as" else self._skill_mentions(line, *comp)
            if m["prep"].lower() == "as":
                kind = "role_specific"
            role = None if skills else m["comp"].strip(" ,")
        else:
            # "MySQL (three years minimum)", "a QA background of 3 to 5 years"
            floor = max(before.rfind(";"), before.rfind(","), -1) + 1
            skills = self._skill_mentions(line, a + floor, a + hit.start())
            if skills:
                start = skills[0].start - a
            elif _BEFORE_LENGTH_RE.search(before) and not reqs:
                role = before[floor:].strip(" ,(-:\u2013\u2014")
                role = re.sub(r"\s+(?:for|of|over|during)$", "", role) or None
                start = floor + len(before[floor:]) - len(before[floor:].lstrip())
            elif not reqs:
                return reqs
        if skills:
            kind = "skill_specific"
        ids = sorted({m.skill_id for m in skills})
        if reqs:
            r = reqs[0]
            assert r.experience is not None  # noqa: S101 - checked above
            r.experience = r.experience.model_copy(
                update={
                    "experience_type": kind,
                    "associated_role": role,
                    "associated_skill_ids": ids,
                }
            )
            return reqs
        words = clause[start:end].strip(" ,")
        return [
            _Req(
                C.WORK_EXPERIENCE, a + start, a + start + len(clause[start:end].rstrip(" ,")), (a, b), (a, b),
                experience=ExperienceRequirement(
                    min_years=low, max_years=high, experience_type=kind,
                    associated_skill_ids=ids, associated_role=role, original_text=words,
                ),
                rule="REQ-EXP-YEARS",
            )
        ]  # fmt: skip

    @staticmethod
    def _credentials(clause: str) -> list[tuple[int, int]]:
        found: list[tuple[int, int]] = []

        def add(s: int, e: int) -> None:
            if e - s >= 2 and not any(s < y and x < e for x, y in found):
                found.append((s, e))

        def named(s: int, e: int) -> tuple[int, int]:
            """Without the words that say what kind of paper it is or that one must hold it."""
            words = list(re.finditer(r"\S+", clause[s:e]))
            last = -1
            for i, w in enumerate(words):
                if w.group().casefold().strip(",") in _NOT_NAME:
                    last = i
            rest = words[last + 1 :]
            return (s + rest[0].start(), s + rest[-1].end()) if rest else (e, e)

        if _EXPERIENCE_OF_RE.search(clause):
            return []
        whole = _credential_clause(clause) if re.search(r"(?i)certif|licen[cs]e", clause) else None
        if whole and not _NOT_ONE_NAME_RE.search(clause[whole[0] : whole[1]]):
            words = list(re.finditer(r"\S+", clause[whole[0] : whole[1]]))
            while words and words[0].group().casefold() in _NOT_NAME:
                words.pop(0)
            if words:
                return [(whole[0] + words[0].start(), whole[1])]
        for m in _CERT_PAIR_RE.finditer(clause):
            for g in ("a", "b"):
                add(*named(*m.span(g)))
        for m in _CERT_NAMED_RE.finditer(clause):
            s, e = named(*m.span("n"))
            if s < e:
                add(s, m.end())
        for m in _CERT_IN_RE.finditer(clause):
            add(*m.span("n"))
        for m in _CERT_TITLE_RE.finditer(clause):
            add(*m.span())
        return sorted(found)

    @staticmethod
    def _education(
        clause: str, a: int, here: tuple[int, int], certs: Iterable[tuple[int, int]]
    ) -> list[_Req]:
        masked = _LEVEL_PHRASE_RE.sub(lambda m: "x" * len(m.group()), clause)
        out: list[_Req] = []
        pos = 0
        while True:
            rest = " " * pos + masked[pos:]
            q = find_qualification(rest)
            if q is not None and q[0].value in {"professional", "certificate"}:
                q = None
            hits = [m for m in (q[1] if q else None, _DEGREE_RE.search(rest)) if m is not None]
            if not hits:
                break
            start = min(m.start() for m in hits)
            if any(s <= start < e for s, e in certs):
                break
            first = max(m.end() for m in hits if m.start() == start)
            stop_m = _EDU_STOP_RE.search(clause, max(start, first - 1))
            pos = max(stop_m.start() if stop_m else len(clause.rstrip()), first)
            out.append(
                _Req(C.EDUCATION, a + start, a + pos, here, here,
                     qualification=clause[start:pos].strip(" ,"),
                     level=q[0].value if q else None, rule="REQ-EDU")
            )  # fmt: skip
        if not out:
            return []
        start = out[0].start - a
        if eq := _EQUIV_RE.search(clause, start):
            out.append(
                _Req(
                    C.WORK_EXPERIENCE, a + eq.start() + 3, a + eq.end(), here, here,
                    experience=ExperienceRequirement(
                        experience_type="general", associated_role="equivalent experience",
                        original_text=eq.group()[3:],
                    ),
                    rule="REQ-EXP-EQUIV",
                )
            )  # fmt: skip
        return out

    # -------------------------------------------------------------------------------- priority
    @staticmethod
    def _cue(
        seg: str, default: tuple[RequirementPriority, str | None] | None
    ) -> tuple[RequirementPriority, PriorityBasis, str | None]:
        """Words of the statement, then the heading, then a quantity, then nothing."""
        local = PriorityBasis.LOCAL_CUE
        if m := _FIRM_RE.search(seg):
            return P.REQUIRED, local, m.group()
        negated = (
            _NOT_WANTED_RE.search(seg) or _NEGATED_CUES.search(seg) or _ELLIPTIC_NOT_RE.search(seg)
        )
        req = None if negated or _FRESH_RE.search(seg) else _REQUIRED_RE.search(seg)
        pref = _PREFERRED_RE.search(seg)
        if req and pref:
            return P.AMBIGUOUS, local, f"{req.group()} / {pref.group()}"
        for m, priority in (
            (pref, P.PREFERRED), (_OPTIONAL_CUES.search(seg), P.OPTIONAL),
            (negated, P.NOT_REQUIRED), (req, P.REQUIRED),
        ):  # fmt: skip
            if m:
                return priority, local, m.group()
        if default is not None:
            return default[0], PriorityBasis.SECTION_HEADING, default[1]
        if m := _QUANTITY_RE.search(seg):
            return P.REQUIRED, local, m.group()
        return P.UNSPECIFIED, PriorityBasis.DEFAULT, None

    def _prioritise(
        self, src: str, at: tuple[int, int], reqs: list[_Req], section: JDSection
    ) -> None:
        a, b = at
        chars = list(src[a:b])
        for r in reqs:
            if r.condition:  # its words say when, and not how important
                x, y = r.condition
                chars[x - a : y - a] = " " * (y - x)
        brackets: dict[int, str] = {}
        runs: dict[int, tuple[int, int]] = {}
        plain = "".join(chars)
        for i, r in enumerate(reqs):
            if r.category in {C.OTHER, C.RESPONSIBILITY}:
                continue
            if m := _BRACKET_RE.match(plain, r.end - a):
                first = _choice_start(plain, [(x.start - a, x.end - a) for x in reqs], i, brackets)
                for k in range(first, i + 1):  # "React or Vue (preferred)"
                    brackets[k], runs[k] = m["cue"], (first, i)
                chars[m.start() : m.end()] = " " * (m.end() - m.start())
        clause = "".join(chars)
        default = (
            (section.default_priority, section.heading)
            if section.default_priority is not None
            else None
        )
        segments = _segments(clause, sorted(r.start - a for r in reqs))
        decided: list[tuple[RequirementPriority, PriorityBasis, str | None]] = []
        for x, y in segments:
            seg = clause[x:y]
            now = self._cue(seg, default)
            if decided and _ELLIPTIC_YES_RE.search(seg) and decided[-1][0] is P.NOT_REQUIRED:
                now = (P.REQUIRED, PriorityBasis.LOCAL_CUE, seg.split()[-1])  # "..., but SQL is"
            decided.append(now)
        for i, r in enumerate(reqs):
            k = next((k for k, (x, y) in enumerate(segments) if x <= r.start - a < y + 1), 0)
            r.seg = (a + segments[k][0], a + segments[k][1])
            r.decided = self._cue(brackets[i], default) if i in brackets else decided[k]
            if i in brackets:
                first, last = runs[i]
                alone = first == 0 or reqs[first - 1].start < a + segments[k][0]
                r.seg = (a + segments[k][0] if alone else reqs[first].start, reqs[last].end)

    # ------------------------------------------------------------------------------- qualifiers
    @staticmethod
    def _qualifiers(src: str, r: _Req, reqs: list[_Req]) -> RequirementQualifiers | None:
        if r.category in {C.RESPONSIBILITY, C.OTHER}:
            return None
        lead = src[max(r.seg[0], r.start - 1000) : r.start]
        tail = src[r.end : max(r.end, min(r.seg[1], r.end + 40))]
        own = src[r.start : r.end]
        depth = level = None
        if r.category not in {C.EDUCATION, C.CERTIFICATION, C.LANGUAGE}:
            if r.category is C.WORK_EXPERIENCE:
                lead, tail = "", src[r.start : r.end] + tail[:20]
            hits = [
                (m.start(), -m.end(), name)
                for name, p in _DEPTHS
                if (m := re.compile(rf"\s*(?:{p.pattern})", re.I).match(tail))
            ]
            if r.category is C.WORK_EXPERIENCE:
                names = [name for name, p in _DEPTHS if p.search(tail)]
                professional = re.search(
                    r"\b(?:professional|commercial|industry|paid)\b", tail, re.I
                )
                depth = (
                    "professional"
                    if professional
                    else ("practical" if "practical" in names else None)
                )
            elif hits:
                depth = min(hits)[2]
                if depth == "practical" and re.search(
                    r"\b(?:professional|commercial|industry)\s*$", lead, re.I
                ):
                    depth = "professional"
            else:
                depth = _depth_before(lead)
        if r.category is not C.WORK_EXPERIENCE:
            after = re.match(
                rf"\s*,?\s*(?:[(:\u2013\u2014-]\s*)?(?:at\s+)?(?:an?\s+)?(?P<l>{_LEVEL_RE.pattern})"
                r"(?=\s*(?:level|[),.;]|$))",
                tail, re.I,
            )  # fmt: skip
            before_ = [*_LEVEL_RE.finditer(lead)][-1:]
            inside = _LEVEL_RE.search(own) if r.skill_id else None
            if after:
                level = after["l"]
            elif inside:
                level = inside.group()
            elif before_ and len(lead) - before_[0].end() <= 60:
                level = before_[0].group()
        around = src[max(r.clause[0], r.start - 30) : r.end]
        validity = _VALID_RE.search(around) if r.category is C.CERTIFICATION else None
        done = (
            _COMPLETE_RE.search(src[r.clause[0] : r.end])
            if r.category in {C.CERTIFICATION, C.EDUCATION}
            else None
        )
        if not any((depth, level, validity, done)):
            return None
        return RequirementQualifiers.model_validate(
            {
                "depth": depth,
                "level": level,
                "validity": validity.group() if validity else None,
                "completion": done.group() if done else None,
            }
        )

    # ---------------------------------------------------------------------------------- groups
    def _groups(self, src: str, reqs: list[_Req]) -> list[Group]:
        out: list[Group] = []
        by_clause: dict[tuple[int, int], list[int]] = {}
        for i, r in enumerate(reqs):
            if r.decided is None or r.decided[0] is not P.NOT_REQUIRED:
                by_clause.setdefault(r.clause, []).append(i)
        for at, idx in by_clause.items():
            self._alternatives(src, reqs, idx, out)
            self._skill_groups(src, reqs, at, [i for i in idx if reqs[i].skill_id], out)
        # "One of the following:" and the list below it.
        lists: dict[tuple[int, int], list[int]] = {}
        in_group = {i: -k for k, g in enumerate(out, 1) for i in g[1] if i >= 0}
        for i, r in enumerate(reqs):
            if r.one_of is not None and r.category is not C.OTHER:
                member = in_group.get(i, i)
                if member not in lists.setdefault(r.one_of, []):
                    lists[r.one_of].append(member)
        for (_, n), members in lists.items():
            if len(members) >= 2:
                out.append((R.ANY_OF, members, n, "list below 'one of the following'", _CLEAR))
        return out

    @staticmethod
    def _alternatives(src: str, reqs: list[_Req], idx: list[int], out: list[Group]) -> None:
        """A degree, a certificate or a length of experience joined to the next one by "or"."""
        items = [i for i in idx if reqs[i].category in _JOINED]
        runs: list[list[int]] = [[]]
        for i in items:
            if runs[-1] and not _ALTERNATIVE_RE.fullmatch(
                src[reqs[runs[-1][-1]].end : reqs[i].start]
            ):
                runs.append([])
            runs[-1].append(i)
        for run in runs:
            if len(run) < 2 or len({(reqs[i].seg, reqs[i].condition) for i in run}) > 1:
                continue
            degree = any(reqs[i].category is C.EDUCATION for i in run)
            relation = R.ALTERNATIVE_QUALIFICATION if degree else R.ANY_OF
            out.append((relation, run, 1, "alternatives joined by 'or'", _CLEAR))

    def _skill_groups(
        self, src: str, reqs: list[_Req], at: tuple[int, int], idx: list[int], out: list[Group]
    ) -> None:
        runs: list[tuple[list[int], list[list[str]]]] = []
        for i in sorted(idx, key=lambda i: reqs[i].start):
            r = reqs[i]
            if runs:
                last = reqs[runs[-1][0][-1]]
                words = _links(src[last.end : r.start])
                if words is not None and (last.seg, last.condition) == (r.seg, r.condition):
                    runs[-1][0].append(i)
                    runs[-1][1].append(words)
                    continue
            runs.append(([i], []))
        for run, gaps in runs:
            if len(run) < 2:
                continue
            before = src[at[0] : reqs[run[0]].start]
            count = _COUNT_RE.search(before)
            flat = {w for g in gaps for w in g}
            has_or = bool(flat & {"or", "nor", "and/or"})
            has_and = bool(flat & {"and", "&"})
            if count and count["n"]:
                n = int(number(count["n"]))
                out.append((R.ANY_OF, run, n, f"minimum count: {count.group().strip()}", _CLEAR))
            elif has_or and has_and:
                self._nested(src, reqs, run, gaps, out)
            elif has_or or count:
                out.append((R.ANY_OF, run, 1, "alternatives joined by 'or'", _CLEAR))
            elif flat and flat <= {"/"}:
                basis = "slash-separated alternatives"
                out.append((R.ANY_OF, run, 1, basis, ExtractionStatus.AMBIGUOUS))
            elif _EXAMPLE_RE.search(before[-30:]):
                out.append((R.ANY_OF, run, 1, "illustrative examples ('such as')", _CLEAR))
            else:
                # Soft skills and other skills stay apart, as in the older rules.
                for soft in (False, True):
                    part = [i for i in run if (reqs[i].category is C.SOFT_SKILL) == soft]
                    if len(part) >= 2:
                        out.append((R.ALL_OF, part, None, "list joined by 'and' or commas", _CLEAR))

    @staticmethod
    def _nested(
        src: str, reqs: list[_Req], run: list[int], gaps: list[list[str]], out: list[Group]
    ) -> None:
        """ "Docker and either AWS or Azure", "(A or B) and C", "A or B, and C"."""
        depth, depths, pos = 0, [], src.rfind("\n", 0, reqs[run[0]].start) + 1
        for i in run:
            piece = src[pos : reqs[i].start]
            depth += piece.count("(") - piece.count(")")
            depths.append(max(depth, 0))
            pos = reqs[i].start
        cuts: list[int] | None = None
        outer_and = True
        if len(set(depths)) > 1:
            cuts = [k for k in range(1, len(run)) if depths[k] != depths[k - 1]]
            cuts += [k for k in range(1, len(run)) if depths[k] == depths[k - 1] == 0]
            words = {w for k in cuts for w in gaps[k - 1]}
            outer_and = "or" not in words
            cuts = cuts if not ("or" in words and words & {"and", "&"}) else None
        elif any("either" in g for g in gaps):
            k = next(k for k, g in enumerate(gaps, 1) if "either" in g)
            if not any("or" in g for g in gaps[: k - 1]):
                ends = [j for j in range(k + 1, len(run)) if {"and", "&"} & {*gaps[j - 1]}]
                cuts = [*range(1, k + 1), *(range(ends[0], len(run)) if ends else ())]
        else:
            # A comma before the word marks the outer level: "PostgreSQL or Oracle, and Git".
            for word, other in (("and", "or"), ("or", "and")):
                strong = [k for k, g in enumerate(gaps, 1) if g[:2] == [",", word]]
                weak = [g for k, g in enumerate(gaps, 1) if k not in strong]
                if (
                    strong
                    and all(word not in g for g in weak)
                    and [","] not in weak
                    and any(other in g for g in weak)
                ):
                    cuts, outer_and = strong, word == "and"
                    break
        if not cuts:
            why = "mixed 'and' / 'or'"
            out.append((R.AMBIGUOUS, run, None, why, ExtractionStatus.AMBIGUOUS))
            return
        edges = [0, *sorted(set(cuts)), len(run)]
        members: list[int] = []
        for x, y in pairwise(edges):
            part = run[x:y]
            if len(part) == 1:
                members.append(part[0])
                continue
            any_ = any("or" in g for g in gaps[x : y - 1])
            basis = "inner alternatives" if any_ else "inner list"
            out.append((R.ANY_OF if any_ else R.ALL_OF, part, 1 if any_ else None, basis, _CLEAR))
            members.append(-len(out))
        relation = (R.ALL_OF, None) if outer_and else (R.ANY_OF, 1)
        out.append((relation[0], members, relation[1], "nested 'and' / 'or'", _CLEAR))

    # ---------------------------------------------------------------------------- completeness
    def _completeness(
        self,
        text: ExtractionText,
        view: ExtractionText,
        reading: _Reading,
        reqs: list[_Req],
        profile: JobDescriptionProfile,
        warnings: list[ExtractionWarning],
    ) -> ExtractionCompleteness:
        by_clause: dict[tuple[int, int], list[_Req]] = {}
        for r in reqs:
            by_clause.setdefault(r.clause, []).append(r)
        mixed = [
            g.evidence[0].span for g in profile.groups if g.relation is R.AMBIGUOUS and g.evidence
        ]
        open_: list[UnresolvedStatement] = []

        def report(a: int, b: int, state: str, reason: str) -> None:
            ev = text.evidence(a, b, method="rule", extractor=COMPONENT, version=self.version)
            assert ev.span is not None  # noqa: S101 - always set by evidence()
            open_.append(
                UnresolvedStatement.model_validate(
                    {"span": ev.span, "snippet": ev.snippet[:300], "state": state, "reason": reason}
                )
            )

        extracted = 0
        for s in reading.statements:
            if s.problem is not None:
                report(s.start, s.end, "not_evaluated", s.problem)
                continue
            own = by_clause.get((s.start, s.end), [])
            if not own:
                report(s.start, s.end, "not_evaluated", "no requirement was recognised")
            elif any(r.decided and r.decided[0] is P.AMBIGUOUS for r in own) or any(
                m and s.start <= m.start < s.end for m in mixed
            ):
                report(
                    s.start,
                    s.end,
                    "ambiguous",
                    "conflicting priority words, or 'and' mixed with 'or'",
                )
            elif all(r.category is C.OTHER for r in own):
                report(
                    s.start,
                    s.end,
                    "unsupported",
                    "kept as text; no rule knows this kind of requirement",
                )
            elif left := _left_over(view.text, s, own):
                report(*left, "partially_extracted", "these words are in no requirement")
            else:
                extracted += 1
        states = [u.state for u in open_]
        limitations = []
        if not any(s.heading for s in profile.sections):
            limitations.append("No headings: requirements were found by their wording only.")
        if any(w.code in {"JDX-001", "JDX-003"} for w in warnings):
            limitations.append("A limit was reached: the rest of the text was not read.")
        missing = sum(x in {"not_evaluated", "partially_extracted"} for x in states)
        if missing:
            warnings.append(
                ExtractionWarning(
                    code="JDX-004",
                    message=f"{missing} statement(s) may hold requirements that were not extracted; "
                    "see completeness.unresolved.",
                    component=COMPONENT,
                )
            )
        return ExtractionCompleteness(
            statements=len(reading.statements),
            extracted=extracted,
            partially_extracted=states.count("partially_extracted"),
            ambiguous=states.count("ambiguous"),
            unsupported=states.count("unsupported"),
            not_evaluated=states.count("not_evaluated"),
            complete=False if open_ or limitations else None,
            limitations=limitations,
            unresolved=open_,
        )


# --------------------------------------------------------------------------------------- helpers
def _outside(at: tuple[int, int], holes: list[tuple[int, int]]) -> Iterator[tuple[int, int]]:
    pos = at[0]
    for s, e in sorted(holes):
        if s > pos:
            yield pos, s
        pos = max(pos, e)
    if pos < at[1]:
        yield pos, at[1]


_ITEM_BEFORE: Final = frozenset(
    [
        "of",
        "with",
        "in",
        "using",
        "or",
        "and",
        ",",
        "/",
        "either",
        "(",
        "&",
        ":",
        "strong",
        "solid",
        "know",
        "some",
        "basic",
        "advanced",
        "intermediate",
        "expert",
        "good",
        "excellent",
        "need",
        "as",
        "both",
        "-",
        "–",
        "—",
        "also",
        "ideally",
        "*",
        "both",
    ]
)
_ITEM_AFTER: Final = frozenset(
    [
        "or",
        "and",
        ",",
        "/",
        ")",
        "(",
        ".",
        ";",
        "&",
        ":",
        "is",
        "would",
        "isn't",
        "are",
        "experience",
        "knowledge",
        "skills",
        "proficiency",
        "developer",
        "development",
        "programming",
        "for",
        "framework",
        "at",
        "-",
        "–",
        "—",
        "if",
        "where",
        "when",
        "depending",
        "in",
        "preferred",
        "required",
        "desirable",
        "optional",
        "not",
    ]
)


def _stands_as_item(surface: str, before: str | None, after: list[str]) -> bool:
    """An ordinary word that is also a skill name, where only an item of a list can stand."""
    if not surface[:1].isupper() or (before and before.casefold() not in _ITEM_BEFORE):
        return False
    if after and after[0].casefold() not in _ITEM_AFTER:
        return False
    if before is None and after and after[0].casefold() in {"and", "or", ",", "in", "at", "for"}:
        return len(after) > 1 and after[1][:1].isupper()  # not "Swift and accurate work"
    return True


def _choice_start(text: str, spans: list[tuple[int, int]], i: int, taken: Container[int]) -> int:
    """First item of the choice that ends with item ``i``: "React/Vue", "Java, Kotlin or Go"."""
    first, joined = i, None
    while first and first - 1 not in taken:
        gap = text[spans[first - 1][1] : spans[first][0]]
        if joined is None:
            joined = next((r for r in (_SLASH_RE, _LAST_OR_RE) if r.fullmatch(gap)), None)
        elif not joined.fullmatch(gap):
            break
        if joined is None:
            break
        first -= 1
        joined = _OR_LIST_RE if joined is _LAST_OR_RE else joined
    return first


def _segments(clause: str, starts: list[int]) -> list[tuple[int, int]]:
    """Parts of a statement with priority words of their own (offsets in the clause)."""

    def cue(s: int, e: int) -> bool:
        return any(p.search(clause[s:e]) for p in _CUE_RES)

    def holds(s: int, e: int) -> bool:
        i = bisect.bisect_left(starts, s)
        return i < len(starts) and starts[i] < e

    parts: list[tuple[int, int]] = []
    pos = 0
    for m in [*_HARD_SPLIT_RE.finditer(clause), None]:
        end = m.start() if m else len(clause)
        start = pos
        for soft in _SOFT_SPLIT_RE.finditer(clause, pos, end):
            x, y = soft.span()
            # "CRM knowledge (HubSpot is essential)": a bracket can speak for its own item only.
            bracket = "(" in soft.group()
            stop = max(clause.find(")", y, end), y) if bracket else end
            both = cue(y, stop) and holds(y, stop) and holds(start, x)
            # "SQL, Docker is a plus": the verb is singular.
            alone = "," in soft.group() and _LAST_ONLY_RE.match(clause, y, end)
            if x > start and both and (bracket or alone or cue(start, x)):
                parts.append((start, x))
                start = y
        if end > start:
            parts.append((start, end))
        pos = m.end() if m else end
    out: list[tuple[int, int]] = []
    for s, e in parts:
        # "useful but not necessary": a part without a requirement describes the one before it.
        if out and not holds(s, e):
            out[-1] = (out[-1][0], e)
        else:
            out.append((s, e))
    return out or [(0, len(clause))]


def _depth_before(lead: str) -> str | None:
    """The wording of the nearest part of the list: "professional experience building" is one."""
    for part in reversed(re.split(r",|;|\band\b|\bor\b", lead)):
        names = [name for name, p in _DEPTHS if p.search(part)]
        if names:
            return "professional" if "professional" in names else names[0]
    return None


def _links(gap: str) -> list[str] | None:
    """The joining words between two names, or None if something else stands there."""
    if len(gap) > 45:
        return None
    words = re.sub(r"[(),/&]", lambda m: f" {m.group()} ", gap.casefold()).split()
    links = [w for w in words if w in _LINK]
    rest = [w for w in words if w not in _LINK]
    if not rest:
        return links if links or not gap.strip() else None
    return links if "or" in links and all(w in _FILLER for w in rest) else None


def _left_over(src: str, s: _Statement, own: list[_Req]) -> tuple[int, int] | None:
    """The longest stretch with content that no requirement of the statement covers."""
    spans = [(r.start, r.end) for r in own] + [r.condition for r in own if r.condition]
    best: tuple[int, int, int] | None = None
    for a, b in _outside((s.start, s.end), [x for x in spans if x]):
        words = [
            m
            for m in _WORD_RE.finditer(src, a, b)
            if m.group().casefold().strip(".'-") not in _PLAIN
            and not re.fullmatch(r"[\d.]+|[ABC][12]", m.group())
        ]
        # One proper name or number-like word is enough; ordinary words need company.
        names = [m for m in words if re.search(r"[A-Z0-9+#]", m.group()) and m.start() > s.start]
        if (names or len(words) >= 3) and (best is None or len(words) > best[0]):
            best = (len(words), words[0].start(), words[-1].end())
    return best[1:] if best else None
