"""Compare three confirmation policies on identical, already exposed cases (step 4.2).

A  the frozen Step 4.1 engine (evaluation/baselines/step4_1): free text confirms by default
B  the current engine, but an unclassified mention becomes ``partial``
C  the current engine and policy: an unclassified mention is ``insufficient_information``

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\compare_confirmation_policies.py [--out NAME]

Every case was used for tuning or inspected before, so this is a regression comparison and
not an accuracy claim. An existing result file is never overwritten.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evaluation" / "benchmarks" / "reliability_v1"
CONFIG = ROOT / "config" / "matching"
RANK = {"confirmed": 3, "partial": 2, "related": 1}  # every other status shows no support
POLICIES = {"A": "frozen Step 4.1", "B": "unclassified is partial", "C": "positive evidence"}


def worker() -> None:
    """Print the rows of one policy as JSON; the caller selects engine and configuration."""
    sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
    import run_matching_benchmark as matching
    import run_reliability_benchmark as reliability
    from evaluation.semantic import run as semantic

    import ats_engine
    from ats_engine.domain.job import JobDescriptionInput

    # The frozen engine would look for the case files inside its own folder.
    semantic.DATA = ROOT / "evaluation" / "datasets" / "semantic_v1"
    semantic.OUT = ROOT / "evaluation" / "benchmarks" / "semantic_v1"

    bench = reliability.Bench()
    rows = []
    for split in ("dev", "val", "test"):
        data = yaml.safe_load((reliability.DATA / f"{split}.yaml").read_text(encoding="utf-8"))
        for part, run in (("cv", bench.cv_case), ("match", bench.match_case)):
            for case in data[part]:
                run(case)
    for r in bench.rows:
        rows.append({"set": "reliability_v1", "denied": r.get("denied") is True,
                     "text": r["text"], "accepted": r["accepted"], "got": r["got"]})  # fmt: skip
    evidence = dict(valid=bench.evidence[True], total=bench.evidence.total())
    for c in reliability.exposed()["checks"]:
        if not any(e.startswith(("years", "priority")) for e in c["expected"]):
            rows.append({"set": "step4_checks", "denied": True, "text": c["text"],
                         "accepted": c["expected"], "got": c["after"]})  # fmt: skip
    for split in ("dev", "val", "test"):
        for path in sorted((matching.DATA / split / "pairs").glob("*.json")):
            gold = json.loads(path.read_text(encoding="utf-8"))
            service = bench.service
            cv = service.extraction.extract_cv_text(gold["cv_text"], matching.REF)
            if gold["incomplete_cv"]:
                cv = cv.model_copy(update={"is_complete": False})
            job = service.extraction.extract_job(
                JobDescriptionInput(text=gold["job_text"]), matching.REF
            )
            report = service.engine.match(
                cv, job, matching.REF, cv_text=gold["cv_text"], job_text=gold["job_text"]
            )
            mapping, found = matching.align(gold, report, job)
            for q in gold["requirements"]:
                i = q["id"]
                got = found[mapping[i]].status.value if i in mapping else "missing"
                rows.append({"set": "matching_v1", "denied": "state:negated" in q["facets"],
                             "text": f"{gold['id']}:{i}", "accepted": [q["expected"]],
                             "got": got})  # fmt: skip
    print(json.dumps({"engine": str(Path(ats_engine.__file__).parent), "rows": rows,
                      "evidence": evidence}))  # fmt: skip


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    count = Counter(r["got"] for r in rows)
    wanted = [r for r in rows if r["accepted"][0] == "confirmed"]
    right = sum(r["got"] == "confirmed" for r in wanted)
    false = sum(r["got"] == "confirmed" and "confirmed" not in r["accepted"] for r in rows)
    lost = sum(r["got"] not in r["accepted"] for r in wanted)
    best = [
        (r["accepted"][0] if r["got"] in r["accepted"] else r["got"], r["accepted"][0])
        for r in rows
    ]
    f1 = [
        2 * sum(p == g == s for p, g in best)
        / (sum(p == s for p, _ in best) + sum(g == s for _, g in best))
        for s in {g for _, g in best}
    ]  # fmt: skip
    precision = right / (right + false) if right + false else 0.0
    recall = right / (right + lost) if right + lost else 0.0

    def rate(x: float) -> float:
        return round(100 * x, 2)

    return {
        "decisions": n,
        "confirmed_precision": rate(precision),
        "confirmed_recall": rate(recall),
        "confirmed_f1": rate(2 * precision * recall / (precision + recall)) if right else 0.0,
        "false_confirmed": false,
        "denied_but_confirmed": sum(r["denied"] and r["got"] == "confirmed"
                                    and "confirmed" not in r["accepted"] for r in rows),
        # any decision below every accepted one, not only a lost confirmation
        "false_downgrade": sum(
            RANK.get(r["got"], 0) < min(RANK.get(a, 0) for a in r["accepted"]) for r in rows
        ),
        "confirmed_downgraded": lost,
        "macro_f1": rate(sum(f1) / len(f1)),
        "insufficient_information_rate": rate(count["insufficient_information"] / n),
        "partial_rate": rate(count["partial"] / n),
        "confirmation_coverage": rate(count["confirmed"] / n),
        "abstention_rate": rate((count["insufficient_information"] + count["ambiguous"]) / n),
        "positives_preserved": f"{right}/{len(wanted)}",
    }  # fmt: skip


def run(policy: str, scratch: Path) -> dict[str, Any]:
    env = os.environ | {"PYTHONIOENCODING": "utf-8"}
    if policy == "A":
        env["PYTHONPATH"] = str(ROOT / "evaluation" / "baselines" / "step4_1" / "src")
    if policy == "B":
        text = (CONFIG / "v1.1.0.yaml").read_text(encoding="utf-8")
        old = "unclassified_only: insufficient_information"
        assert text.count(old) == 3
        (scratch / "v1.1.0.yaml").write_text(
            text.replace(old, "unclassified_only: partial"), encoding="utf-8"
        )
        env["ATS_MATCHING_CONFIG_DIR"] = str(scratch)
    done = subprocess.run(
        [sys.executable, __file__, "--worker"], env=env, cwd=ROOT, check=True,
        stdout=subprocess.PIPE, encoding="utf-8",
    )  # fmt: skip
    result: dict[str, Any] = json.loads(done.stdout.splitlines()[-1])
    assert ("step4_1" in result["engine"]) == (policy == "A"), result["engine"]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--out", help="write results under this name")
    args = parser.parse_args()
    if args.worker:
        worker()
        return 0
    target = OUT / args.out / "results.json" if args.out else None
    if target and target.exists():
        sys.exit(f"{target} exists; results are never overwritten")
    with tempfile.TemporaryDirectory() as scratch:
        got = {p: run(p, Path(scratch)) for p in POLICIES}
    cases = {p: [(r["text"], r["accepted"]) for r in g["rows"]] for p, g in got.items()}
    assert cases["A"] == cases["B"] == cases["C"], "the policies saw different cases"
    names = sorted({r["set"] for r in got["A"]["rows"]})
    result = {
        "label": "exposed regression, synthetic, not human-reviewed",
        "policies": POLICIES,
        "metrics": {
            s: {p: metrics([r for r in g["rows"] if r["set"] == s]) for p, g in got.items()}
            for s in names
        },
        "evidence_reliability_v1": {p: g["evidence"] for p, g in got.items()},
        "different_decisions": [
            {"set": a["set"], "text": a["text"], "accepted": a["accepted"],
             "A": a["got"], "B": b["got"], "C": c["got"]}
            for a, b, c in zip(*(got[p]["rows"] for p in POLICIES), strict=True)
            if len({a["got"], b["got"], c["got"]}) > 1
        ],
    }  # fmt: skip
    for s in names:
        print(f"\n{s}")
        for key in result["metrics"][s]["A"]:  # type: ignore[index]
            print(f"  {key:32}", *(f"{result['metrics'][s][p][key]!s:>10}" for p in POLICIES))  # type: ignore[index]
    print("\nevidence", result["evidence_reliability_v1"])
    if target:
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
