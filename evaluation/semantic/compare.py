"""Compare MiniLM, MPNet and TF-IDF on identical synthetic cases (Phase 5.0 step 7).

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.compare --out NAME

Writes evaluation/benchmarks/model_comparison_v1/NAME: ``quality.json`` (every pair and ranking),
``performance.json`` (every run), ``summary.json`` and ``tables.md``. An existing folder is never
overwritten. Each model runs in its own process, offline. Similarity is raw cosine; nothing here
decides whether a requirement is met, and the application does not use this module.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
import platform
import random
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from evaluation.semantic import run as step4
from evaluation.semantic.model import EmbeddingModel, cosine, get_model
from scripts.embedding_model import (
    block_network,
    drop_file_cache,
    file_state,
    memory_mb,
    network_attempts,
)

from ats_engine.core.config import PROJECT_ROOT
from ats_engine.extraction.sections import lookup_heading
from ats_engine.semantic.models import load
from ats_engine.semantic.segments import lines, segment

DATA = PROJECT_ROOT / "evaluation" / "datasets" / "model_comparison_v1"
OUT = PROJECT_ROOT / "evaluation" / "benchmarks" / "model_comparison_v1"
MINILM, MPNET = "all-MiniLM-L6-v2", "all-mpnet-base-v2"
TFIDF: dict[str, dict[str, Any]] = {
    "tfidf-word": {},
    "tfidf-word-1-2": {"ngram_range": (1, 2)},
    "tfidf-char-3-5": {"analyzer": "char_wb", "ngram_range": (3, 5)},
}
KS = (1, 3, 5, 10)
SIZES = (25, 50, 100)
KINDS = ("supports", "denies", "hard")
RELEVANT = {"supports": ("supports",), "supports_or_denies": ("supports", "denies")}
WORKLOADS = {"small": (20, 10), "medium": (50, 25), "large": (100, 50)}
# (requirements, passages) -> similarity matrix, one row per requirement
Score = Callable[[Sequence[str], Sequence[str]], Any]
ScorePairs = Callable[[list[str], list[str]], list[float]]


def read(name: str) -> Any:
    return yaml.safe_load((DATA / f"{name}.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------- cases
def passages_v1(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """One passage per CV line that is not a heading: the units of step 4."""
    cv = doc["cv"]
    spans = [(a, b) for a, b in lines(cv) if lookup_heading(cv[a:b]) is None]
    return [
        {"id": f"{doc['id']}:{n:03}", "text": cv[a:b], "start": a, "end": b}
        for n, (a, b) in enumerate(spans, start=1)
    ]


def stress_document(doc: dict[str, Any], shared: list[str], size: int) -> dict[str, Any]:
    """All core lines, then equal parts of near and shared lines, in a fixed random order."""
    extra = size - len(doc["core"])
    near = min(len(doc["near"]), math.ceil(extra / 2))
    chosen = [*doc["near"][:near], *shared[: extra - near]]
    named = [*doc["core"].items(), *((None, text) for text in chosen)]
    random.Random(7).shuffle(named)
    units: list[dict[str, Any]] = []
    ids: dict[str | None, str] = {}
    at = 0
    for n, (key, text) in enumerate(named, start=1):
        ids[key] = f"{doc['id']}-{size}:{n:03}"
        units.append({"id": ids[key], "text": text, "start": at, "end": at + len(text)})
        at += len(text) + 1
    requirements = [
        {"text": r["text"]} | {k: [ids[i] for i in r.get(k, [])] for k in KINDS}
        for r in doc["requirements"]
    ]
    return {
        "set": f"stress_{size}",
        "cv": f"{doc['id']}-{size}",
        "passages": units,
        "requirements": requirements,
    }


def documents() -> list[dict[str, Any]]:
    """Every retrieval case. Built without any model, so all strategies get the same input."""
    out = []
    for doc in step4.read("retrieval"):
        units = passages_v1(doc)
        requirements = [
            {"text": r["text"]}
            | {
                k: [u["id"] for u in units if u["text"].startswith(tuple(r.get(k, [])))]
                for k in KINDS
            }
            for r in doc["requirements"]
        ]
        out.append(
            {
                "set": "retrieval_v1",
                "cv": doc["id"],
                "passages": units,
                "requirements": requirements,
            }
        )
    *domains, common = read("stress")
    return out + [stress_document(d, common["shared"], size) for size in SIZES for d in domains]


# ---------------------------------------------------------------------- strategies
def tfidf(name: str) -> Score:
    """Vocabulary and IDF come only from the passages of the one CV being searched."""
    from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore[import-untyped]

    def score(requirements: Sequence[str], passages: Sequence[str]) -> Any:
        vectorizer = TfidfVectorizer(**TFIDF[name])
        documents = vectorizer.fit_transform(passages)
        return (vectorizer.transform(requirements) @ documents.T).toarray()

    return score


def embedding(model: EmbeddingModel) -> Score:
    return lambda requirements, passages: cosine(model.encode(requirements), model.encode(passages))


# ---------------------------------------------------------------------- retrieval
def rank(scores: Sequence[float], *, zero_is_a_miss: bool = False) -> list[int]:
    """Positions, best first. Scores equal to six decimals keep the passage order.

    ``zero_is_a_miss``: TF-IDF gives 0 when no term is shared; such a passage is not retrieved.
    """
    kept = [i for i, s in enumerate(scores) if not zero_is_a_miss or s > 0]
    return sorted(kept, key=lambda i: (-round(float(scores[i]), 6), i))


def retrieve(score: Score, docs: list[dict[str, Any]], *, lexical: bool) -> list[dict[str, Any]]:
    rows = []
    for doc in docs:
        units = doc["passages"]
        matrix = score([r["text"] for r in doc["requirements"]], [u["text"] for u in units])
        for req, scores in zip(doc["requirements"], matrix, strict=True):
            order = rank(scores, zero_is_a_miss=lexical)
            position = {units[i]["id"]: n for n, i in enumerate(order, start=1)}
            label = {i: k for k in KINDS for i in req[k]}
            rows.append(
                {
                    "set": doc["set"],
                    "cv": doc["cv"],
                    "requirement": req["text"],
                    "passages": len(units),
                    "labels": {k: req[k] for k in KINDS},
                    "ranks": {
                        k: sorted(position[i] for i in req[k] if i in position) for k in KINDS
                    },
                    "top": [
                        units[i]
                        | {
                            "rank": n,
                            "similarity": round(float(scores[i]), 4),
                            "label": label.get(units[i]["id"], "unrelated"),
                        }
                        for n, i in enumerate(order[: max(KS)], start=1)
                    ],
                }
            )
    return rows


def query_metrics(row: dict[str, Any], kinds: Sequence[str]) -> dict[str, float] | None:
    """Metrics of one requirement, or None when the CV holds no relevant passage."""
    total = sum(len(row["labels"][k]) for k in kinds)
    if not total:
        return None
    ranks = sorted(r for k in kinds for r in row["ranks"][k])
    out = {"mrr": 1 / ranks[0] if ranks else 0.0}
    for k in KS:
        found = sum(r <= k for r in ranks)
        out[f"precision@{k}"] = found / k
        out[f"recall@{k}"] = found / total
        out[f"hit@{k}"] = float(found > 0)
        if k in {5, 10}:
            ideal = sum(1 / math.log2(n + 1) for n in range(1, min(k, total) + 1))
            out[f"ndcg@{k}"] = sum(1 / math.log2(r + 1) for r in ranks if r <= k) / ideal
    return out


def ranking_failure(row: dict[str, Any]) -> dict[str, Any] | None:
    """A hard negative ranked above the best support (or above the denial, without support)."""
    kind = next((k for k in ("supports", "denies") if row["labels"][k]), None)
    if kind is None or not row["ranks"]["hard"]:
        return None
    best = min(row["ranks"][kind], default=None)
    hard = row["ranks"]["hard"][0]
    if best is not None and best < hard:
        return None
    return {
        "cv": row["cv"],
        "requirement": row["requirement"],
        "relevant": kind,
        "relevant_rank": best,
        "hard_rank": hard,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Macro averages: every eligible requirement counts once."""
    out: dict[str, Any] = {"requirements": len(rows)}
    for name, kinds in (RELEVANT | {"denies": ("denies",)}).items():
        got = [m for r in rows if (m := query_metrics(r, kinds))]
        out[name] = {"eligible": len(got)} | {
            k: round(statistics.mean(m[k] for m in got), 4) for k in got[0]
        }
    hard = [r for r in rows if r["labels"]["hard"]]
    failures = [f for r in hard if (f := ranking_failure(r))]
    frequency = {
        f"in_top_{k}": round(
            statistics.mean(any(x <= k for x in r["ranks"]["hard"]) for r in hard), 4
        )
        for k in KS
    }
    with_support = sum(bool(r["labels"]["supports"]) for r in hard)
    with_any = sum(bool(r["labels"]["supports"] or r["labels"]["denies"]) for r in hard)
    out["hard_negatives"] = {
        "eligible": len(hard),
        **frequency,
        "compared_with_support": with_support,
        "above_support": sum(f["relevant"] == "supports" for f in failures),
        "compared_with_denial_only": with_any - with_support,
        "above_denial": sum(f["relevant"] == "denies" for f in failures),
        "failures": failures,
    }
    none = [r for r in rows if not r["labels"]["supports"] and not r["labels"]["denies"]]
    out["no_evidence_in_cv"] = {
        "requirements": len(none),
        "top_similarity": [r["top"][0]["similarity"] if r["top"] else None for r in none],
    }
    return out


