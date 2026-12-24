"""Context-aware skill extraction against the versioned taxonomy.

Matching (per line, longest match first, non-overlapping):

1. ``exact``/``alias``: token-sequence lookup in the taxonomy index. Tokens keep
   technical punctuation, so "Java" never matches inside "JavaScript", "Git" never
   inside "GitHub", and "C" never inside "C++" or "C#". Case-sensitive aliases
   ("Go", "R", "^JS") must match their exact capitalisation.
2. Ambiguous names (ordinary words or single letters such as Go, R, React, Swift, Spring)
   are kept only with technical context: a skills section or a labelled skill list, a
   delimited list containing another unambiguous technical skill, an adjacent cue
   ("in R", "Go developer"), or an unambiguous skill within a few tokens.
3. ``fuzzy`` (optional, rapidfuzz): only for unmatched word n-grams at least
   ``min_alias_chars`` long, compared only with long, unambiguous, fuzzy-allowed aliases
   that share the first character. The similarity is recorded but is not an accuracy.

Context: each mention is classified from cue phrases in its own clause (negation,
learning, uncertainty, third-party use, training) or else from its section and record.
Mentions are aggregated into one ``SkillEntity`` per canonical skill.
"""

from __future__ import annotations

import bisect
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.cv import (
    POSITIVE_SKILL_STATUSES,
    CVSection,
    CVSectionType,
    MatchMethodKind,
    MentionQualifier,
    SkillCategory,
    SkillContext,
    SkillEntity,
    SkillEvidenceStatus,
    SkillExperienceStatement,
    SkillOccurrence,
)
from ats_engine.domain.evidence import TextSpan
from ats_engine.domain.extraction import (
    DurationPrecision,
    ExperienceDuration,
    ExtractionStatus,
    ExtractionWarning,
)
from ats_engine.extraction.config import ExtractionConfig
from ats_engine.extraction.cv_corrections import StatedLevel, level_follows, stated_level
from ats_engine.extraction.sections import section_for
from ats_engine.extraction.statements import activity_denied, claims, line_tokens, read
from ats_engine.extraction.taxonomy import AliasKind, IndexedAlias, Taxonomy
from ats_engine.extraction.text import (
    NUMBER,
    Deadline,
    ExtractionText,
    Line,
    Token,
    in_years,
    tokenize,
)

COMPONENT: Final = "skill_extractor"
VERSION: Final = "1.3.0"

_LIST_SEPARATORS: Final = frozenset({",", "|", "/", ";", "•", "·", "(", ")", "&", "+"})
_TECH_CUES_BEFORE: Final = frozenset({"in", "with", "using", "via", "and", "learning", "studying"})
_NEED_WORDS: Final = frozenset(
    [
        "required",
        "mandatory",
        "essential",
        "necessary",
        "needed",
        "optional",
        "preferred",
        "desirable",
        "advantageous",
        "beneficial",
        "useful",
        "advantage",
        "plus",
        "bonus",
        "must",
    ]
)
_TECH_CUES_AFTER: Final = frozenset(
    [
        "developer",
        "developers",
        "programming",
        "language",
        "languages",
        "framework",
        "frameworks",
        "library",
        "libraries",
        "code",
        "coding",
        "scripts",
        "scripting",
        "apps",
        "applications",
        "components",
        "hooks",
        "stack",
        "services",
        "api",
        "apis",
        "backend",
        "frontend",
        "microservices",
        "engineer",
        "engineers",
        "projects",
        "modules",
        "packages",
        "queries",
        "query",
        "charts",
        "dashboards",
        "server",
        "servers",
        "cluster",
        "clusters",
        "pipelines",
    ]
)
_COUNT_WORDS: Final = frozenset(
    [
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "fifteen",
        "twenty",
        "several",
    ]
)
_TOOL_VERBS: Final = frozenset({"use", "used", "using", "uses", "with"})
_REJECT_NEXT: Final = frozenset({"to", "through", "ahead", "back", "the", "a", "an", "out", "off"})
_SKILL_LABEL_RE: Final = re.compile(
    r"^\s*(?:[•\-*]\s*)?(?:programming languages|languages|frameworks|libraries|tools|technologies|"
    r"tech(?:nology)? stack|stack|databases|cloud|devops|platforms|software|built with|environment|"
    r"skills|technical skills|key skills|core skills|proficiencies|methodologies|testing|"
    r"data|bi|office|systems|other)\s*[:\-–]",
    re.I,
)

