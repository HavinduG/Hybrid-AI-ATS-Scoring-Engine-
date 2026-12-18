"""End-to-end time and memory of the scoring endpoints (Phase 7.4).

    .\\.venv\\Scripts\\python.exe -m evaluation.tools.measure_scoring_api run1

Real app, real HTTP semantics (ASGI transport, no network), the isolated parser process of
the default settings. Per document and endpoint: the first request (cold) and the median of
RUNS warm requests, with the stage durations the API reports. Then two separate requests
against one combined request, and a short concurrency diagnostic. The advisory runs use the
installed MiniLM model; nothing is downloaded. The documents are made here (synthetic).
Results are never replaced.
"""

from __future__ import annotations

import argparse
import asyncio
import json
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
RESULTS = ROOT / "evaluation" / "benchmarks" / "scoring_api_v1"
RUNS = 5
JOB = (ROOT / "examples" / "scoring" / "job.txt").read_text(encoding="utf-8")
SIZES = (
    "PDF, small (1 page)",
    "PDF, medium (3 pages)",
    "PDF, large (15 pages)",
    "DOCX, small",
    "DOCX, medium",
    "DOCX, large",
)
ENDPOINTS = {
    "compatibility": ("compatibility", {}),
    "job_match": ("job-match", {"job_description": JOB}),
    "combined": ("analyze", {"job_description": JOB}),
    "combined_advisory": ("analyze", {"job_description": JOB, "semantic": "advisory"}),
}


async def call(client: httpx.AsyncClient, path: str, name: str, data: bytes, form: dict[str, str]) -> tuple[float, dict[str, Any]]:  # fmt: skip
    start = time.perf_counter()
    r = await client.post(
        f"/api/v1/scoring/{path}",
        files={"file": (name, data, "application/octet-stream")},
        data={"reference_date": "2026-06-30", **form},
    )
    ms = (time.perf_counter() - start) * 1000
    if r.status_code != 200:
        raise SystemExit(f"{path}: HTTP {r.status_code}")
    return ms, r.json()


async def measure() -> dict[str, Any]:
    from evaluation.semantic.compare import machine
    from evaluation.tools.measure_compatibility_performance import child_peaks, documents
    from scripts.embedding_model import memory_mb

    from ats_engine.api.app import create_app
    from ats_engine.core.config import Settings, get_settings

    before = memory_mb()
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
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://local") as client:
        loaded_before_advisory: list[str] = []
        for endpoint, (path, form) in ENDPOINTS.items():
            if endpoint == "combined_advisory":
                loaded_before_advisory = [m for m in ("torch", "sentence_transformers") if m in sys.modules]  # fmt: skip
            for doc, (name, data) in docs.items():
                cold, first = await call(client, path, name, data, form)
                stop, peaks = threading.Event(), [0.0]
                watcher = threading.Thread(target=child_peaks, args=(stop, peaks))
                watcher.start()
                times, stages = [], []
                for _ in range(RUNS):
                    ms, body = await call(client, path, name, data, form)
                    times.append(ms)
                    stages.append(body["processing"]["duration_ms"])
                stop.set()
                watcher.join()
                keys = sorted(set().union(*stages))
                rows.setdefault(doc, {"size_kb": round(len(data) / 1024, 1)})[endpoint] = {
                    "first_ms": round(cold, 1),
                    "first_semantic": (first.get("semantic") or {}).get("status"),
                    "median_ms": round(statistics.median(times), 1),
                    "max_ms": round(max(times), 1),
                    "stage_median_ms": {
                        k: round(statistics.median(s.get(k, 0.0) for s in stages), 2) for k in keys
                    },
                    "parser_process_peak_mb": round(max(peaks), 1) or None,
                    "response_kb": round(len(json.dumps(body)) / 1024, 1),
                    "processing": {
                        k: v for k, v in body["processing"].items() if k != "duration_ms"
                    },
                }
                print(endpoint, doc, rows[doc][endpoint]["median_ms"], flush=True)
        two_vs_one = {
            doc: {
                "two_requests_median_ms": round(
                    r["compatibility"]["median_ms"] + r["job_match"]["median_ms"], 1
                ),
                "combined_median_ms": r["combined"]["median_ms"],
                "two_requests_parser_runs": 2,
                "combined_parser_runs": r["combined"]["processing"]["parser_runs"],
                "two_requests_cv_extractions": r["compatibility"]["processing"]["cv_extractions"]
                + r["job_match"]["processing"]["cv_extractions"],
                "combined_cv_extractions": r["combined"]["processing"]["cv_extractions"],
                "peak_parser_mb": {
                    e: r[e]["parser_process_peak_mb"]
                    for e in ("compatibility", "job_match", "combined")
                },
            }
            for doc, r in rows.items()
        }
        concurrency = {}
        name, data = docs["PDF, medium (3 pages)"]
        for n in (1, 2, 4, 8):
            start = time.perf_counter()
            done = await asyncio.gather(
                *(call(client, "analyze", name, data, {"job_description": JOB}) for _ in range(n))
            )
            wall = (time.perf_counter() - start) * 1000
            values = {json.dumps([b["compatibility"]["value"], b["job_match"]["value"]]) for _, b in done}  # fmt: skip
            concurrency[str(n)] = {
                "wall_ms": round(wall, 1),
                "median_request_ms": round(statistics.median(ms for ms, _ in done), 1),
                "max_request_ms": round(max(ms for ms, _ in done), 1),
                "identical_scores": len(values) == 1,
            }
            print("concurrency", n, concurrency[str(n)], flush=True)
    return {
        "machine": machine(),
        "python": platform.python_version(),
        "processors": os.cpu_count(),
        "runs": RUNS,
        "parser_isolation": settings.parser_isolation.value,
        "max_concurrent_parses": settings.max_concurrent_parses,
        "app_startup_seconds": round(startup, 2),
        "ml_modules_before_advisory": loaded_before_advisory,
        "memory_mb": {"before": before, "after": memory_mb()},
        "documents": rows,
        "two_requests_vs_combined": two_vs_one,
        "concurrency": concurrency,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    target = RESULTS / f"performance_{parser.parse_args().name}.json"
    if target.exists():
        raise SystemExit(f"{target} exists. Results are never replaced.")
    result = asyncio.run(measure())
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "documents"}, indent=1))


if __name__ == "__main__":
    main()
