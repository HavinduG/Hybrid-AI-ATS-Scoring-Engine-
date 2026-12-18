"""Compare compatibility reports with the labels of ``datasets/compatibility_v1``.

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_compatibility_benchmark.py development
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_compatibility_benchmark.py test --save heldout_run1

``test`` needs ``--save`` and the recorded freeze ``phase6``. Saved results are never replaced.

Counting
    An issue is one root cause in one document. ``all`` counts every finding. ``concrete``
    counts only failures against problems that lose, change or mix content, so a mere warning
    for such a problem is a miss. Findings that are listed as consequences of the same defect
    are counted apart (``side_effects``) and change neither precision nor recall.

There is no combined accuracy, and nothing here says how a commercial system behaves.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path
from typing import Any

from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.core.errors import ATSEngineError
from ats_engine.domain.compatibility import ATSCompatibilityReport
from ats_engine.domain.document import ParsedDocument, StructuralElement
from ats_engine.extraction.service import ExtractionService

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "evaluation" / "datasets" / "compatibility_v1"
RESULTS = ROOT / "evaluation" / "benchmarks" / "compatibility_v1"

# Root cause in the report -> problem in the labels. Written from the descriptions of both.
PROBLEM = {
    "file_type": "file_type",
    "file_damaged": "file_damaged",
    "password_protected": "password_protected",
    "engine_limit": "engine_limit",
    "copy_restricted": "copy_restricted",
    "active_content": "active_content",
    "page_failed": "page_failed",
    "no_text": "no_readable_text",
    "text_as_outlines": "no_readable_text",
    "scanned_pages": "scanned_page",
    "column_order": "columns_mixed",
    "stored_order": "stored_order",
    "page_edge": "clipped_text",
    "overlapping_text": "overlap",
    "table_text": "table_text",
    "nested_tables": "nested_tables",
    "content_in_header": "content_in_header",
    "text_boxes": "text_in_boxes",
    "text_in_graphics": "text_in_graphics",
    "text_in_notes": "text_in_notes",
    "unmapped_text": "lost_characters",
    "wrong_encoding": "wrong_encoding",
    "letter_spacing": "letter_spacing",
    "missing_spaces": "missing_spaces",
    "special_characters": "special_characters",
    "broken_words": "broken_words",
    "hidden_text": "hidden_text",
    "low_contrast": "low_contrast",
    "duplicate_text": "duplicate_text",
    "repeated_content": "repeated_content",
    "contact_links": "contact_link_only",
    "date_format": "date_format",
    "date_order": "date_order",
    "detached_dates": "detached_dates",
}
SECTION_RULES = {
    "STR-001": "no_headings",
    "STR-002": "uncommon_heading",
    "STR-003": "empty_section",
}
FAMILIES = {
    "sections": {"no_headings", "uncommon_heading", "empty_section"},
    "dates": {"date_format", "date_order", "detached_dates"},
}


def predicted(report: ATSCompatibilityReport) -> dict[str, str]:
    """Problem -> "fail" or "warning"."""
    out: dict[str, str] = {}
    for issue in report.issues:
        cause = issue.root_cause_id
        if cause == "section_headings":
            for rule_id in issue.rule_ids:
                out[SECTION_RULES[rule_id]] = issue.outcome.value
        elif cause == "contact_details":
            failed = issue.outcome.value == "fail"
            out["contact_unreadable" if failed else "contact_missing"] = issue.outcome.value
        elif cause == "scanned_pages" and "TEXT-001" in issue.rule_ids:
            out["no_readable_text"] = issue.outcome.value
        else:
            out[PROBLEM[cause]] = issue.outcome.value
    return out


def compact(text: str) -> str:
    return "".join(text.split()).lower()


def order_and_recall(label: dict[str, Any], document: ParsedDocument) -> tuple[float | None, float]:
    """Share of neighbouring labelled passages in the right order, and of passages found."""
    text = compact(document.normalized_text)
    wanted = [compact(s) for s in label["segments"]]
    # Passages that occur twice cannot be placed; short ones are found by chance.
    unique = [s for s in wanted if len(s) >= 6 and text.count(s) <= 1 and wanted.count(s) == 1]
    at = [text.find(s) for s in unique]
    found = [a for a in at if a >= 0]
    pairs = list(pairwise(found))
    order = sum(a < b for a, b in pairs) / len(pairs) if pairs else None
    return order, len(found) / max(1, len(unique))


def features(report: ATSCompatibilityReport, document: ParsedDocument) -> dict[str, Any]:
    kinds = {b.structural_element for b in document.blocks}
    c = report.characteristics
    assert c is not None
    return {
        "pages": c.page_count,
        "columns": c.column_count or 1,
        "tables": len(c.tables),
        "nested": any(t.nested for t in c.tables),
        "header": StructuralElement.HEADER in kinds,
        "footer": StructuralElement.FOOTER in kinds,
        "text_boxes": StructuralElement.TEXT_BOX in kinds,
        "images": c.image_count,
    }


def evidence_errors(report: ATSCompatibilityReport, document: ParsedDocument | None) -> list[str]:
    """Every quote must be in the document at its place; every problem needs evidence."""
    errors = []
    blocks = {b.block_id for b in document.blocks} if document else set()
    for r in report.rules:
        if r.outcome in ("warning", "fail") and not r.evidence:
            errors.append(f"{r.rule_id}: none")
        for e in r.evidence:
            if e.block_id is not None and e.block_id not in blocks:
                errors.append(f"{r.rule_id}: unknown block")
            if e.snippet is not None and (
                document is None
                or e.span is None
                or document.normalized_text[e.span.start : e.span.end] != e.snippet
            ):
                errors.append(f"{r.rule_id}: wrong quote")
    return errors


def applicability_errors(label: dict[str, Any], report: ATSCompatibilityReport) -> list[str]:
    """Rules that need a table, a text box or a header, against the labelled content."""
    if report.analysis_status == "unavailable":
        return []
    outcome = {r.rule_id: r.outcome.value for r in report.rules}
    f = label["features"]
    expected = {
        "TAB-001": f["tables"] > 0,
        "TAB-002": f["tables"] > 0 and label["format"] == "docx",
    }
    if label["format"] == "docx":
        expected["GRA-002"] = f["text_boxes"]
        expected["HDR-002"] = f["header"] or f["footer"]
    return [
        rule
        for rule, applies in expected.items()
        if outcome[rule] != "unknown" and (outcome[rule] == "not_applicable") == applies
    ]


def rates(tp: int, fp: int, fn: int) -> dict[str, float | int | None]:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    show = [None if x is None else round(x, 4) for x in (precision, recall, f1)]
    return dict(zip(("precision", "recall", "f1"), show, strict=True)) | {"tp": tp, "fp": fp, "fn": fn}  # fmt: skip


def evaluate(split: str) -> dict[str, Any]:
    labels = json.loads((DATA / split / "labels.json").read_text(encoding="utf-8"))["documents"]
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    analyzer = CompatibilityAnalyzer(settings, ExtractionService(settings))
    # The second analysis runs without a worker process: quicker, and it compares both ways.
    same_process = settings.model_copy(update={"parser_isolation": ParserIsolation.IN_PROCESS})
    second = CompatibilityAnalyzer(same_process, analyzer.extraction)
    rows: list[dict[str, Any]] = []
    outcomes: dict[str, dict[str, str]] = {}
    for label in labels:
        path = DATA / label["file"]
        data = path.read_bytes()
        report = analyzer.analyze_upload(path.name, data)
        again = second.analyze_upload(path.name, data)
        try:
            document = second.parser.parse_upload(path.name, data)
        except ATSEngineError:
            document = None
        found = predicted(report)
        wanted = {p["key"]: p for p in label["problems"]}
        side = {k for c in label["consequences"] for k in FAMILIES.get(c, {c})}
        order, recall = order_and_recall(label, document) if document else (None, 0.0)
        result = {r.rule_id: r.outcome.value for r in report.rules}
        outcomes[label["doc_id"]] = result
        wrong_features = {}
        if document is not None:
            seen = features(report, document)
            wrong_features = {k: [v, seen[k]] for k, v in label["features"].items() if seen[k] != v}
        rows.append({
            "doc_id": label["doc_id"],
            "format": label["format"],
            "status": report.analysis_status.value,
            "found": found,
            "correct": sorted(found.keys() & wanted.keys()),
            "false": sorted(found.keys() - wanted.keys() - side),
            "missed": sorted(wanted.keys() - found.keys()),
            "side_effects": sorted((found.keys() & side) - wanted.keys()),
            "concrete_correct": sorted(k for k, p in wanted.items() if p["concrete"] and found.get(k) == "fail"),
            "concrete_missed": sorted(k for k, p in wanted.items() if p["concrete"] and found.get(k) != "fail"),
            "false_failures": sorted(k for k, v in found.items() if v == "fail" and k not in side and not (k in wanted and wanted[k]["concrete"])),
            "critical": sorted(k for k, p in wanted.items() if p["critical"]),
            "severity": {i.root_cause_id: i.severity.value for i in report.issues},
            "order_accuracy": order,
            "text_recall": round(recall, 4),
            "sections_missing": sorted(set(label["sections"]) - set(report.characteristics.sections)) if report.characteristics else label["sections"],
            "features_wrong": wrong_features,
            "evidence": sum(len(r.evidence) for r in report.rules),
            "evidence_errors": evidence_errors(report, document),
            "applicability_errors": applicability_errors(label, report),
            "unknown": sorted(k for k, v in result.items() if v == "unknown"),
            "not_evaluated": sum(v == "not_evaluated" for v in result.values()),
            "performed": report.coverage.performed,
            "rules": report.coverage.rules_total,
            "identical_when_repeated": report.deterministic_view() == again.deterministic_view(),
            "same_as": label["same_as"],
        })  # fmt: skip
    for row in rows:
        if row["same_as"]:
            row["differs_from_same_as"] = sorted(
                k for k, v in outcomes[row["doc_id"]].items() if outcomes[row["same_as"]][k] != v
            )
    return {"split": split, "summary": summarise(rows, labels), "documents": rows}


def summarise(rows: list[dict[str, Any]], labels: list[dict[str, Any]]) -> dict[str, Any]:
    def total(key: str) -> int:
        return sum(len(r[key]) for r in rows)

    per: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        for key, name in (("correct", "tp"), ("false", "fp"), ("missed", "fn")):
            for problem in r[key]:
                per[problem][name] += 1
    critical = [(r, k) for r in rows for k in r["critical"]]
    read = [r for r in rows if r["status"] != "unavailable"]
    order = [r["order_accuracy"] for r in read if r["order_accuracy"] is not None]
    checked = [(la["features"], r["features_wrong"]) for la, r in zip(labels, rows, strict=True) if r in read]  # fmt: skip
    names = list(labels[0]["features"])
    whole = [(la, r) for la, r in zip(labels, rows, strict=True) if r["status"] == "complete"]
    sections = sum(len(la["sections"]) for la, _ in whole)
    clean = [r for r, la in zip(rows, labels, strict=True) if not la["problems"]]
    return {
        "documents": len(rows),
        "documents_without_a_problem": len(clean),
        "clean_documents_with_a_finding": [r["doc_id"] for r in clean if r["found"]],
        "all": rates(total("correct"), total("false"), total("missed")),
        "concrete": rates(total("concrete_correct"), total("false_failures"), total("concrete_missed")),
        "critical": {
            "labelled": len(critical),
            "found": sum(k in r["concrete_correct"] for r, k in critical),
            "missed": [f"{r['doc_id']}: {k}" for r, k in critical if k not in r["concrete_correct"]],
        },
        "per_problem": {k: rates(v["tp"], v["fp"], v["fn"]) for k, v in sorted(per.items())},
        "side_effects": total("side_effects"),
        "evidence": {"pieces": sum(r["evidence"] for r in rows), "errors": total("evidence_errors")},
        "repeatable": f"{sum(r['identical_when_repeated'] for r in rows)}/{len(rows)}",
        "equivalent_pairs": f"{sum(r.get('differs_from_same_as') == [] for r in rows)}/{sum(bool(r['same_as']) for r in rows)}",
        "features_correct": {
            n: f"{sum(n not in wrong for _, wrong in checked)}/{len(checked)}" for n in names
        },
        "sections_recognised": f"{sections - sum(len(r['sections_missing']) for _, r in whole)}/{sections}",
        "reading_order": {
            "documents": len(order),
            "mean_pair_accuracy": round(statistics.mean(order), 4) if order else None,
            "below_95_percent": [r["doc_id"] for r in read if r["order_accuracy"] is not None and r["order_accuracy"] < 0.95],
        },
        "applicability_errors": [f"{r['doc_id']}: {x}" for r in rows for x in r["applicability_errors"]],
        "outcomes_unknown": sum(len(r["unknown"]) for r in rows),
        "outcomes_not_evaluated": sum(r["not_evaluated"] for r in rows),
        "rules_performed": f"{sum(r['performed'] for r in rows)}/{sum(r['rules'] for r in rows)}",
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["development", "validation", "test"])
    parser.add_argument("--save", metavar="NAME")
    args = parser.parse_args()
    target = RESULTS / args.save if args.save else None
    if target and target.exists():
        raise SystemExit(f"{target} exists. Results are never replaced.")
    if args.split == "test":
        if target is None:
            raise SystemExit("The held-out split needs --save, so that every run is recorded.")
        tool = str(Path(__file__).with_name("freeze.py"))
        if subprocess.run([sys.executable, tool, "verify", "phase6"], check=False).returncode:
            raise SystemExit("The frozen state changed.")
    result = evaluate(args.split)
    result["python"] = platform.python_version()
    if target:
        target.mkdir(parents=True)
        text = json.dumps(result, indent=1, ensure_ascii=False)
        (target / "results.json").write_text(text + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=1, ensure_ascii=False))
    for r in result["documents"]:
        odd = {k: r[k] for k in ("false", "missed", "concrete_missed", "false_failures", "side_effects", "sections_missing", "features_wrong", "evidence_errors") if r[k]}  # fmt: skip
        if odd or not r["identical_when_repeated"]:
            print(r["doc_id"], odd, r["order_accuracy"])


if __name__ == "__main__":
    main()
