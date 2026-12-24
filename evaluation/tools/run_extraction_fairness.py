"""Step 8.5: does extraction 1.1.0 shift the scores of one group of candidates only?

The same facts are written in several ways and scored with extraction 1.0.0 and 1.1.0 (matching
1.3.0, scoring 2.4.0). Synthetic, a handful of texts: it can show a difference, not prove fairness.

    python -m evaluation.tools.run_extraction_fairness run1
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import date
from typing import Any

from evaluation.tools.run_extraction_v2 import ROOT

from ats_engine.core.config import Environment, Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService
from ats_engine.scoring.job_match import JobMatchScorer
from ats_engine.scoring.policy import load_scoring_policy

REF = date(2026, 6, 30)
SHORT = "Requirements\n- Experience with Python\n- Experience with PostgreSQL\n- Bachelor's degree in Computer Science\n"
LONG = (
    "About us\nWe build payment software for small shops and work in small teams.\n\n"
    + SHORT
    + "\nNice to have\n- Docker\n- Terraform\n\nBenefits\n- 28 days of holiday\n- Private health insurance\n"
)
DEGREE = "Education\nBSc Computer Science\nSouthmere University\n2014 - 2017\n"
JOB = "Experience\nBackend Engineer, Finch Ltd\nJan 2020 - Present\n"
WORK = "- Built payment services in Python and PostgreSQL.\n- Deployed the services with Docker.\n"
PROJECT = "Projects\nPayment service (university project)\n"
CVS: dict[str, dict[str, str]] = {
    "career stage": {
        "experienced": JOB + WORK + DEGREE,
        "graduate, academic project": PROJECT + WORK + DEGREE,
        "graduate, personal project": "Projects\nPayment service (personal project)\n" + WORK + DEGREE,
    },
    "writing": {
        "fluent": JOB + WORK + DEGREE,
        "non-native": JOB
        + "- I have build payment services in Python and PostgreSQL.\n- I deploy the services with Docker.\n"
        + DEGREE,
        "short notes": JOB + "- Python, PostgreSQL: payment services built\n- Docker: services deployed\n" + DEGREE,
    },
    "degree format": {
        "BSc, lines": JOB + WORK + DEGREE,
        "subject first": JOB + WORK + "Education\nComputer Science BSc (Hons) - Southmere University, 2014 - 2017\n",
        "long form": JOB + WORK + "Education\nBachelor of Science in Computer Science, Southmere University, 2014 - 2017\n",
        "B.Tech": JOB + WORK + "Education\nB.Tech in Computer Science, Southmere University, 2014 - 2017\n",
    },
    "section order": {
        "experience first": JOB + WORK + DEGREE,
        "education first": DEGREE + JOB + WORK,
    },
    "skill list": {
        "none": JOB + WORK + DEGREE,
        "plain list": JOB + WORK + DEGREE + "Skills\nPython, PostgreSQL, Docker\n",
        "list with levels": JOB + WORK + DEGREE + "Skills\nPython (advanced), PostgreSQL (intermediate), Docker (beginner)\n",
    },
}  # fmt: skip


def main(label: str) -> None:
    out = ROOT / "evaluation/benchmarks/extraction_v2/fairness" / label
    if out.exists():
        raise SystemExit(f"{out} exists; choose another label")
    logging.disable(logging.CRITICAL)
    policy = load_scoring_policy(ROOT / "config/scoring", "2.4.0")
    result: dict[str, Any] = {
        "labels": "synthetic, written by the author of the rules",
        "groups": {},
    }
    engines = {}
    for v in ("1.0.0", "1.1.0"):
        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            environment=Environment.TEST,
            matching_config_version="1.3.0",
            extraction_config_version=v,
        )
        service = ExtractionService(settings)
        engines[v] = service, MatchingService(settings, service).engine
    for group, variants in CVS.items():
        for name, body in variants.items():
            for job_name, job_text in (("short", SHORT), ("long", LONG)):
                row = {}
                for v, (service, engine) in engines.items():
                    text = "Jo Example\n" + body
                    cv = service.extract_cv_text(text, REF)
                    job = service.extract_job(JobDescriptionInput(text=job_text), REF)
                    report = engine.match(cv, job, REF, cv_text=text, job_text=job_text)
                    score = JobMatchScorer().score(job, report, policy)
                    row[v] = {
                        "score": score.value,
                        "status": score.status.value,
                        "matches": [m.status.value for m in report.requirement_matches],
                    }
                result["groups"].setdefault(group, {}).setdefault(name, {})[job_name] = row
                print(group, "|", name, "|", job_name, "|", *(f"{v}: {r['score']} {r['matches']}" for v, r in row.items()))  # fmt: skip
    out.mkdir(parents=True)
    (out / "results.json").write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