# Cue phrases (casefolded token sequences). Searched before the mention, in its clause.
_LEARNING: Final = (
    "currently learning", "interested in learning", "keen to learn", "eager to learn",
    "plan to learn", "planning to learn", "want to learn", "hope to learn", "hoping to learn",
    "would like to learn", "aiming to learn", "started learning", "beginning to learn",
    "self-studying", "learning", "studying", "teaching myself", "now learning",
    "keen to develop skills in", "looking to learn", "intend to learn",
)  # fmt: skip
_UNCERTAIN: Final = (
    "some exposure to", "basic exposure to", "limited exposure to", "exposure to",
    "familiar with", "familiarity with", "basic knowledge of", "basic understanding of",
    "awareness of", "limited experience with", "limited experience in",
    "introductory knowledge of", "some knowledge of",
)  # fmt: skip
_THIRD_PARTY: Final = (
    "worked with a team that used", "team that used", "team which used", "teams that used",
    "team that uses", "a team using", "teams using", "alongside a team using", "colleagues who used",
    "company uses", "company used", "client's", "the client used", "supported a team that used",
    "in a team that used", "the team used", "our team used", "department that used",
    "engineers who used", "developers who used",
)  # fmt: skip
_TRAINING: Final = (
    "course in", "course on", "training in", "training on", "workshop on", "workshop in",
    "bootcamp", "completed a course", "online course", "certificate course", "short course",
    "module on", "modules in", "modules:", "coursework in", "coursework:",
)  # fmt: skip
_PROFICIENCY_RE: Final = re.compile(
    r"^\s*(?:\(\s*(?P<p1>beginner|basic|elementary|intermediate|advanced|expert|proficient|"
    r"working knowledge|\d+\+?\s*(?:years?|yrs?))\s*\)|[-–:]\s*(?P<p2>beginner|basic|elementary|intermediate|advanced|expert|proficient)\b)",
    re.I,
)
_YEARS_BEFORE_RE: Final = re.compile(
    rf"\b(?P<n>{NUMBER})\+?\s*(?P<u>years?|yrs?|months?)['’]?\s+(?:of\s+)?(?:(?:professional|hands-on|commercial|"
    r"industry|production|practical)\s+)?(?:experience\s+)?(?:(?:with|in|using|of)\s+)?$",
    re.I,
)
_YEARS_AFTER_RE: Final = re.compile(
    r"^\s*(?:(?:software|systems?|tools?|development|programming)\s+)?"
    rf"(?:\(\s*(?P<n>{NUMBER})\+?\s*(?P<u>years?|yrs?|months?)\s*\)"
    rf"|[-–—:,]\s*(?P<n2>{NUMBER})\+?\s*(?P<u2>years?|yrs?|months?)\b)",
    re.I,
)
_LEVEL_LABEL_RE: Final = re.compile(
    r"^\s*(?:[•\-*]\s*)?(?P<p>beginner|basic|intermediate|advanced|expert|proficient)\s*[:\-–]",
    re.I,
)

# Bare cue words that are only cues right before the skill ("learning Go", not "learning
# platform built with React"): maximum tokens between cue and mention.
_TIGHT_CUES: Final[dict[tuple[str, ...], int]] = {("learning",): 0, ("studying",): 1}


_SECTION_CONTEXT: Final = {
    CVSectionType.SKILLS: SkillContext.SKILL_LIST,
    CVSectionType.SOFT_SKILLS: SkillContext.SKILL_LIST,
    CVSectionType.LANGUAGES: SkillContext.SKILL_LIST,
    CVSectionType.SUMMARY: SkillContext.SUMMARY_CLAIM,
    CVSectionType.CONTACT: SkillContext.SUMMARY_CLAIM,
    CVSectionType.EXPERIENCE: SkillContext.WORK_EXPERIENCE,
    CVSectionType.INTERNSHIPS: SkillContext.WORK_EXPERIENCE,
    CVSectionType.VOLUNTEERING: SkillContext.WORK_EXPERIENCE,
    CVSectionType.PROJECTS: SkillContext.PROJECT,
    CVSectionType.EDUCATION: SkillContext.EDUCATION,
    CVSectionType.CERTIFICATIONS: SkillContext.CERTIFICATION,
    CVSectionType.TRAINING: SkillContext.TRAINING,
}


C = SkillContext
# Contexts that only come from where a mention stands, so the sentence must support them.
_FREE_TEXT: Final = frozenset(
    {C.SKILL_LIST, C.SUMMARY_CLAIM, C.WORK_EXPERIENCE, C.PROJECT, C.OTHER}
)
_LEVEL_COUNTS: Final = _FREE_TEXT | {C.UNCERTAIN, C.UNCLASSIFIED}
_SAYS_USED: Final = frozenset({MentionQualifier.HISTORICAL, MentionQualifier.PERSONAL})


def _continues(line: Line, following: Line) -> bool:
    """``following`` is the rest of the sentence that ``line`` started (a wrapped line)."""
    end = line.text.rstrip()[-1:]
    return (
        not following.blank_before
        and not following.has_bullet
        and following.content[:1].islower()
        and end not in {".", "!", "?", ":", ";", ""}
    )


def _phrases(items: tuple[str, ...]) -> list[tuple[str, ...]]:
    return sorted((tuple(t.lower for t in tokenize(p)) for p in items), key=len, reverse=True)


_CUES: Final[tuple[tuple[SkillContext, list[tuple[str, ...]]], ...]] = (
    (SkillContext.THIRD_PARTY, _phrases(_THIRD_PARTY)),
    (SkillContext.LEARNING, _phrases(_LEARNING)),
    (SkillContext.UNCERTAIN, _phrases(_UNCERTAIN)),
    (SkillContext.TRAINING, _phrases(_TRAINING)),
)
# Cue phrases indexed by first token; rank = (context order, phrase order) keeps the
# priority of the original table while each window position costs one dict lookup.
_CUE_INDEX: Final[dict[str, list[tuple[int, int, SkillContext, tuple[str, ...]]]]] = {}
for _ci, (_ctx, _phr_list) in enumerate(_CUES):
    for _pi, _phr in enumerate(_phr_list):
        _CUE_INDEX.setdefault(_phr[0], []).append((_ci, _pi, _ctx, _phr))
