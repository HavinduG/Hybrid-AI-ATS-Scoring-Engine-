"""Score the known compatibility documents: distribution, oracle comparison, sensitivity, time.

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_compatibility_scoring.py
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_compatibility_scoring.py --save run1

Diagnostic only. All documents were made by the author of the engine and were seen before. There
is no human judgement of a score anywhere, so nothing here is an accuracy. Saved results are
never replaced. No weight or threshold was chosen with these numbers.

Oracle
    The same calculation with findings that were written down by hand instead of found: a
    labelled concrete problem breaks its criterion, a labelled risk leaves it open, everything
    else that applies to the file type is met. The differences show what errors and open checks
    of the analysis do to a score. Labels and engine have the same author.
"""

from __future__ import annotations

import argparse
import copy
import json
import platform
import random
import statistics
import time
import tracemalloc
from collections import Counter
from pathlib import Path
from typing import Any

import measure_compatibility_performance as documents_for_speed
import run_compatibility_benchmark as v1
import yaml

from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.domain.compatibility import ATSCompatibilityReport
from ats_engine.domain.scoring import (
    CriterionState,
    ScoreCriterion,
    ScoreResult,
    ScoreStatus,
    ScoreType,
)
from ats_engine.extraction.service import ExtractionService
from ats_engine.scoring.aggregation import calculate_score
from ats_engine.scoring.compatibility import POLICY_VERSION, CompatibilityScorer
from ats_engine.scoring.policy import ScoringPolicy

DATASETS = v1.ROOT / "evaluation" / "datasets"
RESULTS = v1.ROOT / "evaluation" / "benchmarks" / "compatibility_score_v1"
SPLITS = ("compatibility_v1/development", "compatibility_v1/validation", "compatibility_v1/test",
          "compatibility_v2/development", "compatibility_v2/heldout", "compatibility_v2/corrected")  # fmt: skip
RAW = yaml.safe_load(
    (v1.ROOT / "config" / "scoring" / f"v{POLICY_VERSION}.yaml").read_text(encoding="utf-8")
)
POLICY = ScoringPolicy.model_validate(RAW)
CRITERIA = list(RAW["compatibility"]["scoring"]["criteria"])
SCORER = CompatibilityScorer()
E = CriterionState.EVALUATED

# Written by hand from the descriptions of the labels, not from results of the engine.
CAUSE = {problem: cause for cause, problem in v1.PROBLEM.items()} | {
    "no_headings": "section_headings",
    "uncommon_heading": "section_headings",
    "empty_section": "section_headings",
    "contact_unreadable": "contact_details",
}
NEVER_IN = {
    "pdf": {"text_in_graphics", "text_in_notes"},
    "docx": {"text_as_outlines", "column_order", "duplicate_text", "page_failed"},
}
NO_SCORE = {"no_readable_text": ScoreStatus.INSUFFICIENT_INFORMATION,
            "file_damaged": ScoreStatus.UNAVAILABLE,
            "password_protected": ScoreStatus.UNAVAILABLE}  # fmt: skip
# The skills of this CV exist only in a picture. The labels call that undecided for the engine.
KNOWN_BY_HAND = {"compatibility_v2/heldout/fin-skills-as-picture": "scanned_pages"}


def ideal(split: str, label: dict[str, Any]) -> ScoreResult:
    problems = {p["key"]: p["concrete"] for p in label["problems"]}
    withheld = next(((NO_SCORE[k], [k]) for k in problems if k in NO_SCORE), None)
    broken = {CAUSE[k] for k, concrete in problems.items() if concrete and k in CAUSE}
    if hand := KNOWN_BY_HAND.get(f"{split}/{label['doc_id']}"):
        broken.add(hand)
    open_ = {CAUSE[k] for k, concrete in problems.items() if not concrete and k in CAUSE}
    absent = set(NEVER_IN[label["file"].rsplit(".", 1)[1]])
    absent |= set() if label["features"]["tables"] else {"table_text"}
    absent |= {"contact_details"} if "contact_missing" in problems else set()
    absent |= set() if "experience" in label["sections"] else {"detached_dates"}
    criteria = []
    for cause in CRITERIA:
        state, credit = E, 1.0
        if cause in broken:
            credit = 0.0
        elif cause in absent:
            state, credit = CriterionState.NOT_APPLICABLE, None
        elif cause in open_:
            state, credit = CriterionState.UNKNOWN, None
        criteria.append(
            ScoreCriterion(
                criterion_id=cause,
                category=POLICY.compatibility.category_of_cause(cause).value,
                state=state, credit=credit, reason="written by hand",
            )
        )  # fmt: skip
    return calculate_score(ScoreType.ATS_COMPATIBILITY, criteria, POLICY, withheld=withheld)


