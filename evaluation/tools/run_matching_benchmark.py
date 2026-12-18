"""Phase 4 matching benchmark: baselines A/B and engine modes A/B/C on one split.

* oracle_structured (A): gold profiles -> matching engine. Matching logic only.
* oracle_text (B): known-correct text -> extraction -> matching.
* pdf / docx (C): file -> secure parser -> extraction -> matching.
* baseline_a: case-insensitive keyword search of the requirement text in the CV text.
* baseline_b: canonical ids / aliases without context, naive sum of job lengths.

The expected statuses come from the dataset generator. A decision whose requirement was
not extracted counts as wrong (status ``missing``). Usage::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_matching_benchmark.py --split dev
    ... --split test --held-out     (once, after the freeze)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import statistics
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "evaluation" / "datasets" / "matching_v1"
RESULTS = ROOT / "evaluation" / "benchmarks" / "matching_v1"
REF = date(2026, 6, 30)
STATUSES = [
    "confirmed", "partial", "related", "not_evidenced", "contradiction",
    "insufficient_information", "ambiguous", "not_applicable",
]  # fmt: skip
TARGETS = {
    "confirmed_precision": 97, "confirmed_recall": 92, "confirmed_f1": 94, "macro_f1": 90,
    "exact_alias_accuracy": 98, "related_discrimination": 95, "negation_accuracy": 98,
    "general_experience_accuracy": 95, "skill_specific_accuracy": 90, "education_accuracy": 95,
    "certification_accuracy": 95, "group_accuracy": 95, "evidence_validity": 100,
    "consistency": 100,
}  # fmt: skip
_STOP = {
    "a", "an", "and", "at", "experience", "in", "least", "minimum", "must", "of", "or", "the",
    "to", "with", "years", "related", "field", "degree", "fluent",
}  # fmt: skip
Decision = dict[str, Any]  # gold requirement + "got"


# ---------------------------------------------------------------------- alignment
def req_key(r: Any) -> list[Any]:
    """Identity of an extracted requirement, comparable with the gold key."""
    c = r.category.value
    if r.canonical_skill_id:
        return ["skill", r.canonical_skill_id, not r.is_explicit]
    if c == "work_experience" and r.experience is not None:
        e = r.experience
        return ["experience", float(e.min_years or 0), sorted(e.associated_skill_ids)]
    if c == "education":
        return ["education", r.qualification_level]
    if c == "certification":
        return ["certification"]
    if c == "language":
        return ["language", r.language]
    if c == "responsibility":
        return ["duty", r.original_text.strip().rstrip(".")]
    return [c, r.original_text]


def align(gold: dict[str, Any], report: Any, job: Any) -> tuple[dict[str, str], dict[str, Any]]:
    """gold id -> predicted requirement id (first unused with the same key), and matches."""
    free: dict[str, list[str]] = defaultdict(list)
    for r in job.profile.requirements:
        free[json.dumps(req_key(r))].append(r.requirement_id)
    mapping = {}
    for q in gold["requirements"]:
        ids = free.get(json.dumps(q["key"]))
        if not ids and q["key"][0] == "experience":
            # "experience in customer service" may be typed as skill-specific: it is still
            # the same requirement, and its decision is compared like any other.
            same = (k for k, v in free.items() if v and json.loads(k)[:2] == q["key"][:2])
            ids = free.get(next(same, ""))
        if ids:
            mapping[q["id"]] = ids.pop(0)
    return mapping, {m.requirement_id: m for m in report.requirement_matches}


# ---------------------------------------------------------------------- metrics
def pct(a: float, b: float) -> float | None:
    return round(100 * a / b, 2) if b else None


def prf(tp: int, fp: int, fn: int) -> tuple[float | None, float | None, float | None]:
    p, r = pct(tp, tp + fp), pct(tp, tp + fn)
    return p, r, (round(200 * tp / (2 * tp + fp + fn), 2) if tp + fp + fn else None)


def core(rows: list[Decision]) -> dict[str, float | None]:
    tp = sum(d["expected"] == d["got"] == "confirmed" for d in rows)
    fp = sum(d["got"] == "confirmed" != d["expected"] for d in rows)
    fn = sum(d["expected"] == "confirmed" != d["got"] for d in rows)
    p, r, f = prf(tp, fp, fn)
    f1s = []
    for s in STATUSES:
        a = sum(d["expected"] == d["got"] == s for d in rows)
        b = sum(d["got"] == s != d["expected"] for d in rows)
        c = sum(d["expected"] == s != d["got"] for d in rows)
        if a + c:  # averaged over statuses that occur in the gold data
            f1s.append(prf(a, b, c)[2] or 0.0)
    return {
        "confirmed_precision": p,
        "confirmed_recall": r,
        "confirmed_f1": f,
        "accuracy": pct(sum(d["expected"] == d["got"] for d in rows), len(rows)),
        "macro_f1": round(sum(f1s) / len(f1s), 2) if f1s else None,
    }


def accuracy(rows: list[Decision]) -> float | None:
    return pct(sum(d["expected"] == d["got"] for d in rows), len(rows))


def facet(rows: list[Decision], *names: str) -> list[Decision]:
    return [d for d in rows if any(n in d["facets"] for n in names)]


def evaluate(rows: list[Decision], groups: list[Decision]) -> dict[str, Any]:
    skills = [d for d in rows if d["category"] == "technical_skill"]
    absent = facet(skills, "state:absent", "state:third_party")
    out: dict[str, Any] = dict(core(rows))
    out |= {
        "decisions": len(rows),
        "exact_alias_accuracy": accuracy(
            facet(skills, "state:demonstrated", "state:listed", "state:certified")
        ),
        "alias_only_accuracy": accuracy(
            facet(facet(skills, "alias"), "state:demonstrated", "state:listed", "state:certified")
        ),
        "related_discrimination": accuracy(absent),
        "related_recall": accuracy([d for d in skills if d["expected"] == "related"]),
        "negation_accuracy": accuracy(facet(skills, "state:negated", "state:conflict")),
        "context_accuracy": accuracy(
            facet(skills, "state:learning", "state:uncertain", "state:training")
        ),
        "general_experience_accuracy": accuracy(facet(rows, "general")),
        "skill_specific_accuracy": accuracy(facet(rows, "skill_specific")),
        "education_accuracy": accuracy([d for d in rows if d["category"] == "education"]),
        "certification_accuracy": accuracy([d for d in rows if d["category"] == "certification"]),
        "language_accuracy": accuracy([d for d in rows if d["category"] == "language"]),
        "soft_skill_accuracy": accuracy([d for d in rows if d["category"] == "soft_skill"]),
        "responsibility_accuracy": accuracy([d for d in rows if d["category"] == "responsibility"]),
        "group_accuracy": accuracy(groups),
        "missing_requirements": sum(d["got"] == "missing" for d in rows),
    }
    negatives = [d for d in rows if d["expected"] != "confirmed"]
    positives = [d for d in rows if d["expected"] == "confirmed"]
    out["false_positive_rate"] = pct(
        sum(d["got"] == "confirmed" for d in negatives), len(negatives)
    )
    out["false_negative_rate"] = pct(
        sum(d["got"] != "confirmed" for d in positives), len(positives)
    )
    per = {}
    for s in STATUSES:
        a = sum(d["expected"] == d["got"] == s for d in rows)
        b = sum(d["got"] == s != d["expected"] for d in rows)
        c = sum(d["expected"] == s != d["got"] for d in rows)
        per[s] = dict(zip(("precision", "recall", "f1"), prf(a, b, c), strict=True)) | {
            "support": a + c
        }
    out["per_status"] = per
    matrix: dict[str, Counter[str]] = defaultdict(Counter)
    for d in rows:
        matrix[d["expected"]][d["got"]] += 1
    out["confusion"] = {k: dict(sorted(v.items())) for k, v in sorted(matrix.items())}
    for name in ("category", "priority", "domain"):
        values = sorted({d[name] for d in rows})
        out[f"by_{name}"] = {v: core([d for d in rows if d[name] == v]) for v in values}
    return out


def bootstrap(rows: list[Decision], rounds: int = 1000) -> dict[str, list[float]]:
    """95% intervals; whole candidate-job pairs are resampled, not single decisions."""
    by_pair: dict[str, list[Decision]] = defaultdict(list)
    for d in rows:
        by_pair[d["pair"]].append(d)
    ids, rng = sorted(by_pair), random.Random(7)
    samples: dict[str, list[float]] = defaultdict(list)
    for _ in range(rounds):
        drawn = [d for i in rng.choices(ids, k=len(ids)) for d in by_pair[i]]
        for k, v in core(drawn).items():
            if v is not None:
                samples[k].append(v)
    return {
        k: [sorted(v)[int(0.025 * len(v))], sorted(v)[int(0.975 * len(v)) - 1]]
        for k, v in samples.items()
    }


# ---------------------------------------------------------------------- baselines
def baseline_a(gold: dict[str, Any]) -> dict[str, str]:
    cv = gold["cv_text"].casefold()
    tokens = set(re.findall(r"[a-z0-9+#./-]+", cv))
    out = {}
    for q in gold["requirements"]:
        text = q["text"].casefold()
        if q["category"] in {"technical_skill", "soft_skill", "language", "certification"}:
            hit = text in cv
        else:
            wanted = {w.strip(".") for w in re.findall(r"[a-z0-9+#./-]+", text)} - _STOP
            hit = wanted <= tokens
        out[q["id"]] = "confirmed" if hit else "not_evidenced"
    return out


_LEVELS = ["school", "certificate", "diploma", "higher_diploma", "bachelor", "master", "doctorate"]


def baseline_b(gold: dict[str, Any], cv: Any) -> dict[str, str]:
    """Canonical ids without context; jobs' lengths are added up without overlap checks."""
    p = cv.profile
    mentioned = {s.skill_id for s in p.skills}
    months = sum(r.duration.months_estimate or 0 for r in p.employment if r.duration)
    best = max(
        (
            _LEVELS.index(e.qualification_type.value)
            for e in p.education
            if e.qualification_type.value in _LEVELS
        ),
        default=-1,
    )
    names = " | ".join(c.name.casefold() for c in p.certifications)
    langs = {x.language for x in p.languages}
    out = {}
    for q in gold["requirements"]:
        key = q["key"]
        if key[0] == "skill":
            ok = key[1] in mentioned
        elif key[0] == "experience":
            ok = months >= key[1] * 12 and set(key[2]) <= mentioned
        elif key[0] == "education":
            ok = best >= _LEVELS.index(key[1])
        elif key[0] == "certification":
            ok = q["text"].casefold() in names
        elif key[0] == "language":
            ok = key[1] in langs
        else:
            ok = False
        out[q["id"]] = "confirmed" if ok else "not_evidenced"
    return out


