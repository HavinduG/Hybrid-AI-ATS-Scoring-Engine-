"""Install, check or list the pinned embedding, Cross-Encoder and NLI models (CPU only).

Each model has a registry file in config/models. ``install`` downloads exactly the files listed
there, at the recorded revision, into ``ATS_MODEL_CACHE_DIR``. Files already present are not
downloaded again. ``check`` works with the network blocked: it verifies the files, loads the
model, compares it with the registry, runs a few fixed sentences and measures time and memory.
``list`` shows what is installed. No CV or job description is read by this script.

Usage (without ``--model`` the model is all-MiniLM-L6-v2)::

    .\\.venv\\Scripts\\python.exe scripts\\embedding_model.py list
    .\\.venv\\Scripts\\python.exe scripts\\embedding_model.py install --model all-mpnet-base-v2
    .\\.venv\\Scripts\\python.exe scripts\\embedding_model.py check --model ms-marco-MiniLM-L6-v2
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import json
import os
import shutil
import socket
import statistics
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

from ats_engine.core.config import get_settings
from ats_engine.semantic.models import (
    DEFAULT_MODEL,
    bad_files,
    load,
    model_names,
    read_lock,
    snapshot_folder,
)

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder, SentenceTransformer

ROOT = Path(__file__).resolve().parents[1]
SENTENCE = "Experienced Python developer building web services."
# Smoke test only: similarity shows that the model works, never that a requirement is met.
REQUIREMENT = "Experience building web applications with Angular."
HYPOTHESIS = "The candidate has experience building web applications with Angular."
EVIDENCE = {
    "relevant": "Developed and maintained customer portals in Angular for three years.",
    "unrelated": "Prepared pastries and managed the morning bakery shift.",
    "contradictory": "I have no experience building web applications with Angular.",
    "similar technology": "Developed and maintained customer portals in React for three years.",
}
network_attempts: list[str] = []


def block_network() -> None:
    """Refuse and record every connection made through Python; point other clients nowhere.

    This is not operating-system isolation: compiled code could still open a connection.
    """

    def refuse(*args: object, **_: object) -> NoReturn:
        network_attempts.append(repr(args[-1])[:200])
        raise OSError("network access is blocked")

    socket.socket.connect = refuse  # type: ignore[method-assign]
    socket.socket.connect_ex = refuse  # type: ignore[method-assign]
    socket.getaddrinfo = refuse
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ[name] = os.environ[name.lower()] = "http://127.0.0.1:9"
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"


def memory_mb() -> dict[str, float] | None:
    """Current and peak working set of this process (Windows only)."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    names = ("peak_paged", "paged", "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile")

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("faults", wintypes.DWORD),
            ("peak_working_set", ctypes.c_size_t),
            ("working_set", ctypes.c_size_t),
            *((n, ctypes.c_size_t) for n in names),
        ]

    c = Counters()
    c.cb = ctypes.sizeof(c)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    if not kernel32.K32GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return {
        "working_set": round(c.working_set / 2**20, 1),
        "peak": round(c.peak_working_set / 2**20, 1),
    }


def drop_file_cache(path: Path) -> bool:
    """Ask Windows to forget the cached content of a file, so the next read is from disk."""
    if sys.platform != "win32":
        return False
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    # GENERIC_READ, share read, OPEN_EXISTING, FILE_FLAG_NO_BUFFERING
    handle = kernel32.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x20000000, None)
    if handle in {None, wintypes.HANDLE(-1).value}:
        return False
    return bool(kernel32.CloseHandle(handle))


def download(lock: dict[str, Any], cache: Path) -> None:
    from huggingface_hub import snapshot_download

    snapshot_download(
        lock["model_id"],
        revision=lock["revision"],
        cache_dir=cache,
        allow_patterns=list(lock["files"]),
        token=False,
    )


