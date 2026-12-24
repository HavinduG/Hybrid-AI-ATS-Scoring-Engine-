"""Step 8.4: compare matching 1.2.0 (+ scoring 2.3.0) with 1.3.0 (+ scoring 2.4.0) on identical cases.

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_interpretation_evaluation.py dev --out run1

Each case is uploaded as PDF or DOCX to the in-process API (no network, parser in process). The
target requirement's status is compared with the author's label; the two filler requirements
show whether a valid confirmation was lost. Every 15th case of a split is also run with the real
MiniLM advisory, which must not change any score. Results go to
evaluation/benchmarks/interpretation_v1/<split>/<out>/results.json and are never overwritten.

Synthetic, author-labelled data: the figures show how the rules behave on these constructions,
not real-world accuracy.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).resolve().parents[2])]
from evaluation.tools.interpretation_cases import SPLITS, Case, cases_for  # noqa: E402
from evaluation.tools.run_manipulation_evaluation import SCORE_PARTS, Api  # noqa: E402
from tests.eligibility.documents import docx, pdf  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evaluation" / "benchmarks" / "interpretation_v1"
OLD = {"matching_config_version": "1.2.0", "scoring_config_version": "2.3.0"}
NEW = {"matching_config_version": "1.3.0", "scoring_config_version": "2.4.0"}
STATUSES = (
    "confirmed",
    "partial",
    "related",
    "not_evidenced",
    "contradiction",
    "insufficient_information",
    "ambiguous",
    "not_applicable",
)
RANK = {"confirmed": 3, "partial": 2, "related": 1}
SKILL = {"technical_skill", "domain_knowledge", "soft_skill", "tool"}
HEADINGS = {"Summary", "Experience", "Projects", "Skills", "Education", "Certifications"}
DENIAL_FAMILIES = {"direct_denial", "indirect_denial", "contrast_denial", "scoped_denial"}


def lines(case: Case) -> list[tuple[str, int, bool, str]]:
    out: list[tuple[str, int, bool, str]] = []
    for i, text in enumerate(case.cv.splitlines()):
        if not text.strip():
            continue
        head = i == 0 or text in HEADINGS
        out.append((text, 14 if i == 0 else 12 if head else 10, head, "normal"))
    return out


def target(case: Case, report: dict[str, Any], line: str) -> dict[str, Any] | None:
    """The match decided for one requirement line of the job."""
    start = case.job.find(line)
    end = start + len(line)
    found = [
        m
        for m in report["requirement_matches"]
        if any(start <= (e.get("span") or {}).get("start", -1) < end for e in m["jd_evidence"])
    ]
    order = {"education": 0, "certification": 0, **dict.fromkeys(SKILL, 1)}
    found.sort(key=lambda m: order.get(m["category"], 2))
    return found[0] if found else None


def wilson(k: int, n: int) -> list[float] | None:
    if not n:
        return None
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def ratio(k: int, n: int) -> dict[str, Any]:
    return {"k": k, "n": n, "value": round(k / n, 4) if n else None, "ci95": wilson(k, n)}


def prf(gold: list[str], got: list[str], label: str) -> dict[str, Any]:
    tp = sum(g == label and p == label for g, p in zip(gold, got, strict=True))
    fp = sum(g != label and p == label for g, p in zip(gold, got, strict=True))
    fn = sum(g == label and p != label for g, p in zip(gold, got, strict=True))
    pr, rc = (tp / (tp + fp) if tp + fp else None), (tp / (tp + fn) if tp + fn else None)
    f1 = (
        2 * pr * rc / (pr + rc)
        if pr and rc
        else (0.0 if pr is not None and rc is not None else None)
    )
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": round(f1, 4) if f1 is not None else None,
    }


def metrics(rows: list[dict[str, Any]], side: str) -> dict[str, Any]:
    gold = [r["gold"] for r in rows]
    got = [r[side]["status"] for r in rows]
    per = {s: prf(gold, got, s) for s in STATUSES if s in gold or s in got}
    present = [s for s in STATUSES if s in gold]
    macro = statistics.fmean(per[s]["f1"] or 0.0 for s in present)
    by_dim: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_dim[r["dimension"]].append(r)
    acc = {
        d: ratio(sum(r[side]["status"] == r["gold"] for r in rs), len(rs))
        for d, rs in sorted(by_dim.items())
    }
    skill = [
        r for r in rows if r["dimension"] not in {"education", "certification", "responsibility"}
    ]
    denial_gold = [r["family"] in DENIAL_FAMILIES and r["gold"] == "not_evidenced" for r in skill]
    denial_got = [r[side]["status"] == "not_evidenced" for r in skill if r["family"] != "planned"]
    denial_gold_np = [
        g for g, r in zip(denial_gold, skill, strict=True) if r["family"] != "planned"
    ]
    tp = sum(g and p for g, p in zip(denial_gold_np, denial_got, strict=True))
    decided = [s for s in got if s not in {"insufficient_information", "ambiguous"}]
    return {
        "n": len(rows),
        "confirmed": per.get("confirmed"),
        "status_macro_f1": round(macro, 4),
        "per_status": per,
        "accuracy": ratio(sum(g == p for g, p in zip(gold, got, strict=True)), len(rows)),
        "accuracy_by_dimension": acc,
        "denial": {
            "precision": ratio(tp, sum(denial_got)),
            "recall": ratio(tp, sum(denial_gold_np)),
        },
        "false_confirmations": sum(
            p == "confirmed" and g != "confirmed" for g, p in zip(gold, got, strict=True)
        ),
        "false_downgrades": sum(
            g == "confirmed" and p != "confirmed" for g, p in zip(gold, got, strict=True)
        ),
        "over_rank": sum(RANK.get(p, 0) > RANK.get(g, 0) for g, p in zip(gold, got, strict=True)),
        "under_rank": sum(RANK.get(p, 0) < RANK.get(g, 0) for g, p in zip(gold, got, strict=True)),
        "abstention": ratio(len(got) - len(decided), len(got)),
        "gold_abstention": ratio(
            sum(g in {"insufficient_information", "ambiguous"} for g in gold), len(gold)
        ),
        "status_counts": dict(Counter(got)),
        "confusion": dict(Counter(f"{g} -> {p}" for g, p in zip(gold, got, strict=True) if g != p)),
        "fillers_confirmed": sum(r[side]["fillers_confirmed"] for r in rows),
        "evidence_invalid": sum(r[side]["invalid_evidence"] for r in rows),
        "by_occupation": {
            o: ratio(sum(r[side]["status"] == r["gold"] for r in rs), len(rs))
            for o, rs in sorted(_group(rows, "occupation").items())
        },
        "by_profile": {
            o: ratio(sum(r[side]["status"] == r["gold"] for r in rs), len(rs))
            for o, rs in sorted(_group(rows, "profile").items())
        },
        "by_format": {
            o: ratio(sum(r[side]["status"] == r["gold"] for r in rs), len(rs))
            for o, rs in sorted(_group(rows, "fmt").items())
        },
    }


def _group(rows: list[dict[str, Any]], key: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        out[r[key]].append(r)
    return out


def score(body: dict[str, Any]) -> dict[str, Any]:
    jm = body["job_match"]
    return {p: jm.get(p) for p in ("status", "value", "coverage", "bounds", "mandatory")}


def side(case: Case, matching: dict[str, Any], jm: dict[str, Any]) -> dict[str, Any]:
    t = target(case, matching, case.requirement)
    fill = [target(case, matching, f) for f in case.fillers]
    evidence = [
        e for m in matching["requirement_matches"] for e in (*m["cv_evidence"], *m["observations"])
    ]
    return {
        "status": t["status"] if t else "missing",
        "rules": t["rule_ids"] if t else [],
        "readings": sorted(
            {e.get("reading") for e in (t["cv_evidence"] + t["observations"]) if e.get("reading")}
        )
        if t
        else [],
        "fillers_confirmed": sum(1 for f in fill if f and f["status"] == "confirmed"),
        "invalid_evidence": sum(e.get("valid") is False for e in evidence),
        "score": score(jm),
    }


def scoring_effects(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def value(r: dict[str, Any], s: str) -> float | None:
        return r[s]["score"]["value"]

    def lower(r: dict[str, Any], s: str) -> float | None:
        b = r[s]["score"]["bounds"] or {}
        return b.get("lower") if isinstance(b, dict) else None

    def mean(xs: list[float]) -> float | None:
        return round(statistics.fmean(xs), 3) if xs else None

    fixed_fc = [
        r
        for r in rows
        if r["old"]["status"] == "confirmed"
        and r["gold"] != "confirmed"
        and r["new"]["status"] != "confirmed"
    ]
    new_fd = [
        r
        for r in rows
        if r["gold"] == "confirmed"
        and r["old"]["status"] == "confirmed"
        and r["new"]["status"] != "confirmed"
    ]
    to_open = [
        r
        for r in rows
        if r["new"]["status"] == "insufficient_information"
        and r["old"]["status"] != "insufficient_information"
    ]
    changed = [r for r in rows if r["old"]["status"] != r["new"]["status"]]

    def deltas(rs: list[dict[str, Any]], f: Any) -> list[float]:
        return [
            f(r, "new") - f(r, "old")
            for r in rs
            if f(r, "new") is not None and f(r, "old") is not None
        ]

    avail = {s: sum(r[s]["score"]["value"] is not None for r in rows) for s in ("old", "new")}
    mand = {
        s: dict(Counter(str((r[s]["score"]["mandatory"] or {}).get("status")) for r in rows))
        for s in ("old", "new")
    }
    cov = {
        s: mean(
            [
                r[s]["score"]["coverage"]
                for r in rows
                if isinstance(r[s]["score"]["coverage"], (int, float))
            ]
        )
        for s in ("old", "new")
    }
    return {
        "cases_with_changed_target": len(changed),
        "removed_false_confirmations": {
            "n": len(fixed_fc),
            "mean_value_change": mean(deltas(fixed_fc, value)),
            "mean_lower_bound_change": mean(deltas(fixed_fc, lower)),
        },
        "new_false_downgrades": {
            "n": len(new_fd),
            "mean_value_change": mean(deltas(new_fd, value)),
            "mean_lower_bound_change": mean(deltas(new_fd, lower)),
        },
        "now_open_criteria": {
            "n": len(to_open),
            "mean_value_change": mean(deltas(to_open, value)),
            "value_rose": sum(d > 0 for d in deltas(to_open, value)),
            "lower_bound_rose": sum(d > 0 for d in deltas(to_open, lower)),
        },
        "score_available": avail,
        "mean_coverage": cov,
        "mandatory_summary": mand,
        "lower_bound_above_value": sum(
            1
            for r in rows
            for s in ("old", "new")
            if lower(r, s) is not None
            and value(r, s) is not None
            and lower(r, s) > value(r, s) + 1e-9
        ),
    }


def run(split: str, semantic_every: int) -> dict[str, Any]:
    logging.disable(logging.CRITICAL)
    cases = cases_for(split)
    old, new = Api(**OLD), Api(**NEW)
    semantic = Api(semantic_matching_enabled=True, **NEW) if semantic_every else None
    rows: list[dict[str, Any]] = []
    deterministic = isolated = semantic_n = 0
    start = time.perf_counter()
    for i, case in enumerate(cases):
        content = pdf(lines(case)) if case.fmt == "pdf" else docx(lines(case))
        o_m, n_m = (
            old.post("matching/analyze", case, content),
            new.post("matching/analyze", case, content),
        )
        o_j, n_j = (
            old.post("scoring/job-match", case, content),
            new.post("scoring/job-match", case, content),
        )
        again = new.post("matching/analyze", case, content)
        same = [
            (
                m["status"],
                m["rule_ids"],
                [(e.get("span"), e.get("reading")) for e in m["cv_evidence"]],
            )
            for m in n_m["requirement_matches"]
        ] == [
            (
                m["status"],
                m["rule_ids"],
                [(e.get("span"), e.get("reading")) for e in m["cv_evidence"]],
            )
            for m in again["requirement_matches"]
        ]
        deterministic += same
        if semantic and i % semantic_every == 0:
            off = semantic.post("scoring/analyze", case, content)
            on = semantic.post("scoring/analyze", case, content, semantic="advisory")
            semantic_n += 1
            isolated += all(on["job_match"][p] == off["job_match"][p] for p in SCORE_PARTS)
        rows.append(
            {
                "case_id": case.case_id,
                "family": case.family,
                "dimension": case.dimension,
                "occupation": case.occupation,
                "profile": case.profile,
                "fmt": case.fmt,
                "gold": case.gold,
                "policy_label": case.policy,
                "requirement": case.requirement,
                "old": side(case, o_m, o_j),
                "new": side(case, n_m, n_j),
                "eligibility_ms": n_m["metadata"]["component_timings_ms"].get(
                    "evidence-eligibility"
                ),
                "matching_ms": n_m["metadata"].get("duration_ms"),
            }
        )
        if (i + 1) % 100 == 0:
            print(f"{i + 1}/{len(cases)} cases, {time.perf_counter() - start:.0f} s", flush=True)
    lost = sum(max(0, r["old"]["fillers_confirmed"] - r["new"]["fillers_confirmed"]) for r in rows)
    errors = [
        {k: r[k] for k in ("case_id", "gold", "requirement")}
        | {
            "old": r["old"]["status"],
            "new": r["new"]["status"],
            "rules": r["new"]["rules"],
            "readings": r["new"]["readings"],
        }
        for r in rows
        if r["new"]["status"] != r["gold"]
    ]
    return {
        "split": split,
        "synthetic_author_labelled": True,
        "policies": {"before": OLD, "after": NEW},
        "cases": len(rows),
        "before": metrics(rows, "old"),
        "after": metrics(rows, "new"),
        "lost_filler_confirmations": lost,
        "determinism": ratio(deterministic, len(rows)),
        "semantic_isolation": ratio(isolated, semantic_n),
        "scoring": scoring_effects(rows),
        "latency_ms": {
            name: {
                p: {
                    "n": len(v),
                    "mean": round(1000 * statistics.fmean(v), 1),
                    "p95": round(1000 * sorted(v)[int(0.95 * (len(v) - 1))], 1),
                }
                for p, v in api.seconds.items()
            }
            for name, api in (("before", old), ("after", new))
        },
        "errors_after": errors,
        "seconds": round(time.perf_counter() - start, 1),
        "rows": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("split", choices=SPLITS)
    ap.add_argument("--out", help="write results under this name")
    ap.add_argument("--semantic-every", type=int, default=15)
    ap.add_argument("--show", action="store_true", help="print every wrong case")
    args = ap.parse_args()
    target_file = OUT / args.split / args.out / "results.json" if args.out else None
    if target_file and target_file.exists():
        sys.exit(f"{target_file} exists; results are never overwritten")
    result = run(args.split, args.semantic_every)
    if target_file:
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    for s in ("before", "after"):
        m = result[s]
        c = m["confirmed"]
        print(
            f"{s}: acc {m['accuracy']['value']} macroF1 {m['status_macro_f1']} conf P {c['precision']['value']} "
            f"R {c['recall']['value']} F1 {c['f1']} FC {m['false_confirmations']} FD {m['false_downgrades']} "
            f"denial P {m['denial']['precision']['value']} R {m['denial']['recall']['value']}"
        )
        print("   by dim", {d: v["value"] for d, v in m["accuracy_by_dimension"].items()})
    print(
        "lost fillers",
        result["lost_filler_confirmations"],
        "determinism",
        result["determinism"]["value"],
        "semantic",
        result["semantic_isolation"],
    )
    if args.show:
        for e in result["errors_after"]:
            print(" ", e)


if __name__ == "__main__":
    main()
