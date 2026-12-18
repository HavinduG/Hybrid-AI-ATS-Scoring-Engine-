"""Measure denial, context, priority and experience handling on reliability_v1.

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_reliability_benchmark.py dev
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_reliability_benchmark.py dev --show

``--out NAME`` writes evaluation/benchmarks/reliability_v1/NAME/results.json. An existing
result file is never overwritten. The cases are synthetic and not human-reviewed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from ats_engine.core.config import Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "evaluation" / "datasets" / "reliability_v1"
OUT = ROOT / "evaluation" / "benchmarks" / "reliability_v1"
REF = date(2026, 6, 30)
NE, II = "not_evidenced", "insufficient_information"
# code -> (accepted statuses, the first is the label used for the macro-F1; is it denied?)
CODES: dict[str, tuple[list[str], bool | None]] = {
    "D": ([NE], True),
    "S": ([NE, II, "ambiguous"], True),
    "W": (["partial"], None),
    "P": (["confirmed"], False),
    "H": (["confirmed", "partial"], False),
    "L": (["partial"], False),
    "N": ([NE, "partial"], False),
    "U": (["partial"], False),
    "T": ([NE, II], False),
    "X": (["partial", "contradiction", "ambiguous"], True),
}


def ratio(good: int, total: int) -> dict[str, Any]:
    return {"correct": good, "n": total, "rate": round(good / total, 4) if total else None}


class Bench:
    def __init__(self) -> None:
        settings = Settings()
        self.service = MatchingService(settings, ExtractionService(settings))
        self.rows: list[dict[str, Any]] = []
        self.evidence = Counter[bool]()

    def report(self, cv: str, job: str, heading: str = "Requirements") -> Any:
        job = f"Open position\n\n{heading}\n- {job}\n"
        out = self.service.analyze_text(cv, JobDescriptionInput(text=job), REF)
        for m in out.requirement_matches:
            for e in m.cv_evidence:
                self.evidence[e.valid is True and cv[e.span.start : e.span.end] == e.snippet] += 1
        self.evidence[False] += sum(w.code == "MAT-004" for w in out.warnings)
        return out

    def cv_case(self, case: dict[str, Any]) -> None:
        cv = case.get("cv") or f"Summary\n{case['text']}\n"
        profile = self.service.extraction.extract_cv_text(cv, REF).profile
        by_id = {s.skill_id: s for s in profile.skills}
        for key, code in case["expect"].items():
            sid = f"skill:{key}"
            name = self.service.extraction.taxonomy.get(sid).canonical_name
            found = self.report(cv, f"Experience with {name}.").requirement_matches
            status = next(m.status.value for m in found if m.canonical_skill_id == sid)
            accepted, denied = CODES[code] if isinstance(code, str) else (code, None)
            entity = by_id.get(sid)
            contexts = [o.context.value for o in entity.occurrences] if entity else []
            self.rows.append(
                {
                    "part": "cv", "kind": case["kind"], "group": case["group"], "skill": key,
                    "text": case.get("text") or case["cv"], "code": code, "accepted": accepted,
                    "got": status, "denied": denied, "got_denied": "negated" in contexts,
                    "contexts": contexts, "ok": status in accepted,
                }
            )  # fmt: skip

    def jd_case(self, case: dict[str, Any]) -> None:
        found = self.report("Summary\nOffice worker.\n", case["text"]).requirement_matches
        picked = [
            m
            for m in found
            if (m.canonical_skill_id == f"skill:{case['skill']}" if "skill" in case
                else m.category == case["category"])
        ]  # fmt: skip
        got = picked[0].priority if picked else "nothing_extracted"
        applies = not picked or picked[0].status.value != "not_applicable"
        # The old engine expressed "not required" only through not_applicable.
        if not applies:
            got = "not_required"
        self.rows.append(
            {"part": "priority", "group": case["group"], "text": case["text"],
             "accepted": [case["priority"]], "got": got, "ok": got == case["priority"]}
        )  # fmt: skip

    def years_case(self, case: dict[str, Any]) -> None:
        job = JobDescriptionInput(text=f"Open position\n\nRequirements\n- {case['text']}\n")
        reqs = self.service.extraction.extract_job(job, REF).profile.requirements
        exp = next((r.experience for r in reqs if r.experience), None)
        got: Any = None
        if exp is not None:
            got = [exp.min_years, exp.max_years]
            if exp.experience_type == "none_required":
                got = "none_required"
        self.rows.append(
            {"part": "years", "group": case["group"], "text": case["text"],
             "accepted": case["expect"], "got": got, "ok": got == case["expect"]}
        )  # fmt: skip

    def match_case(self, case: dict[str, Any]) -> None:
        duty = case.get("jd_duty")
        found = self.report(
            case["cv"] + "\n", duty or case["jd"], "Responsibilities" if duty else "Requirements"
        ).requirement_matches
        want = "responsibility" if duty else case.get("category", "work_experience")
        if "skill" in case:
            found = [m for m in found if m.canonical_skill_id == f"skill:{case['skill']}"]
        else:
            found = [m for m in found if m.category == want]
        got = found[0].status.value if found else "nothing_extracted"
        self.rows.append(
            {"part": "match", "group": case["group"], "text": duty or case["jd"],
             "cv": case["cv"], "accepted": case["accept"], "got": got,
             "ok": got in case["accept"], "why": found[0].explanation if found else None}
        )  # fmt: skip

    # ------------------------------------------------------------------ metrics
    def metrics(self) -> dict[str, Any]:
        rows = self.rows
        cv = [r for r in rows if r["part"] == "cv"]
        statuses = [r for r in rows if r["part"] in {"cv", "match"}]
        rated = [r for r in cv if r["denied"] is not None]
        tp = sum(r["denied"] and r["got_denied"] for r in rated)
        fp = sum(not r["denied"] and r["got_denied"] for r in rated)
        fn = sum(r["denied"] and not r["got_denied"] for r in rated)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        texts: dict[str, list[bool]] = {}
        for r in rated:
            texts.setdefault(r["text"], []).append(r["denied"] == r["got_denied"])
        several = {t: v for t, v in texts.items() if len(v) > 1}
        confirmed = [r for r in statuses if r["got"] == "confirmed"]
        positive = [r for r in cv if r["code"] == "P"]
        pairs = [(r["accepted"][0], r["accepted"][0] if r["ok"] else r["got"]) for r in statuses]
        labels = sorted({g for g, _ in pairs})
        f1 = []
        for label in labels:
            hit = sum(g == p == label for g, p in pairs)
            f1.append(
                2 * hit / (sum(g == label for g, _ in pairs) + sum(p == label for _, p in pairs))
            )

        def part(name: str) -> dict[str, Any]:
            chosen = [r for r in rows if r["part"] == name]
            return ratio(sum(r["ok"] for r in chosen), len(chosen))

        return {
            "denial": {
                "tp": tp, "fp": fp, "fn": fn, "tn": len(rated) - tp - fp - fn,
                "precision": round(precision, 4), "recall": round(recall, 4),
                "f1": round(2 * precision * recall / (precision + recall), 4) if tp else 0.0,
            },
            "negation_scope_several_skills": ratio(sum(map(all, several.values())), len(several)),
            "confirmed_precision": ratio(sum(r["ok"] for r in confirmed), len(confirmed)),
            "false_confirmed": len([r for r in confirmed if not r["ok"]]),
            "denied_but_confirmed": sum(
                r["denied"] is True and r["got"] == "confirmed" for r in rated
            ),
            "positive_preserved": ratio(sum(r["ok"] for r in positive), len(positive)),
            "priority": part("priority"),
            "experience_constraints": part("years"),
            "numeric_and_other_matching": part("match"),
            "status": {**part("cv"), "macro_f1": round(sum(f1) / len(f1), 4) if f1 else None},
            "evidence_valid": ratio(self.evidence[True], self.evidence.total()),
            "by_kind": {
                k: ratio(sum(r["ok"] for r in cv if r["kind"] == k), n)
                for k, n in sorted(Counter(r["kind"] for r in cv).items())
            },
            "confusion_expected_got": {
                f"{g} -> {p}": n for (g, p), n in sorted(Counter(pairs).items())
            },
            "confusion_priority": {
                f"{g} -> {p}": n
                for (g, p), n in sorted(
                    Counter(
                        (r["accepted"][0], r["got"]) for r in rows if r["part"] == "priority"
                    ).items()
                )
            },
        }  # fmt: skip


def save(target: Path | None, result: dict[str, Any]) -> None:
    if target:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def exposed() -> dict[str, Any]:
    """Step 4 cases (43 denial checks and all sentence pairs) next to their original results.

    Only statuses are recomputed. The similarity numbers do not depend on the rules, so the
    embedding model is not loaded and the original result file is only read.
    """
    sys.path.insert(0, str(ROOT))
    from evaluation.semantic import run as semantic

    semantic.sim = lambda _m, a, _b: [0.0] * len(a)
    rules = semantic.Rules()
    old = json.loads(
        (semantic.OUT / "all-MiniLM-L6-v2" / "results.json").read_text(encoding="utf-8")
    )
    checks = []
    for before, now in zip(old["denials"], semantic.run_denials(None, rules), strict=True):
        assert (before["text"], before["expected"]) == (now["text"], now["expected"])
        checks.append(
            {"text": now["text"], "expected": now["expected"], "before": before["status"],
             "after": now["status"], "ok_before": before["ok"], "ok_after": now["ok"]}
        )  # fmt: skip
    pairs = [
        {"category": r["category"], "requirement": r["requirement"], "evidence": r["evidence"],
         "before": r["deterministic"],
         "after": rules.status(semantic.cv_for(r["category"], r["evidence"]), r["requirement"])}
        for r in old["pairs"]["rows"]
    ]  # fmt: skip
    return {
        "label": "exposed regression",
        "denial_checks": {
            "before": ratio(sum(c["ok_before"] for c in checks), len(checks)),
            "after": ratio(sum(c["ok_after"] for c in checks), len(checks)),
        },
        "pairs_confirmed": {
            when: dict(Counter(p["category"] for p in pairs if "confirmed" in p[when].split(" + ")))
            for when in ("before", "after")
        },
        "checks": checks,
        "pairs": pairs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=("dev", "val", "test", "exposed"))
    parser.add_argument("--out", help="write results under this name")
    parser.add_argument("--show", action="store_true", help="print every wrong case")
    args = parser.parse_args()
    path = DATA / f"{args.split}.yaml"
    target = OUT / args.out / "results.json" if args.out else None
    if target and target.exists():
        sys.exit(f"{target} exists; results are never overwritten")
    if args.split == "exposed":
        result = exposed()
        if args.show:
            for c in result["checks"]:
                if not c["ok_after"]:
                    print(c)
            for p in result["pairs"]:
                if p["before"] != p["after"] or p["category"] == "negation":
                    print(p)
        print(json.dumps({k: result[k] for k in ("denial_checks", "pairs_confirmed")}, indent=1))
        save(target, result)
        return 0
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    bench = Bench()
    for part, run in (
        ("cv", bench.cv_case), ("jd", bench.jd_case), ("years", bench.years_case),
        ("match", bench.match_case),
    ):  # fmt: skip
        for case in data[part]:
            run(case)
    result = {
        "split": args.split,
        "dataset_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "human_reviewed": False,
        "cases": {k: len(v) for k, v in data.items()},
        "metrics": bench.metrics(),
        "rows": bench.rows,
    }
    if args.show:
        for r in bench.rows:
            if not r["ok"] or (r.get("denied") is not None and r["denied"] != r["got_denied"]):
                print(r["part"], r["group"], repr(r["text"]), r.get("skill", ""),
                      "want", r["accepted"], "got", r["got"], r.get("contexts", ""))  # fmt: skip
    print(json.dumps(result["metrics"], indent=1))
    save(target, result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
