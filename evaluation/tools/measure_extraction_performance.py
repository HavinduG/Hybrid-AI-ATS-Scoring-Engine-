"""Step 8.5: time of every stage with extraction 1.0.0 and 1.1.0 (matching 1.3.0, scoring 2.4.0).

    $env:PYTHONPATH="."; .\\.venv\\Scripts\\python.exe -m evaluation.tools.measure_extraction_performance run1

The documents are those of step 8.4. One fresh process per version. Timed apart: parsing, job
extraction, CV extraction, matching, and the whole /api/v1/scoring/analyze request (first = cold).
CPU only, semantic advisory off. Results are never replaced.
"""

from __future__ import annotations

import argparse
import json
import logging
import platform
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from typing import Any

from evaluation.tools.measure_interpretation_performance import documents, spread

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evaluation" / "benchmarks" / "extraction_v2" / "performance"
VERSIONS = ("1.0.0", "1.1.0")


def child(version: str, runs: int) -> dict[str, Any]:
    logging.disable(logging.CRITICAL)
    from fastapi.testclient import TestClient

    from ats_engine.api.app import create_app
    from ats_engine.core.config import Environment, Settings
    from ats_engine.domain.job import JobDescriptionInput

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        temp_dir=Path(tempfile.mkdtemp(prefix="ats-extraction-perf-")),
        extraction_config_version=version,
        matching_config_version="1.3.0",
        scoring_config_version="2.4.0",
    )
    ref = date(2026, 6, 30)
    rows: dict[str, Any] = {}
    with TestClient(create_app(settings)) as client:
        extraction = client.app.state.extraction_service  # type: ignore[attr-defined]
        engine = client.app.state.matching_service.matching.engine  # type: ignore[attr-defined]
        for label, (content, jd) in documents().items():
            t: dict[str, list[float]] = {}

            def timed(stage: str, function: Any, *args: Any, times: Any = t, **kwargs: Any) -> Any:
                start = time.perf_counter()
                out = function(*args, **kwargs)
                times.setdefault(stage, []).append(1000 * (time.perf_counter() - start))
                return out

            for _ in range(runs + 1):
                files = {"file": ("cv.pdf", content, "application/octet-stream")}
                r = timed("full_request", client.post, "/api/v1/scoring/analyze", files=files,
                          data={"job_description": jd, "reference_date": "2026-06-30"})  # fmt: skip
                assert r.status_code == 200, r.text
                doc = timed(
                    "parsing", client.app.state.parsing_service.parse_upload, "cv.pdf", content
                )
                needs = timed("job_extraction", extraction.extract_job, JobDescriptionInput(text=jd), ref)  # fmt: skip
                cv = timed("cv_extraction", extraction.extract_cv, doc, ref)
                timed("matching", engine.match, cv, needs, ref,
                      cv_text=doc.normalized_text, job_text=jd)  # fmt: skip
            rows[label] = {"requirements": len(needs.profile.requirements)}
            rows[label] |= {k: spread(v[1:]) | {"first": round(v[0], 2)} for k, v in t.items()}
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--child", choices=VERSIONS)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(child(args.child, args.runs)))
        return
    target = RESULTS / args.name / "results.json"
    if target.exists():
        sys.exit(f"{target} exists. Results are never replaced.")
    result: dict[str, Any] = {
        "machine": {"platform": platform.platform(), "python": platform.python_version()},
        "runs": args.runs,
        "unit": "milliseconds",
    }
    for version in VERSIONS:
        out = subprocess.run(
            [sys.executable, "-m", "evaluation.tools.measure_extraction_performance",
             args.name, "--runs", str(args.runs), "--child", version],
            capture_output=True, text=True, check=True, cwd=ROOT,
        )  # fmt: skip
        result[version] = json.loads(out.stdout.splitlines()[-1])
        for label, row in result[version].items():
            print(version, label, {k: v["median"] for k, v in row.items() if isinstance(v, dict)})
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
