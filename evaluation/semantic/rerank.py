"""Experimental evidence reranking: MiniLM picks candidates, a Cross-Encoder reorders them.

Nothing in ``ats_engine`` imports this module. It only orders passages. It does not read or change
a match status, and its output must not be used as one: the model was trained to judge whether a
text is relevant to a query, so a denial of a skill can score as high as proof of it.

Whatever is not reranked (a limit, a missing model, ``only``) keeps the MiniLM order and says why.
Candidates live only in the returned object; no text is stored or logged.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace

from evaluation.semantic.model import CrossEncoderModel, EmbeddingModel, cosine

from ats_engine.core.errors import DependencyUnavailableError
from ats_engine.domain.cv import CandidateProfile, EmploymentRecord, ProjectRecord
from ats_engine.extraction.sections import lookup_heading, section_for
from ats_engine.semantic.segments import lines

CHUNK = 4  # batches scored between two looks at the clock


@dataclass(frozen=True)
class Passage:
    id: str
    text: str
    start: int
    end: int
    page: int | None = None  # None: the CV is plain text without pages
    section: str | None = None
    record: str | None = None  # employment or project record of the extraction


@dataclass(frozen=True)
class Requirement:
    id: str
    text: str


@dataclass(frozen=True)
class Limits:
    candidates: int = 10  # per requirement
    pairs: int = 1000  # per request
    batch_size: int = 16
    pair_tokens: int = 512  # never more than the model limit
    seconds: float = 30.0  # checked between chunks, so one chunk may run over
    concurrent: int = 1  # requests in the Cross-Encoder at the same time

    def __post_init__(self) -> None:
        if not 1 <= self.candidates <= 20:
            raise ValueError("candidates must be between 1 and 20")
        if min(self.pairs, self.batch_size, self.pair_tokens, self.concurrent) < 1:
            raise ValueError("limits must be positive")
        if self.seconds <= 0:
            raise ValueError("seconds must be positive")


@dataclass(frozen=True)
class Candidate:
    requirement: Requirement
    passage: Passage
    similarity: float  # MiniLM cosine
    retrieval_rank: int
    rank: int  # final position
    logit: float | None = None  # raw Cross-Encoder output, None when not reranked

    @property
    def relevance(self) -> float | None:
        """Sigmoid of the logit: easier to read, same order. Not a calibrated probability."""
        return None if self.logit is None else 1 / (1 + math.exp(-self.logit))


@dataclass(frozen=True)
class Result:
    """``candidates[i]`` belongs to requirement i; ``skipped`` maps requirement ids to reasons."""

    candidates: list[list[Candidate]]
    skipped: dict[str, str]
    pairs_scored: int
    milliseconds: dict[str, float]  # per stage, and "total"
    models: dict[str, str] = field(default_factory=dict)  # model id -> revision


def cv_passages(cv: str, cv_id: str, profile: CandidateProfile) -> list[Passage]:
    """One passage per CV line that is not a heading, with its section and work record."""
    work: list[EmploymentRecord | ProjectRecord] = [*profile.employment, *profile.projects]
    records = sorted((e.span.start, r.record_id) for r in work for e in r.evidence[:1] if e.span)
    out = []
    spans = [(a, b) for a, b in lines(cv) if lookup_heading(cv[a:b]) is None]
    for n, (a, b) in enumerate(spans, start=1):
        section = section_for(profile.sections, a)
        # The last record that starts before this line, as long as the section is the same.
        own = [r for at, r in records if at < b and section_for(profile.sections, at) == section]
        out.append(
            Passage(
                id=f"{cv_id}:{n:03}",
                text=cv[a:b],
                start=a,
                end=b,
                section=section.section_type.value if section else None,
                record=own[-1] if own else None,
            )
        )
    return out


class Reranker:
    def __init__(
        self, embedder: EmbeddingModel, scorer: CrossEncoderModel, limits: Limits | None = None
    ) -> None:
        self.embedder = embedder
        self.scorer = scorer
        self.limits = limits or Limits()
        self._slots = threading.BoundedSemaphore(self.limits.concurrent)

    def run(
        self,
        requirements: Sequence[Requirement],
        passages: Sequence[Passage],
        only: Collection[str] | None = None,
    ) -> Result:
        """Retrieve for every requirement; rerank all, or only the requirement ids in ``only``."""
        if not requirements or not passages:
            return Result([[] for _ in requirements], {}, 0, {"total": 0.0})
        stages: dict[str, float] = {}
        start = last = time.perf_counter()

        def lap(stage: str) -> None:
            nonlocal last
            now = time.perf_counter()
            stages[stage], last = (now - last) * 1000, now

        size = self.limits.batch_size
        evidence = self.embedder.encode([p.text for p in passages], size)
        lap("embed_evidence")
        queries = self.embedder.encode([r.text for r in requirements], size)
        lap("embed_requirements")
        pools = [
            [
                Candidate(req, passages[i], float(scores[i]), n, n)
                for n, i in enumerate(
                    sorted(range(len(passages)), key=lambda i: (-round(float(scores[i]), 6), i))[
                        : self.limits.candidates
                    ],
                    start=1,
                )
            ]
            for req, scores in zip(requirements, cosine(queries, evidence), strict=True)
        ]
        lap("retrieve")
        skipped = {
            r.id: "not selected" for r in requirements if only is not None and r.id not in only
        }
        out, pairs, stage_times = self.rerank(pools, skipped, deadline=start + self.limits.seconds)
        stages |= stage_times
        stages["total"] = (time.perf_counter() - start) * 1000
        models = {m.lock["model_id"]: m.lock["revision"] for m in (self.embedder, self.scorer)}
        return Result(out, skipped, pairs, stages, models)

    def rerank(
        self, pools: list[list[Candidate]], skipped: dict[str, str], deadline: float
    ) -> tuple[list[list[Candidate]], int, dict[str, float]]:
        """Reorder every pool that fits the limits; note the others in ``skipped``."""
        t0 = time.perf_counter()
        wanted: dict[tuple[str, str], None] = {}  # ordered set: equal pairs are scored once
        chosen = []
        try:
            for pool in pools:
                if not pool or pool[0].requirement.id in skipped:
                    continue
                name = pool[0].requirement.id
                pairs = [(c.requirement.text, c.passage.text) for c in pool]
                room = min(self.limits.pair_tokens, self.scorer.max_tokens)
                if max(self.scorer.pair_tokens(pairs)) > room:
                    skipped[name] = f"a pair exceeds {room} tokens"
                elif len(wanted.keys() | set(pairs)) > self.limits.pairs:
                    skipped[name] = f"over the limit of {self.limits.pairs} pairs"
                else:
                    wanted |= dict.fromkeys(pairs)
                    chosen.append(name)
        except DependencyUnavailableError as exc:
            wanted, chosen = {}, []
            skipped |= {p[0].requirement.id: exc.message for p in pools if p}
        t1 = time.perf_counter()
        logits: dict[tuple[str, str], float] = {}
        if wanted and self._slots.acquire(timeout=max(0.0, deadline - t1)):
            try:
                todo, step = list(wanted), CHUNK * self.limits.batch_size
                for at in range(0, len(todo), step):
                    if time.perf_counter() > deadline:
                        break
                    part = todo[at : at + step]
                    values = self.scorer.score_unchecked(part, self.limits.batch_size)
                    logits |= zip(part, map(float, values), strict=True)
            finally:
                self._slots.release()
        t2 = time.perf_counter()
        out = []
        for pool in pools:
            keys = [(c.requirement.text, c.passage.text) for c in pool]
            name = pool[0].requirement.id if pool else ""
            if name not in chosen:
                out.append(pool)
            elif not all(k in logits for k in keys):
                skipped[name] = f"over the time limit of {self.limits.seconds} s"
                out.append(pool)
            else:
                scored = [replace(c, logit=logits[k]) for c, k in zip(pool, keys, strict=True)]
                # Four decimals: batching changes the rest. Ties keep the retrieval order.
                scored.sort(key=lambda c: (-round(c.logit or 0.0, 4), c.retrieval_rank))
                out.append([replace(c, rank=n) for n, c in enumerate(scored, start=1)])
        t3 = time.perf_counter()
        times = {"prepare_pairs": t1 - t0, "cross_encoder": t2 - t1, "final_rank": t3 - t2}
        return out, len(logits), {k: v * 1000 for k, v in times.items()}