# ---------------------------------------------------------------------- running
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=["dev", "val", "test"])
    ap.add_argument("--held-out", action="store_true")
    ap.add_argument("--label", help="write to <split>_<label>/ (exposed re-runs)")
    ap.add_argument("--errors", type=int, default=0, help="print this many errors per mode")
    args = ap.parse_args()
    if args.split == "test" and args.held_out == bool(args.label):
        raise SystemExit("test needs --held-out (once) or --label (exposed regression re-run)")
    out_dir = RESULTS / (f"{args.split}_{args.label}" if args.label else args.split)
    if args.held_out:
        if (out_dir / "results.json").exists():
            raise SystemExit("held-out results exist and are kept unchanged")
        freeze = [sys.executable, str(ROOT / "evaluation/tools/freeze.py"), "verify", "phase4"]
        if subprocess.call(freeze) != 0:
            raise SystemExit("freeze verification failed; refusing the held-out run")

    from ats_engine.core.config import Environment, ParserIsolation, Settings
    from ats_engine.domain.cv import CVExtractionResult
    from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult
    from ats_engine.extraction.service import ExtractionService
    from ats_engine.matching.config import load_matching_config
    from ats_engine.matching.engine import MatchingEngine
    from ats_engine.parsing.service import DocumentParsingService

    settings = Settings(environment=Environment.TEST, parser_isolation=ParserIsolation.IN_PROCESS)
    service = ExtractionService(settings)
    parser = DocumentParsingService(settings)
    engine = MatchingEngine(
        load_matching_config(settings.matching_config_dir, settings.matching_config_version),
        service.taxonomy,
    )

    def stable(report: Any) -> str:
        return json.dumps(
            report.model_dump(
                mode="json", exclude={"metadata": {"duration_ms", "component_timings_ms"}}
            ),
            sort_keys=True,
        )

    modes = ["oracle_structured", "oracle_text", "pdf", "docx"]
    rows: dict[str, list[Decision]] = defaultdict(list)
    grp: dict[str, list[Decision]] = defaultdict(list)
    timing: dict[str, list[float]] = defaultdict(list)
    total_time: dict[str, list[float]] = defaultdict(list)
    evidence: dict[str, Counter[str]] = defaultdict(Counter)
    attribution: dict[str, Counter[str]] = defaultdict(Counter)
    flags = Counter[str]()
    failures: list[str] = []
    for path in sorted((DATA / args.split / "pairs").glob("*.json")):
        gold = json.loads(path.read_text(encoding="utf-8"))
        pid = gold["id"]
        gold_cv = CVExtractionResult.model_validate(gold["cv"])
        gold_job = JobExtractionResult.model_validate(gold["job"])
        reqs = {q["id"]: q | {"pair": pid, "domain": gold["domain"]} for q in gold["requirements"]}
        job_text = gold["job_text"]
        job = service.extract_job(JobDescriptionInput(text=job_text), REF)
        text_cv = service.extract_cv_text(gold["cv_text"], REF)
        if gold["incomplete_cv"]:  # the text of the readable pages of an unreadable CV
            text_cv = text_cv.model_copy(update={"is_complete": False})
        for name, got in (
            ("baseline_a", baseline_a(gold)),
            ("baseline_b", baseline_b(gold, text_cv)),
        ):
            rows[name] += [q | {"got": got[i]} for i, q in reqs.items()]

        previous: dict[str, str] = {}
        for mode in modes:
            t0 = time.perf_counter()
            if mode == "oracle_structured":
                cv, jb, cv_text = gold_cv, gold_job, gold["cv_text"]
            elif mode == "oracle_text":
                cv, jb, cv_text = text_cv, job, gold["cv_text"]
            else:
                source = DATA / args.split / mode / f"{pid}.{mode}"
                if not source.is_file():
                    continue
                try:
                    document = parser.parse_upload(source.name, source.read_bytes())
                except Exception as exc:
                    failures.append(f"{mode}:{pid}:{type(exc).__name__}")
                    rows[mode] += [q | {"got": "missing"} for q in reqs.values()]
                    continue
                cv, jb, cv_text = service.extract_cv(document, REF), job, document.normalized_text
            report = engine.match(cv, jb, REF, cv_text=cv_text, job_text=job_text)
            total_time[mode].append((time.perf_counter() - t0) * 1000)
            timing[mode].append(report.metadata.duration_ms or 0.0)
            again = engine.match(cv, jb, REF, cv_text=cv_text, job_text=job_text)
            evidence[mode]["runs"] += 1
            evidence[mode]["identical"] += stable(report) == stable(again)
            evidence[mode]["invalid_dropped"] += sum(
                int(w.message.split()[0]) for w in report.warnings if w.code == "MAT-004"
            )
            for m in report.requirement_matches:
                for e in (*m.cv_evidence, *m.observations, *m.jd_evidence):
                    base = job_text if e.origin.value == "job_description" else cv_text
                    good = e.span and base[e.span.start : e.span.end] == e.snippet
                    evidence[mode]["spans"] += 1
                    evidence[mode]["valid"] += bool(good)

            mapping, matches = align(gold, report, jb)
            current = {}
            for i, q in reqs.items():
                got = matches[mapping[i]].status.value if i in mapping else "missing"
                current[i] = got
                rows[mode].append(q | {"got": got, "why": matches[mapping[i]].explanation
                                       if i in mapping else "requirement not extracted"})  # fmt: skip
            # The stage at which a decision first becomes wrong.
            for i, q in reqs.items():
                if current[i] == q["expected"]:
                    continue
                if mode == "oracle_structured" or previous.get(f"A{i}") != q["expected"]:
                    stage = "matching_logic"
                elif i not in mapping:
                    stage = "job_extraction"
                elif mode == "oracle_text":
                    hybrid = engine.match(gold_cv, jb, REF)
                    fixed = next(
                        m for m in hybrid.requirement_matches if m.requirement_id == mapping[i]
                    )
                    right = fixed.status.value == q["expected"]
                    stage = "cv_extraction" if right else "job_extraction"
                else:
                    stage = (
                        "parsing" if previous.get(f"B{i}") == q["expected"] else "text_extraction"
                    )
                attribution[mode][stage] += 1
            if mode in {"oracle_structured", "oracle_text"}:
                letter = "A" if mode == "oracle_structured" else "B"
                previous |= {f"{letter}{i}": s for i, s in current.items()}

            by_members = {
                (g.relation, frozenset(g.member_ids)): g.status.value for g in report.group_matches
            }
            ids = {json.dumps(q["key"]): i for i, q in reqs.items()}
            for g in gold["groups"]:
                members = frozenset(mapping.get(ids[json.dumps(k)], "?") for k in g["members"])
                grp[mode].append(
                    {"pair": pid, "expected": g["expected"],
                     "got": by_members.get((g["relation"], members), "missing")}
                )  # fmt: skip
            if mode == "oracle_text":
                found = any(f.kind == "repeated_skill" for f in report.stuffing_flags)
                flags[f"expected_{gold['keyword_stuffing']}_flagged_{found}"] += 1

    manifest = json.loads((DATA / args.split / "manifest.json").read_text(encoding="utf-8"))
    results: dict[str, Any] = {
        "split": args.split,
        "held_out": args.held_out,
        "label": args.label,
        "labels": manifest["labels"],
        "dataset_sha256": manifest["pairs_sha256"],
        "pairs": manifest["pairs"],
        "targets": TARGETS,
        "failures": failures,
        "stuffing_flags": dict(flags),
        "modes": {},
    }
    for mode in ["baseline_a", "baseline_b", *modes]:
        res = evaluate(rows[mode], grp.get(mode, []))
        res["bootstrap_95"] = bootstrap(rows[mode])
        if mode in timing:
            ev = evidence[mode]
            res["evidence_validity"] = pct(ev["valid"], ev["spans"] + ev["invalid_dropped"])
            res["evidence_spans"] = ev["spans"]
            res["consistency"] = pct(ev["identical"], ev["runs"])
            res["error_attribution"] = dict(attribution[mode])
            for label, values in (("matching_ms", timing[mode]), ("total_ms", total_time[mode])):
                res[label] = {
                    "p50": round(statistics.median(values), 2),
                    "p95": round(sorted(values)[int(0.95 * (len(values) - 1))], 2),
                    "max": round(max(values), 2),
                }
        res["errors"] = [
            {k: d.get(k) for k in ("pair", "text", "facets", "expected", "got", "why")}
            for d in rows[mode]
            if d["expected"] != d["got"]
        ] if mode not in {"baseline_a", "baseline_b"} else []  # fmt: skip
        res["group_errors"] = [g for g in grp.get(mode, []) if g["expected"] != g["got"]]
        results["modes"][mode] = res
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(results, indent=1, ensure_ascii=False)
    (out_dir / "results.json").write_text(raw, encoding="utf-8")

    cols = list(results["modes"])
    print(f"split={args.split} pairs={manifest['pairs']} decisions={manifest['requirement_decisions']}"
          f" failures={failures} sha256={hashlib.sha256(raw.encode()).hexdigest()[:16]}")  # fmt: skip
    print(f"{'metric':28}" + "".join(f"{c[:17]:>19}" for c in cols) + f"{'target':>8}")
    for k in [*TARGETS, "accuracy", "context_accuracy", "language_accuracy", "soft_skill_accuracy",
              "responsibility_accuracy", "missing_requirements"]:  # fmt: skip
        values = "".join(f"{results['modes'][c].get(k)!s:>19}" for c in cols)
        print(f"{k:28}{values}{TARGETS.get(k, ''):>8}")
    for mode in modes:
        res = results["modes"][mode]
        print(mode, "attribution", res["error_attribution"], "timing", res["matching_ms"])
        for e in res["errors"][: args.errors]:
            print("  ", e)
        for e in res["group_errors"][: args.errors]:
            print("   GROUP", e)
    print("stuffing", dict(flags))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
