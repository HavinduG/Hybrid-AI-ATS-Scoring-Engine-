"""Step 8.4: cost of evidence interpretation, before (1.2.0 / 2.3.0) and after (1.3.0 / 2.4.0).

    $env:PYTHONPATH="."; .\\.venv\\Scripts\\python.exe -m evaluation.tools.measure_interpretation_performance run1

One fresh process per policy. Timed: the whole /api/v1/scoring/analyze request (first = cold,
then ``--runs`` warm ones), the matching stage reported by /api/v1/matching/analyze, and the
interpretation work inside the confirmation guard (reading, interpreting, reconsidering) per
request. Small, medium and large synthetic CVs against 3, 10 and 25 requirements. The semantic
advisory is off. Results are never replaced.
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
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evaluation" / "benchmarks" / "interpretation_v1" / "performance"
POLICIES = {
    "before": {"matching_config_version": "1.2.0", "scoring_config_version": "2.3.0"},
    "after": {"matching_config_version": "1.3.0", "scoring_config_version": "2.4.0"},
}
SKILLS = (  # noqa: SIM905 - one readable line of names
    "Python SQL Excel Tableau Docker Terraform Jenkins Linux Git Jira Selenium Xero QuickBooks SAP "
    "Salesforce HubSpot AutoCAD MATLAB SolidWorks Pandas PostgreSQL TypeScript React Kubernetes AWS"
).split()
BULLETS = (
    "Built {s} reports for the finance team.",
    "Received weekly {s} summaries from head office.",
    "Assisted with {s} configuration tasks.",
    "Maintained the {s} estate for three offices.",
    "Currently learning {s}.",
    "Reviewed {s} dashboards prepared by analysts.",
    "Migrated legacy jobs to {s}.",
    "Our team uses {s} for planning.",
)


def cv_lines(jobs: int, bullets: int) -> list[tuple[str, int, bool, str]]:
    lines = [("Sam Example", 14, True, "normal"), ("Summary", 12, True, "normal"),
             ("Analyst with experience in reporting. No professional experience with AWS.", 10, False, "normal"),
             ("Experience", 12, True, "normal")]  # fmt: skip
    k = 0
    for j in range(jobs):
        lines += [(f"Analyst, Company {j + 1} Ltd", 10, False, "normal"),
                  (f"Jan {2024 - 2 * j} - Dec {2025 - 2 * j}", 10, False, "normal")]  # fmt: skip
        for _ in range(bullets):
            text = BULLETS[k % len(BULLETS)].format(s=SKILLS[k % len(SKILLS)])
            lines.append((f"- {text}", 10, False, "normal"))
            k += 1
    lines += [("Skills", 12, True, "normal"),
              (", ".join(SKILLS[: 4 + 2 * jobs]) + ", Python (beginner)", 10, False, "normal"),
              ("Education", 12, True, "normal"),
              ("BSc Computer Science, University of Examplia", 10, False, "normal"),
              ("2014 - 2017", 10, False, "normal"),
              ("Certifications", 12, True, "normal"),
              ("AWS Certified Developer (2019)", 10, False, "normal")]  # fmt: skip
    return lines


def job(n: int) -> str:
    forms = ("Experience with {s}", "Advanced {s} skills", "Knowledge of {s}")
    reqs = [forms[i % 3].format(s=SKILLS[i % len(SKILLS)]) for i in range(n - 2)]
    reqs += ["Bachelor's degree in Computer Science", "Valid AWS Certified Developer certification"]
    return "Analyst\n\nRequirements\n" + "\n".join(f"- {r}" for r in reqs) + "\n"


def documents() -> dict[str, tuple[bytes, str]]:
    from tests.eligibility.documents import pdf

    sizes = {"small": (1, 3), "medium": (3, 6), "large": (6, 8)}
    grid = [("small", 3), ("medium", 10), ("large", 25), ("large", 3), ("small", 25)]
    return {f"{s}_cv_{n}_req": (pdf(cv_lines(*sizes[s])), job(n)) for s, n in grid}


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
    from ats_engine.matching.safeguards import ConfirmationGuard

    spent = [0.0]

    def timed(function: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                spent[0] += 1000 * (time.perf_counter() - start)

        return wrapper

    for name in ("_read", "_interpret", "_reconsider"):
        if hasattr(ConfirmationGuard, name):
            setattr(ConfirmationGuard, name, timed(getattr(ConfirmationGuard, name)))
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        temp_dir=Path(tempfile.mkdtemp(prefix="ats-interpretation-perf-")),
        **POLICIES[policy],
    )
    before = memory_mb()
    rows: dict[str, Any] = {}
    with TestClient(create_app(settings)) as client:
        for label, (content, jd) in documents().items():
            times, matching, interp = [], [], []
            data = {"job_description": jd, "reference_date": "2026-06-30"}
            files = {"file": ("cv.pdf", content, "application/octet-stream")}
            for _ in range(runs + 1):
                spent[0] = 0.0
                start = time.perf_counter()
                r = client.post("/api/v1/scoring/analyze", files=files, data=data)
                times.append(1000 * (time.perf_counter() - start))
                interp.append(spent[0])
                assert r.status_code == 200, r.text
                m = client.post("/api/v1/matching/analyze", files=files, data=data).json()
                matching.append(sum(m["metadata"]["component_timings_ms"].values()))
            rows[label] = {
                "requirements": len(m["requirement_matches"]),
                "first_ms": round(times[0], 1),
                "warm_ms": spread(times[1:]),
                "matching_components_ms": spread(matching[1:]),
                "interpretation_ms": spread(interp[1:]),
            }
    return {"documents": rows, "memory_mb": {"before": before, "after": memory_mb()}}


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
            [sys.executable, "-m", "evaluation.tools.measure_interpretation_performance",
             args.name, "--runs", str(args.runs), "--child", policy],
            capture_output=True, text=True, check=True, cwd=ROOT,
        )  # fmt: skip
        result[policy] = json.loads(out.stdout.strip().splitlines()[-1])
        result[policy]["process_seconds"] = round(time.perf_counter() - start, 1)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1)[:5000])


if __name__ == "__main__":
    main()
