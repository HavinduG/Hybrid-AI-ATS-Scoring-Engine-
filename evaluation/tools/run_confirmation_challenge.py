"""Run the confirmation challenge and compare with the author's or a reviewer's labels.

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_confirmation_challenge.py --out NAME
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_confirmation_challenge.py --reviewed

``--reviewed`` uses the filled rows of human_review.csv. Without it the labels are those of
the engine's author and the result is provisional. Result files are never overwritten.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).parent)]
from compare_confirmation_policies import metrics  # noqa: E402
from run_reliability_benchmark import Bench  # noqa: E402

import ats_engine  # noqa: E402
from ats_engine.core.config import Settings  # noqa: E402
from ats_engine.domain.matching import MatchStatus  # noqa: E402

DATA = ROOT / "evaluation" / "datasets" / "confirmation_challenge_v1"
OUT = ROOT / "evaluation" / "benchmarks" / "confirmation_challenge_v1"


def reviewer_labels() -> dict[str, list[str]]:
    with (DATA / "human_review.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = {r["case_id"]: r["reviewer_status"].strip().lower() for r in csv.DictReader(f)}
    filled = {k: [MatchStatus(v).value] for k, v in rows.items() if v}  # a typo raises here
    if not filled:
        sys.exit("human_review.csv has no reviewer_status yet")
    return filled


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", help="write results under this name")
    parser.add_argument("--reviewed", action="store_true", help="use the reviewer's statuses")
    args = parser.parse_args()
    target = OUT / args.out / "results.json" if args.out else None
    if target and target.exists():
        sys.exit(f"{target} exists; results are never overwritten")
    author = yaml.safe_load((DATA / "author_labels.yaml").read_text(encoding="utf-8"))
    labels = reviewer_labels() if args.reviewed else {k: v["accepted"] for k, v in author.items()}
    bench = Bench()
    settings = Settings()
    config = settings.matching_config_dir / f"v{settings.matching_config_version}.yaml"
    rows: list[dict[str, Any]] = []
    for case in yaml.safe_load((DATA / "cases.yaml").read_text(encoding="utf-8")):
        if case["id"] not in labels:
            continue
        found = bench.report(case["cv"] + "\n", case["requirement"]).requirement_matches
        want = case["target"]
        picked = [m for m in found if want in {m.category, (m.canonical_skill_id or "")[6:]}]
        got = picked[0].status.value if picked else "nothing_extracted"
        kind = author[case["id"]]["kind"]
        rows.append(
            {"id": case["id"], "kind": kind, "requirement": case["requirement"],
             "cv": case["cv"], "accepted": labels[case["id"]], "got": got,
             "ok": got in labels[case["id"]], "denied": kind.endswith("denial"),
             "why": picked[0].explanation if picked else None}
        )  # fmt: skip
    kinds: dict[str, Counter[bool]] = defaultdict(Counter)
    for r in rows:
        kinds[r["kind"]][r["ok"]] += 1
    result = {
        "labels": "human reviewer" if args.reviewed else "engine author, provisional",
        "cases_sha256": hashlib.sha256((DATA / "cases.yaml").read_bytes()).hexdigest(),
        "engine": Path(ats_engine.__file__).parent.relative_to(ROOT).as_posix(),
        "matching_config_sha256": hashlib.sha256(config.read_bytes()).hexdigest(),
        "accepted": f"{sum(r['ok'] for r in rows)}/{len(rows)}",
        "metrics": metrics(rows),
        "evidence": {"valid": bench.evidence[True], "total": bench.evidence.total()},
        "by_kind": {k: f"{c[True]}/{c.total()}" for k, c in kinds.items()},
        "rows": rows,
    }
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=1))
    for r in rows:
        if not r["ok"]:
            print(r["id"], r["kind"], repr(r["cv"]), "|", r["requirement"], "want",
                  r["accepted"], "got", r["got"])  # fmt: skip
    if target:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
