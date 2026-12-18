"""Evaluate a pinned embedding model on fixed synthetic cases. Offline, CPU only.

``quality`` writes results.json and tables.md (no timings, so reruns can be compared).
``performance`` writes performance.json; run it alone, in its own process.
Similarity is reported raw. No threshold, score or requirement decision is derived from it.

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.run quality
    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.run performance
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import date
from functools import partial
from importlib import metadata
from pathlib import Path
from typing import Any

import yaml
from evaluation.semantic.model import EXPERIMENT_MODEL, EmbeddingModel, cosine, get_model
from scripts.embedding_model import block_network, memory_mb, network_attempts

from ats_engine.core.config import PROJECT_ROOT, Settings
from ats_engine.core.errors import DependencyUnavailableError
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import CandidateJobMatchReport
from ats_engine.extraction.sections import lookup_heading
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService
from ats_engine.semantic.segments import Segment, drop_overlapping, lines, segment

DATA = PROJECT_ROOT / "evaluation" / "datasets" / "semantic_v1"
OUT = PROJECT_ROOT / "evaluation" / "benchmarks" / "semantic_v1"
REF = date(2026, 6, 30)
CATEGORIES = ("positive", "related", "negation", "numerical", "unrelated")
TOP = 5


def read(name: str) -> Any:
    return yaml.safe_load((DATA / f"{name}.yaml").read_text(encoding="utf-8"))


def sim(model: EmbeddingModel, a: list[str], b: list[str]) -> list[float]:
    """Similarity of a[i] and b[i]."""
    va, vb = model.encode(a), model.encode(b)
    return [round(float(cosine(x, y)), 4) for x, y in zip(va, vb, strict=True)]


class Rules:
    """The existing deterministic engine, used as it is."""

    def __init__(self) -> None:
        settings = Settings()
        self.service = MatchingService(settings, ExtractionService(settings))

    def report(self, cv: str, requirement: str) -> CandidateJobMatchReport:
        job = f"Open position\n\nRequirements\n- {requirement}\n"
        return self.service.analyze_text(cv, JobDescriptionInput(text=job), REF)

    def status(self, cv: str, requirement: str) -> str:
        found = self.report(cv, requirement).requirement_matches
        return " + ".join(dict.fromkeys(m.status.value for m in found)) or "nothing_extracted"


def cv_for(category: str, evidence: str) -> str:
    if category in {"negation", "numerical"}:
        return f"Summary\n{evidence}\n"
    return f"Experience\nEmployee | Example Company | Jan 2020 - Present\n• {evidence}\n"


def wins(high: list[float], low: list[float]) -> float:
    """Chance that a random value of ``high`` is above a random value of ``low`` (AUC)."""
    won = sum((h > x) + 0.5 * (h == x) for h in high for x in low)
    return round(won / (len(high) * len(low)), 3)


def run_pairs(model: EmbeddingModel, rules: Rules) -> dict[str, Any]:
    data, rows = read("pairs"), []
    for category in CATEGORIES:
        cases = data[category]
        scores = sim(model, [c[2] for c in cases], [c[3] for c in cases])
        other: list[float | None] = [None] * len(cases)
        if len(cases[0]) == 5:
            other = list(sim(model, [c[2] for c in cases], [c[4] for c in cases]))
        for c, score, affirmed in zip(cases, scores, other, strict=True):
            row = {
                "category": category, "source": c[0], "domain": c[1], "requirement": c[2],
                "evidence": c[3], "similarity": score,
                "deterministic": rules.status(cv_for(category, c[3]), c[2]),
            }  # fmt: skip
            if affirmed is not None:
                row |= {"affirmative": c[4], "affirmative_similarity": affirmed}
            rows.append(row)
    by = {k: [r["similarity"] for r in rows if r["category"] == k] for k in CATEGORIES}
    with_other = [r for r in rows if "affirmative" in r]
    return {
        "rows": rows,
        "by_category": {
            k: {"n": len(v), "min": min(v), "median": round(statistics.median(v), 4), "max": max(v)}
            for k, v in by.items()
        },
        "positive_ranks_above": {k: wins(by["positive"], by[k]) for k in CATEGORIES[1:]},
        "affirmative_above_failing_evidence": {
            k: [
                sum(r["affirmative_similarity"] > r["similarity"] for r in group),
                len(group),
                round(
                    statistics.median(r["affirmative_similarity"] - r["similarity"] for r in group),
                    4,
                ),
            ]
            for k in ("negation", "numerical")
            for group in [[r for r in with_other if r["category"] == k]]
        },
    }


def run_denials(model: EmbeddingModel, rules: Rules) -> list[dict[str, Any]]:
    data, rows = read("denials"), []
    for c in data["cv"]:
        for skill, expected in c["expect"].items():
            record = rules.service.extraction.taxonomy.get(f"skill:{skill}")
            assert record is not None, skill
            requirement = f"Experience with {record.canonical_name}"
            report = rules.report(f"Summary\n{c['text']}\n", f"{requirement}.")
            m = next(
                m for m in report.requirement_matches if m.canonical_skill_id == f"skill:{skill}"
            )
            rows.append(
                {
                    "side": "cv", "kind": c["kind"], "source": c["source"], "text": c["text"],
                    "requirement": requirement,
                    "similarity": sim(model, [requirement], [c["text"].replace("\n", " ")])[0],
                    "expected": expected, "status": m.status.value,
                    "explanation": m.explanation, "ok": m.status.value in expected,
                }
            )  # fmt: skip
    silent = "Summary\nOffice administrator.\n"
    for c in [*data["jd"], *data["other"]]:
        text = c.get("text") or c["jd"]
        found = rules.report(c.get("cv", silent), text).requirement_matches
        skill = c.get("skill")
        picked = [m for m in found if not skill or m.canonical_skill_id == f"skill:{skill}"]
        status = picked[0].status.value if picked else "nothing_extracted"
        priority = picked[0].priority if picked else None
        years = picked[0].experience if picked else None
        if "expect_min_years" in c:
            got = (years.required_min_years, years.required_max_years) if years else None
            ok, status = got == (c["expect_min_years"], c["expect_max_years"]), f"years {got}"
            expected = [f"years ({c['expect_min_years']}, {c['expect_max_years']})"]
        else:
            expected = [*c["expect"], *(f"priority {p}" for p in c.get("or_priority", []))]
            ok = status in c["expect"] or priority in c.get("or_priority", [])
        rows.append(
            {
                "side": "jd" if "text" in c else "cv+jd", "kind": c["kind"], "source": c["source"],
                "text": text, "cv": c.get("cv"), "expected": expected, "status": status,
                "priority": priority, "ok": ok,
                "explanation": picked[0].explanation if picked else None,
            }
        )  # fmt: skip
    return rows


def evidence_units(model: EmbeddingModel, cv: str) -> list[Segment]:
    """One unit per CV line that is not a section heading."""
    spans = [(a, b) for a, b in lines(cv) if lookup_heading(cv[a:b]) is None]
    return segment(cv, model.offsets, model.max_tokens, records=spans)


def run_retrieval(model: EmbeddingModel, rules: Rules) -> dict[str, Any]:
    rows = []
    for doc in read("retrieval"):
        cv = doc["cv"]
        units = evidence_units(model, cv)
        vectors = model.encode([u.text for u in units])
        for req in doc["requirements"]:
            scores = cosine(model.encode([req["text"]]), vectors)[0]
            order = sorted(range(len(units)), key=lambda i: (-float(scores[i]), i))

            def label(u: Segment, req: dict[str, Any] = req) -> str:
                kinds = ("supports", "denies", "hard")
                return next(
                    (k for k in kinds if any(u.text.startswith(p) for p in req.get(k, []))),
                    "unrelated",
                )

            labels = [label(units[i]) for i in order]
            kept = drop_overlapping(units[i] for i in order)[:TOP]
            value = {id(units[i]): float(scores[i]) for i in order}
            rows.append(
                {
                    "cv": doc["id"], "requirement": req["text"], "units": len(units),
                    "ranks": {
                        k: [i + 1 for i, x in enumerate(labels) if x == k]
                        for k in ("supports", "denies", "hard")
                    },
                    "top": [
                        {
                            "rank": n, "similarity": round(value[id(u)], 4), "label": label(u),
                            "text": u.text, "start": u.start, "end": u.end,
                        }
                        for n, u in enumerate(kept, start=1)
                    ],
                    "deterministic": rules.status(cv, req["text"]),
                }
            )  # fmt: skip
    return {"rows": rows, "metrics": retrieval_metrics(rows)}


def retrieval_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def measure(kinds: tuple[str, ...]) -> dict[str, float]:
        ranks = [sorted(r for k in kinds for r in row["ranks"][k]) for row in rows]
        ranks = [r for r in ranks if r]
        out: dict[str, float] = {"requirements": len(ranks)}
        for k in (1, 3, 5):
            found = [sum(x <= k for x in r) for r in ranks]
            out[f"recall@{k}"] = round(
                statistics.mean(f / len(r) for f, r in zip(found, ranks, strict=True)), 3
            )
            out[f"any_in_top_{k}"] = round(statistics.mean(f > 0 for f in found), 3)
        return out | {"mrr": round(statistics.mean(1 / r[0] for r in ranks), 3)}

    hard = [r for r in rows if r["ranks"]["hard"]]
    both = [r for r in hard if r["ranks"]["supports"]]
    empty = [r for r in rows if not r["ranks"]["supports"] and not r["ranks"]["denies"]]
    with_top = [r for r in rows if r["ranks"]["supports"]]
    return {
        "supporting_evidence": measure(("supports",)),
        "supporting_or_denying_evidence": measure(("supports", "denies")),
        "denying_evidence": measure(("denies",)),
        "hard_negatives": {
            "requirements": len(hard),
            **{
                f"any_in_top_{k}": round(
                    statistics.mean(r["ranks"]["hard"][0] <= k for r in hard), 3
                )
                for k in (1, 3, 5)
            },
            "ranked_above_support": [
                sum(r["ranks"]["hard"][0] < r["ranks"]["supports"][0] for r in both),
                len(both),
            ],
        },
        "top1_similarity": {
            "requirement_has_support": spread([r["top"][0]["similarity"] for r in with_top]),
            "requirement_has_no_evidence_at_all": spread(
                [r["top"][0]["similarity"] for r in empty]
            ),
        },
    }


def spread(values: list[float]) -> dict[str, float]:
    return {
        "n": len(values),
        "min": min(values),
        "median": round(statistics.median(values), 4),
        "max": max(values),
    }


def covered(text: str, parts: list[Segment]) -> bool:
    """Every visible character is in a segment, and every segment is an exact slice."""
    seen = {i for p in parts for i in range(p.start, p.end)}
    return all(i in seen for i, c in enumerate(text) if not c.isspace()) and all(
        text[p.start : p.end] == p.text for p in parts
    )


def run_long_text(model: EmbeddingModel) -> dict[str, Any]:
    data, rows = read("long_text"), []
    filler: list[str] = data["filler"]
    for case in data["needles"]:
        for place, at in (("start", 0), ("middle", len(filler) // 2), ("end", len(filler))):
            text = " ".join([*filler[:at], case["needle"], *filler[at:]])
            tokens = model.offsets(text)
            query = model.encode([case["requirement"]])
            parts = segment(text, model.offsets, model.max_tokens)
            single = [(text.index(s), text.index(s) + len(s)) for s in [*filler, case["needle"]]]
            small = segment(text, model.offsets, model.max_tokens, records=sorted(single))
            big_scores = cosine(query, model.encode([p.text for p in parts]))[0]
            small_scores = cosine(query, model.encode([p.text for p in small]))[0]
            best = small[int(small_scores.argmax())]
            visible = text[: tokens[: model.max_tokens][-1][1]]
            rows.append(
                {
                    "requirement": case["requirement"], "relation": case["relation"],
                    "needle_at": place, "tokens": len(tokens),
                    "needle_seen_by_truncated_input": case["needle"] in visible,
                    "truncated_similarity": round(
                        float(cosine(query, model.encode_unchecked([text]))[0][0]), 4
                    ),
                    "segments": len(parts),
                    "needle_whole_in_a_segment": any(case["needle"] in p.text for p in parts),
                    "best_segment_similarity": round(float(big_scores.max()), 4),
                    "best_segment_has_needle": case["needle"]
                    in parts[int(big_scores.argmax())].text,
                    "best_sentence_similarity": round(float(small_scores.max()), 4),
                    "best_sentence_is_needle": best.text == case["needle"],
                    "nothing_lost": covered(text, parts) and covered(text, small),
                }
            )  # fmt: skip

    limit = model.max_tokens
    lengths = []
    for n in (1, limit - 1, limit, limit + 1, limit + 2, 2 * limit, 5 * limit):
        text = " ".join(["stock"] * n)
        parts = segment(text, model.offsets, limit)
        lengths.append(
            {
                "tokens": len(model.offsets(text)), "segments": [p.tokens for p in parts],
                "nothing_lost": covered(text, parts),
            }
        )  # fmt: skip
    tools = ", ".join(f"tool{i}" for i in range(150))
    denied = segment(f"I have no experience with {tools}.", model.offsets, limit)
    return {
        "limit_without_special_tokens": limit,
        "rows": rows,
        "limit_checks": lengths,
        "long_denial": [{"tokens": p.tokens, "negated_by": p.negated_by} for p in denied],
    }


def cache_state(folder: Path) -> dict[str, list[int]]:
    return {
        p.relative_to(folder).as_posix(): [p.stat().st_size, p.stat().st_mtime_ns]
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def check_missing() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        try:
            EmbeddingModel(cache=Path(tmp)).encode(["text"])
        except DependencyUnavailableError as exc:
            return {"error": type(exc).__name__, "files_created": len(list(Path(tmp).rglob("*")))}
    return {"error": None}


def table(head: str, rows: list[list[Any]]) -> str:
    def cell(x: Any) -> str:
        text = f"{x:.3f}" if isinstance(x, float) else str(x)
        return text.replace("|", "/").replace("\n", " ⏎ ")

    n = head.count("|") + 1
    body = ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join([f"| {head} |", "|" + "---|" * n, *body])


def tables(r: dict[str, Any]) -> str:
    expected = {
        "positive": "supports", "related": "related, not the same", "negation": "denied or weaker",
        "numerical": "falls short", "unrelated": "unrelated",
    }  # fmt: skip
    out = [
        f"# {r['model_id']}: generated tables",
        "Written by `evaluation.semantic.run`. Synthetic cases, not human-reviewed. "
        "Similarity is raw cosine, not a match score.",
        "## Pairs",
        table(
            "Requirement | CV Evidence | Cosine Similarity | Expected Relationship | "
            "Deterministic Status",
            [
                [p["requirement"], p["evidence"], p["similarity"], expected[p["category"]],
                 p["deterministic"]]
                for p in r["pairs"]["rows"]
            ],
        ),
        "## Failing evidence against its affirmative version",
        table(
            "Requirement | Failing evidence | Similarity | Affirmative evidence | Similarity",
            [
                [p["requirement"], p["evidence"], p["similarity"], p["affirmative"],
                 p["affirmative_similarity"]]
                for p in r["pairs"]["rows"]
                if "affirmative" in p
            ],
        ),
        "## Deterministic negation regression",
        table(
            "Side | Kind | Source | Text | Requirement | Similarity | Expected | Status | Result",
            [
                [d["side"], d["kind"], d["source"], d["text"], d.get("requirement", ""),
                 d.get("similarity", ""), " or ".join(d["expected"]),
                 d["status"] + (f" ({d['priority']})" if d.get("priority") else ""),
                 "ok" if d["ok"] else "**wrong**"]
                for d in r["denials"]
            ],
        ),
        "## Long text",
        table(
            "Requirement | Needle at | Tokens | Seen when cut | Cut similarity | Best segment | "
            "Best sentence | Best sentence is the needle",
            [
                [x["requirement"], x["needle_at"], x["tokens"],
                 x["needle_seen_by_truncated_input"], x["truncated_similarity"],
                 x["best_segment_similarity"], x["best_sentence_similarity"],
                 x["best_sentence_is_needle"]]
                for x in r["long_text"]["rows"]
            ],
        ),
        "## Retrieval: top five per requirement",
    ]  # fmt: skip
    for row in r["retrieval"]["rows"]:
        out.append(f"**{row['cv']}: {row['requirement']}** (deterministic: {row['deterministic']})")
        out.append(
            table(
                "Rank | Similarity | Label | Source text | Characters",
                [
                    [t["rank"], t["similarity"], t["label"], t["text"], f"{t['start']}-{t['end']}"]
                    for t in row["top"]
                ],
            )
        )
    return "\n\n".join(out) + "\n"


def quality(name: str) -> dict[str, Any]:
    model, rules = get_model(name), Rules()
    before = cache_state(model.cache)
    result: dict[str, Any] = {
        "model_id": model.lock["model_id"],
        "revision": model.lock["revision"],
        "dataset": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(DATA.glob("*.yaml"))
        },
        "human_reviewed": False,
        "pairs": run_pairs(model, rules),
        "denials": run_denials(model, rules),
        "long_text": run_long_text(model),
        "retrieval": run_retrieval(model, rules),
    }
    result["offline"] = {
        "network_attempts": list(network_attempts),
        "model_folder_unchanged": cache_state(model.cache) == before,
        "python_files_in_model_folder": len(list(model.folder.rglob("*.py"))),
        "missing_model": check_missing(),
    }
    return result


def performance(name: str) -> dict[str, Any]:
    memory: dict[str, Any] = {"start": memory_mb()}

    def timed(fn: Callable[[], object]) -> float:
        t = time.perf_counter()
        fn()
        return (time.perf_counter() - t) * 1000

    def import_libraries() -> None:
        import sentence_transformers  # noqa: F401
        import torch  # noqa: F401

    model = get_model(name)
    out: dict[str, Any] = {"import_ms": round(timed(import_libraries), 1)}
    memory["imported"] = memory_mb()
    out["load_ms_including_hash_check"] = round(timed(lambda: model.max_tokens), 1)
    memory["loaded"] = memory_mb()

    pairs, docs = read("pairs"), read("retrieval")
    pool = [text for k in CATEGORIES for c in pairs[k] for text in c[3:]]
    pool += [u.text for d in docs for u in evidence_units(model, d["cv"])]
    pool = list(dict.fromkeys(pool))
    texts = [pool[i * len(pool) // 100] for i in range(100)]  # evenly spread over the pool
    lengths = [len(model.offsets(t)) for t in texts]
    out["first_inference_ms"] = round(timed(lambda: model.encode(texts[:1])), 2)
    warm = [timed(lambda: model.encode(texts[:1])) for _ in range(20)]
    out["warm_inference_ms"] = {
        "median": round(statistics.median(warm), 2), "max": round(max(warm), 2), "runs": 20,
    }  # fmt: skip
    rows = []
    for count in (1, 10, 25, 50, 100):
        for size in (4, 8, 16, 32):
            chosen = texts[:count]
            model.encode(chosen, size)  # warm-up, not counted
            runs = [timed(partial(model.encode, chosen, size)) for _ in range(10)]
            now = memory_mb() or {}
            rows.append(
                {
                    "batch_size": size, "sentences": count, "runs": len(runs),
                    "median_ms": round(statistics.median(runs), 2), "max_ms": round(max(runs), 2),
                    "ms_per_sentence": round(statistics.median(runs) / count, 3),
                    "memory_mb": now.get("working_set"), "peak_mb": now.get("peak"),
                }
            )  # fmt: skip
    full = [" ".join(["stock"] * model.max_tokens)] * 8  # the longest input allowed
    model.encode(full, 8)
    runs = [timed(partial(model.encode, full, 8)) for _ in range(5)]
    out["full_length_ms_per_segment"] = round(statistics.median(runs) / len(full), 2)

    import torch

    return out | {
        "model_id": model.lock["model_id"],
        "revision": model.lock["revision"],
        "token_lengths": {"median": statistics.median(lengths), "max": max(lengths)},
        "memory_mb": memory,
        "batches": rows,
        "threads": {
            "torch_intra_op": torch.get_num_threads(),
            "torch_inter_op": torch.get_num_interop_threads(),
            "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"),
            "logical_cpus": os.cpu_count(),
        },
        "environment": {
            "python": platform.python_version(),
            "processor": platform.processor(),
            **{p: metadata.version(p) for p in ("torch", "transformers", "sentence-transformers")},
        },
        "network_attempts": list(network_attempts),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("quality", "performance"))
    parser.add_argument("--model", default=EXPERIMENT_MODEL, help="a lock file in config/models")
    args = parser.parse_args()
    block_network()
    folder = OUT / args.model
    folder.mkdir(parents=True, exist_ok=True)
    result = quality(args.model) if args.action == "quality" else performance(args.model)
    name = "results.json" if args.action == "quality" else "performance.json"
    (folder / name).write_text(
        json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if args.action == "quality":
        (folder / "tables.md").write_text(tables(result), encoding="utf-8")
    print(f"written to {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
