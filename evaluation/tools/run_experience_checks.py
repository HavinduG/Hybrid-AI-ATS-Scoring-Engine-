"""Step 8.6: fairness pairs and latency of the experience calculation.

The same length of work is written for different kinds of candidates and scored with the step 8.5
versions and with the step 8.6 versions. Synthetic, a handful of texts: it can show a difference,
not prove fairness. Latency is measured in this process, on extracted records (matching only).

    python -m evaluation.tools.run_experience_checks fairness run1
    python -m evaluation.tools.run_experience_checks latency run1
"""

from __future__ import annotations

import json
import logging
import statistics
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

from ats_engine.core.config import Environment, Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService
from ats_engine.scoring.job_match import JobMatchScorer
from ats_engine.scoring.policy import load_scoring_policy

ROOT = Path(__file__).resolve().parents[2]
REF = date(2026, 6, 30)
VERSIONS = {"8.5": ("1.1.0", "1.3.0", "2.4.0"), "8.6": ("1.2.0", "1.4.0", "2.5.0")}
JOB = (
    "Software Engineer\n\nRequirements\n- 2 years of experience\n- 1 year of Python experience\n"
    "- Experience with PostgreSQL\n- Bachelor's degree in Computer Science\n"
)
DEGREE = "Education\nBSc Computer Science, Southmere University, 2016 - 2019\n"
WORK = "- Used Python throughout.\n- Designed the PostgreSQL database.\n"


def work(*jobs: tuple[str, str]) -> str:
    return "Experience\n" + "".join(f"{head}\n{dates}\n{WORK}" for head, dates in jobs)


DEV = "Software Engineer, Finch Ltd"
CVS: dict[str, dict[str, str]] = {
    "employment type (48 months each)": {
        "employee": work((DEV, "Jan 2022 - Dec 2025")),
        "freelancer": work(("Freelance Software Engineer", "Jan 2022 - Dec 2025")),
        "part-time": work(("Software Engineer (part-time), Finch Ltd", "Jan 2022 - Dec 2025")),
        "contractor": work(("Software Engineer (contract), Finch Ltd", "Jan 2022 - Dec 2025")),
        "two jobs at once": work(
            (DEV, "Jan 2022 - Dec 2025"), ("Backend Developer, Oak Ltd", "Jan 2023 - Dec 2024")
        ),
    },
    "career path (48 months each)": {
        "no gap": work((DEV, "Jan 2022 - Dec 2025")),
        "gap of two years": work(
            (DEV, "Jan 2024 - Dec 2025"), ("Software Engineer, Oak Ltd", "Jan 2020 - Dec 2021")
        ),
        "earlier career in teaching": work((DEV, "Jan 2022 - Dec 2025"))
        + "Teacher, Hill School\nJan 2015 - Dec 2021\n- Taught mathematics.\n",
    },
    "employer (48 months each)": {
        "unknown company": work((DEV, "Jan 2022 - Dec 2025")),
        "famous company": work(("Software Engineer, Google", "Jan 2022 - Dec 2025")),
        "family business": work(("Software Engineer, Perera & Sons", "Jan 2022 - Dec 2025")),
    },
    "start of career": {
        "intern, 12 months": work(
            ("Software Engineering Intern, Finch Ltd", "Jan 2025 - Dec 2025")
        ),
        "academic project, 12 months": "Projects\nShop (university project)\nJan 2025 - Dec 2025\n"
        + WORK,
        "personal project, 12 months": "Projects\nShop (personal project)\nJan 2025 - Dec 2025\n"
        + WORK,
        "graduate without dates": "Projects\nShop (university project)\n" + WORK,
    },
}


def engines() -> dict[str, tuple[ExtractionService, Any, Any]]:
    out = {}
    for name, (extraction, matching, scoring) in VERSIONS.items():
        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            environment=Environment.TEST,
            extraction_config_version=extraction,
            matching_config_version=matching,
        )
        service = ExtractionService(settings)
        policy = load_scoring_policy(ROOT / "config" / "scoring", scoring)
        out[name] = service, MatchingService(settings, service).engine, policy
    return out


def fairness() -> dict[str, Any]:
    result: dict[str, Any] = {"labels": "synthetic, written by the author of the rules"}
    for group, variants in CVS.items():
        for name, body in variants.items():
            text = "Jo Example\n\n" + body + "\n" + DEGREE
            row = {}
            for v, (service, engine, policy) in engines().items():
                cv = service.extract_cv_text(text, REF)
                job = service.extract_job(JobDescriptionInput(text=JOB), REF)
                report = engine.match(cv, job, REF, cv_text=text, job_text=JOB)
                score = JobMatchScorer().score(job, report, policy)
                row[v] = {
                    "score": score.value,
                    "status": score.status.value,
                    "matches": [m.status.value for m in report.requirement_matches],
                }
            result.setdefault(group, {})[name] = row
            print(
                group, "|", name, *(f"| {v}: {r['score']} {r['matches']}" for v, r in row.items())
            )
    return result


def latency() -> dict[str, Any]:
    result: dict[str, Any] = {}
    needs = JOB + "".join(
        f"- {n} years of experience as a {t}\n"
        for n, t in enumerate(("Software Engineer", "Data Analyst", "Accountant", "QA Engineer"), 1)
    )
    built = engines()
    for size in (1, 5, 15):
        jobs = [
            (f"Software Engineer, Firm{i} Ltd", f"Jan {2010 + i} - Mar {2011 + i}")
            for i in range(size)
        ]
        text = "Jo Example\n\n" + work(*jobs) + "\n" + DEGREE
        row = result[f"{size} jobs"] = {}
        data = {}
        for v, (service, engine, _) in built.items():
            cv = service.extract_cv_text(text, REF)
            data[v] = engine, cv, service.extract_job(JobDescriptionInput(text=needs), REF)
        times: dict[str, list[float]] = {v: [] for v in built}
        for _ in range(60):  # alternating, so that a slow moment of the machine hits both
            for v, (engine, cv, job) in data.items():
                t = time.perf_counter()
                engine.match(cv, job, REF, cv_text=text, job_text=needs)
                times[v].append((time.perf_counter() - t) * 1000)
        for v, values in times.items():
            values.sort()
            row[v] = {
                "n": len(values),
                "median_ms": round(statistics.median(values), 1),
                "p95_ms": round(values[int(0.95 * len(values))], 1),
            }
        print(size, "jobs", row)
    return result


def main() -> None:
    kind, label = sys.argv[1:]
    out = ROOT / "evaluation" / "benchmarks" / "experience_v1" / kind / label / "results.json"
    if out.exists():
        raise SystemExit(f"{out} exists; choose another label")
    logging.disable(logging.CRITICAL)
    result = {"fairness": fairness, "latency": latency}[kind]()
    out.parent.mkdir(parents=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