# ---------------------------------------------------------------------- similarity
def pair_rows(score_pairs: ScorePairs) -> list[dict[str, Any]]:
    data, groups = step4.read("pairs"), read("groups")
    rows: list[dict[str, Any]] = []
    default = {"negation": "explicit_denial", "numerical": "numerical_shortfall"}
    for category in step4.CATEGORIES:
        for n, case in enumerate(data[category]):
            special = [g for g, at in groups.get(category, {}).items() if n in at]
            rows.append(
                {
                    "category": category,
                    "group": special[0] if special else default.get(category, category),
                    "requirement": case[2],
                    "evidence": case[3],
                    "affirmative": case[4] if len(case) == 5 else None,
                }
            )
    got = score_pairs([r["requirement"] for r in rows], [r["evidence"] for r in rows])
    for r, s in zip(rows, got, strict=True):
        r["similarity"] = s
    both = [r for r in rows if r["affirmative"]]
    got = score_pairs([r["requirement"] for r in both], [r["affirmative"] for r in both])
    for r, s in zip(both, got, strict=True):
        r["affirmative_similarity"] = s
    return rows


def contrast_rows(score_pairs: ScorePairs) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {"kind": kind, "topic": c[0], "requirement": c[1], "positive": c[2], "negative": c[3]}
        for kind, cases in read("contrast").items()
        for c in cases
    ]
    for side in ("positive", "negative"):
        got = score_pairs([r["requirement"] for r in rows], [r[side] for r in rows])
        for r, s in zip(rows, got, strict=True):
            r[f"{side}_similarity"] = s
    return rows