def load_cross_encoder(lock: dict[str, Any], cache: Path) -> CrossEncoder:
    """Like ``load``, for a model that reads text pairs (relevance or NLI). Raw logits."""
    import torch
    from sentence_transformers import CrossEncoder

    model: CrossEncoder = CrossEncoder(
        lock["model_id"],
        revision=lock["revision"],
        cache_folder=str(cache),
        device="cpu",
        local_files_only=True,
        trust_remote_code=False,
        token=False,
        model_kwargs={"use_safetensors": True},
        activation_fn=torch.nn.Identity(),
    )
    return model


def describe_cross_encoder(model: CrossEncoder) -> dict[str, Any]:
    config: Any = model.config
    # In the order of the output columns. A model with one output has no classes.
    labels = [config.id2label[i] for i in range(config.num_labels)]
    return ({"labels": labels} if len(labels) > 1 else {}) | {
        "architecture": type(model[0].auto_model).__name__,
        "outputs": config.num_labels,
        "default_activation": getattr(config, "sbert_ce_default_activation_function", None),
        "max_sequence_length": model.max_seq_length,
        "parameters": sum(p.numel() for p in model.parameters()),
        "dtype": str(next(model.parameters()).dtype).removeprefix("torch."),
        "tokenizer": {
            "class": type(model.tokenizer).__name__,
            "vocabulary": len(model.tokenizer),
            "special_tokens_added_to_a_pair": int(
                model.tokenizer.num_special_tokens_to_add(pair=True)
            ),
        },
        "device": str(model.device),
    }


def describe(model: SentenceTransformer) -> dict[str, Any]:
    """The registry fields as the loaded model reports them."""
    return {
        "architecture": type(model[0].auto_model).__name__,
        "modules": [type(m).__name__ for m in model],
        "pooling": model[1].pooling_mode,
        "embedding_dimension": model.get_embedding_dimension(),
        "max_sequence_length": model.max_seq_length,
        "parameters": sum(p.numel() for p in model.parameters()),
        "dtype": str(next(model.parameters()).dtype).removeprefix("torch."),
        "tokenizer": {
            "class": type(model.tokenizer).__name__,
            "vocabulary": len(model.tokenizer),
            "special_tokens_added": int(model.tokenizer.num_special_tokens_to_add()),
        },
        "device": str(model.device),
    }


def file_state(folder: Path) -> dict[str, tuple[int, int]]:
    return {
        p.relative_to(folder).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in folder.rglob("*")
        if p.is_file()
    }


