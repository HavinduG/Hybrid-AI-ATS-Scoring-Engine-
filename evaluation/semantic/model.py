"""Offline access to the models that were tested and not adopted (Phase 5.0, experiments only).

Nothing in ``ats_engine`` imports this module. The embedding model, the registry and the offline
loader are the application's (``ats_engine.semantic.models``); they never download.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import cached_property, lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import NDArray
from scripts.embedding_model import load_cross_encoder

from ats_engine.semantic.models import DEFAULT_MODEL, EmbeddingModel, LocalModel, cosine, get_model

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder

__all__ = ["EmbeddingModel", "cosine", "get_model"]  # the application's own, used as they are

Vectors = NDArray[np.float32]
EXPERIMENT_MODEL = DEFAULT_MODEL
CROSS_ENCODER = "ms-marco-MiniLM-L6-v2"
NLI_MODEL = "nli-deberta-v3-small"
RELATIONS = ("contradiction", "entailment", "neutral")


class PairModel(LocalModel):
    """A model that reads two texts together and returns raw logits."""

    @cached_property
    def _model(self) -> CrossEncoder:
        model: CrossEncoder = self._load(load_cross_encoder)
        return model

    @cached_property
    def max_tokens(self) -> int:
        """The model limit for both texts and the special tokens together."""
        limit = self._model.max_seq_length
        assert limit is not None
        return limit

    def pair_tokens(self, pairs: Sequence[tuple[str, str]]) -> list[int]:
        """Full length of every pair, special tokens included, nothing cut."""
        if not pairs:
            return []
        left, right = map(list, zip(*pairs, strict=True))
        enc = self._model.tokenizer(left, right, truncation=False, verbose=False)
        return [len(ids) for ids in enc["input_ids"]]

    def score(self, pairs: Sequence[tuple[str, str]], batch_size: int = 16) -> Vectors:
        """Raw logits per pair. Empty texts and pairs over the limit are refused, never cut."""
        if any(not text.strip() for pair in pairs for text in pair):
            raise ValueError("the texts of a pair must not be empty")
        long = [i for i, n in enumerate(self.pair_tokens(pairs)) if n > self.max_tokens]
        if long:
            raise ValueError(f"pairs {long} exceed {self.max_tokens} tokens; segment the evidence")
        return self.score_unchecked(pairs, batch_size)

    def score_unchecked(self, pairs: Sequence[tuple[str, str]], batch_size: int = 16) -> Vectors:
        """Like ``score``, but the library cuts long pairs. For benchmarks only."""
        if not pairs:
            return np.empty(0, np.float32)
        inputs: Any = list(pairs)  # the library types allow images and audio as well
        logits: Any = self._model.predict(
            inputs, batch_size=batch_size, show_progress_bar=False, convert_to_numpy=True
        )
        if not np.isfinite(logits).all():
            raise ValueError(f"{self.name} returned a value that is not finite")
        return np.asarray(logits, np.float32)


class CrossEncoderModel(PairModel):
    """Scores (requirement, evidence) pairs. The output is a raw relevance logit: unbounded,
    only comparable within one requirement, and neither a probability nor proof of a match."""

    kind = "cross-encoder"

    def __init__(self, name: str = CROSS_ENCODER, cache: Path | None = None) -> None:
        super().__init__(name, cache)


class NliModel(PairModel):
    """Reads (premise, hypothesis) pairs, in this order: three logits per pair, one for each
    name in ``labels``. It judges wording only and does not check that the premise is true."""

    kind = "nli"

    def __init__(self, name: str = NLI_MODEL, cache: Path | None = None) -> None:
        super().__init__(name, cache)

    @cached_property
    def labels(self) -> tuple[str, ...]:
        """Output columns, as the loaded model names them; they differ between NLI models."""
        config: Any = self._model.config
        found = tuple(str(config.id2label[i]).lower() for i in range(config.num_labels))
        if sorted(found) != sorted(RELATIONS) or list(found) != self.lock["labels"]:
            raise ValueError(f"unexpected label order {found} in {self.name}")
        return found


@lru_cache(maxsize=1)
def get_nli_model(name: str = NLI_MODEL) -> NliModel:
    """The process-wide instance, so the weights are loaded once."""
    return NliModel(name)


@lru_cache(maxsize=1)
def get_cross_encoder(name: str = CROSS_ENCODER) -> CrossEncoderModel:
    """The process-wide instance, so the weights are loaded once."""
    return CrossEncoderModel(name)