def describe(values: list[float]) -> dict[str, Any]:
    bins = [0] * 12  # width 0.1, from -0.2 to 1.0
    for v in values:
        bins[min(11, max(0, math.floor((v + 0.2) * 10 + 1e-9)))] += 1
    return {
        "n": len(values),
        "min": min(values),
        "max": max(values),
        "mean": round(statistics.mean(values), 4),
        "median": round(statistics.median(values), 4),
        "stdev": round(statistics.stdev(values), 4) if len(values) > 1 else None,
        "histogram_from_-0.2_by_0.1": bins,
    }


def versus(pairs: list[tuple[float, float]], tolerance: float) -> dict[str, Any]:
    margins = [round(p - n, 6) for p, n in pairs]
    return {
        "n": len(pairs),
        "positive_higher": sum(m > tolerance for m in margins),
        "negative_higher": sum(m < -tolerance for m in margins),
        "tie": sum(abs(m) <= tolerance for m in margins),
        "mean_margin": round(statistics.mean(margins), 4),
    }


def summarize_similarity(detail: dict[str, Any], tolerance: float) -> dict[str, Any]:
    pairs, contrast = detail["pairs"], detail["contrast"]

    def of(category: str) -> list[float]:
        return [r["similarity"] for r in pairs if r["category"] == category]

    def compare(key: str, value: str) -> dict[str, Any]:
        chosen = [r for r in contrast if r[key] == value]
        return versus(
            [(r["positive_similarity"], r["negative_similarity"]) for r in chosen], tolerance
        )

    return {
        "pairs": {
            g: describe([r["similarity"] for r in pairs if r["group"] == g])
            for g in dict.fromkeys(r["group"] for r in pairs)
        },
        "support_above_other_category": {
            c: step4.wins(of("positive"), of(c)) for c in step4.CATEGORIES[1:]
        },
        "affirmative_versus_failing_94": {
            c: versus(
                [
                    (r["affirmative_similarity"], r["similarity"])
                    for r in pairs
                    if r["category"] == c
                ],
                tolerance,
            )
            for c in ("negation", "numerical")
        },
        "contrast_all": versus(
            [(r["positive_similarity"], r["negative_similarity"]) for r in contrast], tolerance
        ),
        "contrast_kinds": {
            k: compare("kind", k) for k in dict.fromkeys(r["kind"] for r in contrast)
        },
        "contrast_topics": {
            k: compare("topic", k) for k in dict.fromkeys(r["topic"] for r in contrast)
        },
    }