def brief(result: ScoreResult) -> dict[str, Any]:
    assert result.coverage
    by_credit: dict[str, list[str]] = {"broken": [], "open": []}
    for c in result.contributions:
        if c.criterion.credit == 0:
            by_credit["broken"].append(c.criterion.criterion_id)
        elif c.criterion.credit is None and c.applied_weight:
            by_credit["open"].append(c.criterion.criterion_id)
    return {
        "score": None if result.value is None else round(result.value, 3),
        "status": result.status.value,
        "coverage": None if result.coverage.ratio is None else round(result.coverage.ratio, 4),
        "bounds": result.bounds and [round(result.bounds.lower, 3), round(result.bounds.upper, 3)],
        **by_credit,
    }


def load() -> list[dict[str, Any]]:
    settings = Settings(_env_file=None, parser_isolation=ParserIsolation.IN_PROCESS)  # type: ignore[call-arg]
    analyzer = CompatibilityAnalyzer(settings, ExtractionService(settings))
    rows = []
    for split in SPLITS:
        folder = DATASETS / split
        for label in json.loads((folder / "labels.json").read_text(encoding="utf-8"))["documents"]:
            path = folder.parent / label["file"]
            rows.append({"split": split, "label": label,
                         "report": analyzer.analyze_upload(path.name, path.read_bytes())})  # fmt: skip
    return rows


