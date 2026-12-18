"""Does a Cross-Encoder improve the evidence order of MiniLM? (Phase 5.0 step 8)

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.compare_rerank --out NAME

Same CVs, passages, labels and metrics as step 7 (``compare.py``). TF-IDF and MPNet rankings are
read from the stored step 7 run. Writes evaluation/benchmarks/reranking_v1/NAME; an existing
folder is never overwritten. Each worker runs in its own process, offline. Nothing here decides
whether a requirement is met, and the application does not use this module.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict
from functools import partial
from typing import Any

import numpy as np
import yaml
from evaluation.semantic import compare as step7
from evaluation.semantic import run as step4
from evaluation.semantic.compare import MINILM, MPNET, RELEVANT, query_metrics, ranking_failure
from evaluation.semantic.model import CrossEncoderModel, EmbeddingModel, PairModel
from evaluation.semantic.rerank import (
    Candidate,
    Limits,
    Passage,
    Requirement,
    Reranker,
    Result,
    cv_passages,
)
from scripts.embedding_model import (
    block_network,
    drop_file_cache,
    file_state,
    load_cross_encoder,
    memory_mb,
    network_attempts,
)

from ats_engine.core.config import PROJECT_ROOT
from ats_engine.semantic.models import load
from ats_engine.semantic.segments import segment

DATA = PROJECT_ROOT / "evaluation" / "datasets" / "reranking_v1"
OUT = PROJECT_ROOT / "evaluation" / "benchmarks" / "reranking_v1"
STEP7 = step7.OUT / "run1" / "quality.json"
TOP_K = (5, 10, 20)
PAIR_COUNTS = (10, 20, 50, 100, 250, 500, 1000)
BATCH_SIZES = (4, 8, 16, 32)
MODULE = "evaluation.semantic.compare_rerank"
Row = dict[str, Any]


def read(name: str) -> Any:
    return yaml.safe_load((DATA / f"{name}.yaml").read_text(encoding="utf-8"))


def strategy(k: int) -> str:
    return f"MiniLM top {k} + Cross-Encoder"


# ---------------------------------------------------------------------- retrieval
def inputs(doc: Row) -> tuple[list[Requirement], list[Passage]]:
    passages = [Passage(**u) for u in doc["passages"]]
    if doc["set"] == "retrieval_v1":  # real CV layout: add section and work record
        cv = next(d["cv"] for d in step4.read("retrieval") if d["id"] == doc["cv"])
        profile = step4.Rules().service.extraction.extract_cv_text(cv, step4.REF).profile
        located = cv_passages(cv, doc["cv"], profile)
        assert [(p.id, p.text) for p in located] == [(p.id, p.text) for p in passages]
        passages = located
    return [
        Requirement(f"{doc['cv']}:R{n:02}", r["text"]) for n, r in enumerate(doc["requirements"], 1)
    ], passages


def to_row(doc: Row, req: Row, ranked: Sequence[Candidate]) -> Row:
    """The row format of step 7, so that the same metrics apply. Passages outside the candidate
    pool are not retrieved."""
    position = {c.passage.id: c.rank for c in ranked}
    label = {i: k for k in step7.KINDS for i in req[k]}
    return {
        "set": doc["set"],
        "cv": doc["cv"],
        "requirement": req["text"],
        "requirement_id": ranked[0].requirement.id,
        "passages": len(doc["passages"]),
        "labels": {k: req[k] for k in step7.KINDS},
        "ranks": {
            k: sorted(position[i] for i in req[k] if i in position) for k in step7.KINDS
        },
        "top": [
            asdict(c.passage)
            | {
                "rank": c.rank,
                "retrieval_rank": c.retrieval_rank,
                "similarity": round(c.similarity, 4),
                "logit": None if c.logit is None else round(c.logit, 4),
                "sigmoid": None if c.relevance is None else round(c.relevance, 6),
                "label": label.get(c.passage.id, "unrelated"),
            }
            for c in ranked
        ],
    }  # fmt: skip


def movements(rows: list[Row], kinds: Sequence[str]) -> dict[str, Any]:
    """What happened to every relevant passage between retrieval and the final order."""
    out = dict.fromkeys(
        ("relevant", "in_pool", "omitted", "promoted", "demoted", "unchanged",
         "into_top_5", "out_of_top_5"), 0,
    )  # fmt: skip
    for row in rows:
        found = {t["id"]: t for t in row["top"]}
        for i in (i for k in kinds for i in row["labels"][k]):
            out["relevant"] += 1
            if i not in found:
                out["omitted"] += 1
                continue
            before, after = found[i]["retrieval_rank"], found[i]["rank"]
            out["in_pool"] += 1
            out["promoted"] += after < before
            out["demoted"] += after > before
            out["unchanged"] += after == before
            out["into_top_5"] += after <= 5 < before
            out["out_of_top_5"] += before <= 5 < after
    return out


def pool_recall(rows: list[Row], kinds: Sequence[str]) -> float:
    """The most that any order of the candidates can reach."""
    shares = [
        sum(len(r["ranks"][k]) for k in kinds) / total
        for r in rows
        if (total := sum(len(r["labels"][k]) for k in kinds))
    ]
    return round(statistics.mean(shares), 4)


def conditional(doc: Row, requirements: list[Requirement], base: Result, rule: Row,
                gap: float) -> dict[str, set[str]]:  # fmt: skip
    """Requirement ids to rerank per policy. The deterministic engine is only read."""
    cv = next(
        (d["cv"] for d in step4.read("retrieval") if d["id"] == doc["cv"]),
        "\n".join(u["text"] for u in doc["passages"]),
    )
    rules = step4.Rules()
    open_ones = {
        r.id
        for r in requirements
        if not set(rules.status(cv, r.text).split(" + ")) <= set(rule["resolved_statuses"])
    }
    return {
        "every requirement": {r.id for r in requirements},
        "unresolved only": open_ones,
        "ambiguous only": {
            pool[0].requirement.id
            for pool in base.candidates
            if pool[0].similarity - pool[1].similarity < gap
        },
    }


def quality() -> dict[str, Any]:
    embedder, scorer = EmbeddingModel(MINILM), CrossEncoderModel()
    before = file_state(embedder.cache)
    rule = read("criteria")
    docs = step7.documents()
    out: dict[str, Any] = {
        "models": {
            m.lock["model_id"]: {"revision": m.lock["revision"], "files": m.lock["files"]}
            for m in (embedder, scorer)
        }
    }

    def pipeline(k: int) -> Reranker:
        return Reranker(embedder, scorer, Limits(candidates=k, seconds=600))

    prepared = [(d, *inputs(d)) for d in docs]
    retrieval: dict[str, list[Row]] = {}
    for k in TOP_K:
        rows = []
        for doc, reqs, passages in prepared:
            got = pipeline(k).run(reqs, passages)
            assert not got.skipped
            rows += [
                to_row(doc, r, c) for r, c in zip(doc["requirements"], got.candidates, strict=True)
            ]
        retrieval[strategy(k)] = rows
    out["retrieval"] = retrieval

    # The first stage alone, whole CV, compared below with the stored step 7 ranks.
    out["minilm"] = step7.retrieve(step7.embedding(embedder), docs, lexical=False)

    # Diagnostic: the stored MPNet top 10, reordered.
    stored = json.loads(STEP7.read_text(encoding="utf-8"))[MPNET]["retrieval"]
    rows = []
    for (doc, n), old in zip(
        ((d, n) for d in docs for n in range(len(d["requirements"]))), stored, strict=True
    ):
        req = Requirement(f"{doc['cv']}:R{n + 1:02}", old["requirement"])
        pool = [
            Candidate(req, Passage(t["id"], t["text"], t["start"], t["end"]), t["similarity"],
                      t["rank"], t["rank"])
            for t in old["top"]
        ]  # fmt: skip
        (ranked,), _, _ = pipeline(10).rerank([pool], {}, time.perf_counter() + 600)
        rows.append(to_row(doc, doc["requirements"][n], ranked))
    retrieval["MPNet top 10 + Cross-Encoder"] = rows

    out["conditional"] = conditional_rows(prepared, pipeline(rule["conditional_top_k"]), rule)

    def score_pairs(a: list[str], b: list[str]) -> list[float]:
        return [round(float(x), 4) for x in scorer.score(list(zip(a, b, strict=True)))]

    out["pairs"] = step7.pair_rows(score_pairs)
    out["contrast"] = step7.contrast_rows(score_pairs)
    out["smoke"] = smoke(scorer)
    out["long_text"] = long_text(scorer)
    return out | {
        "network_attempts": list(network_attempts),
        "model_files_unchanged": file_state(embedder.cache) == before,
    }


def conditional_rows(prepared: list[Any], reranker: Reranker, rule: Row) -> dict[str, Any]:
    chosen = [p for p in prepared if p[0]["set"] in rule["decision_sets"]]
    plain = [reranker.run(reqs, passages, only=()) for _, reqs, passages in chosen]
    gaps = [
        pool[0].similarity - pool[1].similarity
        for (doc, _, _), got in zip(chosen, plain, strict=True)
        if doc["set"] == "retrieval_v1"
        for pool in got.candidates
    ]
    gap = statistics.median(gaps)
    result: dict[str, Any] = {"ambiguity_gap": round(gap, 4), "policies": {}}
    for (doc, reqs, passages), base in zip(chosen, plain, strict=True):
        for name, only in conditional(doc, reqs, base, rule, gap).items():
            runs = [reranker.run(reqs, passages, only=only) for _ in range(5)]
            entry = result["policies"].setdefault(
                name, {"requirements": 0, "reranked": 0, "pairs": 0, "ms": 0.0, "rows": []}
            )
            entry["requirements"] += len(reqs)
            entry["reranked"] += len(only)
            entry["pairs"] += runs[0].pairs_scored
            entry["ms"] += statistics.median(r.milliseconds["cross_encoder"] for r in runs)
            entry["rows"] += [
                to_row(doc, r, c)
                for r, c in zip(doc["requirements"], runs[0].candidates, strict=True)
            ]
    return result


def smoke(scorer: CrossEncoderModel) -> dict[str, Any]:
    cases = read("smoke")
    pairs = [(a, b) for a, b in cases.values()]
    first = scorer.score(pairs)
    again, single = scorer.score(pairs), scorer.score(pairs, batch_size=1)
    return {
        "rows": [
            {"kind": k, "requirement": a, "evidence": b, "logit": round(float(x), 4),
             "sigmoid": round(1 / (1 + float(np.exp(-x))), 6)}
            for (k, (a, b)), x in zip(cases.items(), first, strict=True)
        ],
        "max_difference_repeated": float(np.abs(first - again).max()),
        "max_difference_batch_1": float(np.abs(first - single).max()),
    }  # fmt: skip


def long_text(scorer: CrossEncoderModel) -> dict[str, Any]:
    """Evidence hidden at the end of a text over the limit: cut by the library, or in segments."""
    data, rows = step4.read("long_text"), []
    filler: list[str] = data["filler"]

    def offsets(text: str) -> list[tuple[int, int]]:
        enc = scorer._model.tokenizer(
            text, add_special_tokens=False, return_offsets_mapping=True, verbose=False
        )
        return [(int(a), int(b)) for a, b in enc["offset_mapping"]]

    for case in data["needles"]:
        query, needle = case["requirement"], case["needle"]
        text = " ".join([*filler, *filler, needle])
        whole = (query, text)
        tokens = scorer.pair_tokens([whole])[0]
        try:
            scorer.score([whole])
            refused = False
        except ValueError:
            refused = True
        parts = segment(text, offsets, scorer.max_tokens - len(offsets(query)) - 3)
        scores = scorer.score([(query, p.text) for p in parts]).tolist()
        short = " ".join([*filler, needle])
        rows.append(
            {
                "requirement": query,
                "relation": case["relation"],
                "pair_tokens": tokens,
                "refused": refused,
                "cut_logit": round(float(scorer.score_unchecked([whole])[0]), 4),
                "filler_only_logit": round(
                    float(scorer.score_unchecked([(query, " ".join([*filler, *filler]))])[0]), 4
                ),
                "segments": len(parts),
                "best_segment_has_needle": needle in parts[scores.index(max(scores))].text,
                "best_segment_logit": round(max(scores), 4),
                "half_length_tokens": scorer.pair_tokens([(query, short)])[0],
                "half_length_logit": round(float(scorer.score([(query, short)])[0]), 4),
                "needle_alone_logit": round(float(scorer.score([(query, needle)])[0]), 4),
            }
        )
    # A requirement that leaves no room for evidence.
    huge = "stock " * 600
    return {
        "rows": rows,
        "long_requirement_tokens": scorer.pair_tokens([(huge, "Baked bread.")])[0],
    }


# ---------------------------------------------------------------------- performance
def timed(fn: Callable[[], object]) -> float:
    t = time.perf_counter()
    fn()
    return (time.perf_counter() - t) * 1000


def import_libraries() -> None:
    import sentence_transformers  # noqa: F401
    import torch

    torch.set_num_threads(4)


def all_pairs() -> list[tuple[str, str]]:
    docs = [d for d in step7.documents() if d["set"] == "stress_100"]
    return [(r["text"], u["text"]) for d in docs for r in d["requirements"] for u in d["passages"]]


def performance_alone(
    scorer: PairModel | None = None,
    pairs: list[tuple[str, str]] | None = None,
    counts: Sequence[int] = PAIR_COUNTS,
    repeats: int = 5,
) -> dict[str, Any]:
    """The Cross-Encoder without MiniLM: loading, single pairs, batches."""
    state = step7.machine()
    memory: dict[str, Any] = {"start": memory_mb()}
    scorer = scorer or CrossEncoderModel()
    scorer.verify()  # before the file cache is dropped
    out: dict[str, Any] = {"import_ms": timed(import_libraries)}
    memory["imported"] = memory_mb()
    dropped = drop_file_cache((scorer.folder / "model.safetensors").resolve())

    def cold() -> None:
        vars(scorer)["_model"] = load_cross_encoder(scorer.lock, scorer.cache)

    out["load_cold_ms"] = timed(cold)
    memory["loaded"] = memory_mb()
    pairs = pairs or all_pairs()
    tokens = scorer.pair_tokens(pairs)
    out["first_inference_ms"] = timed(lambda: scorer.score_unchecked(pairs[:1]))
    warm = [timed(lambda: scorer.score_unchecked(pairs[:1])) for _ in range(20)]
    out["warm_inference_ms"] = {"median": statistics.median(warm), "max": max(warm)}
    batches = []
    for count in counts:
        for size in BATCH_SIZES:
            chosen = pairs[:count]
            scorer.score_unchecked(chosen[: 2 * size], size)  # warm-up, not counted
            runs = [timed(partial(scorer.score_unchecked, chosen, size)) for _ in range(repeats)]
            middle, now = statistics.median(runs), memory_mb() or {}
            batches.append(
                {
                    "pairs": count,
                    "batch_size": size,
                    "median_ms": middle,
                    "max_ms": max(runs),
                    "ms_per_pair": middle / count,
                    "pairs_per_second": 1000 * count / middle,
                    "peak_mb": now.get("peak", 0.0),
                }
            )
    memory["end"] = memory_mb()
    out["load_warm_ms"] = timed(lambda: load_cross_encoder(scorer.lock, scorer.cache))
    return out | {
        "machine": state,
        "file_cache_dropped": dropped,
        "pair_tokens": step7.describe_lengths(tokens),
        "batches": batches,
        "memory_mb": memory,
        "network_attempts": list(network_attempts),
    }


def performance_together() -> dict[str, Any]:
    """Both models in one process: the whole pipeline on three CV sizes."""
    state = step7.machine()
    memory: dict[str, Any] = {"start": memory_mb()}
    embedder, scorer = EmbeddingModel(MINILM), CrossEncoderModel()
    embedder.verify()
    scorer.verify()
    out: dict[str, Any] = {"import_ms": timed(import_libraries)}
    memory["imported"] = memory_mb()
    for model in (embedder, scorer):
        drop_file_cache((model.folder / "model.safetensors").resolve())

    def load_embedder() -> None:
        vars(embedder)["_model"] = load(embedder.lock, embedder.cache)

    def load_scorer() -> None:
        vars(scorer)["_model"] = load_cross_encoder(scorer.lock, scorer.cache)

    docs = step7.documents()
    pool = [Passage(**u) for u in next(d for d in docs if d["set"] == "stress_100")["passages"]]
    texts = list(dict.fromkeys(r["text"] for d in docs for r in d["requirements"]))
    wanted = [Requirement(f"R{n:02}", t) for n, t in enumerate(texts, start=1)]

    def request(workload: str, k: int) -> dict[str, float]:
        passages, requirements = step7.WORKLOADS[workload]
        limits = Limits(candidates=k or 10, seconds=600)
        got = Reranker(embedder, scorer, limits).run(
            wanted[:requirements], pool[:passages], only=None if k else ()
        )
        assert bool(got.skipped) == (k == 0)
        return got.milliseconds | {"pairs": got.pairs_scored}

    out["load_minilm_ms"] = timed(load_embedder)
    memory["minilm_loaded"] = memory_mb()
    request("small", 0)
    memory["minilm_used"] = memory_mb()
    out["load_cross_encoder_ms"] = timed(load_scorer)
    memory["both_loaded"] = memory_mb()
    first = request("small", 10)
    out["first_small_request_ms"] = first["total"]
    out["cold_start_ms"] = sum(
        out[k] for k in ("import_ms", "load_minilm_ms", "load_cross_encoder_ms")
    ) + first["total"]  # fmt: skip
    latency: dict[str, Any] = {}
    for workload in step7.WORKLOADS:
        for k in (0, *TOP_K):
            runs = [request(workload, k) for _ in range(5)]
            latency.setdefault(workload, {})[str(k)] = {
                name: statistics.median(r[name] for r in runs) for name in runs[0]
            } | {"max_total": max(r["total"] for r in runs)}
            memory[f"after_{workload}_{k}"] = memory_mb()
    memory["end"] = memory_mb()
    return out | {
        "machine": state,
        "latency": latency,
        "memory_mb": memory,
        "network_attempts": list(network_attempts),
    }


# ---------------------------------------------------------------------- summary
def grouped_interval(gains: list[tuple[str, float]], seed: int, samples: int) -> list[float]:
    """95% interval of the mean gain, resampling whole CVs, because the requirements of one CV
    share its text."""
    groups = [[g for c, g in gains if c == cv] for cv in dict.fromkeys(c for c, _ in gains)]
    sums = np.array([sum(g) for g in groups])
    sizes = np.array([len(g) for g in groups])
    picks = np.random.default_rng(seed).integers(0, len(groups), (samples, len(groups)))
    means = sums[picks].sum(axis=1) / sizes[picks].sum(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return [round(float(low), 4), round(float(high), 4)]


def set_mean(rows: list[Row], sets: list[str], kinds: Sequence[str], metric: str) -> float:
    return statistics.mean(
        statistics.mean(m[metric] for r in rows if r["set"] == s and (m := query_metrics(r, kinds)))
        for s in sets
    )


def failures(rows: list[Row], sets: list[str]) -> int:
    return sum(
        (f := ranking_failure(r)) is not None and f["relevant"] == "supports"
        for r in rows
        if r["set"] in sets
    )


def assess(base: list[Row], rows: list[Row], rule: Row, ms: float, peak: float) -> dict[str, Any]:
    """One reranked strategy against MiniLM alone, by criteria.yaml."""
    sets = rule["decision_sets"]
    metrics = []
    for spec in rule["quality_metrics"]:
        kinds = RELEVANT[spec["relevant"]]
        a, b = (set_mean(x, sets, kinds, spec["metric"]) for x in (base, rows))
        metrics.append({**spec, "before": round(a, 4), "after": round(b, 4),
                        "gain": round(b - a, 4)})  # fmt: skip
    gains: dict[str, list[tuple[str, float]]] = {}
    for a_row, b_row in zip(base, rows, strict=True):
        assert (a_row["cv"], a_row["requirement"]) == (b_row["cv"], b_row["requirement"])
        x, y = (query_metrics(r, ("supports",)) for r in (a_row, b_row))
        if a_row["set"] in sets and x and y:
            for spec in rule["quality_metrics"]:
                name = spec["metric"]
                gains.setdefault(name, []).append((a_row["cv"], y[name] - x[name]))
    intervals = {k: grouped_interval(v, **rule["bootstrap"]) for k, v in gains.items()}
    denials = [set_mean(x, sets, ("denies",), "recall@5") for x in (base, rows)]
    wrong = [failures(x, sets) for x in (base, rows)]
    checks = {
        "enough_metrics_gain": sum(m["gain"] >= rule["min_gain"] for m in metrics)
        >= rule["min_metrics_with_gain"],
        "no_metric_loses": all(m["gain"] >= -rule["max_loss"] for m in metrics),
        "interval_excludes_zero": intervals[rule["interval_metric"]][0] > 0,
        "denials_stay_visible": denials[0] - denials[1] <= rule["max_denial_recall_loss"],
        "no_more_hard_negative_failures": wrong[1] - wrong[0]
        <= rule["max_extra_hard_negative_failures"],
        "medium_request_fast_enough": ms <= rule["max_medium_request_ms"],
        "memory_acceptable": peak <= rule["max_peak_memory_mb"],
    }
    return {
        "metrics": metrics,
        "intervals_by_cv": intervals,
        "denial_recall@5": [round(x, 4) for x in denials],
        "hard_negative_failures": wrong,
        "medium_request_ms": ms,
        "peak_mb": peak,
        "checks": checks,
        "passes": all(checks.values()),
    }


def decide(results: dict[int, dict[str, Any]], rule: Row) -> int | None:
    """The smallest passing top k that is close to the best one, or None for MiniLM alone."""
    ndcg = {
        k: next(m["after"] for m in r["metrics"] if m["metric"] == "ndcg@5")
        for k, r in results.items()
        if r["passes"]
    }
    good = [k for k, v in ndcg.items() if v >= max(ndcg.values()) - rule["ndcg_slack"]]
    return min(good, default=None)


def versus_kinds(detail: Row, tolerance: float) -> dict[str, Any]:
    def sides(rows: list[Row]) -> list[tuple[float, float]]:
        return [(r["positive_similarity"], r["negative_similarity"]) for r in rows]

    contrast, old = detail["contrast"], [r for r in detail["pairs"] if r["affirmative"]]
    return {
        "all": step7.versus(sides(contrast), tolerance),
        **{
            key: {
                v: step7.versus(sides([r for r in contrast if r[key] == v]), tolerance)
                for v in dict.fromkeys(r[key] for r in contrast)
            }
            for key in ("kind", "topic")
        },
        "affirmative_versus_failing_94": {
            g: step7.versus(
                [(r["affirmative_similarity"], r["similarity"]) for r in old if r["group"] == g],
                tolerance,
            )
            for g in dict.fromkeys(r["group"] for r in old)
        },
        "pairs_94": {
            g: step7.describe([r["similarity"] for r in detail["pairs"] if r["group"] == g])
            | {"histogram_from_-0.2_by_0.1": None}  # made for cosine, not for logits
            for g in dict.fromkeys(r["group"] for r in detail["pairs"])
        },
    }


def summarize_all(detail: Row, runs: dict[str, list[Row]]) -> dict[str, Any]:
    rule = read("criteria")
    stored = json.loads(STEP7.read_text(encoding="utf-8"))
    base = stored[MINILM]["retrieval"]
    fresh = [(r["requirement"], r["ranks"]) for r in detail["minilm"]]
    assert fresh == [(r["requirement"], r["ranks"]) for r in base], "MiniLM differs from step 7"
    ranked: dict[str, list[Row]] = {
        "TF-IDF words": stored["tfidf-word"]["retrieval"],
        "TF-IDF characters": stored["tfidf-char-3-5"]["retrieval"],
        "MiniLM": base,
        **detail["retrieval"],
        "MPNet": stored[MPNET]["retrieval"],
    }
    speed = {k: step7.middle([{x: y for x, y in r.items() if x != "machine" and x in (
        "import_ms", "load_cold_ms", "load_warm_ms", "first_inference_ms", "warm_inference_ms",
        "load_minilm_ms", "load_cross_encoder_ms", "first_small_request_ms", "cold_start_ms",
        "latency", "memory_mb")} for r in v]) for k, v in runs.items()}  # fmt: skip
    speed["alone"]["batches"] = [
        step7.middle([r["batches"][i] for r in runs["alone"]])
        for i in range(len(runs["alone"][0]["batches"]))
    ]
    speed["alone"]["pair_tokens"] = runs["alone"][0]["pair_tokens"]
    peak = max(r["memory_mb"]["end"]["peak"] for r in runs["together"])
    results = {
        k: assess(base, ranked[strategy(k)], rule,
                  speed["together"]["latency"]["medium"][str(k)]["total"], peak)
        for k in TOP_K
    }  # fmt: skip
    sets = list(dict.fromkeys(r["set"] for r in base))

    def of(rows: list[Row], s: str) -> list[Row]:
        return [r for r in rows if r["set"] == s]

    policies = {
        name: {k: v for k, v in p.items() if k != "rows"}
        | {
            "supports": {m: round(set_mean(p["rows"], rule["decision_sets"], ("supports",), m), 4)
                         for m in ("mrr", "ndcg@5", "recall@5")},
            "supports_or_denies": {
                m: round(set_mean(p["rows"], rule["decision_sets"], ("supports", "denies"), m), 4)
                for m in ("mrr", "ndcg@5", "recall@5")},
            "hard_negative_failures": failures(p["rows"], rule["decision_sets"]),
        }
        for name, p in detail["conditional"]["policies"].items()
    }  # fmt: skip
    chosen = decide(results, rule)
    return {
        "human_reviewed": False,
        "selection": {
            "top_k": results,
            "selected": f"rerank top {chosen}" if chosen else "MiniLM without reranking",
            "provisional": True,
        },
        "retrieval": {
            s: {name: step7.summarize(of(rows, s)) for name, rows in ranked.items()} for s in sets
        },
        "pools": {
            s: {
                k: {
                    name: {"pool_recall": pool_recall(of(ranked[strategy(k)], s), kinds)}
                    | movements(of(ranked[strategy(k)], s), kinds)
                    for name, kinds in (RELEVANT | {"denies": ("denies",)}).items()
                }
                for k in TOP_K
            }
            for s in sets
        },
        "contrast": versus_kinds(detail, rule["logit_tie_tolerance"]),
        "conditional": {"ambiguity_gap": detail["conditional"]["ambiguity_gap"],
                        "policies": policies},
        "smoke": detail["smoke"],
        "long_text": detail["long_text"],
        "speed": speed,
        "combined_peak_mb": peak,
    }  # fmt: skip


def tables(summary: Row, detail: Row) -> str:
    names = [*(f"recall@{k}" for k in (1, 3, 5)), "mrr", "ndcg@5",
             *(f"precision@{k}" for k in (1, 3, 5)), "hit@5"]  # fmt: skip
    out = [
        "# Reranking: generated tables",
        "Synthetic cases, not human-reviewed. Logits are relevance scores, not match scores.",
    ]
    for dataset, found in summary["retrieval"].items():
        for relevant in (*RELEVANT, "denies"):
            n = found["MiniLM"][relevant]["eligible"]
            rows = [[s, *(float(m[relevant][k]) for k in names)] for s, m in found.items()]
            out += [f"## {dataset}: {relevant} ({n} requirements)",
                    step4.table("Strategy | " + " | ".join(names), rows)]  # fmt: skip
        rows = [
            [s, *(float(h[f"in_top_{k}"]) for k in (1, 3, 5)),
             f"{h['above_support']} of {h['compared_with_support']}",
             f"{h['above_denial']} of {h['compared_with_denial_only']}"]
            for s, m in found.items() for h in [m["hard_negatives"]]
        ]  # fmt: skip
        out += [f"## {dataset}: hard negatives",
                step4.table("Strategy | top 1 | top 3 | top 5 | above support | above denial",
                            rows)]  # fmt: skip
    rows = [
        [r["topic"], r["requirement"], r["positive"], r["negative"],
         r["positive_similarity"], r["negative_similarity"]] for r in detail["contrast"]
    ]  # fmt: skip
    out += ["## Contrast pairs: raw logits",
            step4.table("Topic | Requirement | Satisfying | Misleading | Logit | Logit",
                        rows)]  # fmt: skip
    rows = [[r["group"], r["requirement"], r["evidence"], r["similarity"],
             r.get("affirmative_similarity", "")] for r in detail["pairs"]]  # fmt: skip
    out += ["## The 94 pairs: raw logits",
            step4.table("Group | Requirement | Evidence | Logit | Logit of the affirmative",
                        rows)]  # fmt: skip
    return "\n\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", help="name of the new result folder")
    parser.add_argument("--rounds", type=int, default=3, help="timed processes per kind")
    parser.add_argument("--worker", nargs=2, metavar=("ACTION", "NAME"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        block_network()
        workers = {"quality": quality, "alone": performance_alone,
                   "together": performance_together}  # fmt: skip
        print(json.dumps(workers[args.worker[0]]()))
        return 0
    if not args.out:
        parser.error("--out is required")
    folder = OUT / args.out
    if folder.exists():
        sys.exit(f"{folder} exists; results are never overwritten")
    for model in (EmbeddingModel(MINILM), CrossEncoderModel()):
        model.verify()  # a missing model fails here, before any work

    def save(name: str, content: object) -> None:
        text = json.dumps(content, indent=1, ensure_ascii=False) + "\n"
        (folder / f"{name}.json").write_text(text, encoding="utf-8")

    print("quality", flush=True)
    detail = step7.spawn("quality", "-", MODULE)
    folder.mkdir(parents=True)
    save("quality", detail)
    runs: dict[str, list[Row]] = {"alone": [], "together": []}
    for n in range(args.rounds):
        for kind in list(runs) if n % 2 == 0 else reversed(runs):
            print(f"performance, round {n + 1}: {kind}", flush=True)
            runs[kind].append({"round": n + 1} | step7.spawn(kind, "-", MODULE))
            save("performance", runs)
    command = f"python -m {MODULE} --out {args.out} --rounds {args.rounds}"
    environment = step7.environment(command, (DATA, step7.DATA, step4.DATA))
    summary = {"environment": environment} | summarize_all(detail, runs)
    save("summary", summary)
    (folder / "tables.md").write_text(tables(summary, detail), encoding="utf-8")
    print(f"written to {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