# ---------------------------------------------------------------------- long text
def chunk_rows(model: EmbeddingModel, limit: int) -> dict[str, Any]:
    """The 100-line CVs as one running paragraph, cut into the largest chunks allowed."""
    rows: list[dict[str, Any]] = []
    for doc in documents():
        if doc["set"] != "stress_100":
            continue
        text = " ".join(u["text"] for u in doc["passages"])
        where = {u["id"]: (u["start"], u["end"]) for u in doc["passages"]}
        chunks = segment(text, model.offsets, limit)
        matrix = cosine(
            model.encode([r["text"] for r in doc["requirements"]]),
            model.encode([c.text for c in chunks]),
        )
        for req, scores in zip(doc["requirements"], matrix, strict=True):
            wanted = [where[i] for k in ("supports", "denies") for i in req[k]]
            good = [any(c.start <= a and b <= c.end for a, b in wanted) for c in chunks]
            first = next(n for n, i in enumerate(rank(scores), start=1) if good[i])
            rows.append(
                {
                    "cv": doc["cv"],
                    "requirement": req["text"],
                    "chunk_tokens": [c.tokens for c in chunks],
                    "chunks_with_evidence": sum(good),
                    "first_right_chunk": first,
                }
            )
    return {
        "limit_without_special_tokens": limit,
        "requirements": len(rows),
        "mean_chunks": round(statistics.mean(len(r["chunk_tokens"]) for r in rows), 2),
        "right_chunk_first": round(statistics.mean(r["first_right_chunk"] == 1 for r in rows), 4),
        "right_chunk_first_by_chance": round(
            statistics.mean(r["chunks_with_evidence"] / len(r["chunk_tokens"]) for r in rows), 4
        ),
        "mrr": round(statistics.mean(1 / r["first_right_chunk"] for r in rows), 4),
        "rows": rows,
    }


# ---------------------------------------------------------------------- workers
def quality(name: str) -> dict[str, Any]:
    docs = documents()
    if name in TFIDF:
        return {
            "strategy": name,
            "settings": repr(TFIDF[name]),
            "retrieval": retrieve(tfidf(name), docs, lexical=True),
        }
    model = get_model(name)
    before = file_state(model.cache)
    # encode() refuses a passage over the model's limit, so nothing is cut silently.
    counts = [len(model.offsets(u["text"])) for d in docs for u in d["passages"]]

    def score_pairs(a: list[str], b: list[str]) -> list[float]:
        return step4.sim(model, a, b)

    return {
        "strategy": name,
        "revision": model.lock["revision"],
        "files": model.lock["files"],  # compared with the disk before loading
        "passage_tokens": describe_lengths(counts) | {"limit": model.max_tokens},
        "pairs": pair_rows(score_pairs),
        "contrast": contrast_rows(score_pairs),
        "retrieval": retrieve(embedding(model), docs, lexical=False),
        "chunks": [chunk_rows(model, n) for n in sorted({254, model.max_tokens})],
        "long_text": step4.run_long_text(model),
        "network_attempts": list(network_attempts),
        "model_files_unchanged": file_state(model.cache) == before,
    }


