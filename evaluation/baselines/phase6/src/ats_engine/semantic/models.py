"""Model registry and offline access to the pinned embedding model.

A model is named by its lock file in config/models; storage comes from ``ATS_MODEL_CACHE_DIR``.
ML libraries are imported, and the model is loaded, at the first call that needs them. A missing
or altered file is an error: this module never downloads.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Callable, Sequence
from functools import cached_property, lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ats_engine.core.config import PROJECT_ROOT, get_settings
from ats_engine.core.errors import DependencyUnavailableError

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray
    from sentence_transformers import SentenceTransformer

    Vectors = NDArray[np.float32]

REGISTRY = PROJECT_ROOT / "config" / "models"
DEFAULT_MODEL = "all-MiniLM-L6-v2"


# ---------------------------------------------------------------------- registry
def model_names(kind: str | None = None) -> list[str]:
    """Registered models, or only those of one type: "embedding", "cross-encoder" or "nli"."""
    names = sorted(p.stem for p in REGISTRY.glob("*.json"))
    return names if kind is None else [n for n in names if read_lock(n)["type"] == kind]


def read_lock(name: str) -> dict[str, Any]:
    if name not in model_names():
        raise ValueError(f"Unknown model {name!r}. Known models: {', '.join(model_names())}")
    lock: dict[str, Any] = json.loads((REGISTRY / f"{name}.json").read_text(encoding="utf-8"))
    return lock


def snapshot_folder(lock: dict[str, Any], cache: Path) -> Path:
    repo: str = "models--" + lock["model_id"].replace("/", "--")
    return cache / repo / "snapshots" / str(lock["revision"])


def published_hash(path: Path, expected: str) -> str:
    """Hash in the Hub's own format: SHA-256 for LFS files, git blob SHA-1 for the others."""
    with path.open("rb") as f:  # read in blocks: the weights can be hundreds of megabytes
        if len(expected) == 64:
            return hashlib.file_digest(f, "sha256").hexdigest()
        data = f.read()
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def bad_files(folder: Path, files: dict[str, dict[str, Any]]) -> list[str]:
    """Names of locked files that are missing or differ from the published hash."""
    return [
        name
        for name, f in files.items()
        if not (folder / name).is_file() or published_hash(folder / name, f["hash"]) != f["hash"]
    ]


# ---------------------------------------------------------------------- models
def load(lock: dict[str, Any], cache: Path) -> SentenceTransformer:
    """Load the locked revision from local files only, on the CPU, without repository code."""
    from sentence_transformers import SentenceTransformer

    model: SentenceTransformer = SentenceTransformer(
        lock["model_id"],
        revision=lock["revision"],
        cache_folder=str(cache),
        device="cpu",
        local_files_only=True,
        trust_remote_code=False,
        token=False,
        model_kwargs={"use_safetensors": True},
    )
    return model


class LocalModel:
    kind: str  # the registry type this class can load

    def __init__(self, name: str, cache: Path | None = None) -> None:
        self.name = name
        self.lock: dict[str, Any] = read_lock(name)
        if self.lock["type"] != self.kind:
            raise ValueError(f"{name} is of type {self.lock['type']!r}, not {self.kind!r}")
        self.cache: Path = (cache or get_settings().model_cache_dir).resolve()

    @property
    def folder(self) -> Path:
        return snapshot_folder(self.lock, self.cache)

    def verify(self) -> None:
        """Raise unless every locked file is present with its published hash."""
        bad = bad_files(self.folder, self.lock["files"])
        if bad:
            raise DependencyUnavailableError(
                f"{self.lock['model_id']} is missing or damaged in the local model folder "
                f"({', '.join(bad)}). Nothing was downloaded. "
                f"Run: python scripts/embedding_model.py install --model {self.name}"
            )

    def _load(self, loader: Callable[[dict[str, Any], Path], Any]) -> Any:
        self.verify()
        # Also passed as local_files_only; these cover any other Hugging Face call.
        os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
        try:
            return loader(self.lock, self.cache)
        except ImportError as exc:
            raise DependencyUnavailableError("The 'ml' extra is not installed.") from exc


class EmbeddingModel(LocalModel):
    """Thread-safe: the weights are loaded once, and one call uses the model at a time (the
    tokenizer keeps its settings in the object and must not be shared by running calls)."""

    kind = "embedding"

    def __init__(self, name: str = DEFAULT_MODEL, cache: Path | None = None) -> None:
        super().__init__(name, cache)
        self._busy = threading.RLock()

    @cached_property
    def _model(self) -> SentenceTransformer:
        model: SentenceTransformer = self._load(load)
        return model

    @property
    def loaded(self) -> bool:
        return "_model" in vars(self)

    def prepare(self, wait_seconds: float, cpu_threads: int) -> None:
        """Load the model. Gives up when another thread holds it longer than ``wait_seconds``;
        a load that this call has started cannot be interrupted."""
        if self.loaded:
            return
        if not self._busy.acquire(timeout=wait_seconds):
            raise DependencyUnavailableError("The model is still being loaded by another request.")
        try:
            _ = self._model
            import torch

            torch.set_num_threads(cpu_threads)  # for the whole process
        finally:
            self._busy.release()

    def encode(self, texts: Sequence[str], batch_size: int = 32) -> Vectors:
        """Unit-length vectors. Text over the limit is refused, never cut silently."""
        with self._busy:
            long = [i for i, t in enumerate(texts) if len(self.offsets(t)) > self.max_tokens]
            if long:
                raise ValueError(
                    f"texts {long} exceed {self.max_tokens} tokens; segment them first"
                )
            return self.encode_unchecked(texts, batch_size)

    def encode_unchecked(self, texts: Sequence[str], batch_size: int = 32) -> Vectors:
        """Like ``encode``, but the library cuts long text. For benchmarks only."""
        with self._busy:
            return self._model.encode(
                list(texts),
                batch_size=batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
                convert_to_numpy=True,
            )

    @cached_property
    def max_tokens(self) -> int:
        """Room for text tokens: the model limit minus the special tokens it adds."""
        with self._busy:
            limit = self._model.max_seq_length
            assert limit is not None  # noqa: S101 - for the type checker
            return limit - int(self._model.tokenizer.num_special_tokens_to_add())

    def offsets(self, text: str) -> list[tuple[int, int]]:
        """Character range of every token, special tokens excluded, nothing cut."""
        with self._busy:
            enc = self._model.tokenizer(
                text,
                add_special_tokens=False,
                return_offsets_mapping=True,
                truncation=False,
                verbose=False,
            )
        return [(int(a), int(b)) for a, b in enc["offset_mapping"]]


# One entry, so that asking for another model lets go of the first: never two in memory.
@lru_cache(maxsize=1)
def get_model(name: str = DEFAULT_MODEL, cache: Path | None = None) -> EmbeddingModel:
    """The process-wide instance, so the weights are loaded once."""
    return EmbeddingModel(name, cache)


def cosine(a: Vectors, b: Vectors) -> Vectors:
    """Raw cosine similarity of unit vectors. Rounding can leave [-1, 1] by ~1e-7: clipped."""
    result: Vectors = (a @ b.T).clip(-1.0, 1.0)
    return result
