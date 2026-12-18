"""Optional spaCy loading (used by the evaluation baseline, not by the default engine).

Never downloads anything. If the model is missing, :func:`load_spacy_model` raises a
``ConfigurationError`` naming the explicit install command, documented in
docs/INSTALLATION_NLP.md::

    python -m spacy download en_core_web_sm
"""

from __future__ import annotations

import time
from functools import lru_cache
from typing import Any

from ats_engine.core.errors import ConfigurationError

DEFAULT_MODEL = "en_core_web_sm"


@lru_cache(maxsize=2)
def load_spacy_model(name: str = DEFAULT_MODEL) -> tuple[Any, float]:
    """Load a spaCy pipeline once; returns ``(nlp, load_seconds)``."""
    try:
        import spacy
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise ConfigurationError(
            'spaCy is not installed. Install the optional extra: pip install -e ".[nlp]"'
        ) from exc
    start = time.perf_counter()
    try:
        nlp = spacy.load(name)
    except OSError as exc:
        raise ConfigurationError(
            f"spaCy model {name!r} is not installed. It is never downloaded automatically; "
            f"install it explicitly with: python -m spacy download {name}"
        ) from exc
    return nlp, time.perf_counter() - start


def spacy_available(name: str = DEFAULT_MODEL) -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("spacy") is not None and (
            importlib.util.find_spec(name) is not None
        )
    except (ImportError, ValueError):  # pragma: no cover
        return False
