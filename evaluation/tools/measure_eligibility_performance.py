"""Step 8.3: cost of evidence eligibility, before (1.1.0 / 2.2.0) and after (1.2.0 / 2.3.0).

    $env:PYTHONPATH="."; .\\.venv\\Scripts\\python.exe -m evaluation.tools.measure_eligibility_performance run1

One fresh process per policy, so that cold numbers and peak memory belong to that policy only.
The parser runs in its own process as on the server; the semantic advisory is off. Timed: the
whole /api/v1/scoring/analyze request (first request = cold, then ``--runs`` warm ones per
document), the eligibility stage, and inside it the hidden-text, copied-text and keyword
checks. Synthetic documents only. Results are never replaced.
"""

from __future__ import annotations

import argparse
import json
import logging
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evaluation" / "benchmarks" / "manipulation_v1" / "performance"
POLICIES = {
    "before": {"matching_config_version": "1.1.0", "scoring_config_version": "2.2.0"},
    "after": {"matching_config_version": "1.2.0", "scoring_config_version": "2.3.0"},
}


def documents() -> dict[str, tuple[str, bytes, str]]:
    from evaluation.tools.manipulation_cases import cases_for
    from tests.eligibility.documents import docx, pdf

    wanted = {
        "clean_pdf": "test-software_engineer-experienced-pdf-clean",
        "hidden_pdf": "test-software_engineer-experienced-pdf-hidden-white",
        "copied_docx": "test-accountant-career_changer-docx-copied-additional",
        "long_skills_pdf": "test-data_analyst-graduate-pdf-long-skills",
    }
    cases = {c.case_id: c for c in cases_for("test")}
    out = {}
    for label, case_id in wanted.items():
        c = cases[case_id]
        out[label] = (f"cv.{c.fmt}", pdf(c.lines) if c.fmt == "pdf" else docx(c.lines), c.job)
    return out


def spread(values: list[float]) -> dict[str, Any]:
    ordered = sorted(values)
    return {
        "n": len(values),
        "median": round(statistics.median(values), 2),
        "p95": round(ordered[int(0.95 * (len(ordered) - 1))], 2),
        "max": round(ordered[-1], 2),
    }


def child(policy: str, runs: int) -> dict[str, Any]:
    logging.disable(logging.CRITICAL)
    from fastapi.testclient import TestClient
    from scripts.embedding_model import memory_mb

    from ats_engine.api.app import create_app
    from ats_engine.core.config import Environment, Settings
    from ats_engine.eligibility import assessor

    checks: dict[str, list[float]] = defaultdict(list)

    def timed(name: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                checks[name].append(1000 * (time.perf_counter() - start))

        return wrapper

    assessor.hidden_text = timed("hidden_text", assessor.hidden_text)  # type: ignore[assignment]
    assessor.copied_lines = timed("copied_text", assessor.copied_lines)  # type: ignore[assignment]
    assessor.keyword_collections = timed("keywords", assessor.keyword_collections)  # type: ignore[assignment]
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        temp_dir=Path(tempfile.mkdtemp(prefix="ats-eligibility-perf-")),
        **POLICIES[policy],
    )
    before = memory_mb()
    rows: dict[str, Any] = {}
    with TestClient(create_app(settings)) as client:
        for label, (name, content, job) in documents().items():
            times, stage = [], []
            for _ in range(runs + 1):
                start = time.perf_counter()
                r = client.post(
                    "/api/v1/scoring/analyze",
                    files={"file": (name, content, "application/octet-stream")},
                    data={"job_description": job, "reference_date": "2026-06-30"},
                )
                times.append(1000 * (time.perf_counter() - start))
                assert r.status_code == 200, r.text
                m = client.post(
                    "/api/v1/matching/analyze",
                    files={"file": (name, content, "application/octet-stream")},
                    data={"job_description": job, "reference_date": "2026-06-30"},
                )
                stage.append(
                    m.json()["metadata"]["component_timings_ms"].get("evidence-eligibility", 0.0)
                )
            rows[label] = {
                "first_ms": round(times[0], 1),
                "warm_ms": spread(times[1:]),
                "eligibility_ms": spread(stage[1:]),
            }
    return {
        "documents": rows,
        "checks_ms": {k: spread(v) for k, v in checks.items()},
        "memory_mb": {"before": before, "after": memory_mb()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--child", choices=sorted(POLICIES))
    args = parser.parse_args()
    if args.child:
        print(json.dumps(child(args.child, args.runs)))
        return
    target = RESULTS / args.name / "results.json"
    if target.exists():
        sys.exit(f"{target} exists. Results are never replaced.")
    result: dict[str, Any] = {
        "note": __doc__.split("\n\n")[2].replace("\n", " "),
        "machine": {"platform": platform.platform(), "python": platform.python_version()},
        "runs": args.runs,
    }
    for policy in POLICIES:
        start = time.perf_counter()
        out = subprocess.run(
            [sys.executable, "-m", "evaluation.tools.measure_eligibility_performance",
             args.name, "--runs", str(args.runs), "--child", policy],
            capture_output=True, text=True, check=True, cwd=ROOT,
        )  # fmt: skip
        result[policy] = json.loads(out.stdout.strip().splitlines()[-1])
        result[policy]["process_seconds"] = round(time.perf_counter() - start, 1)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1)[:4000])


if __name__ == "__main__":
    main()