# Mentions processed in full per skill and document; later repeats only count.
_PROCESS_FACTOR: Final = 4
# Tokens read on each side of a mention; bounds the work on very long lines.
_STATEMENT_TOKENS: Final = 60


def _first_cue(lowers: Sequence[str], limit: int) -> tuple[SkillContext, int, int] | None:
    """The cue phrase that decides for a name right after ``lowers``: context, start, length."""
    best: tuple[int, int, int, SkillContext, int, int] | None = None
    n = len(lowers)
    for p, word in enumerate(lowers):
        for ci, pi, context, phrase in _CUE_INDEX.get(word, ()):
            k = len(phrase)
            if p + k > n or tuple(lowers[p : p + k]) != phrase:
                continue
            dist = n - (p + k)
            if dist > _TIGHT_CUES.get(phrase, limit):
                continue
            cand = (ci, pi, -p, context, p, k)
            if best is None or cand[:3] < best[:3]:
                best = cand
    if best is None:
        return None
    return best[3:]


def claimed_phrase(text: str, start: int, end: int) -> bool:
    """Does the line around ``text[start:end]`` positively state it for the candidate?

    For evidence that was not read during extraction, such as a passage a semantic step found.
    """
    span = line_tokens(text, start, end)
    if span is None:
        return False
    low, i, j = span
    inside = [k for k in range(i, j) if low[k][:1].isalnum()]
    if len(inside) > 3:
        i = inside[-1]  # a whole passage: judge the sentence that leads to its last word
        j = i + 1
    sentence = next((k + 1 for k in range(i - 1, -1, -1) if low[k] in {".", ";"}), 0)
    if _first_cue(low[sentence:i], i):
        return False
    reading = read(low, i, j)
    return (reading is None or reading.context is None) and claims(low, i, j)


@dataclass(slots=True)
class RawMention:
    skill_id: str
    alias: IndexedAlias | None
    method: MatchMethodKind
    start: int
    end: int
    token_start: int
    token_end: int
    line: Line
    similarity: float | None = None


@dataclass(slots=True)
class RecordSpan:
    record_id: str
    kind: str  # "employment" | "project" | "education" | "certification"
    start: int
    end: int
    duration: ExperienceDuration | None = None
    subtype: str | None = None  # certification status for certification records
    title_span: tuple[int, int] | None = None  # job title text (employment records)
    name_span: tuple[int, int] | None = None  # employer or issuer name: never skill evidence


def _is_count(token: str) -> bool:
    return token.isdigit() or token in _COUNT_WORDS


