"""Ranks CV passages for each requirement: MiniLM cosine, and character TF-IDF if configured."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import islice
from typing import TYPE_CHECKING, Any

from ats_engine.semantic.config import SemanticConfig
from ats_engine.semantic.evidence import EvidenceUnit, Hit, drop_overlapping, representatives
from ats_engine.semantic.models import EmbeddingModel, cosine

if TYPE_CHECKING:
    from ats_engine.semantic.models import Vectors

CHUNK = 4  # batches encoded between two looks at the clock


class OverTimeError(Exception):
    """The time limit passed between two batches."""


@dataclass(frozen=True, slots=True)
class Found:
    """One entry per query. The maps go from unit positions to score and rank."""

    semantic: list[dict[int, Hit]]
    lexical: list[dict[int, Hit]]
    similarity: list[list[float]]  # against every unit, retrieved or not
    same: list[int]  # per unit, the first one with the same text
    texts_encoded: int


def ranked(scores: Sequence[float], *, zero_is_a_miss: bool = False) -> list[int]:
    """Positions, best first. Scores equal to six decimals keep the order of the CV."""
    kept = [i for i, s in enumerate(scores) if not zero_is_a_miss or s > 0]
    return sorted(kept, key=lambda i: (-round(scores[i], 6), i))


def character_tfidf(queries: Sequence[str], texts: Sequence[str]) -> list[list[float]]:
    """Cosine of 3 to 5 character n-grams; the vocabulary comes from this one CV."""
    from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore[import-untyped]

    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
    documents = vectorizer.fit_transform(texts)
    scores: Any = (vectorizer.transform(queries) @ documents.T).toarray().clip(0.0, 1.0)
    rows: list[list[float]] = scores.tolist()
    return rows


def search(
    queries: Sequence[str],
    units: Sequence[EvidenceUnit],
    model: EmbeddingModel,
    config: SemanticConfig,
    deadline: float,
    lap: Callable[[str], None] = lambda _: None,
) -> Found:
    """Every distinct text is encoded once. Vectors live only as long as this call."""
    same = representatives(units)
    if not queries or not units:
        nothing: list[dict[int, Hit]] = [{} for _ in queries]
        return Found(nothing, nothing, [[] for _ in queries], same, 0)
    first = sorted(set(same))  # positions of the distinct units
    texts = [units[i].text for i in first]
    distinct = list(dict.fromkeys(queries))
    evidence = _encode(texts, model, config.model.batch_size, deadline)
    lap("embed_evidence")
    wanted = _encode(distinct, model, config.model.batch_size, deadline)
    lap("embed_requirements")
    cosines: list[list[float]] = cosine(wanted, evidence).tolist()

    def top(scores: list[float], *, zero_is_a_miss: bool) -> dict[int, Hit]:
        score = dict(zip(first, scores, strict=True))
        order = (first[n] for n in ranked(scores, zero_is_a_miss=zero_is_a_miss))
        best = islice(drop_overlapping(order, units), config.retrieval.top_k)
        return {i: Hit(score[i], n) for n, i in enumerate(best, start=1)}

    semantic = {q: top(r, zero_is_a_miss=False) for q, r in zip(distinct, cosines, strict=True)}
    lexical: dict[str, dict[int, Hit]] = {}
    if config.retrieval.lexical:
        words = character_tfidf(distinct, texts)
        lexical = {q: top(r, zero_is_a_miss=True) for q, r in zip(distinct, words, strict=True)}
    place = {i: n for n, i in enumerate(first)}
    similarity = {q: [r[place[i]] for i in same] for q, r in zip(distinct, cosines, strict=True)}
    lap("retrieval")
    return Found(
        [semantic[q] for q in queries],
        [lexical.get(q, {}) for q in queries],
        [similarity[q] for q in queries],
        same,
        len(texts) + len(distinct),
    )


def _encode(texts: list[str], model: EmbeddingModel, size: int, deadline: float) -> Vectors:
    import numpy as np  # part of the optional 'ml' extra

    parts = []
    for at in range(0, len(texts), CHUNK * size):
        if time.perf_counter() > deadline:
            raise OverTimeError
        parts.append(model.encode(texts[at : at + CHUNK * size], size))
    return np.concatenate(parts)