def compare(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        found, hand = SCORER.score(row["report"], POLICY), ideal(row["split"], row["label"])
        a, b = brief(found), brief(hand)
        out.append({
            "document": f"{row['split']}/{row['label']['doc_id']}",
            "engine": a,
            "oracle": b,
            "excluded": [e.root_cause_id for e in found.excluded_findings],
            "categories": {c.name: c.raw_value for c in found.components},
            "missed_failures": sorted({*b["broken"]} - {*a["broken"]}),
            "extra_failures": sorted({*a["broken"]} - {*b["broken"]}),
            "extra_open": sorted({*a["open"]} - {*b["open"]}),
            "difference": None
            if found.value is None or hand.value is None
            else round(found.value - hand.value, 3),
        })  # fmt: skip
    return out


def spread(values: list[float]) -> dict[str, float]:
    return {"n": len(values), "min": round(min(values), 2), "median": round(statistics.median(values), 2),
            "mean": round(statistics.fmean(values), 2), "max": round(max(values), 2)}  # fmt: skip


def summarise(rows: list[dict[str, Any]], documents: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [d for d in documents if d["engine"]["score"] is not None]
    both = [d for d in documents if d["difference"] is not None]
    differing = [d for d in both if abs(d["difference"]) > 0.001]
    suffix = {f"{r['split']}/{r['label']['doc_id']}": r["label"]["file"][-4:] for r in rows}
    formats = {"pdf": [d for d in scored if suffix[d["document"]] == ".pdf"],
               "docx": [d for d in scored if suffix[d["document"]] != ".pdf"]}  # fmt: skip
    return {
        "documents": len(documents),
        "status": dict(Counter(d["engine"]["status"] for d in documents)),
        "score": spread([d["engine"]["score"] for d in scored]),
        "score_of_100": sum(d["engine"]["score"] == 100 for d in scored),
        "coverage": {k: spread([d["engine"]["coverage"] for d in v]) for k, v in formats.items()},
        "by_number_of_failures": {
            str(n): spread([d["engine"]["score"] for d in scored if len(d["engine"]["broken"]) == n])
            for n in sorted({len(d["engine"]["broken"]) for d in scored})
        },
        "broken_criteria": dict(Counter(x for d in scored for x in d["engine"]["broken"]).most_common()),
        "open_criteria": dict(Counter(x for d in scored for x in d["engine"]["open"]).most_common()),
        "rule_findings": sum(len(r["report"].rules) and sum(x.root_cause_id is not None for x in r["report"].rules) for r in rows),
        "root_causes": sum(len(r["report"].issues) for r in rows),
        "oracle": {
            "both_have_a_score": len(both),
            "absolute_difference": spread([abs(d["difference"]) for d in both]),
            "same_score": len(both) - len(differing),
            "different_availability": [
                f"{d['document']}: engine {d['engine']['status']}, oracle {d['oracle']['status']}"
                for d in documents
                if (d["engine"]["score"] is None) != (d["oracle"]["score"] is None)
            ],
            "differences": [
                {k: d[k] for k in ("document", "difference", "missed_failures", "extra_failures", "extra_open")}
                for d in differing
            ],
            "coverage_difference": spread(
                [d["oracle"]["coverage"] - d["engine"]["coverage"] for d in both]
            ),
            "missed_failures": sum(len(d["missed_failures"]) for d in both),
            "extra_failures": sum(len(d["extra_failures"]) for d in both),
        },
    }  # fmt: skip


# ----------------------------------------------------------------------- sensitivity
def variant(change: Any) -> ScoringPolicy:
    raw = copy.deepcopy(RAW)
    change(raw["compatibility"])
    return ScoringPolicy.model_validate(raw)


def scaled(name: str, factor: float) -> ScoringPolicy:
    def change(part: dict[str, Any]) -> None:
        weights = {k: c["weight"] for k, c in part["categories"].items()}
        new = weights[name] * factor
        rest = (1 - new) / (1 - weights[name])
        for k, c in part["categories"].items():
            c["weight"] = new if k == name else weights[k] * rest

    return variant(change)


def sensitivity(rows: list[dict[str, Any]]) -> dict[str, Any]:
    reports: list[ATSCompatibilityReport] = [r["report"] for r in rows]
    base = [SCORER.score(r, POLICY).value for r in reports]

    def against(policy: ScoringPolicy) -> dict[str, Any]:
        new = [SCORER.score(r, policy).value for r in reports]
        pairs = [(a, b) for a, b in zip(base, new, strict=True) if a is not None and b is not None]
        pairs_of_pairs = [(x, y) for i, x in enumerate(pairs) for y in pairs[:i]]
        return {
            "with_score": sum(b is not None for b in new),
            "largest_change": round(max(abs(a - b) for a, b in pairs), 2),
            "reversed_order_of_two_documents": sum(
                (x[0] - y[0]) * (x[1] - y[1]) < -1e-9 for x, y in pairs_of_pairs
            ),
        }

    def coverage(value: float) -> ScoringPolicy:
        return variant(lambda p: p.update(minimum_coverage=value))

    def need(**values: Any) -> ScoringPolicy:
        return variant(lambda p: p["scoring"]["prerequisites"].update(values))

    def equal(part: dict[str, Any]) -> None:
        for c in part["categories"].values():
            c["weight"] = 0.2

    def by_count(part: dict[str, Any]) -> None:
        for name, c in part["categories"].items():
            own = [x for x in CRITERIA if x in part["root_cause_categories"][name]]
            c["weight"] = len(own) / len(CRITERIA)

    out: dict[str, Any] = {"default": against(POLICY)}
    for name in RAW["compatibility"]["categories"]:
        out[f"{name} -20%"] = against(scaled(name, 0.8))
        out[f"{name} +20%"] = against(scaled(name, 1.2))
    out["equal category weights"] = against(variant(equal))
    out["weights by number of criteria"] = against(variant(by_count))
    for value in (0.3, 0.6, 0.7, 0.8, 0.9, 1.0):
        out[f"minimum coverage {value}"] = against(coverage(value))
    for value in (0.25, 0.4, 0.75):
        out[f"unread page share {value}"] = against(need(maximum_unread_page_share=value))
    for value in (30, 120, 200):
        out[f"minimum words {value}"] = against(need(minimum_words=value))
    return {"policies": out, "price_of_one_failure": prices(), "failures_and_unknowns": mixtures()}


def result_of(states: dict[str, float | None], absent: set[str]) -> ScoreResult:
    return calculate_score(
        ScoreType.ATS_COMPATIBILITY,
        [
            ScoreCriterion(
                criterion_id=c,
                category=POLICY.compatibility.category_of_cause(c).value,
                state=CriterionState.NOT_APPLICABLE if c in absent
                else CriterionState.UNKNOWN if states.get(c, 1.0) is None else E,
                credit=None if c in absent else states.get(c, 1.0),
                reason="synthetic",
            )
            for c in CRITERIA
        ],
        POLICY,
    )  # fmt: skip


def prices() -> dict[str, dict[str, float]]:
    """What one broken criterion costs if everything else is met and known."""
    out: dict[str, dict[str, float]] = {}
    for kind, absent in NEVER_IN.items():
        for c in CRITERIA:
            if c not in absent:
                value = result_of({c: 0.0}, absent | ({"table_text"} - {c})).value
                assert value is not None
                out.setdefault(c, {})[kind] = round(100 - value, 2)
    return out


def mixtures() -> list[dict[str, Any]]:
    """Random sets of broken and open criteria for a PDF, 300 per combination."""
    rng, out = random.Random(7), []
    names = [c for c in CRITERIA if c not in NEVER_IN["pdf"] | {"table_text"}]
    for broken in (0, 1, 2, 4):
        for open_ in (0, 2, 4, 8):
            results = []
            for _ in range(300):
                chosen = rng.sample(names, broken + open_)
                states: dict[str, float | None] = dict.fromkeys(chosen[:broken], 0.0)
                states |= dict.fromkeys(chosen[broken:], None)
                results.append(result_of(states, NEVER_IN["pdf"] | {"table_text"}))
            scores = [r.value for r in results if r.value is not None]
            widths = [r.bounds.upper - r.bounds.lower for r in results if r.bounds]
            out.append({"broken": broken, "open": open_, "without_score": len(results) - len(scores),
                        "score": spread(scores), "width_of_bounds": spread(widths)})  # fmt: skip
    return out


# ------------------------------------------------------------------------------ time
def speed() -> dict[str, Any]:
    settings = Settings(_env_file=None, parser_isolation=ParserIsolation.IN_PROCESS)  # type: ignore[call-arg]
    analyzer = CompatibilityAnalyzer(settings, ExtractionService(settings))
    out = {}
    for name, (file, content) in documents_for_speed.documents().items():
        report = analyzer.analyze_upload(file, content)
        SCORER.score(report, POLICY)
        times = []
        for _ in range(200):
            start = time.perf_counter()
            result = SCORER.score(report, POLICY)
            times.append((time.perf_counter() - start) * 1000)
        tracemalloc.start()
        SCORER.score(report, POLICY)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        out[name] = {
            "median_ms": round(statistics.median(times), 3),
            "maximum_ms": round(max(times), 3),
            "analysis_ms": round(report.metadata.duration_ms["total"], 1),
            "criteria": len(result.contributions),
            "findings": sum(r.root_cause_id is not None for r in report.rules),
            "root_causes": len(report.issues),
            "peak_kib": round(peak / 1024),
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", metavar="NAME")
    args = parser.parse_args()
    target = RESULTS / args.save if args.save else None
    if target and target.exists():
        raise SystemExit(f"{target} exists. Results are never replaced.")
    rows = load()
    documents = compare(rows)
    result = {
        "note": "Known synthetic documents, labels by the author of the engine, uncalibrated "
        "policy. Diagnostic, no accuracy.",
        "policy": POLICY_VERSION,
        "summary": summarise(rows, documents),
        "sensitivity": sensitivity(rows),
        "speed": speed(),
        "python": platform.python_version(),
        "documents": documents,
    }
    if target:
        target.mkdir(parents=True)
        text = json.dumps(result, indent=1, ensure_ascii=False)
        Path(target / "results.json").write_text(text + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "documents"}, indent=1))


if __name__ == "__main__":
    main()
