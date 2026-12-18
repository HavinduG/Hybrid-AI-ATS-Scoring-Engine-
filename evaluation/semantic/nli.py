"""Experimental evidence checks with a Natural Language Inference model (Phase 5.0 step 8.1).

Nothing in ``ats_engine`` imports this module and no match report is changed: the policies at the
end return a new status beside the deterministic one. Premise = original CV line, hypothesis = a
sentence that states one requirement; the order matters. The class scores say how the model reads
the wording. They are not calibrated, do not verify that the CV is true, and are no ATS score.
Texts live only in the returned objects; nothing is stored or logged.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

import numpy as np
from evaluation.semantic.model import NliModel
from evaluation.semantic.rerank import CHUNK, Limits, Passage

from ats_engine.core.errors import DependencyUnavailableError
from ats_engine.domain.cv import SkillContext
from ats_engine.domain.evidence import EvidenceOrigin, TextSpan
from ats_engine.domain.job import (
    JobRequirement,
    RequirementCategory,
    RequirementPolarity,
    RequirementPriority,
)
from ats_engine.domain.matching import (
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.matching.safeguards import ConfirmationGuard

S, Category = MatchStatus, RequirementCategory

# ---------------------------------------------------------------------- hypotheses
_WORD_RE: Final = re.compile(r"[^\W_]+(?:[-'’+#.][^\W_]+)*[+#]*")
_LEVEL_RE: Final = re.compile(
    r"\b(advanced|expert|strong|good|solid|excellent|intermediate|basic|beginner)\b", re.I
)
_PRACTICE_RE: Final = re.compile(
    r"\b(professional|commercial|production|hands-on|practical|industry|enterprise|current|recent)\b",
    re.I,
)
_KNOWLEDGE_RE: Final = re.compile(r"\b(knowledge|understanding)\b", re.I)
_FAMILIAR_RE: Final = re.compile(r"\bfamiliar(?:ity)?\b", re.I)
_FLUENCY_RE: Final = re.compile(r"\b(fluent|native|conversational|intermediate|basic)\b", re.I)
_AT_LEAST_RE: Final = re.compile(r"^\W*(?:at least|a minimum of|minimum(?: of)?|over)\s+", re.I)
_LICENCE_RE: Final = re.compile(r"\b(?:licen[cs]e|certificate|permit)\b", re.I)
# Words that carry no condition of their own, or that the requirement's priority already holds.
_PLAIN: Final = frozenset(
    [
        "a",
        "an",
        "and",
        "any",
        "are",
        "be",
        "bonus",
        "but",
        "also",
        "completed",
        "desirable",
        "desired",
        "essential",
        "ideally",
        "in",
        "is",
        "it",
        "experience",
        "experienced",
        "have",
        "having",
        "level",
        "mandatory",
        "must",
        "need",
        "needed",
        "nice",
        "nor",
        "not",
        "of",
        "only",
        "or",
        "plus",
        "preferable",
        "preferably",
        "preferred",
        "proficiency",
        "proficient",
        "required",
        "skill",
        "skills",
        "solid",
        "the",
        "to",
        "using",
        "use",
        "with",
        "work",
        "working",
        "certification",
        "certified",
        "certificate",
        "language",
        "speaker",
        "speaking",
        "familiar",
        "familiarity",
        "knowledge",
        "understanding",
    ]
)


@dataclass(frozen=True)
class Hypothesis:
    """``text`` is None unless ``state`` is "built"; ``reason`` then says why."""

    state: Literal["built", "unsupported", "not_applicable"]
    text: str | None = None
    reason: str | None = None
    qualifiers: tuple[str, ...] = ()
    numeric: bool = False  # years are stated: the deterministic check decides, never the model


def _unsupported(reason: str) -> Hypothesis:
    return Hypothesis("unsupported", reason=reason)


def _lower_first(text: str) -> str:
    """Lower case for a sentence start, but not for an acronym such as AWS."""
    return text if text[1:2].isupper() else text[:1].lower() + text[1:]


def _leftover(clause: str, *known: str) -> list[str]:
    """Words of the clause that no template would carry into the hypothesis."""
    for text in sorted(known, key=len, reverse=True):
        clause = re.sub(rf"(?<!\w){re.escape(text)}(?!\w)", " ", clause, flags=re.I)
    for pattern in (_LEVEL_RE, _PRACTICE_RE, _FLUENCY_RE):
        clause = pattern.sub(" ", clause)
    return [w for w in _WORD_RE.findall(clause) if w.lower() not in _PLAIN]


def build_hypothesis(req: JobRequirement, names: Sequence[str] = ()) -> Hypothesis:
    """A sentence about the candidate for one atomic requirement, by fixed templates.

    ``names``: texts of the other requirements of the same clause, which have their own
    hypotheses. A clause with any other word the templates cannot carry is refused, because
    dropping it would make the requirement weaker.
    """
    if (
        req.priority is RequirementPriority.NOT_REQUIRED
        or req.polarity is RequirementPolarity.NEGATED
    ):
        return Hypothesis("not_applicable", reason="the job does not ask for it")
    clause, name = req.clause_text.strip().rstrip("."), req.original_text.strip().rstrip(".")
    if req.category in {Category.TECHNICAL_SKILL, Category.DOMAIN_KNOWLEDGE}:
        return _skill_hypothesis(req, clause, name, names)
    if req.category is Category.WORK_EXPERIENCE:
        years = req.experience
        if years is None or years.min_years is None or " or " in clause.lower():
            return _unsupported("no single stated duration")
        if left := _leftover(clause, name, "at least", "minimum", "over"):
            return _unsupported(f"not represented: {' '.join(left)}")
        text = _lower_first(_AT_LEAST_RE.sub("", name))
        bound = "" if years.max_years else "at least "
        return Hypothesis("built", f"The candidate has {bound}{text}.", numeric=True)
    if left := _leftover(clause, name):
        return _unsupported(f"not represented: {' '.join(left)}")
    if req.category is Category.EDUCATION:
        if " or " in name.lower():
            return _unsupported("alternatives in one requirement")
        text = _lower_first(re.sub(r"^completed\s+", "", name, flags=re.I))
        article = "an" if text[:1] in "aeiou" else "a"
        return Hypothesis("built", f"The candidate has completed {article} {text}.")
    if req.category is Category.CERTIFICATION:
        if _LICENCE_RE.search(name):
            text = _lower_first(name)
            article = "an" if text[:1] in "aeiou" else "a"
            return Hypothesis("built", f"The candidate holds {article} {text}.")
        return Hypothesis("built", f"The candidate holds the {name} certification.")
    if req.category is Category.LANGUAGE:
        found = _FLUENCY_RE.search(clause)
        level = found.group(1).lower() if found else None
        verb = {None: "speaks", "fluent": "is fluent in", "native": "is a native speaker of"}.get(
            level, f"has {level} knowledge of"
        )
        return Hypothesis(
            "built", f"The candidate {verb} {name}.", qualifiers=(level,) if level else ()
        )
    return _unsupported(f"no template for {req.category.value}")


def _skill_hypothesis(
    req: JobRequirement, clause: str, name: str, names: Sequence[str]
) -> Hypothesis:
    name = _LEVEL_RE.sub("", name).strip()  # "Advanced Excel" is a known name; the level is below
    if req.category is Category.DOMAIN_KNOWLEDGE and clause.startswith(name):
        name = _lower_first(name)  # the capital only marked the start of the line
    # "Kubernetes deployment experience": the words in between belong to the thing asked for.
    noun = re.search(rf"{re.escape(name)}((?:\s+[a-z]+){{1,2}})\s+(?:experience|skills)\b", clause)
    thing = name + (noun.group(1) if noun and _leftover(noun.group(1)) else "")
    if left := _leftover(clause, thing, *names):
        return _unsupported(f"not represented: {' '.join(left)}")
    level = [m.lower() for m in _LEVEL_RE.findall(clause)]
    practice = [m.lower() for m in _PRACTICE_RE.findall(clause)]
    if len(level) > 1 or len(practice) > 1:
        return _unsupported("more than one qualifier of the same kind")
    using = "using" if req.category is Category.TECHNICAL_SKILL and thing == name else "with"
    if practice:
        tail = f" at {level[0]} level" if level else ""
        using = "with" if practice[0] == "hands-on" else using
        text = f"has {practice[0]} experience {using} {thing}{tail}"
    elif level:
        article = "good" if level[0] in {"good", "strong", "solid", "excellent"} else None
        kind = "skills" if article else "proficiency"
        kind = "knowledge of" if _KNOWLEDGE_RE.search(clause) else f"{kind} in"
        text = f"has {level[0]} {kind} {thing}"
    elif _FAMILIAR_RE.search(clause):
        text = f"is familiar with {thing}"
    elif _KNOWLEDGE_RE.search(clause):
        text = f"has knowledge of {thing}"
    else:
        text = f"has experience {using} {thing}"
    return Hypothesis("built", f"The candidate {text}.", qualifiers=(*practice, *level))


# ---------------------------------------------------------------------- inference
@dataclass(frozen=True)
class Pair:
    evidence_id: str
    premise: str
    hypothesis: str


@dataclass(frozen=True)
class Verdict:
    pair: Pair
    logits: dict[str, float]  # raw, by class name
    scores: dict[str, float]  # softmax of the logits, not calibrated
    warnings: tuple[str, ...] = ()

    @property
    def relation(self) -> str:
        return max(self.scores, key=self.scores.__getitem__)

    @property
    def margin(self) -> float:
        best, second, *_ = sorted(self.scores.values(), reverse=True)
        return best - second

    def is_(self, relation: str, threshold: float, margin: float = 0.0) -> bool:
        return (
            self.relation == relation
            and self.scores[relation] >= threshold
            and self.margin >= margin
        )


@dataclass(frozen=True)
class Reading:
    """``verdicts[i]`` belongs to pair i; None when it was not read, see ``skipped``."""

    verdicts: list[Verdict | None]
    skipped: dict[int, str]
    pairs_scored: int
    milliseconds: float
    models: dict[str, str] = field(default_factory=dict)  # model id -> revision


def softmax(logits: Sequence[float]) -> list[float]:
    x = np.asarray(logits, np.float64)
    e = np.exp(x - np.max(x))
    return [float(v) for v in e / e.sum()]


class NliReader:
    """Reads pairs within the limits. A missing model or a limit leaves a pair unread."""

    def __init__(self, model: NliModel, limits: Limits | None = None) -> None:
        self.model = model
        self.limits = limits or Limits()
        self._slots = threading.BoundedSemaphore(self.limits.concurrent)

    def read(self, pairs: Sequence[Pair]) -> Reading:
        start = time.perf_counter()
        deadline = start + self.limits.seconds
        skipped: dict[int, str] = {}
        wanted: dict[tuple[str, str], None] = {}  # ordered set: equal texts are read once
        got: dict[tuple[str, str], Verdict] = {}
        texts = [(p.premise, p.hypothesis) for p in pairs]
        try:
            room = min(self.limits.pair_tokens, self.model.max_tokens) if pairs else 0
            for i, (key, size) in enumerate(zip(texts, self.model.pair_tokens(texts), strict=True)):
                if not key[0].strip() or not key[1].strip():
                    skipped[i] = "empty text"
                elif size > room:
                    skipped[i] = f"over the limit of {room} tokens"
                elif key not in wanted and len(wanted) >= self.limits.pairs:
                    skipped[i] = f"over the limit of {self.limits.pairs} pairs"
                else:
                    wanted[key] = None
            if wanted and self._slots.acquire(timeout=self.limits.seconds):
                try:
                    todo, step = list(wanted), CHUNK * self.limits.batch_size
                    for at in range(0, len(todo), step):
                        if time.perf_counter() > deadline:
                            break
                        part = todo[at : at + step]
                        rows = self.model.score_unchecked(part, self.limits.batch_size)
                        got |= {k: self._verdict(k, row) for k, row in zip(part, rows, strict=True)}
                finally:
                    self._slots.release()
        except DependencyUnavailableError as exc:
            skipped = dict.fromkeys(range(len(pairs)), f"model unavailable: {exc.message}")
        out: list[Verdict | None] = []
        for i, (pair, key) in enumerate(zip(pairs, texts, strict=True)):
            found = got.get(key) if i not in skipped else None
            if found is None and i not in skipped:
                skipped[i] = f"over the time limit of {self.limits.seconds} s"
            out.append(found and Verdict(pair, found.logits, found.scores, found.warnings))
        ms = (time.perf_counter() - start) * 1000
        lock = self.model.lock
        return Reading(out, skipped, len(got), ms, {lock["model_id"]: lock["revision"]})

    def _verdict(self, key: tuple[str, str], row: Sequence[float]) -> Verdict:
        labels = self.model.labels
        scores = softmax(row)
        warnings = ["uncalibrated"]
        if sorted(scores)[-1] - sorted(scores)[-2] < 0.2:
            warnings.append("two classes are close")
        if len(key[0].split()) < 4:
            warnings.append("the premise is not a full sentence")
        return Verdict(
            Pair("", *key),
            dict(zip(labels, map(float, row), strict=True)),
            dict(zip(labels, scores, strict=True)),
            tuple(warnings),
        )


# ---------------------------------------------------------------------- policies
@dataclass(frozen=True)
class Policy:
    """Experimental. ``advisory`` never changes a status."""

    variant: Literal["advisory", "B-contradiction", "B-neutral", "C"] = "advisory"
    contradiction: float = 0.9
    neutral: float = 0.9
    entailment: float = 0.9
    margin: float = 0.0
    # Deterministic statuses that are sent to the model; None: all.
    only: frozenset[MatchStatus] | None = None


@dataclass(frozen=True)
class Evidence:
    passage: Passage
    verdict: Verdict | None
    supports: bool  # the deterministic engine used it as support
    named: bool  # the passage contains the exact name of the requirement


@dataclass(frozen=True)
class Decision:
    status: MatchStatus
    changed: bool
    reason: str
    supporting: tuple[str, ...] = ()  # passage ids by relation; nothing is dropped
    contradicting: tuple[str, ...] = ()
    neutral: tuple[str, ...] = ()
    unread: tuple[str, ...] = ()


# Lines of these sections are entries, not sentences: "neutral" says nothing about them.
LIST_SECTIONS: Final = frozenset({"skills", "education", "certifications", "languages"})
_CLOSED_CONTEXTS: Final = frozenset(
    c.value for c in (SkillContext.NEGATED, SkillContext.THIRD_PARTY, SkillContext.LEARNING)
)


def name_spans(passage: Passage, req: JobRequirement) -> list[tuple[int, int]]:
    """Where the CV names the exact technology or subject, whatever the similarity says."""
    names = filter(None, (req.canonical_name, req.original_text.rstrip(" .")))
    return [
        (passage.start + m.start(), passage.start + m.end())
        for n in dict.fromkeys(names)
        for m in re.finditer(rf"(?<![\w+#]){re.escape(n)}(?![\w+#])", passage.text, re.I)
    ]


def decide(
    match: RequirementMatch,
    req: JobRequirement,
    evidence: Sequence[Evidence],
    policy: Policy,
    guard: ConfirmationGuard,
    cv_text: str,
) -> Decision:
    """The experimental status of one requirement. Passages are read one by one: no average, and
    repeated text adds nothing. Durations stay with the deterministic check in both directions."""

    def ids(relation: str) -> tuple[str, ...]:
        return tuple(e.passage.id for e in evidence if e.verdict and e.verdict.relation == relation)

    def result(status: MatchStatus, reason: str) -> Decision:
        return Decision(
            status,
            status is not match.status,
            reason,
            ids("entailment"),
            ids("contradiction"),
            ids("neutral"),
            tuple(e.passage.id for e in evidence if e.verdict is None),
        )

    untouched = (
        policy.variant == "advisory"
        or (policy.only is not None and match.status not in policy.only)
        or req.category is Category.WORK_EXPERIENCE
    )
    found = None
    if not untouched and match.status is S.CONFIRMED:
        found = _objection(evidence, policy)
    elif not untouched and policy.variant == "C":
        found = _proposal(match, req, evidence, policy, guard, cv_text)
    return result(*(found or (match.status, "deterministic status kept")))


def _objection(evidence: Sequence[Evidence], policy: Policy) -> tuple[MatchStatus, str] | None:
    """Why a confirmation should not stand. The model can only make the engine abstain."""

    def says(e: Evidence, relation: str, threshold: float) -> bool:
        return e.verdict is not None and e.verdict.is_(relation, threshold, policy.margin)

    support = [e for e in evidence if e.supports]
    # A contradiction in a line about something else says nothing about this requirement.
    against = [
        e
        for e in evidence
        if (e.named or e.supports) and says(e, "contradiction", policy.contradiction)
    ]
    if against:
        if all(e in against for e in support):
            return S.INSUFFICIENT_INFORMATION, "the supporting text contradicts it"
        return S.AMBIGUOUS, "passages conflict, so this needs clarification"
    if policy.variant == "B-contradiction" or not support:
        return None
    if all(
        e.passage.section not in LIST_SECTIONS and says(e, "neutral", policy.neutral)
        for e in support
    ):
        return S.INSUFFICIENT_INFORMATION, "no supporting sentence states it"
    return None


def _proposal(
    match: RequirementMatch,
    req: JobRequirement,
    evidence: Sequence[Evidence],
    policy: Policy,
    guard: ConfirmationGuard,
    cv_text: str,
) -> tuple[MatchStatus, str] | None:
    """A confirmation that a sentence entails and the engine's own guard accepts unchanged."""
    if (
        match.status not in {S.INSUFFICIENT_INFORMATION, S.NOT_EVIDENCED}
        or req.category not in {Category.TECHNICAL_SKILL, Category.DOMAIN_KNOWLEDGE}
        # A level or professional use cannot be checked by a rule here, so it is not proposed.
        or _LEVEL_RE.search(req.clause_text)
        or _PRACTICE_RE.search(req.clause_text)
        or any(o.context in _CLOSED_CONTEXTS for o in match.observations)
        or any(e.named and e.verdict and e.verdict.relation == "contradiction" for e in evidence)
    ):
        return None
    for e in evidence:
        if e.verdict is None or not e.verdict.is_("entailment", policy.entailment, policy.margin):
            continue
        for start, end in name_spans(e.passage, req):
            named = MatchEvidence(
                origin=EvidenceOrigin.CV,
                snippet=cv_text[start:end],
                span=TextSpan(start=start, end=end),
            )
            proposal = match.model_copy(
                update={
                    "status": S.CONFIRMED,
                    "method": MatchMethod.CROSS_ENCODER_VERIFIED,
                    "cv_evidence": [named],
                }
            )
            if guard.apply(proposal, req, cv_text).status is S.CONFIRMED:
                return S.CONFIRMED, "a sentence states it and the confirmation guard agrees"
    return None