def machine() -> dict[str, Any]:
    """What can be observed about power, memory and load right now (Windows only)."""
    if sys.platform != "win32":
        return {}
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class Power(ctypes.Structure):
        _fields_ = [
            *((n, ctypes.c_ubyte) for n in ("mains", "flag", "percent", "saver")),
            ("life", ctypes.c_ulong),
            ("full", ctypes.c_ulong),
        ]

    class Memory(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("load", ctypes.c_ulong),
            *(
                (n, ctypes.c_ulonglong)
                for n in ("total", "free", "page", "page_free", "virt", "virt_free", "extended")
            ),
        ]

    def cpu_times() -> list[int]:
        values = [ctypes.c_ulonglong() for _ in range(3)]  # idle, kernel (with idle), user
        kernel32.GetSystemTimes(*(ctypes.byref(v) for v in values))
        return [v.value for v in values]

    power, memory = Power(), Memory()
    memory.length = ctypes.sizeof(memory)
    kernel32.GetSystemPowerStatus(ctypes.byref(power))
    kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
    earlier = cpu_times()
    time.sleep(1)
    idle, kernel, user = (b - a for a, b in zip(earlier, cpu_times(), strict=True))
    plan = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, check=False)
    return {
        "mains_power": {0: False, 1: True}.get(power.mains),
        "battery_percent": power.percent,
        "battery_saver": bool(power.saver),
        "power_plan": plan.stdout.decode(errors="replace").strip(),
        "ram_total_mb": memory.total // 2**20,
        "ram_free_mb": memory.free // 2**20,
        "cpu_busy_percent_before": round(100 * (1 - idle / (kernel + user)), 1),
    }


def performance(name: str) -> dict[str, Any]:
    state = machine()
    memory: dict[str, Any] = {"start": memory_mb()}

    def timed(fn: Callable[[], object]) -> float:
        t = time.perf_counter()
        fn()
        return (time.perf_counter() - t) * 1000

    def import_libraries() -> None:
        import sentence_transformers  # noqa: F401
        import torch  # noqa: F401

    model = get_model(name)
    model.verify()  # before the file cache is dropped, so hashing is not part of the load time
    import_ms = timed(import_libraries)
    import torch

    torch.set_num_threads(4)
    memory["imported"] = memory_mb()
    dropped = drop_file_cache((model.folder / "model.safetensors").resolve())
    before = file_state(model.cache)

    def load_into_wrapper() -> None:
        # Where the wrapper keeps its own instance, so the weights are not loaded twice.
        vars(model)["_model"] = load(model.lock, model.cache)

    load_cold_ms = timed(load_into_wrapper)
    memory["loaded"] = memory_mb()

    docs = documents()
    pool = [u["text"] for u in next(d for d in docs if d["set"] == "stress_100")["passages"]]
    wanted = list(dict.fromkeys(r["text"] for d in docs for r in d["requirements"]))
    first_ms = timed(lambda: model.encode(pool[:1]))

    def request(passages: int, requirements: int) -> dict[str, float]:
        cv = "\n".join(pool[:passages])
        stages: dict[str, float] = {}
        start = last = time.perf_counter()

        def lap(stage: str) -> None:
            nonlocal last
            now = time.perf_counter()
            stages[stage], last = (now - last) * 1000, now

        units = segment(cv, model.offsets, model.max_tokens, records=lines(cv))
        lap("preprocessing")
        evidence = model.encode([u.text for u in units])  # once, for all requirements
        lap("embed_evidence")
        queries = model.encode(wanted[:requirements])
        lap("embed_requirements")
        matrix = cosine(queries, evidence)
        lap("similarity")
        tops = [rank(row)[: max(KS)] for row in matrix]
        lap("top_k")
        assert (len(units), len(tops)) == (passages, requirements)
        return stages | {"total": (last - start) * 1000}

    first_request = request(*WORKLOADS["small"])
    memory["first_request"] = memory_mb()
    warm = [timed(lambda: model.encode(pool[:1])) for _ in range(20)]

    def batch(count: int, size: int) -> dict[str, Any]:
        chosen = pool[:count]
        model.encode(chosen, size)  # warm-up, not counted
        runs = [timed(lambda: model.encode(chosen, size)) for _ in range(7)]
        middle = statistics.median(runs)
        now = memory_mb() or {}
        return {
            "sentences": count,
            "batch_size": size,
            "median_ms": middle,
            "max_ms": max(runs),
            "ms_per_sentence": middle / count,
            "sentences_per_second": 1000 * count / middle,
            "memory_mb": now.get("working_set", 0.0),
            "peak_mb": now.get("peak", 0.0),
        }

    batches = [batch(n, size) for n in (1, 10, 25, 50, 100) for size in (4, 8, 16, 32)]
    latency = {}
    for workload, shape in WORKLOADS.items():
        runs = [request(*shape) for _ in range(7)]
        latency[workload] = {k: statistics.median(r[k] for r in runs) for k in runs[0]} | {
            "max_total": max(r["total"] for r in runs)
        }
    memory["end"] = memory_mb()  # before the second load, which would double the weights
    load_warm_ms = timed(lambda: load(model.lock, model.cache))
    return {
        "model": name,
        "revision": model.lock["revision"],
        "machine": state,
        "file_cache_dropped": dropped,
        "threads": torch.get_num_threads(),
        "token_lengths": describe_lengths([len(model.offsets(t)) for t in pool]),
        "weights_bytes": model.lock["files"]["model.safetensors"]["size"],
        "disk_bytes": sum(f["size"] for f in model.lock["files"].values()),
        "import_ms": import_ms,
        "load_cold_ms": load_cold_ms,
        "load_warm_ms": load_warm_ms,
        "first_inference_ms": first_ms,
        "warm_inference_ms": {"median": statistics.median(warm), "max": max(warm)},
        "cold_start_small_request_ms": import_ms + load_cold_ms + first_ms + first_request["total"],
        "batches": batches,
        "latency_ms": latency,
        "memory_mb": memory,
        "network_attempts": list(network_attempts),
        "model_files_unchanged": file_state(model.cache) == before,
    }


