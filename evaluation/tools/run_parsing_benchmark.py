"""Run the parsing evaluation: baseline vs improved, per split and per category.

Usage (from the project root)::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_parsing_benchmark.py

Writes ``evaluation/benchmarks/results/parsing_<dataset>_<timestamp>.json`` (full
per-document detail) and ``evaluation/metrics_reports/parsing_<dataset>.md`` (summary).
Nothing is excluded: failed parses count as failures and contribute empty text.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.security_fixtures import security_fixtures  # noqa: E402

from ats_engine import __version__  # noqa: E402
from ats_engine.core.config import ParserIsolation, Settings  # noqa: E402
from ats_engine.core.errors import ATSEngineError  # noqa: E402
from ats_engine.domain.document import (  # noqa: E402
    LayoutType,
    PageContentClass,
    ParsedDocument,
    StructuralElement,
)
from ats_engine.evaluation.parsing_metrics import (  # noqa: E402
    collapse_whitespace,
    completeness,
    critical_recall,
    duplicate_rate,
    edit_counts,
    eval_normalize,
    reading_order,
    set_labels_prf,
)
from ats_engine.parsing.service import DocumentParsingService, ensure_usable  # noqa: E402
from ats_engine.security.file_validation import validate_upload  # noqa: E402

DATASET_DIR = ROOT / "evaluation" / "datasets" / "parsing_v1"
RESULTS_DIR = ROOT / "evaluation" / "benchmarks" / "results"
REPORTS_DIR = ROOT / "evaluation" / "metrics_reports"
LABELS = (
    "multi_column",
    "tables",
    "nested_tables",
    "text_boxes",
    "header_footer_text",
    "images",
    "hyperlinks",
    "scanned_pages",
    "mixed_content",
)
TARGETS = {
    "cer": 0.01,
    "wer": 0.02,
    "critical_recall": 0.98,
    "reading_order": 0.95,
    "layout_f1": 0.90,
}


# --------------------------------------------------------------------------- systems


def baseline_text(path: Path) -> str:
    """The naive extractions the improved parser is compared against."""
    if path.suffix == ".pdf":
        import pdfplumber

        with pdfplumber.open(path) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    import docx

    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)


def pypdf_text(path: Path) -> str:
    """Second PDF baseline: pypdf's plain text extraction (evaluated before adding any
    other PDF dependency; it is not used by the engine)."""
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def predicted_labels(doc: ParsedDocument) -> set[str]:
    s = doc.layout
    labels: set[str] = set()
    if s.layout_type is LayoutType.MULTI_COLUMN:
        labels.add("multi_column")
    for flag, name in (
        (s.has_tables, "tables"),
        (s.has_nested_tables, "nested_tables"),
        (s.has_text_boxes, "text_boxes"),
        (s.has_images, "images"),
        (s.has_hyperlinks, "hyperlinks"),
    ):
        if flag:
            labels.add(name)
    if any(
        b.structural_element in (StructuralElement.HEADER, StructuralElement.FOOTER)
        for b in doc.blocks
    ):
        labels.add("header_footer_text")
    classes = {p.classification for p in doc.pages}
    if PageContentClass.SCANNED in classes:
        labels.add("scanned_pages")
    if PageContentClass.MIXED in classes or (
        PageContentClass.SCANNED in classes and PageContentClass.TEXT in classes
    ):
        labels.add("mixed_content")
    return labels


# --------------------------------------------------------------------------- per document


def text_metrics(gt: dict[str, Any], hyp_raw: str, hyp_norm: str) -> dict[str, Any]:
    ref_raw = collapse_whitespace("\n".join(gt["expected_segments"]))
    ref_norm = eval_normalize(ref_raw)
    hyp_raw_c = collapse_whitespace(hyp_raw)
    hyp_norm_c = eval_normalize(hyp_norm)
    out: dict[str, Any] = {}
    for kind, ref, hyp in (("raw", ref_raw, hyp_raw_c), ("normalized", ref_norm, hyp_norm_c)):
        c = edit_counts(ref, hyp)
        w = edit_counts(ref.split(), hyp.split())
        out[kind] = {
            "char_edits": c.distance,
            "char_ref": c.reference_length,
            "char_subs": c.substitutions,
            "char_dels": c.deletions,
            "char_ins": c.insertions,
            "word_edits": w.distance,
            "word_ref": w.reference_length,
            "cer": c.error_rate,
            "wer": w.error_rate,
            "char_accuracy": (c.reference_length - c.substitutions - c.deletions)
            / max(1, c.reference_length),
        }
    crit_values = [eval_normalize(c["value"]) for c in gt["critical_fields"]]
    recall, missing = critical_recall(crit_values, hyp_norm_c)
    tech = [eval_normalize(t) for t in gt["technical_terms"]]
    tech_recall, tech_missing = critical_recall(tech, hyp_norm_c)
    order = reading_order([eval_normalize(s) for s in gt["expected_segments"]], hyp_norm_c)
    out.update(
        critical_recall=recall,
        critical_missing=missing,
        technical_term_recall=tech_recall,
        technical_terms_missing=tech_missing,
        completeness=completeness(ref_norm, hyp_norm_c),
        duplicate_rate=duplicate_rate(ref_norm, hyp_norm_c),
        reading_order=order.accuracy,
        order_anchored=order.anchored,
        order_segments=order.total_segments,
        order_concordant=order.concordant_pairs,
        order_pairs=order.total_pairs,
    )
    return out


def run_document(
    gt: dict[str, Any], path: Path, svc: DocumentParsingService, settings: Settings
) -> dict[str, Any]:
    content = path.read_bytes()
    record: dict[str, Any] = {
        "doc_id": gt["doc_id"],
        "split": gt["split"],
        "format": gt["format"],
        "template": gt["template"],
        "categories": gt["categories"],
        "size_bytes": len(content),
    }
    # baseline
    t0 = time.perf_counter()
    try:
        base = baseline_text(path)
        record["baseline"] = {"failed": False, "duration_ms": (time.perf_counter() - t0) * 1000}
    except Exception as exc:  # baseline failures are recorded, not raised
        base = ""
        record["baseline"] = {
            "failed": True,
            "error": type(exc).__name__,
            "duration_ms": (time.perf_counter() - t0) * 1000,
        }
    record["baseline"].update(text_metrics(gt, base, base))
    if path.suffix == ".pdf":
        t0 = time.perf_counter()
        try:
            alt = pypdf_text(path)
            record["baseline_pypdf"] = {"failed": False}
        except Exception as exc:  # recorded, not raised
            alt = ""
            record["baseline_pypdf"] = {"failed": True, "error": type(exc).__name__}
        record["baseline_pypdf"]["duration_ms"] = (time.perf_counter() - t0) * 1000
        record["baseline_pypdf"].update(text_metrics(gt, alt, alt))

    # improved, in-process (metrics, timing)
    source = validate_upload(path.name, content, settings)
    t0 = time.perf_counter()
    try:
        doc = svc.parse(path, source)
        improved: dict[str, Any] = {"failed": False, "status": doc.status.value}
    except ATSEngineError as exc:
        doc = None
        improved = {"failed": True, "status": "failed", "error": exc.code.value}
    improved["duration_ms"] = (time.perf_counter() - t0) * 1000
    if doc is not None:
        improved.update(text_metrics(gt, doc.reading_order_text, doc.normalized_text))
        pred = predicted_labels(doc)
        exp = set(gt["expected_layout_labels"])
        tp, fp, fn = set_labels_prf(exp, pred)
        improved["layout"] = {
            "expected": sorted(exp),
            "predicted": sorted(pred),
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
        exp_pages = gt.get("expected_page_classes", {})
        improved["page_classes"] = {
            str(p.page_number): {
                "expected": exp_pages.get(str(p.page_number)),
                "predicted": p.classification.value,
            }
            for p in doc.pages
        }
        improved["status_matches_expected"] = doc.status.value == gt["expected_status_without_ocr"]
        improved["findings"] = sorted({f.rule_id for f in doc.findings})
        improved["ocr_state"] = doc.ocr.state.value
        expected_links = set(gt["expected_hyperlinks"])
        found_links = {h.uri for h in doc.hyperlinks}
        improved["hyperlink_recall"] = (
            len(expected_links & found_links) / len(expected_links) if expected_links else None
        )
        # repeatability: second in-process parse must give an identical deterministic view
        again = svc.parse(path, source)
        improved["repeatable"] = _digest(doc) == _digest(again)
    else:
        improved.update(text_metrics(gt, "", ""))
    # memory (separate pass: tracemalloc slows parsing down)
    tracemalloc.start()
    with contextlib.suppress(ATSEngineError):
        svc.parse(path, source)
    improved["peak_python_alloc_kib"] = tracemalloc.get_traced_memory()[1] / 1024
    tracemalloc.stop()
    record["improved"] = improved
    return record


def _digest(doc: ParsedDocument) -> str:
    return hashlib.sha256(
        json.dumps(doc.deterministic_view(), sort_keys=True, default=str).encode()
    ).hexdigest()


# --------------------------------------------------------------------------- aggregation


def aggregate(records: list[dict[str, Any]], system: str) -> dict[str, Any]:
    records = [r for r in records if system in r]
    if not records:
        return {"documents": 0}
    rs = [r[system] for r in records]
    out: dict[str, Any] = {"documents": len(rs), "failures": sum(1 for r in rs if r["failed"])}
    for kind in ("raw", "normalized"):
        ce = sum(r[kind]["char_edits"] for r in rs)
        cr = sum(r[kind]["char_ref"] for r in rs)
        we = sum(r[kind]["word_edits"] for r in rs)
        wr = sum(r[kind]["word_ref"] for r in rs)
        sd = sum(r[kind]["char_subs"] + r[kind]["char_dels"] for r in rs)
        out[kind] = {
            "cer_pooled": ce / cr if cr else None,
            "wer_pooled": we / wr if wr else None,
            "cer_mean": statistics.fmean(r[kind]["cer"] for r in rs),
            "cer_max": max(r[kind]["cer"] for r in rs),
            "wer_mean": statistics.fmean(r[kind]["wer"] for r in rs),
            "char_accuracy_pooled": (cr - sd) / cr if cr else None,
        }
    crit_total = sum(len(r["critical_missing"]) for r in rs)
    out["critical_recall_mean"] = statistics.fmean(r["critical_recall"] for r in rs)
    out["critical_missing_total"] = crit_total
    out["technical_term_recall_mean"] = statistics.fmean(r["technical_term_recall"] for r in rs)
    out["completeness_mean"] = statistics.fmean(r["completeness"] for r in rs)
    out["duplicate_rate_mean"] = statistics.fmean(r["duplicate_rate"] for r in rs)
    out["duplicate_rate_max"] = max(r["duplicate_rate"] for r in rs)
    conc = sum(r["order_concordant"] for r in rs)
    pairs = sum(r["order_pairs"] for r in rs)
    out["reading_order_pooled"] = conc / pairs if pairs else None
    orders = [r["reading_order"] for r in rs if r["reading_order"] is not None]
    out["reading_order_min"] = min(orders) if orders else None
    out["order_anchored_share"] = sum(r["order_anchored"] for r in rs) / max(
        1, sum(r["order_segments"] for r in rs)
    )
    durations = [r["duration_ms"] for r in rs]
    out["duration_ms"] = {
        "mean": statistics.fmean(durations),
        "median": statistics.median(durations),
        "max": max(durations),
    }
    if system == "improved":
        tp = sum(r.get("layout", {}).get("tp", 0) for r in rs)
        fp = sum(r.get("layout", {}).get("fp", 0) for r in rs)
        fn = sum(r.get("layout", {}).get("fn", 0) for r in rs)
        p = tp / (tp + fp) if tp + fp else None
        rcl = tp / (tp + fn) if tp + fn else None
        out["layout"] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": p,
            "recall": rcl,
            "f1": (2 * p * rcl / (p + rcl)) if p and rcl else None,
        }
        out["repeatable_share"] = sum(1 for r in rs if r.get("repeatable")) / len(rs)
        out["status_matches_expected"] = sum(
            1 for r in rs if r.get("status_matches_expected")
        ) / len(rs)
        out["peak_python_alloc_kib_max"] = max(r["peak_python_alloc_kib"] for r in rs)
        links = [r["hyperlink_recall"] for r in rs if r.get("hyperlink_recall") is not None]
        out["hyperlink_recall_mean"] = statistics.fmean(links) if links else None
    return out


GROUPS: dict[str, Callable[[dict[str, Any]], bool]] = {
    "all": lambda r: True,
    "clean": lambda r: "clean" in r["categories"],
    "pdf": lambda r: r["format"] == "pdf",
    "docx": lambda r: r["format"] == "docx",
    "pdf_clean": lambda r: r["format"] == "pdf" and "clean" in r["categories"],
    "docx_clean": lambda r: r["format"] == "docx" and "clean" in r["categories"],
    "single_column": lambda r: "single_column" in r["categories"],
    "multi_column": lambda r: "multi_column" in r["categories"],
    "table": lambda r: "table" in r["categories"],
    "scanned": lambda r: "scanned" in r["categories"],
    "mixed_scanned": lambda r: "mixed_scanned" in r["categories"],
}


# --------------------------------------------------------------------------- extra runs


def run_security(settings: Settings) -> list[dict[str, Any]]:
    rows = []
    for fx in security_fixtures(settings.max_upload_bytes, settings.max_pages):
        s = settings.model_copy(
            update={"parser_isolation": ParserIsolation.SUBPROCESS, **fx.settings_overrides}
        )
        svc = DocumentParsingService(s)
        t0 = time.perf_counter()
        got, findings = None, []
        try:
            doc = ensure_usable(svc.parse_upload(fx.filename, fx.build()))
            findings = sorted({f.rule_id for f in doc.findings})
        except ATSEngineError as exc:
            got = exc.code.value
        passed = got == fx.expected_error and (
            fx.expected_finding is None or fx.expected_finding in findings
        )
        rows.append(
            {
                "fixture": fx.name,
                "expected": fx.expected_error,
                "got": got,
                "findings": findings,
                "passed": passed,
                "duration_ms": (time.perf_counter() - t0) * 1000,
            }
        )
    return rows


def run_isolated_timing(
    docs: list[tuple[dict[str, Any], Path]], settings: Settings
) -> dict[str, Any]:
    s = settings.model_copy(update={"parser_isolation": ParserIsolation.SUBPROCESS})
    svc = DocumentParsingService(s)
    durations, identical = [], 0
    in_proc = DocumentParsingService(settings)
    for _gt, path in docs:
        content = path.read_bytes()
        source = validate_upload(path.name, content, s)
        t0 = time.perf_counter()
        isolated = svc.parse_file(path, source)
        durations.append((time.perf_counter() - t0) * 1000)
        identical += _digest(isolated) == _digest(in_proc.parse(path, source))
    return {
        "documents": len(durations),
        "duration_ms": {
            "mean": statistics.fmean(durations),
            "median": statistics.median(durations),
            "max": max(durations),
        },
        "identical_to_in_process": identical,
    }


def run_ocr_enabled(
    docs: list[tuple[dict[str, Any], Path]], settings: Settings
) -> list[dict[str, Any]]:
    s = settings.model_copy(update={"ocr_enabled": True})
    svc = DocumentParsingService(s)
    rows = []
    for gt, path in docs:
        if not gt["ocr_required_pages"]:
            continue
        source = validate_upload(path.name, path.read_bytes(), s)
        doc = svc.parse(path, source)
        rows.append(
            {
                "doc_id": gt["doc_id"],
                "ocr_state": doc.ocr.state.value,
                "status": doc.status.value,
                "message": doc.ocr.message,
            }
        )
    return rows


# --------------------------------------------------------------------------- report


def _pct(v: float | None, digits: int = 2) -> str:
    return "n/a" if v is None else f"{v * 100:.{digits}f}%"


def markdown(result: dict[str, Any]) -> str:
    lines = [
        f"# Parsing evaluation - {result['dataset_version']}",
        "",
        f"Run: {result['run_at']} | engine {result['engine_version']} | Python {result['python']} | {result['platform']}",
        "",
        "Ground truth is generated from the rendering specification and has **not been reviewed by a human**.",
        "Sample sizes are small (see `documents`); differences of a few tenths of a percent are within noise.",
        "",
    ]
    for split in ("validation", "test"):
        lines += [
            f"## {split} split",
            "",
            "| Group | Docs | System | CER raw | CER norm | WER norm | Char acc | Critical recall | Completeness | Dup rate | Reading order | Layout F1 | Failures |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for group, agg in result["splits"][split].items():
            for system in ("baseline", "baseline_pypdf", "improved"):
                a = agg.get(system, {})
                if not a.get("documents"):
                    continue
                lay = a.get("layout", {}).get("f1") if system == "improved" else None
                lines.append(
                    f"| {group} | {a['documents']} | {system} | {_pct(a['raw']['cer_pooled'])} | {_pct(a['normalized']['cer_pooled'])} | "
                    f"{_pct(a['normalized']['wer_pooled'])} | {_pct(a['normalized']['char_accuracy_pooled'])} | "
                    f"{_pct(a['critical_recall_mean'])} | {_pct(a['completeness_mean'])} | {_pct(a['duplicate_rate_mean'])} | "
                    f"{_pct(a['reading_order_pooled'])} | {_pct(lay) if system == 'improved' else 'n/a'} | {a['failures']} |"
                )
        lines.append("")
    lines += [
        "## Documents where the improved parser is worse than the baseline (normalized CER)",
        "",
    ]
    worse = [
        d
        for d in result["documents"]
        if d["improved"]["normalized"]["cer"] > d["baseline"]["normalized"]["cer"] + 1e-9
    ]
    lines += [
        f"- {d['doc_id']} ({d['template']}): baseline {_pct(d['baseline']['normalized']['cer'])} vs improved {_pct(d['improved']['normalized']['cer'])}"
        for d in worse
    ] or ["- none"]
    lines += [
        "",
        "## Security fixtures",
        "",
        "| Fixture | Expected | Got | Passed |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {r['fixture']} | {r['expected']} | {r['got']} | {'yes' if r['passed'] else 'NO'} |"
        for r in result["security"]
    ]
    iso = result["isolated_timing"]
    lines += [
        "",
        "## Isolation",
        "",
        f"Subprocess-isolated parse (spawn + parse + teardown): mean {iso['duration_ms']['mean']:.0f} ms, median {iso['duration_ms']['median']:.0f} ms, max {iso['duration_ms']['max']:.0f} ms over {iso['documents']} documents; identical output to in-process for {iso['identical_to_in_process']}/{iso['documents']}.",
        "",
    ]
    lines += ["## OCR", "", "OCR enabled on documents that need it:", ""]
    lines += [
        f"- {r['doc_id']}: ocr_state={r['ocr_state']}, status={r['status']}"
        for r in result["ocr_enabled"]
    ]
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", type=Path, default=DATASET_DIR)
    ap.add_argument("--skip-isolated", action="store_true")
    args = ap.parse_args()
    manifest = json.loads((args.dataset / "manifest.json").read_text(encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="ats-bench-")
    settings = Settings(
        _env_file=None, parser_isolation=ParserIsolation.IN_PROCESS, temp_dir=Path(tmp)
    )
    svc = DocumentParsingService(settings)
    docs = []
    for entry in manifest["documents"]:
        split_dir = args.dataset / entry["split"]
        gt = json.loads(
            (split_dir / "ground_truth" / f"{entry['doc_id']}.json").read_text(encoding="utf-8")
        )
        path = split_dir / gt["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != gt["sha256"]:
            raise SystemExit(
                f"{entry['doc_id']}: file hash does not match ground truth; regenerate the dataset"
            )
        docs.append((gt, path))
    records = []
    for gt, path in docs:
        records.append(run_document(gt, path, svc, settings))
        print(f"{gt['doc_id']:9} done", file=sys.stderr)
    splits: dict[str, Any] = defaultdict(dict)
    for split in ("validation", "test"):
        for group, pred in GROUPS.items():
            subset = [r for r in records if r["split"] == split and pred(r)]
            if subset:
                splits[split][group] = {
                    "baseline": aggregate(subset, "baseline"),
                    "baseline_pypdf": aggregate(subset, "baseline_pypdf"),
                    "improved": aggregate(subset, "improved"),
                }
    result = {
        "dataset_version": manifest["dataset_version"],
        "ground_truth_review_status": manifest["review_status"],
        "engine_version": __version__,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "targets": TARGETS,
        "splits": splits,
        "documents": records,
        "security": run_security(settings),
        "isolated_timing": run_isolated_timing(docs, settings)
        if not args.skip_isolated
        else {
            "documents": 0,
            "duration_ms": {"mean": 0, "median": 0, "max": 0},
            "identical_to_in_process": 0,
        },
        "ocr_enabled": run_ocr_enabled(docs, settings),
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = RESULTS_DIR / f"parsing_{manifest['dataset_version']}_{stamp}.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    report = REPORTS_DIR / f"parsing_{manifest['dataset_version']}.md"
    report.write_text(markdown(result), encoding="utf-8")
    print(f"results: {out}\nreport:  {report}", file=sys.stderr)


if __name__ == "__main__":
    main()
