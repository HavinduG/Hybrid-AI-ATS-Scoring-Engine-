"""Phase 7.5: time, percentiles and memory of the scoring endpoints.

    .\\.venv\\Scripts\\python.exe -m evaluation.tools.measure_scoring_performance run1 --runs 10

Like ``measure_scoring_api`` (Phase 7.4), whose results stay as they are, with what step 7.5
asks for in addition: p95 and sample counts, a short and a long job description, the very
first request after start (cold) apart from the first of each combination, and repeated
concurrency rounds. Default settings: parser in its own process, semantic advisory switched
on in this app only, with the installed MiniLM model. Nothing is downloaded or optimised.
With few samples a p95 is close to the maximum; the sample count is given with every figure.
Results are never replaced.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import platform
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from evaluation.tools.measure_scoring_api import JOB, SIZES, call  # noqa: E402
from evaluation.tools.scoring_verification_cases import ROLES, job_description  # noqa: E402

RESULTS = ROOT / "evaluation" / "benchmarks" / "scoring_verification_v1"
LONG_JOB = "\n".join(job_description(r) for r in ROLES.values())  # ten roles, about 60 lines
ENDPOINTS = {
    "compatibility only": ("compatibility", {}),
    "job match only, short JD": ("job-match", {"job_description": JOB}),
    "job match only, long JD": ("job-match", {"job_description": LONG_JOB}),
    "combined, short JD": ("analyze", {"job_description": JOB}),
    "combined, long JD": ("analyze", {"job_description": LONG_JOB}),
    "combined + advisory, short JD": ("analyze", {"job_description": JOB, "semantic": "advisory"}),
}


def spread(values: list[float]) -> dict[str, Any]:
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "median": round(statistics.median(ordered), 1),
        # nearest rank
        "p95": round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)], 1),
        "max": round(ordered[-1], 1),
    }


async def measure(runs: int, rounds: int) -> dict[str, Any]:
    from evaluation.semantic.compare import machine
    from evaluation.tools.measure_compatibility_performance import child_peaks, documents
    from scripts.embedding_model import memory_mb

    from ats_engine.api.app import create_app
    from ats_engine.core.config import Settings, get_settings

    before = memory_mb()
    host = machine()
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        log_level="WARNING",
        semantic_matching_enabled=True,
        model_cache_dir=get_settings().model_cache_dir,
    )
    start = time.perf_counter()
    app = create_app(settings)
    startup = time.perf_counter() - start
    docs = {k: v for k, v in documents().items() if k in SIZES}
    rows: dict[str, Any] = {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://local", timeout=600
    ) as client:
        name, data = docs["PDF, small (1 page)"]
        very_first, _ = await call(client, "analyze", name, data, {"job_description": JOB})
        for endpoint, (path, form) in ENDPOINTS.items():
            for doc, (name, data) in docs.items():
                first, _ = await call(client, path, name, data, form)
                stop, peaks = threading.Event(), [0.0]
                watcher = threading.Thread(target=child_peaks, args=(stop, peaks))
                watcher.start()
                times, stages = [], []
                for _ in range(runs):
                    ms, body = await call(client, path, name, data, form)
                    times.append(ms)
                    stages.append(body["processing"]["duration_ms"])
                stop.set()
                watcher.join()
                keys = sorted(set().union(*stages))
                rows.setdefault(doc, {"size_kb": round(len(data) / 1024, 1)})[endpoint] = {
                    "first_of_combination_ms": round(first, 1),
                    "warm_ms": spread(times),
                    "stages_ms": {k: spread([s.get(k, 0.0) for s in stages]) for k in keys},
                    "parser_process_peak_mb": round(max(peaks), 1) or None,
                    "requirements": body.get("requirement_count"),
                }
                print(endpoint, doc, rows[doc][endpoint]["warm_ms"], flush=True)
        concurrency = {}
        name, data = docs["PDF, medium (3 pages)"]
        for n in (1, 2, 4, 8):
            walls, each, same = [], [], True
            for _ in range(rounds):
                start = time.perf_counter()
                done = await asyncio.gather(
                    *(
                        call(client, "analyze", name, data, {"job_description": JOB})
                        for _ in range(n)
                    )
                )
                walls.append((time.perf_counter() - start) * 1000)
                each += [ms for ms, _ in done]
                same &= (
                    len({json.dumps([b["compatibility"], b["job_match"]]) for _, b in done}) == 1
                )
            concurrency[str(n)] = {
                "rounds": rounds,
                "wall_ms": spread(walls),
                "request_ms": spread(each),
                "identical_scores": same,
            }
            print("concurrency", n, concurrency[str(n)], flush=True)
    return {
        "note": "Synthetic documents. Times of one laptop; not a capacity statement.",
        "machine_before": host,
        "machine_after": machine(),
        "python": platform.python_version(),
        "processors": os.cpu_count(),
        "runs_per_combination": runs,
        "parser_isolation": settings.parser_isolation.value,
        "max_concurrent_parses": settings.max_concurrent_parses,
        "app_startup_seconds": round(startup, 2),
        "very_first_request_ms": round(very_first, 1),
        "long_job_description_lines": len(LONG_JOB.splitlines()),
        "memory_mb": {"before": before, "after": memory_mb()},
        "documents": rows,
        "concurrency": concurrency,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    target = RESULTS / args.name / "performance.json"
    if target.exists():
        raise SystemExit(f"{target} exists. Results are never replaced.")
    result = asyncio.run(measure(args.runs, args.rounds))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "documents"}, indent=1))


if __name__ == "__main__":
    main()
