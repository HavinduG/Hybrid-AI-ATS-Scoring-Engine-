"""Compare the integrated matching modes with the frozen step 4.2 engine (Phase 5.0, step 9).

A  the frozen Step 4.2 engine (evaluation/baselines/step4_2), in its own process
B  the integrated service in deterministic mode
C  + MiniLM candidates (semantic_advisory)
D  + MiniLM and character TF-IDF candidates
E  validated_hybrid: C with the separate, unvalidated experimental status

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.integration --out run1

All cases are synthetic, were used before and carry labels of the engine's author. The numbers
show regressions and retrieval behaviour; they are not an accuracy claim. Nothing is
downloaded, and an existing result folder is never overwritten.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date
from importlib import import_module
from pathlib import Path
from typing import Any

from ats_engine.core.config import PROJECT_ROOT, Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService

Row = dict[str, Any]
OUT = PROJECT_ROOT / "evaluation" / "benchmarks" / "hybrid_v1"
BASELINE = PROJECT_ROOT / "evaluation" / "baselines" / "step4_2" / "src"
MODULE = "evaluation.semantic.integration"
STRATEGIES = {
    "A": "frozen step 4.2 engine",
    "B": "integrated, deterministic",
    "C": "integrated, MiniLM advisory",
    "D": "integrated, MiniLM and character TF-IDF advisory",
    "E": "integrated, validated hybrid (experimental)",
}
REF = date(2026, 6, 30)  # "today" of every data set
KS = (5, 10, 20)
WORKLOADS = {"small": (20, 10), "medium": (50, 25), "large": (100, 50)}
WARM_RUNS = 10


def job_text(requirements: Sequence[str]) -> str:
    return "Open position\n\nRequirements\n" + "".join(f"- {r}\n" for r in requirements)


def decisions_of(report: Any) -> Row:
    """The whole deterministic report without the measured times."""
    out: Row = report.model_dump(mode="json", exclude={"semantic"})
    for key in ("duration_ms", "component_timings_ms"):
        del out["metadata"][key]
    return out


def frozen_worker(path: str) -> None:
    """Strategy A. Runs with PYTHONPATH on the frozen copy; uses nothing that came later."""
    import ats_engine

    where = str(Path(ats_engine.__file__).parent)
    assert "step4_2" in where, where
    settings = Settings()
    service = MatchingService(settings, ExtractionService(settings))
    out = [
        decisions_of(service.analyze_text(cv, JobDescriptionInput(text=job), REF))
        for cv, job in json.loads(Path(path).read_text(encoding="utf-8"))
    ]
    Path(path).write_text(json.dumps(out), encoding="utf-8")


def frozen(texts: list[tuple[str, str]]) -> list[Row]:
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "cases.json"
        path.write_text(json.dumps(texts), encoding="utf-8")
        subprocess.run(
            [sys.executable, "-m", MODULE, "--frozen-worker", str(path)],
            env=os.environ | {"PYTHONPATH": str(BASELINE)}, cwd=PROJECT_ROOT, check=True,
        )  # fmt: skip
        rows: list[Row] = json.loads(path.read_text(encoding="utf-8"))
    return rows


# ---------------------------------------------------------------------- decisions
def labelled_cases() -> list[Row]:
    """CV, job, and how to find the labelled decision in a report."""
    from evaluation.semantic import compare_nli as earlier

    cases = [
        {"set": name, "id": r["id"], "cv": r["cv"], "job": job_text([r["requirement"]]),
         "target": r["target"], "accepted": r["accepted"], "denied": r["denied"]}
        for name, rows in (
            ("nli_v1_pairs", earlier.pair_rows("dev", "val", "test")),
            ("challenge_82", earlier.challenge_rows()),
            ("reliability_v1", earlier.reliability_rows(earlier.Engine())),
        )
        for r in rows
    ]  # fmt: skip
    for path in sorted((earlier.DATASETS / "matching_v1").glob("*/pairs/*.json")):
        gold = json.loads(path.read_text(encoding="utf-8"))
        cases.append(
            {"set": "matching_v1", "id": gold["id"], "cv": gold["cv_text"],
             "job": gold["job_text"], "gold": gold}
        )  # fmt: skip
    return cases


def labelled_decisions(case: Row, report: Any, job: Any, statuses: dict[str, str]) -> list[Row]:
    """One row per labelled requirement, with the status given by ``statuses``."""
    if "gold" in case:
        gold = case["gold"]
        # A parser failure cannot be told through the plain-text interface.
        if gold["incomplete_cv"]:
            return []
        align: Any = import_module("evaluation.tools.run_matching_benchmark").align
        mapping, _ = align(gold, report, job)
        return [
            {"set": case["set"], "id": f"{case['id']}:{q['id']}",
             "denied": "state:negated" in q["facets"], "accepted": [q["expected"]],
             "got": statuses[mapping[q["id"]]] if q["id"] in mapping else "missing"}
            for q in gold["requirements"]
        ]  # fmt: skip
    at = next(
        (m.requirement_id for m in report.requirement_matches
         if case["target"] in (m.category, (m.canonical_skill_id or "")[6:])), None,
    )  # fmt: skip
    got = statuses[at] if at else "nothing_extracted"
    return [{k: case[k] for k in ("set", "id", "denied", "accepted")} | {"got": got}]


def services(model: Any = None) -> dict[str, Callable[[str, str], Any]]:
    """Strategies B to E as functions of CV text and job text."""

    from ats_engine.domain.semantic import MatchingMode as Mode
    from ats_engine.semantic.config import SemanticConfig, load_semantic_config
    from ats_engine.semantic.pipeline import HybridMatchingService

    settings = Settings(semantic_matching_enabled=True, semantic_hybrid_enabled=True)
    matching = MatchingService(settings, ExtractionService(settings))
    config = load_semantic_config(settings.semantic_config_dir, settings.semantic_config_version)
    raw = config.model_dump()
    raw["retrieval"]["lexical"] = True
    with_lexical = SemanticConfig.model_validate(raw)
    raw["retrieval"] |= {"lexical": True, "top_k": 20}
    wide = SemanticConfig.model_validate(raw)

    def runner(chosen: SemanticConfig, mode: Mode) -> Callable[[str, str], Any]:
        service = HybridMatchingService(settings, matching, chosen, model)
        return lambda cv, job: service.analyze(cv, JobDescriptionInput(text=job), REF, mode)

    return {
        "B": runner(config, Mode.DETERMINISTIC),
        "C": runner(config, Mode.SEMANTIC_ADVISORY),
        "D": runner(with_lexical, Mode.SEMANTIC_ADVISORY),
        "E": runner(config, Mode.VALIDATED_HYBRID),
        "wide": runner(wide, Mode.SEMANTIC_ADVISORY),
    }


def squash(text: str) -> str:
    return " ".join(text.casefold().split())


def compare_decisions() -> Row:

    metrics: Any = import_module("evaluation.tools.compare_confirmation_policies").metrics
    cases = labelled_cases()
    before = frozen([(c["cv"], c["job"]) for c in cases])
    settings = Settings()
    extraction = ExtractionService(settings)
    jobs = [extraction.extract_job(JobDescriptionInput(text=c["job"]), REF) for c in cases]
    run = services()
    out: Row = {"documents": dict(Counter(c["set"] for c in cases)), "strategies": {}}
    rows_of: dict[str, list[Row]] = {}
    changed: list[Row] = []
    for key in "BCDE":
        agree = total = identical = 0
        evidence, counts, states = Counter[bool](), Counter[str](), Counter[str]()
        rows: list[Row] = []
        for case, old, job in zip(cases, before, jobs, strict=True):
            report = run[key](case["cv"], case["job"])
            new = decisions_of(report)
            identical += new == old
            pairs = zip(old["requirement_matches"], new["requirement_matches"], strict=True)
            same = [a["status"] == b["status"] for a, b in pairs]
            agree, total = agree + sum(same), total + len(same)
            quoted: list[Any] = [e for m in report.requirement_matches for e in m.cv_evidence]
            statuses = {m.requirement_id: m.status.value for m in report.requirement_matches}
            if key != "B":
                assert report.semantic.status == "completed", report.semantic.reason
                for r in report.semantic.requirements:
                    quoted += r.candidates
                    texts = Counter(squash(c.snippet) for c in r.candidates)
                    counts["candidates"] += len(r.candidates)
                    counts["shown_twice"] += sum(n - 1 for n in texts.values())
                    counts["repeats_joined"] += sum(len(c.repeated_at) for c in r.candidates)
                    states.update(c.state.value for c in r.candidates)
                    if r.experimental:
                        statuses[r.requirement_id] = r.experimental.status.value
                        if r.experimental.changed:
                            changed.append({"id": case["id"], "requirement": r.requirement_text})
            evidence.update(
                e.span is not None and case["cv"][e.span.start : e.span.end] == e.snippet
                for e in quoted
            )
            rows += labelled_decisions(case, report, job, statuses)
        rows_of[key] = rows
        out["strategies"][key] = {
            "reports_identical_to_A": f"{identical}/{len(cases)}",
            "deterministic_status_agreement_with_A": f"{agree}/{total}",
            "evidence_exact": f"{evidence[True]}/{evidence.total()}",
            **counts,
            "candidate_states": dict(states),
        }
    names = list(dict.fromkeys(c["set"] for c in cases))
    out["labelled_status_metrics"] = {
        s: {k: metrics([r for r in rows if r["set"] == s]) for k, rows in rows_of.items()}
        for s in names
    }
    out["experimental_status_changes"] = changed
    out["different_labelled_decisions_B_to_E"] = [
        a | {"E": e["got"]}
        for a, e in zip(rows_of["B"], rows_of["E"], strict=True)
        if a["got"] != e["got"]
    ]
    return out


def compare_fallback(tmp: Path) -> Row:
    """Every pair of matching_v1 with a model folder that is empty."""
    from ats_engine.semantic.models import EmbeddingModel

    run = services(EmbeddingModel(cache=tmp))
    cases = [c for c in labelled_cases() if c["set"] == "matching_v1"]
    right = 0
    for c in cases:
        plain, got = run["B"](c["cv"], c["job"]), run["E"](c["cv"], c["job"])
        s = got.semantic
        right += (
            decisions_of(plain) == decisions_of(got)
            and s.status == "unavailable"
            and bool(s.reason)
            and not s.requirements
            and s.model is None
        )
    return {"correct": f"{right}/{len(cases)}", "files_created": len(list(tmp.iterdir()))}


# ---------------------------------------------------------------------- retrieval
def found_at(rows: list[Row], source: str, kind: str, k: int) -> tuple[float, float]:
    """Macro recall and hit rate over the requirements that have such a passage."""
    got = [
        [r["ranks"][source].get(i, 999) <= k for i in r["labels"][kind]]
        for r in rows
        if r["labels"][kind]
    ]
    return (
        round(statistics.mean(sum(g) / len(g) for g in got), 4),
        round(statistics.mean(any(g) for g in got), 4),
    )


def compare_retrieval() -> tuple[Row, list[Row]]:
    """Through the whole pipeline: one job per requirement, labels matched by position."""
    from evaluation.semantic import compare as step7
    from evaluation.semantic import run as step4

    texts = {d["id"]: d["cv"] for d in step4.read("retrieval")}
    run = services()
    rows: list[Row] = []
    for doc in step7.documents():
        cv = texts.get(doc["cv"]) or "\n".join(p["text"] for p in doc["passages"])
        place = {p["id"]: p for p in doc["passages"]}
        assert all(cv[p["start"] : p["end"]] == p["text"] for p in doc["passages"])
        for req in doc["requirements"]:
            report = run["wide"](cv, job_text([req["text"]]))
            found = [c for r in report.semantic.requirements for c in r.candidates]
            ranks: Row = {"rules": {}, "minilm": {}, "characters": {}}
            for pid, p in place.items():
                spans = [(c, [c.span, *c.repeated_at]) for c in found]
                here = [
                    c
                    for c, at in spans
                    if any(a.start < p["end"] and p["start"] < a.end for a in at)
                ]
                if any("deterministic" in c.sources for c in here):
                    ranks["rules"][pid] = 1
                for name, field in (("minilm", "semantic_rank"), ("characters", "lexical_rank")):
                    best = [getattr(c, field) for c in here if getattr(c, field)]
                    if best:
                        ranks[name][pid] = min(best)
            rows.append(
                {
                    "set": doc["set"],
                    "cv": doc["cv"],
                    "requirement": req["text"],
                    "extracted": len(report.semantic.requirements),
                    "labels": {k: req[k] for k in ("supports", "denies", "hard")},
                    "ranks": ranks,
                    "shown": [
                        {"text": c.snippet, "rank": c.semantic_rank}
                        for c in found
                        if c.semantic_rank and c.semantic_rank <= 3
                    ],
                }
            )
    out: Row = {}
    for name in dict.fromkeys(r["set"] for r in rows):
        part = [r for r in rows if r["set"] == name]
        result: Row = {
            "requirements": len(part),
            "not_extracted_from_the_job": sum(not r["extracted"] for r in part),
            "with_support": sum(bool(r["labels"]["supports"]) for r in part),
            "with_denial": sum(bool(r["labels"]["denies"]) for r in part),
            "support_quoted_by_the_rules": found_at(part, "rules", "supports", 1)[0],
        }
        for source in ("minilm", "characters"):
            for kind in ("supports", "denies"):
                if not result["with_support" if kind == "supports" else "with_denial"]:
                    continue
                for k in KS:
                    recall, hit = found_at(part, source, kind, k)
                    result[f"{source}_{kind}_recall@{k}"] = recall
                    result[f"{source}_{kind}_hit@{k}"] = hit
        wanted = [(r["ranks"], i) for r in part for i in r["labels"]["supports"]]
        result["supports"] = len(wanted)
        # The same reading effort: ten from each retriever, or twenty from MiniLM.
        result["supports_in_minilm_10_or_characters_10"] = sum(
            min(r["minilm"].get(i, 99), r["characters"].get(i, 99)) <= 10 for r, i in wanted
        )
        result["supports_in_minilm_20"] = sum(r["minilm"].get(i, 99) <= 20 for r, i in wanted)
        result["supports_only_in_characters_10"] = sum(
            r["characters"].get(i, 99) <= 10 and i not in r["minilm"] for r, i in wanted
        )
        out[name] = result
    return out, rows


def write_review_sheet(rows: list[Row], path: Path) -> int:
    """Retrieved passages for a person to judge: shuffled by text, no ranks and no labels."""
    cases = sorted(
        {(r["requirement"], " ".join(s["text"].split())) for r in rows if r["set"] == "stress_50"
         for s in r["shown"]},
        key=lambda c: (c[0], c[1]),
    )  # fmt: skip
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(["id", "job_requirement", "cv_passage", "human_relevance",
                      "human_evidence_sufficiency", "human_comments"])  # fmt: skip
        out.writerows([f"R{n:03}", *c, "", "", ""] for n, c in enumerate(cases, start=1))
    return len(cases)


# ---------------------------------------------------------------------- performance
def documents_for_timing() -> dict[str, tuple[bytes, str]]:
    """A DOCX file and a job per workload, from the step 7 lines."""
    import io

    import docx
    from evaluation.semantic import compare as step7

    docs = step7.documents()
    lines = [p["text"] for p in next(d for d in docs if d["set"] == "stress_100")["passages"]]
    needs = list(dict.fromkeys(r["text"] for d in docs for r in d["requirements"]))
    out = {}
    for size, (passages, requirements) in WORKLOADS.items():
        document = docx.Document()
        document.add_heading("Experience", 1)
        document.add_paragraph("Project Officer | Example Ltd | Jan 2015 - Present")
        for line in lines[: passages - 1]:
            document.add_paragraph(line, style="List Bullet")
        buffer = io.BytesIO()
        document.save(buffer)
        out[size] = (buffer.getvalue(), job_text(needs[:requirements]))
    return out


def performance_worker(strategy: str) -> Row:
    """One strategy in a new process, so that memory and the first request are its own."""
    from evaluation.semantic.compare import machine
    from scripts.embedding_model import block_network, drop_file_cache, memory_mb, network_attempts

    from ats_engine.parsing.service import DocumentParsingService
    from ats_engine.semantic.models import get_model

    state = machine()
    files = documents_for_timing()
    start = time.perf_counter()
    run: Any = services()[strategy]
    parser = DocumentParsingService(Settings())
    setup_ms = (time.perf_counter() - start) * 1000
    block_network()
    memory: Row = {"ready": memory_mb()}
    dropped = drop_file_cache((get_model().folder / "model.safetensors").resolve())

    def request(size: str) -> Row:
        content, job = files[size]
        start = time.perf_counter()
        document = parser.parse_upload("cv.docx", content)
        parsed = time.perf_counter()
        report = run(document, job)
        end = time.perf_counter()
        stages: Row = {"parsing": (parsed - start) * 1000}
        if strategy != "B":
            semantic = report.semantic
            assert semantic.status == "completed", semantic.reason
            stages |= {k: v for k, v in semantic.processing.stage_ms.items() if k != "total"}
            stages["evidence_units"] = semantic.retrieval.evidence_units
        stages["requirements"] = len(report.requirement_matches)
        stages["analysis"] = (end - parsed) * 1000
        stages["total"] = (end - start) * 1000
        return stages

    first = request("small")
    memory["after_first_request"] = memory_mb()
    warm = {}
    for size in files:
        request(size)  # not counted
        runs = [request(size) for _ in range(WARM_RUNS)]
        warm[size] = {k: round(statistics.median(r[k] for r in runs), 2) for k in runs[0]} | {
            "total_max": round(max(r["total"] for r in runs), 2)
        }
    memory["end"] = memory_mb()
    return {
        "strategy": strategy,
        "machine_before": state,
        "service_setup_ms": round(setup_ms, 1),
        "model_file_cache_dropped": dropped,
        "first_request_small": {k: round(v, 2) for k, v in first.items()},
        "warm_median": warm,
        "memory": memory,
        "network_attempts": list(network_attempts),
    }


def performance() -> Row:
    out = {}
    for strategy in "BCDE":
        done = subprocess.run(
            [sys.executable, "-m", MODULE, "--performance-worker", strategy],
            cwd=PROJECT_ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8",
        )  # fmt: skip
        out[strategy] = json.loads(done.stdout.strip().splitlines()[-1])
    return {
        "cpu": platform.processor(),
        "python": platform.python_version(),
        "warm_runs": WARM_RUNS,
        "strategies": out,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", help="write a new result folder under this name")
    parser.add_argument("--frozen-worker", help=argparse.SUPPRESS)
    parser.add_argument("--performance-worker", choices=list("BCDE"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.frozen_worker:
        frozen_worker(args.frozen_worker)
        return 0
    if args.performance_worker:
        print(json.dumps(performance_worker(args.performance_worker)))
        return 0
    target: Path | None = OUT / args.out if args.out else None
    if target and target.exists():
        sys.exit(f"{target} exists; results are never overwritten")
    speed = performance()  # first: the other parts would warm up the machine
    retrieval, rows = compare_retrieval()
    with tempfile.TemporaryDirectory() as empty:
        fallback = compare_fallback(Path(empty))
    result = {
        "label": "exposed regression, synthetic, author labels, not human-reviewed",
        "strategies": STRATEGIES,
        "decisions": compare_decisions(),
        "retrieval_through_the_pipeline": retrieval,
        "fallback_without_a_model": fallback,
        "performance": speed,
    }
    print(json.dumps(result, indent=1, ensure_ascii=False))
    if target:
        target.mkdir(parents=True)
        for name, data in (("results", result), ("retrieval_rows", rows)):
            (target / f"{name}.json").write_text(
                json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        write_review_sheet(rows, target / "retrieval_human_review.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
