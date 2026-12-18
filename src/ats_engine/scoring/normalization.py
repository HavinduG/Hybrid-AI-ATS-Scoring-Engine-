"""Which statements of a job description ask for the same thing, and which asks for more.

A requirement becomes a small comparable key. Keys are compared by identity and by fixed logic,
never by similarity: Java is not JavaScript, and AWS is not Azure. What cannot be shown to be the
same stays apart.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.job import ExperienceRequirement, JobRequirement, RequirementCategory
from ats_engine.matching.safeguards import asks_for_familiarity, asks_for_professional_use

_C = RequirementCategory
SKILL_CATEGORIES: Final = frozenset({_C.TECHNICAL_SKILL, _C.SOFT_SKILL, _C.DOMAIN_KNOWLEDGE})
_WORD_RE: Final = re.compile(r"[a-z0-9+#]+(?:[./][a-z0-9]+)*")
# They say how important something is, and not what it is.
_NO_SUBJECT: Final = frozenset(
    {"a", "an", "the", "is", "are", "be", "must", "have", "required", "requires", "require"}
    | {"preferred", "mandatory", "essential", "desirable", "optional", "necessary", "needed"}
    | {"plus", "advantage", "ideally"}
)
# A level word counts for what follows it, until another one comes: "advanced Python, basic SQL".
_OTHER_LEVELS: Final = r"basic|beginner|introductory|working|some|familiar(?:ity)?"


@dataclass(frozen=True, slots=True)
class Leaf:
    kind: str
    subject: str
    unshown: str | None = None  # what the statement also asks for and no report shows
    professional: bool = False
    familiarity: bool = False
    stated: bool = True  # False: only named inside a duty
    min_months: int | None = None
    max_months: int | None = None
    condition: str | None = None

    def __str__(self) -> str:
        months = None
        if self.min_months is not None or self.max_months is not None:
            low = "" if self.min_months is None else self.min_months
            months = f"{low}..{self.max_months or ''} months"
        notes = [
            self.unshown,
            "professional" if self.professional else None,
            "familiarity" if self.familiarity else None,
            None if self.stated else "named in a duty",
            months,
            "conditional" if self.condition else None,
        ]
        return " | ".join([f"{self.kind}:{self.subject}", *(n for n in notes if n)])


@dataclass(frozen=True, slots=True)
class Group:
    """At least ``need`` of the members. All of them: AND. One: OR."""

    need: int
    members: frozenset[Key]

    def __str__(self) -> str:
        return f"{self.need} of ({', '.join(sorted(map(str, self.members)))})"


Key = Leaf | Group


def group_key(need: int | None, members: list[Key]) -> Key:
    """``need`` None: all. A group of one thing is that thing."""
    distinct = frozenset(members)
    return (
        next(iter(distinct))
        if len(distinct) == 1
        else Group(len(distinct) if need is None else need, distinct)
    )


def implies(strong: Key, weak: Key) -> bool:
    """Whoever satisfies ``strong`` also satisfies ``weak``, by the wording of both."""
    if strong == weak:
        return True
    # Any ``need`` satisfied members include one that implies ``weak``.
    if isinstance(strong, Group) and (
        sum(not implies(m, weak) for m in strong.members) < strong.need
    ):
        return True
    if isinstance(weak, Group):
        return sum(implies(strong, m) for m in weak.members) >= weak.need
    return isinstance(strong, Leaf) and _leaf_implies(strong, weak)


def _leaf_implies(strong: Leaf, weak: Leaf) -> bool:
    if (
        strong.subject != weak.subject
        or strong.condition != weak.condition
        or (weak.professional and not strong.professional)
        or (weak.unshown is not None and weak.unshown != strong.unshown)
        or (weak.stated and not strong.stated)
        or (strong.familiarity and not weak.familiarity)
    ):
        return False
    if strong.kind == "experience" and weak.kind == "skill":
        return bool(strong.min_months)  # "at most 5 years" does not ask for the skill
    if strong.kind == weak.kind == "experience":
        return (
            strong.max_months is None
            and weak.max_months is None
            and (strong.min_months or 0) >= (weak.min_months or 0)
        )
    return strong.kind == weak.kind == "skill"


def subjects(key: Key) -> set[str]:
    if isinstance(key, Leaf):
        return {key.subject}
    return {s for m in key.members for s in subjects(m)}


def requirement_key(req: JobRequirement, *, unshown: str | None, condition: str | None) -> Key:
    if req.canonical_skill_id and req.category in SKILL_CATEGORIES:
        return Leaf(
            "skill",
            req.canonical_skill_id,
            unshown=unshown,
            professional=asks_for_professional_use(req),
            familiarity=asks_for_familiarity(req),
            stated=req.is_explicit,
            condition=condition,
        )
    if req.experience is not None:
        return _experience_key(req, req.experience, unshown, condition)
    text = req.qualification or req.certification or req.original_text
    if req.category is _C.LANGUAGE:
        text = req.clause_text  # the level stands around the language
    words = [w for w in _WORD_RE.findall(text.casefold()) if w not in _NO_SUBJECT]
    subject = " ".join(words) or req.requirement_id
    if req.language:
        subject = f"{req.language.casefold()}: {subject}"
    return Leaf(req.category.value, subject, unshown=unshown, condition=condition)


def _experience_key(
    req: JobRequirement, exp: ExperienceRequirement, unshown: str | None, condition: str | None
) -> Key:
    role = " ".join(
        w for w in _WORD_RE.findall((exp.associated_role or "").casefold()) if w not in _NO_SUBJECT
    )
    other = f"{exp.experience_type} {role}".strip()

    def leaf(subject: str) -> Key:
        return Leaf(
            "experience",
            subject,
            unshown=unshown,
            professional=asks_for_professional_use(req),
            min_months=None if exp.min_years is None else round(exp.min_years * 12),
            max_months=None if exp.max_years is None else round(exp.max_years * 12),
            condition=condition,
        )

    if not exp.associated_skill_ids:
        return leaf(other)
    return group_key(
        1 if names_alternatives(exp) else None, [leaf(s) for s in exp.associated_skill_ids]
    )


def names_alternatives(exp: ExperienceRequirement) -> bool:
    """Like the experience matcher: "Python or Java", "Python/Java"."""
    return re.search(r"\bor\b|/", exp.original_text, re.I) is not None


def asked_level(req: JobRequirement, levels: list[str]) -> str | None:
    """The unverifiable level that the statement names for this requirement."""
    if not levels or not (req.category in SKILL_CATEGORIES or req.experience):
        return None
    clause, name = req.clause_text.casefold(), req.original_text.casefold()
    at = max(clause.find(name), 0)
    wanted = "|".join(sorted(map(re.escape, levels), key=len, reverse=True))
    known = rf"\b(?P<level>{wanted}|{_OTHER_LEVELS})\b"
    # An experience requirement is a longer span, which can contain the word itself.
    before = list(re.finditer(known, clause[: at + (len(name) if req.experience else 0)]))
    after = re.match(
        rf"\s*(?:[(:\u2013-]\s*|at\s+(?:an?\s+)?)(?P<level>{wanted})\b", clause[at + len(name) :]
    )
    found = after or (before[-1] if before else None)
    return found["level"] if found and found["level"] in levels else None
