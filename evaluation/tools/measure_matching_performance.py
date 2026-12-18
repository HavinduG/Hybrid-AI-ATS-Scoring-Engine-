"""Measure matching performance (wall clock and Python memory) on the dev split.

Prints JSON. ``synthetic_scale`` loads a generated taxonomy the size of the ESCO skills
pillar; it is NOT ESCO data and only shows how loading scales.
"""

from __future__ import annotations

import io
import json
import statistics
import subprocess
import sys
import time
import tracemalloc
from datetime import date
from pathlib import Path
from typing import Any

from ats_engine.core.config import Environment, ParserIsolation, Settings
from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult
from ats_engine.extraction.service import ExtractionService
from ats_engine.extraction.taxonomy import Taxonomy, load_taxonomy
from ats_engine.matching.config import load_matching_config
from ats_engine.matching.service import MatchingService

ROOT = Path(__file__).resolve().parents[2]
REF = date(2026, 6, 30)


def ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


def spread(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        "p50": round(statistics.median(ordered), 3),
        "p95": round(ordered[int(0.95 * (len(ordered) - 1))], 3),
        "max": round(ordered[-1], 3),
    }


def main() -> None:
    out: dict[str, Any] = {}
    start = time.perf_counter()
    subprocess.run([sys.executable, "-c", "import ats_engine.main"], check=True, cwd=ROOT)
    out["cold_process_import_ms"] = ms(start)

    settings = Settings(environment=Environment.TEST, parser_isolation=ParserIsolation.IN_PROCESS)
    start = time.perf_counter()
    taxonomy = load_taxonomy(settings.taxonomy_dir, settings.taxonomy_version)
    out["taxonomy_load_and_index_ms"] = ms(start)
    start = time.perf_counter()
    Taxonomy(list(taxonomy.records.values()), taxonomy.version, [])
    out["taxonomy_index_only_ms"] = ms(start)
    start = time.perf_counter()
    load_matching_config(settings.matching_config_dir, settings.matching_config_version)
    out["matching_config_load_ms"] = ms(start)

    tracemalloc.start()
    service = MatchingService(settings, ExtractionService(settings))
    out["service_memory_mb"] = round(tracemalloc.get_traced_memory()[0] / 2**20, 2)
    tracemalloc.stop()

    files = sorted((ROOT / "evaluation/datasets/matching_v1/dev/pairs").glob("*.json"))
    pairs = [json.loads(p.read_text(encoding="utf-8")) for p in files]
    first = pairs[0]
    start = time.perf_counter()
    service.analyze_text(first["cv_text"], JobDescriptionInput(text=first["job_text"]), REF)
    out["first_request_text_ms"] = ms(start)
    matching: list[float] = []
    text_pipeline: list[float] = []
    parts: dict[str, list[float]] = {}
    for p in pairs:
        cv = CVExtractionResult.model_validate(p["cv"])
        job = JobExtractionResult.model_validate(p["job"])
        start = time.perf_counter()
        report = service.engine.match(cv, job, REF)
        matching.append(ms(start))
        for name, value in report.metadata.component_timings_ms.items():
            parts.setdefault(name, []).append(value)
        start = time.perf_counter()
        service.analyze_text(p["cv_text"], JobDescriptionInput(text=p["job_text"]), REF)
        text_pipeline.append(ms(start))
    out["matching_only_ms"] = spread(matching)
    out["components_ms"] = {k: spread(v) for k, v in parts.items()}
    out["warm_text_pipeline_ms"] = spread(text_pipeline)

    base = next(r for r in taxonomy.records.values() if r.aliases and not r.abstract)
    many = [
        base.model_copy(
            update={
                "skill_id": f"skill:synthetic_{i}",
                "canonical_name": f"synthetic skill number {i}",
                "aliases": [
                    base.aliases[0].model_copy(update={"text": f"{word}synthetic{i} skill name"})
                    for word in ("", "other ", "third ")
                ],
                "activity_cues": [],
            }
        )
        for i in range(13_900)
    ]
    start = time.perf_counter()
    Taxonomy([*taxonomy.records.values(), *many], taxonomy.version, [])
    out["synthetic_scale_index_ms_14k_records"] = ms(start)
    io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8").write(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
