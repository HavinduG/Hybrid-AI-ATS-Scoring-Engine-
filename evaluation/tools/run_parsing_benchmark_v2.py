"""Phase 2.1 parsing benchmark: several extraction strategies on identical datasets.

Usage (from the project root)::

    $env:PYTHONIOENCODING = "utf-8"
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_parsing_benchmark_v2.py --label dev
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_parsing_benchmark_v2.py --label heldout --datasets test

Systems (all on the same documents):

* ``pdfplumber``: ``page.extract_text()`` (PDF); python-docx paragraphs then tables (DOCX).
* ``pypdf``: ``PdfReader.extract_text()`` (PDF only; content-stream order).
* ``phase2``: the frozen Phase 2 parser (evaluation/baselines/phase2, config 1.0.0).
* ``geometric`` / ``content_stream`` / ``hybrid``: the current parser with parsing
  config 1.1.0 and the given reading-order strategy. ``production`` names whichever
  strategy config 1.1.0 selects.

Datasets: ``v1_development`` (parsing-v1 validation, used for Phase 2 development),
``regression`` (parsing-v1 test, exposed in Phase 2), ``development``, ``validation``,
``test`` (parsing-v2; the test split is only evaluated when named explicitly) and ``ocr``.

Writes evaluation/benchmarks/results/parsing_v2_<label>_<timestamp>.json and
evaluation/metrics_reports/parsing_v2_<label>.md. Nothing is excluded: failures count
with empty text. Drawing-order variants are reported separately from unique documents.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_parsing_benchmark import (  # noqa: E402
    baseline_text,
    predicted_labels,
    pypdf_text,
    run_security,
    text_metrics,
)

from ats_engine import __version__  # noqa: E402
from ats_engine.core.config import ParserIsolation, Settings  # noqa: E402
from ats_engine.core.errors import ATSEngineError  # noqa: E402
from ats_engine.domain.document import ParsedDocument  # noqa: E402
from ats_engine.evaluation.parsing_metrics import (  # noqa: E402
    critical_recall,
    edit_counts,
    eval_normalize,
    set_labels_prf,
)
from ats_engine.parsing.config import ParsingConfig, ReadingOrderStrategy, load_parsing_config  # noqa: E402
from ats_engine.parsing.service import DocumentParsingService  # noqa: E402
from ats_engine.security.file_validation import validate_upload  # noqa: E402

DATASETS = {
    "v1_development": ROOT / "evaluation/datasets/parsing_v1/validation",
    "regression": ROOT / "evaluation/datasets/parsing_v1/test",
    "development": ROOT / "evaluation/datasets/parsing_v2/development",
    "validation": ROOT / "evaluation/datasets/parsing_v2/validation",
    "test": ROOT / "evaluation/datasets/parsing_v2/test",
    "ocr": ROOT / "evaluation/datasets/parsing_v2/ocr",
}
DEFAULT_DATASETS = ("v1_development", "regression", "development", "validation")
RESULTS_DIR = ROOT / "evaluation/benchmarks/results"
REPORTS_DIR = ROOT / "evaluation/metrics_reports"
CONFIG_VERSION = "1.1.0"
STRATEGIES = ("geometric", "content_stream", "hybrid")
SYSTEMS = ("pdfplumber", "pypdf", "phase2", *STRATEGIES)
TARGETS = {
    "cer": 0.01,
    "wer": 0.02,
    "critical_recall": 0.98,
    "reading_order": 0.95,
    "layout_f1": 0.90,
}


def load_docs(name: str) -> list[dict[str, Any]]:
    folder = DATASETS[name]
    docs = []
    for gt_path in sorted((folder / "ground_truth").glob("*.json")):
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        gt["dataset"] = name
        gt["path"] = str(folder / gt["file"])
        gt.setdefault("variant_of", None)
        gt.setdefault("producer", "reportlab" if gt["format"] == "pdf" else "python-docx")
        gt.setdefault("drawing_order", "logical")
        docs.append(gt)
    return docs


def services(settings: Settings) -> dict[str, DocumentParsingService]:
    base = load_parsing_config(settings.parsing_config_dir, CONFIG_VERSION)
    out = {}
    for strategy in STRATEGIES:
        layout = base.layout.model_copy(
            update={"reading_order_strategy": ReadingOrderStrategy(strategy)}
        )
        cfg: ParsingConfig = base.model_copy(update={"layout": layout})
        out[strategy] = DocumentParsingService(settings, cfg)
    return out


def _digest(doc: ParsedDocument) -> str:
    return hashlib.sha256(
        json.dumps(doc.deterministic_view(), sort_keys=True, default=str).encode()
    ).hexdigest()


def found_critical(gt: dict[str, Any], text: str) -> list[str]:
    hyp = eval_normalize(text)
    vals = [eval_normalize(c["value"]) for c in gt["critical_fields"]]
    _, missing = critical_recall(vals, hyp)
    return sorted(set(vals) - set(missing))


def run_parser(
    gt: dict[str, Any], svc: DocumentParsingService, settings: Settings, *, extra: bool
) -> tuple[dict[str, Any], str]:
    path = Path(gt["path"])
    content = path.read_bytes()
    t0 = time.perf_counter()
    try:
        source = validate_upload(path.name, content, settings)
        doc = svc.parse(path, source)
        rec: dict[str, Any] = {"failed": False, "status": doc.status.value}
    except ATSEngineError as exc:
        doc = None
        rec = {"failed": True, "status": "failed", "error": exc.code.value}
    rec["duration_ms"] = (time.perf_counter() - t0) * 1000
    if doc is None:
        rec.update(text_metrics(gt, "", ""))
        rec["status_matches_expected"] = False
        return rec, ""
    rec.update(text_metrics(gt, doc.reading_order_text, doc.normalized_text))
    pred = predicted_labels(doc)
    exp = set(gt["expected_layout_labels"])
    tp, fp, fn = set_labels_prf(exp, pred)
    rec["layout"] = {
        "expected": sorted(exp),
        "predicted": sorted(pred),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }
    rec["status_matches_expected"] = doc.status.value == gt["expected_status_without_ocr"]
    rec["findings"] = sorted({f.rule_id for f in doc.findings})
    rec["ocr_state"] = doc.ocr.state.value
    exp_links = set(gt["expected_hyperlinks"])
    rec["hyperlink_recall"] = (
        len(exp_links & {h.uri for h in doc.hyperlinks}) / len(exp_links) if exp_links else None
    )
    # evidence traceability: share of normalised characters covered by a block span
    # whose source (page + bbox for PDF, block id for DOCX) is recorded
    covered = sum(
        b.norm_end - b.norm_start
        for b in doc.blocks
        if b.block_id and (gt["format"] != "pdf" or (b.bbox is not None and b.page_number))
    )
    letters = len(doc.normalized_text.replace("\n", ""))
    rec["traceable_share"] = min(1.0, covered / letters) if letters else None
    rec["found_critical"] = found_critical(gt, doc.normalized_text)
    page_exp = gt.get("expected_page_classes", {})
    rec["page_class_errors"] = [
        p.page_number
        for p in doc.pages
        if page_exp.get(str(p.page_number)) not in (None, p.classification.value)
    ]
    if extra:
        again = svc.parse(path, source)
        rec["repeatable"] = _digest(doc) == _digest(again)
        tracemalloc.start()
        with contextlib.suppress(ATSEngineError):
            svc.parse(path, source)
        rec["peak_python_alloc_kib"] = tracemalloc.get_traced_memory()[1] / 1024
        tracemalloc.stop()
    return rec, doc.normalized_text


def run_phase2(docs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    worker = Path(__file__).resolve().parent / "phase2_worker.py"
    proc = subprocess.run(
        [sys.executable, str(worker)],
        input=json.dumps([d["path"] for d in docs]),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=3600,
    )
    return {o["path"]: o for o in map(json.loads, proc.stdout.splitlines())}


def run_baseline(gt: dict[str, Any], fn: Callable[[Path], str]) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        text = fn(Path(gt["path"]))
        rec: dict[str, Any] = {"failed": False}
    except Exception as exc:  # baseline failures are recorded, not raised
        text, rec = "", {"failed": True, "error": type(exc).__name__}
    rec["duration_ms"] = (time.perf_counter() - t0) * 1000
    rec.update(text_metrics(gt, text, text))
    rec["found_critical"] = found_critical(gt, text)
    rec["traceable_share"] = 0.0  # plain text: no page / position evidence
    return rec


def run_all(
    docs: list[dict[str, Any]], settings: Settings, production: str
) -> list[dict[str, Any]]:
    svcs = services(settings)
    phase2 = run_phase2(docs)
    records = []
    for gt in docs:
        rec: dict[str, Any] = {
            k: gt[k]
            for k in (
                "doc_id",
                "dataset",
                "split",
                "format",
                "template",
                "categories",
                "producer",
                "drawing_order",
                "variant_of",
            )
        }
        rec["candidate_id"] = gt.get("candidate_id")
        rec["size_bytes"] = Path(gt["path"]).stat().st_size
        rec["pdfplumber"] = run_baseline(gt, baseline_text)
        if gt["format"] == "pdf":
            rec["pypdf"] = run_baseline(gt, pypdf_text)
        p2 = phase2[gt["path"]]
        r2: dict[str, Any] = {
            "failed": p2["failed"],
            "status": p2["status"],
            "duration_ms": p2["duration_ms"],
        }
        r2.update(text_metrics(gt, p2.get("reading_order_text", ""), p2.get("normalized_text", "")))
        if not p2["failed"]:
            exp = set(gt["expected_layout_labels"])
            tp, fp, fn = set_labels_prf(exp, set(p2["labels"]))
            r2["layout"] = {
                "expected": sorted(exp),
                "predicted": p2["labels"],
                "tp": tp,
                "fp": fp,
                "fn": fn,
            }
        r2["status_matches_expected"] = p2["status"] == gt["expected_status_without_ocr"]
        r2["found_critical"] = found_critical(gt, p2.get("normalized_text", ""))
        rec["phase2"] = r2
        texts = {}
        for strategy in STRATEGIES:
            rec[strategy], texts[strategy] = run_parser(
                gt, svcs[strategy], settings, extra=strategy == production
            )
        rec["_norm_text"] = texts[production]
        records.append(rec)
        print(
            f"{gt['doc_id']:16s} "
            + " ".join(
                f"{s}={rec[s]['normalized']['cer'] * 100:6.2f}" for s in SYSTEMS if s in rec
            ),
            file=sys.stderr,
        )
    # drawing-order consistency: variant output vs its base document's output
    by_id = {r["doc_id"]: r for r in records}
    for r in records:
        base = by_id.get(r["variant_of"] or "")
        if base is None:
            continue
        for system in (*STRATEGIES, "phase2", "pypdf", "pdfplumber"):
            if system not in r or system not in base:
                continue
            r[system]["same_critical_as_base"] = (
                r[system]["found_critical"] == base[system]["found_critical"]
            )
        a, b = base["_norm_text"], r["_norm_text"]
        c = edit_counts(eval_normalize(a), eval_normalize(b))
        r["consistency"] = {"identical_to_base": a == b, "cer_vs_base": c.error_rate}
    for r in records:
        r.pop("_norm_text", None)
    return records


def aggregate(records: list[dict[str, Any]], system: str) -> dict[str, Any]:
    rs = [r[system] for r in records if system in r]
    if not rs:
        return {"documents": 0}
    out: dict[str, Any] = {"documents": len(rs), "failures": sum(1 for r in rs if r["failed"])}
    for kind in ("raw", "normalized"):
        ce = sum(r[kind]["char_edits"] for r in rs)
        cr = sum(r[kind]["char_ref"] for r in rs)
        we = sum(r[kind]["word_edits"] for r in rs)
        wr = sum(r[kind]["word_ref"] for r in rs)
        out[kind] = {
            "cer_pooled": ce / cr if cr else None,
            "wer_pooled": we / wr if wr else None,
            "cer_max": max(r[kind]["cer"] for r in rs),
        }
    out["critical_recall_mean"] = statistics.fmean(r["critical_recall"] for r in rs)
    out["critical_missing_total"] = sum(len(r["critical_missing"]) for r in rs)
    out["technical_term_recall_mean"] = statistics.fmean(r["technical_term_recall"] for r in rs)
    out["completeness_mean"] = statistics.fmean(r["completeness"] for r in rs)
    out["duplicate_rate_mean"] = statistics.fmean(r["duplicate_rate"] for r in rs)
    out["duplicate_rate_max"] = max(r["duplicate_rate"] for r in rs)
    conc = sum(r["order_concordant"] for r in rs)
    pairs = sum(r["order_pairs"] for r in rs)
    out["reading_order_pooled"] = conc / pairs if pairs else None
    orders = [r["reading_order"] for r in rs if r["reading_order"] is not None]
    out["reading_order_min"] = min(orders) if orders else None
    durations = [r["duration_ms"] for r in rs]
    out["duration_ms"] = {
        "mean": statistics.fmean(durations),
        "median": statistics.median(durations),
        "max": max(durations),
    }
    with_layout = [r for r in rs if "layout" in r]
    if with_layout:
        tp = sum(r["layout"]["tp"] for r in with_layout)
        fp = sum(r["layout"]["fp"] for r in with_layout)
        fn = sum(r["layout"]["fn"] for r in with_layout)
        p = tp / (tp + fp) if tp + fp else None
        rc = tp / (tp + fn) if tp + fn else None
        out["layout"] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": p,
            "recall": rc,
            "f1": (2 * p * rc / (p + rc)) if p and rc else None,
        }
    if any("status_matches_expected" in r for r in rs):
        out["status_matches_expected"] = sum(
            1 for r in rs if r.get("status_matches_expected")
        ) / len(rs)
    trace = [r["traceable_share"] for r in rs if r.get("traceable_share") is not None]
    out["traceable_share_mean"] = statistics.fmean(trace) if trace else None
    rep = [r["repeatable"] for r in rs if "repeatable" in r]
    out["repeatable_share"] = sum(rep) / len(rep) if rep else None
    mem = [r["peak_python_alloc_kib"] for r in rs if "peak_python_alloc_kib" in r]
    out["peak_python_alloc_kib_max"] = max(mem) if mem else None
    same = [r["same_critical_as_base"] for r in rs if "same_critical_as_base" in r]
    out["variants_same_critical_share"] = sum(same) / len(same) if same else None
    return out


def _cat(name: str) -> Callable[[dict[str, Any]], bool]:
    return lambda r: name in r["categories"]


GROUPS: dict[str, Callable[[dict[str, Any]], bool]] = {
    "all": lambda r: True,
    "clean": _cat("clean"),
    "pdf_clean": lambda r: r["format"] == "pdf" and "clean" in r["categories"],
    "docx": lambda r: r["format"] == "docx",
    "single_column": _cat("single_column"),
    "multi_column": _cat("multi_column"),
    "row_layout": _cat("row_layout"),
    "mixed_row_column": _cat("mixed_row_column"),
    "sidebar": _cat("sidebar"),
    "table": _cat("table"),
    "unruled_table": _cat("unruled_table"),
    "multi_page": _cat("multi_page"),
    "header_footer": _cat("header_footer"),
    "producer_reportlab": lambda r: r["producer"] == "reportlab",
    "producer_chromium": lambda r: r["producer"] == "chromium",
    "producer_word": lambda r: r["producer"] == "word",
    "scanned": _cat("scanned"),
    "mixed_scanned": _cat("mixed_scanned"),
}


def summarise(records: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for dataset in dict.fromkeys(r["dataset"] for r in records):
        rs = [r for r in records if r["dataset"] == dataset]
        for subset, pick in (
            ("unique", lambda r: not r["variant_of"]),
            ("out_of_order_variants", lambda r: bool(r["variant_of"])),
        ):
            chosen = [r for r in rs if pick(r)]
            if not chosen:
                continue
            groups = {}
            for g, f in GROUPS.items():
                members = [r for r in chosen if f(r)]
                if members:
                    groups[g] = {s: aggregate(members, s) for s in SYSTEMS}
            out.setdefault(dataset, {})[subset] = groups
        variants = [r for r in rs if r.get("consistency")]
        if variants:
            out[dataset]["consistency"] = {
                "variants": len(variants),
                "identical_to_base": sum(r["consistency"]["identical_to_base"] for r in variants),
                "cer_vs_base_max": max(r["consistency"]["cer_vs_base"] for r in variants),
            }
    return out


def run_isolated_overhead(docs: list[dict[str, Any]], settings: Settings) -> dict[str, Any]:
    iso = Settings(
        parser_isolation=ParserIsolation.SUBPROCESS, parsing_config_version=CONFIG_VERSION
    )
    svc_iso = DocumentParsingService(
        iso, load_parsing_config(iso.parsing_config_dir, CONFIG_VERSION)
    )
    svc_in = DocumentParsingService(
        settings, load_parsing_config(settings.parsing_config_dir, CONFIG_VERSION)
    )
    iso_ms, in_ms, identical = [], [], 0
    for gt in docs:
        path = Path(gt["path"])
        source = validate_upload(path.name, path.read_bytes(), settings)
        t0 = time.perf_counter()
        try:
            a = svc_iso.parse_file(path, source)  # spawned worker (process isolation)
        except ATSEngineError:
            a = None
        iso_ms.append((time.perf_counter() - t0) * 1000)
        t0 = time.perf_counter()
        try:
            b = svc_in.parse(path, source)
        except ATSEngineError:
            b = None
        in_ms.append((time.perf_counter() - t0) * 1000)
        identical += (a is None and b is None) or (
            a is not None and b is not None and _digest(a) == _digest(b)
        )
    over = [i - j for i, j in zip(iso_ms, in_ms, strict=True)]
    return {
        "documents": len(docs),
        "isolated_ms": {
            "mean": statistics.fmean(iso_ms),
            "median": statistics.median(iso_ms),
            "max": max(iso_ms),
        },
        "in_process_ms": {
            "mean": statistics.fmean(in_ms),
            "median": statistics.median(in_ms),
            "max": max(in_ms),
        },
        "worker_overhead_ms": {
            "mean": statistics.fmean(over),
            "median": statistics.median(over),
            "max": max(over),
        },
        "identical": identical,
    }


def run_ocr(docs: list[dict[str, Any]]) -> dict[str, Any]:
    """Real OCR accuracy on the OCR set, only when Tesseract is installed. Without it the
    run is recorded as skipped: no recognition accuracy is reported (mocked OCR tests in
    tests/ check the pipeline, not recognition quality)."""
    from ats_engine.parsing.ocr import TesseractOCREngine

    settings = Settings(
        parser_isolation=ParserIsolation.IN_PROCESS,
        ocr_enabled=True,
        parsing_config_version=CONFIG_VERSION,
    )
    engine = TesseractOCREngine(
        tesseract_cmd=settings.tesseract_cmd,
        language=settings.ocr_language,
        page_segmentation_mode=load_parsing_config(
            settings.parsing_config_dir, CONFIG_VERSION
        ).ocr.page_segmentation_mode,
    )
    if not engine.is_available():
        return {
            "status": "skipped",
            "reason": "Tesseract is not installed or not found (set ATS_TESSERACT_CMD); "
            "no OCR accuracy was measured.",
            "documents": [d["doc_id"] for d in docs],
        }
    svc = DocumentParsingService(
        settings, load_parsing_config(settings.parsing_config_dir, CONFIG_VERSION)
    )
    records = []
    for gt in docs:
        rec, _ = run_parser(gt, svc, settings, extra=False)
        records.append({"doc_id": gt["doc_id"], "categories": gt["categories"], **rec})
    groups: dict[str, Any] = {}
    for cat in sorted({c for r in records for c in r["categories"] if c.startswith("ocr_")}):
        members = [{"x": r} for r in records if cat in r["categories"]]
        groups[cat] = aggregate(members, "x")
    return {
        "status": "measured",
        "tesseract_version": engine.engine_version(),
        "overall": aggregate([{"x": r} for r in records], "x"),
        "by_category": groups,
        "documents": records,
    }


# --------------------------------------------------------------------------- report


def _p(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.2f}%"


def markdown(result: dict[str, Any]) -> str:
    m = result["meta"]
    lines = [
        f"# Parsing benchmark (Phase 2.1) - {m['label']}",
        "",
        f"Run {m['run_at']} | engine {m['engine_version']} | parsing config {m['config_version']} "
        f"(production strategy: {m['production_strategy']}) | Python {m['python']} | {m['platform']}",
        "",
        "All documents are synthetic; ground truth is generated from the rendering specification and "
        "has **not been reviewed by a person**. `phase2` is the frozen Phase 2 parser. Drawing-order "
        "variants are reported separately and are not independent samples.",
        "",
    ]
    head = "| Group | Docs | System | CER | WER | Critical recall | Reading order | Layout F1 | Dup max | Failures | Mean ms |"
    for dataset, subsets in result["summary"].items():
        for subset, groups in subsets.items():
            if subset == "consistency":
                continue
            lines += [f"## {dataset} - {subset}", "", head, "|" + "---|" * 11]
            for g, systems in groups.items():
                for s, a in systems.items():
                    if not a.get("documents"):
                        continue
                    lines.append(
                        f"| {g} | {a['documents']} | {s} | {_p(a['normalized']['cer_pooled'])} | {_p(a['normalized']['wer_pooled'])} | "
                        f"{_p(a['critical_recall_mean'])} | {_p(a['reading_order_pooled'])} | {_p((a.get('layout') or {}).get('f1'))} | "
                        f"{_p(a['duplicate_rate_max'])} | {a['failures']} | {a['duration_ms']['mean']:.0f} |"
                    )
            lines.append("")
        if "consistency" in subsets:
            c = subsets["consistency"]
            lines += [
                f"Drawing-order consistency ({dataset}, production strategy): {c['identical_to_base']}/{c['variants']} variants identical to their base document; max CER between variant and base {_p(c['cer_vs_base_max'])}.",
                "",
            ]
    prod = m["production_strategy"]
    worse = [
        (
            r["doc_id"],
            r["template"],
            r["pdfplumber"]["normalized"]["cer"],
            r.get("pypdf", {}).get("normalized", {}).get("cer"),
            r["phase2"]["normalized"]["cer"],
            r[prod]["normalized"]["cer"],
        )
        for r in result["documents"]
        if r[prod]["normalized"]["cer"]
        > min(
            r["pdfplumber"]["normalized"]["cer"],
            r.get("pypdf", {}).get("normalized", {}).get("cer", 9),
            r["phase2"]["normalized"]["cer"],
        )
        + 1e-9
    ]
    lines += [
        f"## Documents where `{prod}` is worse than another system (normalised CER)",
        "",
        "| Doc | Template | pdfplumber | pypdf | phase2 | production |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {d} | {t} | {_p(a)} | {_p(b)} | {_p(c)} | {_p(e)} |" for d, t, a, b, c, e in worse
    ] or ["| none | | | | | |"]
    if result.get("security"):
        ok = sum(1 for s in result["security"] if s["passed"])
        lines += ["", f"Security fixtures: {ok}/{len(result['security'])} passed."]
    if result.get("isolation"):
        i = result["isolation"]
        lines += [
            "",
            f"Isolation ({i['documents']} docs): isolated mean {i['isolated_ms']['mean']:.0f} ms, in-process mean {i['in_process_ms']['mean']:.0f} ms, worker overhead mean {i['worker_overhead_ms']['mean']:.0f} ms (median {i['worker_overhead_ms']['median']:.0f}); identical {i['identical']}/{i['documents']}.",
        ]
    if result.get("ocr") is not None:
        o = result["ocr"]
        if o["status"] == "skipped":
            lines += ["", f"OCR evaluation skipped: {o['reason']}"]
        else:
            a = o["overall"]
            lines += [
                "",
                f"OCR (Tesseract {o['tesseract_version']}, {a['documents']} documents): CER {_p(a['normalized']['cer_pooled'])}, "
                f"WER {_p(a['normalized']['wer_pooled'])}, critical recall {_p(a['critical_recall_mean'])}.",
            ]
            for cat, g in o["by_category"].items():
                lines.append(
                    f"- {cat}: CER {_p(g['normalized']['cer_pooled'])}, WER {_p(g['normalized']['wer_pooled'])} ({g['documents']} docs)"
                )
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--datasets", nargs="+", default=list(DEFAULT_DATASETS), choices=list(DATASETS))
    ap.add_argument("--skip-isolated", action="store_true")
    ap.add_argument("--skip-security", action="store_true")
    args = ap.parse_args()
    settings = Settings(
        parser_isolation=ParserIsolation.IN_PROCESS, parsing_config_version=CONFIG_VERSION
    )
    production = load_parsing_config(
        settings.parsing_config_dir, CONFIG_VERSION
    ).layout.reading_order_strategy.value
    docs = [d for name in args.datasets if name != "ocr" for d in load_docs(name)]
    records = run_all(docs, settings, production) if docs else []
    result: dict[str, Any] = {
        "meta": {
            "label": args.label,
            "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "engine_version": __version__,
            "config_version": CONFIG_VERSION,
            "production_strategy": production,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "datasets": args.datasets,
        },
        "summary": summarise(records),
        "documents": records,
    }
    if not args.skip_security:
        result["security"] = run_security(Settings(parsing_config_version=CONFIG_VERSION))
    if not args.skip_isolated and docs:
        unique = [d for d in docs if not d["variant_of"]]
        result["isolation"] = run_isolated_overhead(unique, settings)
    if "ocr" in args.datasets:
        result["ocr"] = run_ocr(load_docs("ocr"))
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = RESULTS_DIR / f"parsing_v2_{args.label}_{stamp}.json"
    out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    (REPORTS_DIR / f"parsing_v2_{args.label}.md").write_text(markdown(result), encoding="utf-8")
    print(f"results: {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
