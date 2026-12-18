"""Run the Phase 3 extraction benchmark on one split.

Modes
  A  oracle text      - extraction on the generator's known-correct text
  B  end-to-end       - PDF and DOCX through the secure parser, then extraction

Systems: improved engine, Baseline A (regex + dictionary), Baseline B (spaCy).

Usage::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_extraction_benchmark.py --split dev
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_extraction_benchmark.py --split test --held-out

``--held-out`` refuses to run unless the Phase 3 freeze verifies, and refuses to
overwrite an existing held-out result (the first held-out run is kept unchanged).
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "evaluation" / "baselines"))

DATA = ROOT / "evaluation" / "datasets" / "extraction_v1"
RESULTS = ROOT / "evaluation" / "benchmarks" / "extraction_v1"
COMPONENTS_CV = ["sections", "skills", "employment_relaxed", "employment_exact", "education", "certifications",
                 "projects", "achievements", "languages"]  # fmt: skip


def load_split(split: str) -> list[dict[str, Any]]:
    base = DATA / split
    if not base.is_dir():
        raise SystemExit(f"split {split!r} not generated")
    return [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((base / "annotations").glob("*.json"))
    ]


def fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{100 * v:.1f}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=["dev", "val", "test"])
    ap.add_argument("--held-out", action="store_true")
    ap.add_argument("--skip-baseline-b", action="store_true")
    ap.add_argument(
        "--label",
        default=None,
        help="write to <split>_<label>/ instead of <split>/ (e.g. exposed_regression_phase4); "
        "required to re-run the exposed test split",
    )
    args = ap.parse_args()
    if args.split == "test" and not args.held_out and not args.label:
        raise SystemExit(
            "the test split runs only with --held-out (after the freeze), or with --label for an "
            "exposed regression re-run that never replaces the held-out result"
        )
    if args.held_out and args.label:
        raise SystemExit("--held-out and --label are exclusive")
    out_dir = RESULTS / (f"{args.split}_{args.label}" if args.label else args.split)
    if args.held_out:
        if (out_dir / "results.json").exists():
            raise SystemExit(
                "held-out results already exist; the first held-out result is kept unchanged"
            )
        rc = subprocess.call(
            [sys.executable, str(ROOT / "evaluation" / "tools" / "freeze.py"), "verify", "phase3"]
        )
        if rc != 0:
            raise SystemExit("freeze verification failed; refusing the held-out run")

    t0 = time.perf_counter()
    from extraction_baselines import BaselineA, BaselineB

    from ats_engine.core.config import Environment, ParserIsolation, Settings
    from ats_engine.domain.job import JobDescriptionInput
    from ats_engine.evaluation.extraction_metrics import (
        CVScores,
        JDScores,
        cv_prediction,
        jd_prediction,
        score_cv,
        score_jd,
    )  # fmt: skip
    from ats_engine.extraction.config import load_extraction_config
    from ats_engine.extraction.cv_extractor import CVExtractor
    from ats_engine.extraction.jd_extractor import JobRequirementExtractor
    from ats_engine.extraction.taxonomy import load_taxonomy
    from ats_engine.parsing.service import DocumentParsingService

    import_s = time.perf_counter() - t0
    t1 = time.perf_counter()
    cfg = load_extraction_config(ROOT / "config" / "extraction", "1.0.0")
    tax = load_taxonomy(ROOT / "data" / "taxonomy", "1.0.0")
    taxonomy_load_s = time.perf_counter() - t1
    cv_ex, jd_ex = CVExtractor(cfg, tax), JobRequirementExtractor(cfg, tax)
    canonical = {r.skill_id: r.canonical_name for r in tax.records.values()}
    systems: dict[str, Any] = {"improved": None, "baseline_a": BaselineA(tax)}
    spacy_load_s = None
    if not args.skip_baseline_b:
        b = BaselineB(tax)
        spacy_load_s = b.load_seconds
        systems["baseline_b"] = b
    tmp = Path(tempfile.mkdtemp(prefix="ats-p3-"))
    parser = DocumentParsingService(Settings(_env_file=None, environment=Environment.TEST, temp_dir=tmp,  # type: ignore[call-arg]
                                             parser_isolation=ParserIsolation.IN_PROCESS))  # fmt: skip
    golds = load_split(args.split)
    # NB: modes B use the parser's normalized text for baselines too.
    inputs: dict[str, dict[str, Any]] = {"A": {}, "B_pdf": {}, "B_docx": {}}
    parse_ms: list[float] = []
    failures: dict[str, int] = {}
    for g in golds:
        did = g["doc_id"]
        inputs["A"][did] = (DATA / args.split / "text" / f"{did}.txt").read_text(encoding="utf-8")
        for mode, ext in (("B_pdf", "pdf"), ("B_docx", "docx")):
            path = DATA / args.split / ext / f"{did}.{ext}"
            ts = time.perf_counter()
            try:
                inputs[mode][did] = parser.parse_upload(path.name, path.read_bytes())
            except Exception:
                failures[f"parse_{mode}"] = failures.get(f"parse_{mode}", 0) + 1
                inputs[mode][did] = None
            parse_ms.append((time.perf_counter() - ts) * 1000)

    ref = date.fromisoformat(golds[0]["reference_date"])
    report: dict[str, Any] = {"split": args.split, "held_out": args.held_out, "label": args.label, "documents": len(golds),
                              "reference_date": ref.isoformat(), "systems": {}}  # fmt: skip
    timings: dict[str, list[float]] = {}
    component_ms: dict[str, list[float]] = {}
    per_doc: dict[str, dict[str, Any]] = {}
    for sys_name, system in systems.items():
        for mode in inputs:
            cv_tot, jd_tot = CVScores(), JDScores()
            by_domain: dict[str, CVScores] = {}
            jd_by_domain: dict[str, JDScores] = {}
            by_case: dict[str, CVScores] = {}
            jd_by_case: dict[str, JDScores] = {}
            for g in golds:
                did = g["doc_id"]
                item = inputs[mode][did]
                if item is None:
                    continue
                text = item if isinstance(item, str) else item.normalized_text
                ts = time.perf_counter()
                try:
                    if g["kind"] == "cv":
                        if system is None:
                            res = (
                                cv_ex.extract_text(text, ref)
                                if isinstance(item, str)
                                else cv_ex.extract(item, ref)
                            )
                            pred = cv_prediction(res, text)
                            for k, v in res.metadata.component_timings_ms.items():
                                component_ms.setdefault(k, []).append(v)
                        else:
                            pred = system.cv(text)
                    else:
                        jd_text = text
                        pred = (
                            jd_prediction(jd_ex.extract(JobDescriptionInput(text=jd_text), ref))
                            if system is None
                            else system.jd(jd_text)
                        )
                except Exception:
                    failures[f"{sys_name}_{mode}"] = failures.get(f"{sys_name}_{mode}", 0) + 1
                    traceback.print_exc()
                    continue
                timings.setdefault(f"{sys_name}_{mode}_{g['kind']}", []).append(
                    (time.perf_counter() - ts) * 1000
                )
                if g["kind"] == "cv":
                    sc = score_cv(g, pred, canonical)
                    cv_tot.add(sc)
                    by_domain.setdefault(g["domain"], CVScores()).add(sc)
                    for c in g["difficult_cases"]:
                        by_case.setdefault(c, CVScores()).add(sc)
                    per_doc.setdefault(did, {})[f"{sys_name}_{mode}"] = {
                        "skills_fn": sorted(k for k in {x["skill_id"] for x in g["skills"] if x["asserted"] and x["in_taxonomy"]}
                                            - {p["skill_id"] for p in pred["skills"] if p["asserted"]}),
                        "skills_fp": sorted({p["skill_id"] for p in pred["skills"] if p["asserted"]}
                                            - {x["skill_id"] for x in g["skills"] if x["asserted"]}),
                    }  # fmt: skip
                else:
                    sj = score_jd(g, pred)
                    jd_tot.add(sj)
                    jd_by_domain.setdefault(g["domain"], JDScores()).add(sj)
                    for c in g["difficult_cases"]:
                        jd_by_case.setdefault(c, JDScores()).add(sj)

            def macro(d: dict[str, Any], comp: str) -> float | None:
                vals = [getattr(v, comp).f1 for v in d.values() if getattr(v, comp).f1 is not None]
                return sum(vals) / len(vals) if vals else None

            report["systems"].setdefault(sys_name, {})[mode] = {
                "cv": cv_tot.summary(),
                "jd": jd_tot.summary(),
                "macro_by_domain": {c: macro(by_domain, c) for c in ("skills", "employment_relaxed", "sections")}
                | {"requirements": macro(jd_by_domain, "requirements")},
                "by_domain": {d: {"skills_f1": v.skills.f1, "employment_f1": v.employment_relaxed.f1} for d, v in sorted(by_domain.items())}
                | {f"jd:{d}": {"requirements_f1": v.requirements.f1} for d, v in sorted(jd_by_domain.items())},
                "by_difficult_case": {c: {"skills_f1": v.skills.f1, "employment_f1": v.employment_relaxed.f1,
                                          "context_fp_rate": v.context_fp.value} for c, v in sorted(by_case.items())}
                | {f"jd:{c}": {"requirements_f1": v.requirements.f1, "groups_f1": v.groups.f1,
                               "priority_macro_f1": v.priority_macro_f1()} for c, v in sorted(jd_by_case.items())},
            }  # fmt: skip

    # error-source attribution (improved): what Mode B loses relative to Mode A
    attribution: dict[str, Any] = {}
    for mode in ("B_pdf", "B_docx"):
        lost = gained = 0
        for _did, d in per_doc.items():
            a, b = d.get("improved_A"), d.get(f"improved_{mode}")
            if not a or not b:
                continue
            lost += len(set(b["skills_fn"]) - set(a["skills_fn"]))
            gained += len(set(b["skills_fp"]) - set(a["skills_fp"]))
        attribution[mode] = {
            "skill_misses_caused_by_parsing": lost,
            "skill_false_positives_caused_by_parsing": gained,
        }
    report["error_source_attribution"] = attribution
    # repeatability: improved Mode A twice
    same = 0
    for g in golds:
        txt = inputs["A"][g["doc_id"]]
        if g["kind"] == "cv":
            r1 = cv_ex.extract_text(txt, ref).model_dump(
                mode="json", exclude={"metadata": {"duration_ms", "component_timings_ms"}}
            )
            r2 = cv_ex.extract_text(txt, ref).model_dump(
                mode="json", exclude={"metadata": {"duration_ms", "component_timings_ms"}}
            )
        else:
            r1 = jd_ex.extract(JobDescriptionInput(text=txt), ref).model_dump(
                mode="json", exclude={"metadata": {"duration_ms"}}
            )
            r2 = jd_ex.extract(JobDescriptionInput(text=txt), ref).model_dump(
                mode="json", exclude={"metadata": {"duration_ms"}}
            )
        same += int(r1 == r2)
    report["repeatability"] = {"identical": same, "total": len(golds)}
    report["failures"] = failures
    report["performance"] = {
        "import_seconds": round(import_s, 3),
        "taxonomy_and_config_load_seconds": round(taxonomy_load_s, 3),
        "spacy_model_load_seconds": None if spacy_load_s is None else round(spacy_load_s, 3),
        "parse_ms_median": round(statistics.median(parse_ms), 1) if parse_ms else None,
        "extraction_ms": {k: {"median": round(statistics.median(v), 2), "p95": round(sorted(v)[int(0.95 * (len(v) - 1))], 2),
                              "max": round(max(v), 2), "n": len(v)} for k, v in sorted(timings.items())},
        "improved_component_ms_median": {k: round(statistics.median(v), 3) for k, v in sorted(component_ms.items())},
        "cold_first_document_ms": round(timings.get("improved_A_cv", [0])[0], 2),
        "warm_median_document_ms": round(statistics.median(timings.get("improved_A_cv", [0])[1:] or [0]), 2),
    }  # fmt: skip
    report["environment"] = {"python": platform.python_version(), "platform": platform.platform(),
                             "timestamp": datetime.now(UTC).isoformat(timespec="seconds")}  # fmt: skip
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    # console summary
    lines = [f"split={args.split} docs={len(golds)} failures={failures}"]
    for sys_name in report["systems"]:
        for mode, r in report["systems"][sys_name].items():
            cv, jd = r["cv"], r["jd"]
            lines.append(
                f"{sys_name:11} {mode:7} sec F1 {fmt(cv['sections']['f1'])} | skills P/R/F1 {fmt(cv['skills']['precision'])}/"
                f"{fmt(cv['skills']['recall'])}/{fmt(cv['skills']['f1'])} | emp F1 {fmt(cv['employment_relaxed']['f1'])} "
                f"(exact {fmt(cv['employment_exact']['f1'])}) dates {fmt(cv['dates']['value'])} | edu {fmt(cv['education']['f1'])} "
                f"cert {fmt(cv['certifications']['f1'])} | req P/R/F1 {fmt(jd['requirements']['precision'])}/"
                f"{fmt(jd['requirements']['recall'])}/{fmt(jd['requirements']['f1'])} prio {fmt(jd['priority_macro_f1'])} "
                f"grp {fmt(jd['groups']['f1'])} | ev {fmt(cv['evidence']['value'])}"
            )  # fmt: skip
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