class SkillExtractor:
    def __init__(self, taxonomy: Taxonomy, config: ExtractionConfig) -> None:
        self.taxonomy = taxonomy
        self.config = config
        self.corrected = config.corrections is not None and config.corrections.cv_records
        self._fuzzy_index: dict[str, list[IndexedAlias]] | None = None

    # ------------------------------------------------------------------ matching
    def _fuzzy_candidates(self) -> dict[str, list[IndexedAlias]]:
        if self._fuzzy_index is None:
            index: dict[str, list[IndexedAlias]] = defaultdict(list)
            for entry in self.taxonomy.matchable_aliases():
                rec = self.taxonomy.records[entry.skill_id]
                compact = entry.alias.text.replace(" ", "")
                if (
                    rec.fuzzy_allowed
                    and not entry.alias.ambiguous
                    and not entry.alias.case_sensitive
                    and len(compact) >= self.config.fuzzy.min_alias_chars
                    and compact.isascii()
                ):
                    index[entry.alias.text[0].casefold()].append(entry)
            self._fuzzy_index = dict(index)
        return self._fuzzy_index

    def match_line(self, line: Line, cues: bool = False) -> list[RawMention]:
        tokens = line.tokens
        index = self.taxonomy.cues if cues else self.taxonomy.index
        out: list[RawMention] = []
        i = 0
        n = len(tokens)
        while i < n:
            matched = None
            for entry in index.get(tokens[i].lower, ()):
                k = len(entry.tokens)
                if i + k > n:
                    continue
                if any(
                    tokens[i + j].lower != entry.tokens[j]
                    # "#" in an activity cue stands for a count ("supervised # staff")
                    and not (cues and entry.tokens[j] == "#" and _is_count(tokens[i + j].lower))
                    for j in range(k)
                ):
                    continue
                if entry.alias.case_sensitive and any(
                    tokens[i + j].text != entry.raw_tokens[j] for j in range(k)
                ):
                    continue
                matched = entry
                break
            if matched is None:
                i += 1
                continue
            k = len(matched.tokens)
            kind = (
                MatchMethodKind.ACTIVITY_PATTERN
                if cues
                else MatchMethodKind.EXACT
                if matched.alias.kind is AliasKind.CANONICAL
                else MatchMethodKind.ALIAS
            )
            out.append(
                RawMention(
                    matched.skill_id, matched, kind, tokens[i].start, tokens[i + k - 1].end,
                    i, i + k, line,
                )
            )  # fmt: skip
            i += k
        return out

    def _fuzzy_line(self, line: Line, taken: list[RawMention]) -> list[RawMention]:
        if not self.config.fuzzy.enabled:
            return []
        try:
            from rapidfuzz import fuzz
        except ImportError:  # pragma: no cover - rapidfuzz is part of the nlp extra
            return []
        tokens = line.tokens
        used = {t for m in taken for t in range(m.token_start, m.token_end)}
        candidates = self._fuzzy_candidates()
        out: list[RawMention] = []
        n = len(tokens)
        i = 0
        while i < n:
            best: tuple[float, int, IndexedAlias] | None = None
            for k in range(min(self.config.fuzzy.max_ngram_tokens, n - i), 0, -1):
                span = tokens[i : i + k]
                if any(i + j in used for j in range(k)) or not all(
                    t.text[:1].isalpha() for t in span
                ):
                    continue
                phrase = " ".join(t.text for t in span)
                if len(phrase.replace(" ", "")) < self.config.fuzzy.min_alias_chars:
                    continue
                for entry in candidates.get(phrase[0].casefold(), ()):
                    if abs(len(entry.alias.text) - len(phrase)) > max(2, len(phrase) // 5):
                        continue
                    if len(entry.tokens) != k:
                        continue
                    last = span[-1].lower
                    if (
                        _AGENT_NOUN_RE.search(last)
                        and last != entry.alias.text.casefold().rsplit(" ", 1)[-1]
                    ):
                        continue
                    score = fuzz.ratio(phrase.casefold(), entry.alias.text.casefold())
                    if score >= self.config.fuzzy.min_similarity and (
                        best is None or score > best[0]
                    ):
                        best = (score, k, entry)
            if best is not None:
                score, k, entry = best
                out.append(
                    RawMention(entry.skill_id, entry, MatchMethodKind.FUZZY, tokens[i].start,
                               tokens[i + k - 1].end, i, i + k, line, similarity=round(score, 1))
                )  # fmt: skip
                used |= set(range(i, i + k))
                i += k
            else:
                i += 1
        return out

    # ------------------------------------------------------------------ ambiguity
    def _is_technical(self, mention: RawMention, accepted: frozenset[int] = frozenset()) -> bool:
        rec = self.taxonomy.records[mention.skill_id]
        return rec.category in {SkillCategory.TECHNICAL, SkillCategory.TOOL} and (
            not (mention.alias is not None and mention.alias.alias.ambiguous)
            or id(mention) in accepted
        )

    def _is_domain(self, mention: RawMention) -> bool:
        rec = self.taxonomy.records[mention.skill_id]
        return rec.category is SkillCategory.DOMAIN and not (
            mention.alias is not None and mention.alias.alias.ambiguous
        )

    def filter_ambiguous(
        self, mentions: list[RawMention], section: CVSectionType | None
    ) -> list[RawMention]:
        """Keep unambiguous mentions, plus ambiguous ones with technical context.

        Two passes: an ambiguous name accepted on its own context ("with React") can
        then support its list neighbour ("React or Angular").
        """
        mentions = sorted(mentions, key=lambda m: m.token_start)
        starts = [m.token_start for m in mentions]
        reach = self.config.skills.ambiguous_neighbour_window + 8  # + longest alias tokens

        def near(m: RawMention) -> list[RawMention]:
            lo = bisect.bisect_left(starts, m.token_start - reach)
            hi = bisect.bisect_right(starts, m.token_end + reach)
            return mentions[lo:hi]

        accepted: set[int] = set()
        for _ in range(2):
            for m in mentions:
                if (
                    m.alias is not None
                    and m.alias.alias.ambiguous
                    and id(m) not in accepted
                    and self._accept_ambiguous(m, near(m), section, frozenset(accepted))
                ):
                    accepted.add(id(m))
        return [
            m
            for m in mentions
            if not (m.alias is not None and m.alias.alias.ambiguous) or id(m) in accepted
        ]

    @staticmethod
    def _proper_name_in_prose(mention: RawMention, surface: str) -> bool:
        """ "Applied Workday on three projects": a capitalised name inside a sentence.

        Not used for short names, names next to other capitals or numbers ("Spring 2021",
        "Swift Logistics"), or lines too short to be a sentence.
        """
        tokens, i, j = mention.line.tokens, mention.token_start, mention.token_end
        if len(surface) < 4 or not surface[0].isupper() or i == 0 or j >= len(tokens):
            return False
        if sum(t.text[:1].isalpha() for t in tokens) < 4:
            return False
        before, after = tokens[i - 1].text, tokens[j].text
        starts_bullet = mention.line.has_bullet and not any(
            t.text[:1].isalnum() for t in tokens[: i - 1]
        )
        return (before[:1].islower() or (starts_bullet and before[:1].isalpha())) and (
            after[:1].islower() or after in {".", ","}
        )

    def _accept_ambiguous(
        self,
        mention: RawMention,
        line_mentions: list[RawMention],
        section: CVSectionType | None,
        accepted: frozenset[int] = frozenset(),
    ) -> bool:
        tokens = mention.line.tokens
        i, j = mention.token_start, mention.token_end
        nxt = tokens[j].lower if j < len(tokens) else ""
        prev = tokens[i - 1].lower if i > 0 else ""
        # "use React to build …" names the tool; "react to incidents" does not.
        if nxt in _REJECT_NEXT and not (
            nxt == "to" and (prev in _TOOL_VERBS or (prev == "on" and tokens[i].text[:1].isupper()))
        ):
            return False
        surface = mention.line.text[
            mention.start - mention.line.start : mention.end - mention.line.start
        ]
        if (
            surface.casefold() in _COMPANY_SUFFIXES
            and i > 0
            and tokens[i - 1].text[:1].isupper()
            and (j >= len(tokens) or not tokens[j].text[:1].isalnum())
        ):
            return False  # "Harbourgate Bank PLC": a company suffix, not a skill
        single_letter = (
            len(
                mention.line.text[
                    mention.start - mention.line.start : mention.end - mention.line.start
                ]
            )
            == 1
        )
        if single_letter and (
            nxt == "." or prev in {"grade", "block", "vitamin", "class", "level", "type", "plan"}
        ):
            return False
        if (
            mention.line.has_bullet
            and not single_letter
            and not any(t.text[:1].isalnum() for t in (*tokens[:i], *tokens[j:]))
        ):
            return True  # "- React": a bullet that is nothing but the name
        if section in {CVSectionType.SKILLS, CVSectionType.SOFT_SKILLS} or _SKILL_LABEL_RE.match(
            mention.line.text
        ):
            return True
        if self._proper_name_in_prose(mention, surface):
            return True
        if prev in _TECH_CUES_BEFORE - {"and"} and not single_letter:
            return True
        if nxt in _TECH_CUES_AFTER:
            return True
        # "React is not mandatory": a capitalised name that the sentence rates as a need.
        if (
            surface[:1].isupper()
            and not single_letter
            and nxt in {"is", "would", "isn't"}
            and any(t.lower in _NEED_WORDS for t in tokens[j : j + 6])
        ):
            return True
        window = self.config.skills.ambiguous_neighbour_window
        in_list = (prev in _LIST_SEPARATORS or prev in {"and", "or"}) or (
            nxt in _LIST_SEPARATORS or nxt in {"and", "or"}
        )
        for other in line_mentions:
            if other.token_end < i - window or other.token_start > j + window:
                continue  # cheap bound first: long lines stay linear-ish
            if other is mention:
                continue
            if not self._is_technical(other, accepted) and not (
                # inside a list ("recruitment, payroll or Workday") a domain skill also
                # shows that the items are skills
                in_list and not single_letter and self._is_domain(other)
            ):
                continue
            distance = min(abs(other.token_start - j), abs(i - other.token_end))
            if distance <= window and (in_list or not single_letter):
                return True
        return False

    # ------------------------------------------------------------------ context
    @staticmethod
    def _clause_start(line: Line, token_index: int, floor: int = 0) -> int:
        tokens = line.tokens
        k = token_index - 1
        while k >= floor:
            if tokens[k].text in {".", ";", "!", "?"} or (
                tokens[k].text == "," and k > 0 and tokens[k - 1].lower in {"however", "but"}
            ):
                return k + 1
            if tokens[k].lower in {"but", "however", "while", "whereas"}:
                return k + 1
            k -= 1
        return floor

    @staticmethod
    def _statement(text: ExtractionText, line: Line) -> tuple[list[Token], int]:
        """Tokens of the sentence around ``line`` and the position of the line's first token.

        A line that only wraps the previous one, or a bullet under "No experience with:",
        is read together with the words it depends on.
        """
        lines, before, after = text.lines, [], []
        k = line.index
        if line.has_bullet:
            while k > 0 and lines[k].has_bullet and not lines[k].blank_before:
                k -= 1
            if k != line.index and lines[k].text.rstrip().endswith(":"):
                before = lines[k].tokens
        elif k > 0 and _continues(lines[k - 1], line):
            before = lines[k - 1].tokens
        if line.index + 1 < len(lines) and _continues(line, lines[line.index + 1]):
            after = lines[line.index + 1].tokens
        return [*before, *line.tokens, *after], len(before)

    def _cue(
        self, text: ExtractionText, mention: RawMention, taken: set[int]
    ) -> tuple[SkillContext | None, str | None, MentionQualifier | None, tuple[bool, bool]]:
        """What the sentence says about the mention: statement rules, then cue phrases.

        The last item tells whether the sentence positively claims the skill: read strictly,
        and read as part of the candidate's own record.
        """
        tokens, shift = self._statement(text, mention.line)
        i, j = mention.token_start + shift, mention.token_end + shift
        lo = max(0, i - _STATEMENT_TOKENS)
        near = tokens[lo : j + _STATEMENT_TOKENS]
        i, j = i - lo, j - lo
        low = [t.lower for t in near]
        names = {t + shift - lo for t in taken} - set(range(i, j))

        def verbatim(a: int, b: int) -> str:
            return text.text[near[a].start : near[max(a, b - 1)].end]

        if mention.method is MatchMethodKind.ACTIVITY_PATTERN:
            q = activity_denied(low, i)
            if q is not None:
                return SkillContext.NEGATED, verbatim(q, i), MentionQualifier.DENIED, (False, False)
        reading = read(low, i, j, names)
        qualifier = reading.qualifier if reading else None
        if reading is not None and reading.context is not None:
            return reading.context, verbatim(reading.start, reading.end), qualifier, (False, False)
        phrase = self._cue_phrase(mention, taken)
        if phrase is not None:
            if phrase[0] is SkillContext.UNCERTAIN:
                qualifier = qualifier or MentionQualifier.BASIC
            return *phrase, qualifier, (False, False)
        claim = claims(low, i, j, names)
        return None, None, qualifier, (claim, claim or claims(low, i, j, names, own_record=True))

    def _cue_phrase(self, mention: RawMention, taken: set[int]) -> tuple[SkillContext, str] | None:
        tokens = mention.line.tokens
        floor = max(0, mention.token_start - self.config.skills.context_window_tokens - 6)
        lo = self._clause_start(mention.line, mention.token_start, floor)
        window = [
            t for k, t in enumerate(tokens[lo : mention.token_start], start=lo) if k not in taken
        ]
        lowers = [t.lower for t in window]
        found = _first_cue(lowers, self.config.skills.context_window_tokens)
        if found is None:
            return None
        context, p, k = found
        a, b = window[p].start, window[p + k - 1].end
        return context, mention.line.text[a - mention.line.start : b - mention.line.start]

    def _proficiency(
        self, text: ExtractionText, mention: RawMention
    ) -> tuple[str | None, float | None]:
        line = mention.line
        after = text.text[mention.end : line.end]
        before = text.text[line.start : mention.start]
        level = None
        m = _PROFICIENCY_RE.match(after)
        if m:
            level = (m.group("p1") or m.group("p2")).strip()
        label = _LEVEL_LABEL_RE.match(line.text)
        if level is None and label:
            level = label.group("p")
        years = None
        rest = after[m.end() :] if m else after
        # "(5 years)" is also proficiency wording, so look at the whole tail first.
        ya = _YEARS_AFTER_RE.match(after) or _YEARS_AFTER_RE.match(rest)
        if ya:
            years = in_years(ya.group("n") or ya.group("n2"), ya.group("u") or ya.group("u2"))
        else:
            yb = _YEARS_BEFORE_RE.search(before[-60:])
            if yb:
                years = in_years(yb.group("n"), yb.group("u"))
        return level, years

    @staticmethod
    def _stated_level(text: ExtractionText, mention: RawMention) -> StatedLevel | None:
        line, lines = mention.line, text.lines
        following = lines[line.index + 1] if line.index + 1 < len(lines) else None
        below = (following.start, following.end) if following else None
        at = (mention.start, mention.end)
        return stated_level(text.text, (line.start, line.end), at, below)

    # ------------------------------------------------------------------ extraction
    def extract(
        self,
        text: ExtractionText,
        sections: list[CVSection],
        records: list[RecordSpan],
        deadline: Deadline | None = None,
    ) -> tuple[list[SkillEntity], list[ExtractionWarning]]:
        occurrences: dict[str, list[tuple[SkillOccurrence, float | None, int]]] = defaultdict(list)
        warnings: list[ExtractionWarning] = []
        stuffing_lines = 0
        cap = self.config.limits.max_occurrences_per_skill * _PROCESS_FACTOR
        skipped: dict[str, int] = defaultdict(int)
        for line in text.lines:
            if deadline is not None and line.index % 100 == 0:
                deadline.check()
            section = section_for(sections, line.start)
            stype = section.section_type if section else None
            mentions = self.match_line(line)
            mentions += self._fuzzy_line(line, mentions)
            kept = self.filter_ambiguous(mentions, stype)
            label_end = _label_end(line, stype)
            if self.corrected and label_end > line.start:
                # "Jira: elementary level" and "Docker: used daily" name a skill, not a category.
                label = line.text[: label_end - line.start]
                named = any(
                    not label[: m.start - line.start].strip(" *-\u2022")
                    and not label[m.end - line.start :].strip(" :")
                    for m in kept
                )
                rest = text.text[label_end : line.end]
                if named and (level_follows(rest) or not any(m.start >= label_end for m in kept)):
                    label_end = line.start
            kept = [m for m in kept if m.start >= label_end]
            activity = [m for m in self.match_line(line, cues=True)
                        if not any(m.start < k.end and k.start < m.end for k in kept)]  # fmt: skip
            taken = {t for m in kept for t in range(m.token_start, m.token_end)}
            counts: dict[str, int] = defaultdict(int)
            for m in kept + activity:
                counts[m.skill_id] += 1
            if any(c >= 3 for c in counts.values()):
                stuffing_lines += 1
            for m in kept + activity:
                if len(occurrences.get(m.skill_id, ())) >= cap:
                    skipped[m.skill_id] += 1
                    continue
                rec = self.taxonomy.records[m.skill_id]
                said, cue_text, qualifier, claimed = self._cue(text, m, taken)
                if said is SkillContext.TRAINING and stype is CVSectionType.SKILLS:
                    said = None
                record = next((r for r in records if r.start <= m.start < r.end + 1), None)
                if record is not None and (
                    # "Brightline Contact Centre" names an employer; "BA in Mass
                    # Communication" names a degree. Neither is evidence of the skill.
                    (record.name_span and record.name_span[0] <= m.start < record.name_span[1])
                    or (record.kind == "education" and rec.category is SkillCategory.SOFT)
                ):
                    continue
                if said is not None:
                    context = said
                elif m.method is MatchMethodKind.ACTIVITY_PATTERN:
                    context, cue_text = SkillContext.DEMONSTRATED_ACTIVITY, None
                elif rec.category is SkillCategory.SOFT:
                    context, cue_text = SkillContext.SELF_REPORTED_CLAIM, None
                elif (
                    record is not None
                    and record.kind == "certification"
                    and record.subtype == "in_progress"
                ):
                    # an unfinished credential is ongoing learning, not an achievement
                    context, cue_text = SkillContext.LEARNING, None
                elif (
                    record is not None
                    and record.kind == "certification"
                    and record.subtype in _TRAINING_CERT
                ):
                    context, cue_text = SkillContext.TRAINING, None
                elif (
                    record is not None
                    and record.title_span is not None
                    and record.title_span[0] <= m.start < record.title_span[1]
                ):
                    # "DevOps Engineer" names a role: a claim, not evidence of the work
                    context, cue_text = SkillContext.OTHER, "job title"
                elif stype in _SECTION_CONTEXT:
                    context, cue_text = _SECTION_CONTEXT[stype], None
                elif record is not None and record.kind == "employment":
                    context, cue_text = SkillContext.WORK_EXPERIENCE, None
                else:
                    context, cue_text = SkillContext.OTHER, None
                if (
                    m.method is MatchMethodKind.ACTIVITY_PATTERN
                    and said is not None
                    and said is not SkillContext.NEGATED
                ):
                    continue  # "learned how they led a team": not the candidate's activity
                level, years = self._proficiency(text, m)
                stated = self._stated_level(text, m) if self.corrected else None
                if self.corrected and not (level and level[:1].isdigit()):
                    level = stated.text if stated and stated.in_entry else None
                if stated and stated.context and said is None and context in _FREE_TEXT:
                    context, cue_text = stated.context, stated.text
                    if context is C.UNCERTAIN:
                        qualifier = qualifier or MentionQualifier.BASIC
                if (
                    context in _FREE_TEXT
                    and cue_text is None
                    and m.method is not MatchMethodKind.ACTIVITY_PATTERN
                    and level is None
                    and years is None
                    and qualifier not in _SAYS_USED
                    and not claimed[context not in {C.SUMMARY_CLAIM, C.OTHER}]
                ):
                    context = C.UNCLASSIFIED
                if stated and level is None and context in _LEVEL_COUNTS:
                    level = stated.text  # in a sentence: recorded, but it claims nothing by itself
                status = (
                    ExtractionStatus.AMBIGUOUS
                    if m.alias is not None and m.alias.alias.ambiguous
                    else ExtractionStatus.CLEAR
                )
                evidence = text.evidence(
                    m.start, m.end, method=m.method.value, extractor=COMPONENT, version=VERSION,
                    rule_id=f"SKL-{context.value}", section=stype.value if stype else None,
                    section_id=section.section_id if section else None,
                    taxonomy_version=self.taxonomy.version, status=status,
                )  # fmt: skip
                occ = SkillOccurrence(
                    surface_form=evidence.snippet,
                    match_method=m.method,
                    matched_alias=m.alias.alias.text if m.alias else evidence.snippet,
                    fuzzy_similarity=m.similarity,
                    context=context,
                    context_cue=cue_text,
                    qualifier=qualifier,
                    section_type=stype or CVSectionType.UNCLASSIFIED,
                    record_id=record.record_id if record else None,
                    proficiency_text=level,
                    proficiency_span=TextSpan(start=stated.start, end=stated.end)
                    if stated and level == stated.text
                    else None,
                    evidence=evidence,
                )
                occurrences[m.skill_id].append((occ, years, line.index))
        if skipped:
            warnings.append(
                ExtractionWarning(
                    code="EXT-011",
                    message=f"{sum(skipped.values())} repeated skill mention(s) beyond the "
                    f"per-skill limit of {cap} were not analysed.",
                    component=COMPONENT,
                )
            )
        if stuffing_lines:
            warnings.append(
                ExtractionWarning(
                    code="EXT-010",
                    message=f"{stuffing_lines} line(s) repeat the same skill three or more times "
                    "(possible keyword stuffing); repeated mentions are counted once.",
                    component=COMPONENT,
                )
            )
        entities = [self._aggregate(sid, occs, records) for sid, occs in occurrences.items()]
        entities.sort(
            key=lambda e: (
                e.occurrences[0].evidence.span.start if e.occurrences[0].evidence.span else 0,
                e.skill_id,
            )
        )
        return entities, warnings

    def _aggregate(
        self,
        skill_id: str,
        occs: list[tuple[SkillOccurrence, float | None, int]],
        records: list[RecordSpan],
    ) -> SkillEntity:
        rec = self.taxonomy.records[skill_id]
        S, C = SkillEvidenceStatus, SkillContext
        status = skill_evidence_status([o for o, _, _ in occs])
        distinct = {(o.context, o.section_type, o.record_id) for o, _, _ in occs}
        levels = sorted({o.proficiency_text for o, _, _ in occs if o.proficiency_text})
        years = [
            y for o, y, _ in occs if y is not None and o.context not in {C.NEGATED, C.THIRD_PARTY}
        ]
        explicit = None
        if years:
            explicit = ExperienceDuration(
                months_estimate=round(max(years) * 12), months_min=round(max(years) * 12),
                months_max=None, precision=DurationPrecision.APPROXIMATE,
                basis="explicit_statement_self_reported",
                notes=["stated in the CV; '3+ years' gives a lower bound only"],
            )  # fmt: skip
        experience: list[SkillExperienceStatement] = []
        positive_records = sorted(
            {
                o.record_id
                for o, _, _ in occs
                if o.record_id and o.context in {C.WORK_EXPERIENCE, C.PROJECT}
            }
        )
        for rid in positive_records:
            span = next((r for r in records if r.record_id == rid), None)
            if span is not None and span.kind == "employment" and span.duration is not None:
                role = span.duration.model_copy(
                    update={"basis": "role_duration_not_skill_duration", "record_ids": [rid]}
                )
                experience.append(
                    SkillExperienceStatement(kind="role_associated", record_id=rid, duration=role)
                )
        limit = self.config.limits.max_occurrences_per_skill
        notes = []
        if len(occs) > limit:
            notes.append(f"{len(occs)} mentions; first {limit} stored")
        any_ambiguous = all(o.evidence.status is ExtractionStatus.AMBIGUOUS for o, _, _ in occs)
        return SkillEntity(
            skill_id=skill_id,
            canonical_name=rec.canonical_name,
            category=rec.category,
            subcategory=rec.subcategory,
            taxonomy_source=rec.source,
            evidence_status=status,
            is_asserted=status in POSITIVE_SKILL_STATUSES,
            occurrences=[o for o, _, _ in occs[:limit]],
            distinct_context_count=len(distinct),
            self_reported_proficiency=levels,
            experience=experience,
            explicit_skill_duration=explicit,
            status=ExtractionStatus.CONFLICTING
            if status is S.CONFLICTING
            else ExtractionStatus.AMBIGUOUS
            if any_ambiguous
            else ExtractionStatus.CLEAR,
            notes=notes,
        )


def skill_evidence_status(occurrences: list[SkillOccurrence]) -> SkillEvidenceStatus:
    """The strongest evidence over all mentions of one skill (shared with evidence eligibility)."""
    S, C = SkillEvidenceStatus, SkillContext
    contexts = {o.context for o in occurrences}
    positive_ctx = contexts & {
        C.WORK_EXPERIENCE, C.PROJECT, C.DEMONSTRATED_ACTIVITY, C.CERTIFICATION, C.EDUCATION,
        C.TRAINING, C.SKILL_LIST, C.SUMMARY_CLAIM, C.SELF_REPORTED_CLAIM, C.OTHER,
    }  # fmt: skip
    # "No AWS certification" says nothing against knowing AWS.
    denied = any(
        o.context is C.NEGATED and o.qualifier is not MentionQualifier.CREDENTIAL_DENIED
        for o in occurrences
    )
    if denied and positive_ctx:
        return S.CONFLICTING
    if contexts & {C.WORK_EXPERIENCE, C.PROJECT, C.DEMONSTRATED_ACTIVITY}:
        return S.DEMONSTRATED
    if C.CERTIFICATION in contexts:
        return S.CERTIFIED
    if contexts & {C.EDUCATION, C.TRAINING}:
        return S.EDUCATION_OR_TRAINING
    if contexts & {C.SKILL_LIST, C.SUMMARY_CLAIM, C.SELF_REPORTED_CLAIM, C.OTHER}:
        return S.LISTED
    if C.UNCERTAIN in contexts:
        return S.UNCERTAIN
    if C.THIRD_PARTY in contexts:
        return S.THIRD_PARTY_ONLY
    if C.LEARNING in contexts:
        return S.LEARNING_ONLY
    if not denied and C.UNCLASSIFIED in contexts:
        return S.UNCLASSIFIED_ONLY
    return S.NEGATED_ONLY


_COMPANY_SUFFIXES: Final = frozenset({"plc", "ltd", "llc", "inc", "gmbh", "llp", "pvt"})
_TRAINING_CERT: Final = frozenset({"training_course", "workshop", "participation"})
# Agent nouns ("Administrator", "Engineer") name a role; a fuzzy match from one to an
# activity alias ("administration", "engineering") would turn a job title into a skill.
_AGENT_NOUN_RE: Final = re.compile(r"(?:or|er|ist|ian|ant|ent|eer)s?$")
_LABEL_RE: Final = re.compile(r"^\s*(?:[•\-*]\s*)?[A-Za-z][\w &/+.-]{0,40}?:")


def _label_end(line: Line, section: CVSectionType | None) -> int:
    """End offset of a short "Category:" label in skill lists (labels are not claims)."""
    if section not in {CVSectionType.SKILLS, CVSectionType.SOFT_SKILLS, CVSectionType.LANGUAGES}:
        return line.start
    m = _LABEL_RE.match(line.text)
    if m is None or len(m.group().split()) > 4:
        return line.start
    return line.start + m.end()


def tokens_of(text: str) -> list[Token]:
    return tokenize(text)