def check(lock: dict[str, Any], cache: Path) -> dict[str, Any]:
    """Offline inference test and measurements. Run it in its own process."""
    memory = {"start": memory_mb()}
    t = time.perf_counter()

    def lap() -> float:
        nonlocal t
        now = time.perf_counter()
        took, t = now - t, now
        return round(took, 4)

    import numpy as np
    import sentence_transformers  # noqa: F401 - timed separately from loading
    import torch

    seconds: dict[str, Any] = {"import": lap()}
    memory["imported"] = memory_mb()
    folder = snapshot_folder(lock, cache)
    cold = drop_file_cache((folder / "model.safetensors").resolve())
    before = file_state(cache)
    lap()
    pairs, nli = lock["type"] != "embedding", lock["type"] == "nli"
    load_model = load_cross_encoder if pairs else load
    model: Any = load_model(lock, cache)
    seconds["load_cold" if cold else "load"] = lap()
    memory["loaded"] = memory_mb()

    def infer(texts: list[str]) -> Any:
        if nli:  # the text is the premise; one raw logit per class
            return model.predict([(t, HYPOTHESIS) for t in texts], show_progress_bar=False)
        if pairs:  # one raw logit per text, scored against the requirement
            return model.predict([(REQUIREMENT, t) for t in texts], show_progress_bar=False)
        return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    first = infer([SENTENCE])
    seconds["first_encode"] = lap()
    runs, again = [], first
    for _ in range(20):
        lap()
        again = infer([SENTENCE])
        runs.append(lap())
    seconds["warm_encode_median_of_20"] = round(statistics.median(runs), 4)
    memory["encoded"] = memory_mb()

    if pairs:
        output = infer(list(EVIDENCE.values()))
        smoke = output
        actual = describe_cross_encoder(model)
        shape = (len(EVIDENCE), lock["outputs"]) if nli else (len(EVIDENCE),)
        own_checks = {"one_row_of_logits_per_pair": output.shape == shape}
    else:
        output = infer([REQUIREMENT, *EVIDENCE.values()])
        smoke = np.atleast_1d(output[1:] @ output[0])
        actual = describe(model)
        own_checks = {
            "dimension": output.shape == (len(EVIDENCE) + 1, lock["embedding_dimension"]),
            "normalized": bool(np.allclose(np.linalg.norm(output, axis=1), 1.0, atol=1e-5)),
            "similarity_in_range": bool((np.abs(smoke) <= 1 + 1e-6).all()),
        }
    # A second load in the same process: libraries and weights are already in memory or cache.
    model = None
    gc.collect()
    lap()
    load_model(lock, cache)
    seconds["load_warm"] = lap()

    checks = {
        "registry_matches": all(lock.get(k) == v for k, v in actual.items()),
        **own_checks,
        "finite": bool(np.isfinite(output).all() and np.isfinite(first).all()),
        "repeatable": bool(np.allclose(first, again, atol=1e-6)),
        "no_network_attempt": not network_attempts,
        "model_files_unchanged": file_state(cache) == before,
    }
    return {
        "checks": checks,
        "actual": actual,
        "smoke_raw_logit" if pairs else "smoke_raw_cosine": {
            k: np.round(x, 4).tolist() for k, x in zip(EVIDENCE, smoke, strict=True)
        },
        "seconds": seconds,
        "memory_mb": memory,
        "threads": torch.get_num_threads(),
        "ok": all(checks.values()),
    }


def install(lock: dict[str, Any], cache: Path) -> dict[str, Any]:
    missing = bad_files(snapshot_folder(lock, cache), lock["files"])
    size = sum(lock["files"][name]["size"] for name in missing)
    cache.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(cache).free
    if free < 2 * size:
        sys.exit(f"Not enough space in {cache}: {free} bytes free, {size} bytes to download")
    started = time.perf_counter()
    download(lock, cache)
    return {
        "downloaded_bytes": size,
        "download_seconds": round(time.perf_counter() - started, 1),
        "free_bytes_before": free,
        "free_bytes_after": shutil.disk_usage(cache).free,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "check", "list"))
    parser.add_argument("--model", default=DEFAULT_MODEL, choices=model_names())
    args = parser.parse_args()
    cache = get_settings().model_cache_dir.resolve()
    if args.action == "list":
        for name in model_names():
            lock = read_lock(name)
            bad = bad_files(snapshot_folder(lock, cache), lock["files"])
            state = "installed" if not bad else f"missing or damaged: {', '.join(bad)}"
            print(f"{name}  {lock['revision']}  {state}")
        print(f"cache: {cache}")
        return 0
    # Must be set before huggingface_hub is imported. Plain HTTPS instead of xet, which can
    # keep a second copy of the weights in its own chunk cache.
    os.environ.setdefault("HF_HOME", str(cache.parent))
    os.environ["HF_HUB_DISABLE_XET"] = os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

    lock = read_lock(args.model)
    folder = snapshot_folder(lock, cache)
    out: dict[str, Any] = {
        "model_id": lock["model_id"],
        "revision": lock["revision"],
        "folder": str(folder),
    }
    if args.action == "install":
        out |= install(lock, cache)
    else:
        block_network()
    out["bad_files"] = bad_files(folder, lock["files"])
    out["ok"] = not out["bad_files"]
    if not out["ok"]:
        out["hint"] = f"Run: python scripts/embedding_model.py install --model {args.model}"
    elif args.action == "check":
        out |= check(lock, cache)
    print(json.dumps(out, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