def describe_lengths(values: list[int]) -> dict[str, float]:
    return {
        "min": min(values),
        "median": statistics.median(values),
        "p95": round(float(np.percentile(values, 95)), 1),
        "max": max(values),
    }


def middle(values: list[Any]) -> Any:
    """Median over several runs, key by key for nested results."""
    if isinstance(values[0], dict):
        return {k: middle([v[k] for v in values]) for k in values[0]}
    return round(statistics.median(values), 2)


def merge_speed(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Median over the alternated processes of one model, and the range where it matters."""

    def span(values: list[float]) -> list[float]:
        return [round(min(values), 1), round(max(values), 1)]

    keys = (
        "import_ms", "load_cold_ms", "load_warm_ms", "first_inference_ms", "warm_inference_ms",
        "cold_start_small_request_ms", "latency_ms", "memory_mb",
    )  # fmt: skip
    sizes = range(len(runs[0]["batches"]))
    return {k: middle([r[k] for r in runs]) for k in keys} | {
        "load_cold_range_ms": span([r["load_cold_ms"] for r in runs]),
        "warm_inference_range_ms": span([r["warm_inference_ms"]["median"] for r in runs]),
        "medium_request_range_ms": span([r["latency_ms"]["medium"]["total"] for r in runs]),
        "peak_mb": max(r["memory_mb"]["end"]["peak"] for r in runs),
        "disk_bytes": runs[0]["disk_bytes"],
        "weights_bytes": runs[0]["weights_bytes"],
        "token_lengths": runs[0]["token_lengths"],
        "batches": [middle([r["batches"][i] for r in runs]) for i in sizes],
    }


# ---------------------------------------------------------------------- decision
def bootstrap(gains: list[float], seed: int, samples: int) -> list[float]:
    """95% interval of the mean of paired differences, resampling requirements."""
    values = np.array(gains)
    picks = np.random.default_rng(seed).integers(0, len(values), (samples, len(values)))
    low, high = np.percentile(values[picks].mean(axis=1), [2.5, 97.5])
    return [round(float(low), 4), round(float(high), 4)]


def decide(
    rows: dict[str, list[dict[str, Any]]], speed: dict[str, Any], rule: dict[str, Any]
) -> dict[str, Any]:
    """Apply criteria.yaml, which was written before any of these results existed."""
    sets = rule["decision_sets"]

    def value(model: str, spec: dict[str, str]) -> float:
        kinds = RELEVANT[spec["relevant"]]
        per_set = [
            [
                m[spec["metric"]]
                for r in rows[model]
                if r["set"] == s and (m := query_metrics(r, kinds))
            ]
            for s in sets
        ]
        return statistics.mean(statistics.mean(v) for v in per_set)

    metrics = []
    for spec in rule["quality_metrics"]:
        a, b = value(MINILM, spec), value(MPNET, spec)
        metrics.append(
            {**spec, "minilm": round(a, 4), "mpnet": round(b, 4), "gain": round(b - a, 4)}
        )
    name = rule["interval_metric"]
    gains = [
        y[name] - x[name]
        for a, b in zip(rows[MINILM], rows[MPNET], strict=True)
        if a["set"] in sets
        and (x := query_metrics(a, ("supports",)))
        and (y := query_metrics(b, ("supports",)))
    ]
    interval = bootstrap(gains, **rule["bootstrap"])
    failures = {
        m: sum(
            (f := ranking_failure(r)) is not None and f["relevant"] == "supports"
            for r in rows[m]
            if r["set"] in sets
        )
        for m in (MINILM, MPNET)
    }
    checks = {
        "enough_metrics_gain": sum(m["gain"] >= rule["min_gain"] for m in metrics)
        >= rule["min_metrics_with_gain"],
        "no_metric_loses": all(m["gain"] >= -rule["max_loss"] for m in metrics),
        "interval_excludes_zero": interval[0] > 0,
        "no_more_hard_negative_failures": failures[MPNET] - failures[MINILM]
        <= rule["max_extra_hard_negative_failures"],
        "medium_request_fast_enough": speed[MPNET]["latency_ms"]["medium"]["total"]
        <= rule["max_medium_request_ms"],
        "memory_acceptable": speed[MPNET]["peak_mb"] <= rule["max_peak_memory_mb"],
    }
    return {
        "metrics": metrics,
        "ndcg_gain_95_interval": interval,
        "requirements_compared": len(gains),
        "hard_negative_failures": failures,
        "checks": checks,
        "selected": MPNET if all(checks.values()) else MINILM,
        "provisional": True,
    }


def summarize_all(detail: dict[str, Any], runs: list[dict[str, Any]]) -> dict[str, Any]:
    rule, models = read("criteria"), (MINILM, MPNET)
    speed = {m: merge_speed([r for r in runs if r["model"] == m]) for m in models}
    return {
        "human_reviewed": False,
        "selection": decide({m: detail[m]["retrieval"] for m in models}, speed, rule),
        "retrieval": {
            s: {
                name: summarize([r for r in d["retrieval"] if r["set"] == s])
                for name, d in detail.items()
            }
            for s in dict.fromkeys(r["set"] for r in detail[MINILM]["retrieval"])
        },
        "similarity": {m: summarize_similarity(detail[m], rule["tie_tolerance"]) for m in models},
        "chunks": {
            m: [{k: v for k, v in c.items() if k != "rows"} for c in detail[m]["chunks"]]
            for m in models
        },
        "speed": speed,
    }


# ---------------------------------------------------------------------- output
def tables(summary: dict[str, Any], detail: dict[str, Any]) -> str:
    table = step4.table
    out = [
        "# Model comparison: generated tables",
        "Synthetic cases, not human-reviewed. Similarity is raw cosine, not a match score.",
    ]
    names = [
        *(f"recall@{k}" for k in KS), "mrr", "ndcg@5", "ndcg@10",
        *(f"precision@{k}" for k in (1, 3, 5)), "hit@5",
    ]  # fmt: skip
    for dataset, found in summary["retrieval"].items():
        for relevant in (*RELEVANT, "denies"):
            n = found[MINILM][relevant]["eligible"]
            rows = [[s, *(float(m[relevant][k]) for k in names)] for s, m in found.items()]
            out.append(f"## {dataset}: {relevant} ({n} requirements)")
            out.append(table("Strategy | " + " | ".join(names), rows))
        rows = []
        for strategy, m in found.items():
            h = m["hard_negatives"]
            rows.append(
                [
                    strategy,
                    *(float(h[f"in_top_{k}"]) for k in KS),
                    f"{h['above_support']} of {h['compared_with_support']}",
                    f"{h['above_denial']} of {h['compared_with_denial_only']}",
                ]
            )
        out.append(f"## {dataset}: hard negatives")
        out.append(
            table("Strategy | top 1 | top 3 | top 5 | top 10 | above support | above denial", rows)
        )
    a, b = detail[MINILM], detail[MPNET]
    rows = [
        [x["group"], x["requirement"], x["evidence"], x["similarity"], y["similarity"]]
        for x, y in zip(a["pairs"], b["pairs"], strict=True)
    ]
    out.append("## All similarity pairs")
    out.append(table("Group | Requirement | Evidence | MiniLM | MPNet", rows))

    def both(r: dict[str, Any]) -> str:
        return f"{r['positive_similarity']:.3f} / {r['negative_similarity']:.3f}"

    rows = [
        [x["topic"], x["requirement"], x["positive"], x["negative"], both(x), both(y)]
        for x, y in zip(a["contrast"], b["contrast"], strict=True)
    ]
    out.append("## All contrast pairs (satisfying / misleading)")
    out.append(table("Topic | Requirement | Satisfying | Misleading | MiniLM | MPNet", rows))
    return "\n\n".join(out) + "\n"


def environment(command: str, datasets: Sequence[Path] = (DATA, step4.DATA)) -> dict[str, Any]:
    packages = (
        "torch", "transformers", "sentence-transformers", "tokenizers", "scikit-learn", "numpy",
    )  # fmt: skip
    return {
        "command": command,
        "python": platform.python_version(),
        "windows": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "threads": 4,
        "device": "cpu",
        "packages": {p: metadata.version(p) for p in packages},
        "dataset_sha256": {
            f"{folder.name}/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in datasets
            for p in sorted(folder.glob("*.yaml"))
        },
    }


def spawn(action: str, name: str, module: str = "evaluation.semantic.compare") -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, "-m", module, "--worker", action, name],
        cwd=PROJECT_ROOT,
        check=True,
        stdout=subprocess.PIPE,
        encoding="utf-8",
        env=os.environ | {"PYTHONIOENCODING": "utf-8", "OMP_NUM_THREADS": "4"},
    )
    result: dict[str, Any] = json.loads(done.stdout.splitlines()[-1])
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", help="name of the new result folder")
    parser.add_argument("--rounds", type=int, default=4, help="timed processes per model")
    parser.add_argument("--worker", nargs=2, metavar=("ACTION", "NAME"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        block_network()
        action, name = args.worker
        print(json.dumps(quality(name) if action == "quality" else performance(name)))
        return 0
    if not args.out:
        parser.error("--out is required")
    folder = OUT / args.out
    if folder.exists():
        sys.exit(f"{folder} exists; results are never overwritten")
    for name in (MINILM, MPNET):
        EmbeddingModel(name).verify()  # a missing model fails here, before any work

    def save(name: str, content: object) -> None:
        text = json.dumps(content, indent=1, ensure_ascii=False) + "\n"
        (folder / f"{name}.json").write_text(text, encoding="utf-8")

    detail = {}
    for name in (*TFIDF, MINILM, MPNET):
        print(f"quality: {name}", flush=True)
        detail[name] = spawn("quality", name)
    folder.mkdir(parents=True)
    save("quality", detail)  # each part as soon as it exists: a later failure loses nothing
    runs = []
    for n in range(args.rounds):
        for name in (MINILM, MPNET) if n % 2 == 0 else (MPNET, MINILM):
            print(f"performance, round {n + 1}: {name}", flush=True)
            runs.append({"round": n + 1} | spawn("performance", name))
    save("performance", runs)
    command = f"python -m evaluation.semantic.compare --out {args.out} --rounds {args.rounds}"
    summary = {"environment": environment(command)} | summarize_all(detail, runs)
    save("summary", summary)
    (folder / "tables.md").write_text(tables(summary, detail), encoding="utf-8")
    print(f"written to {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
