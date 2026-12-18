"""Build the ground-truth review kit for the parsing-v2 dataset.

For every document it writes:

* ``review/expected/<doc_id>.txt``: the expected text, one numbered segment per line,
  in the expected reading order, followed by the critical fields;
* ``review/previews/<doc_id>-p<n>.png``: page images (PDF only, 72 dpi). Drawing-order
  variants are pixel-identical to their base document (automatically checked) and
  point to the base document's previews;
* ``review/review_manifest.csv`` and ``review/review_manifest.json``: one row per
  document with its split, format, producer, template, categories, layout labels,
  critical fields, automatic-check results, ground-truth origin and version, and the
  review columns (``review_status``, ``reviewer``, ``reviewed_at``, ``reviewer_notes``).

Review status values:

``generated``           ground truth comes from the rendering specification only;
``auto_verified``       every automatic check passed (text present in the file, page
                        count, pixel identity for variants). Not a human review;
``human_reviewed``      a person compared the preview with the expected text and set
                        this value in the CSV (with reviewer and date);
``rejected``            a person found an error; see reviewer_notes.

Only a person sets ``human_reviewed`` or ``rejected``: re-running this tool keeps the
values already entered in review_manifest.csv for unchanged documents (same sha256) and
never sets them itself.

Usage::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\build_review_kit.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "evaluation" / "datasets" / "parsing_v2"
REVIEW = DATASET / "review"
SPLITS = ("development", "validation", "test", "ocr")
HUMAN = ("human_reviewed", "rejected")
COLUMNS = [
    "doc_id",
    "split",
    "format",
    "producer",
    "template",
    "domain",
    "categories",
    "drawing_order",
    "variant_of",
    "file",
    "sha256",
    "expected_text_file",
    "previews",
    "expected_segments",
    "critical_fields",
    "layout_labels",
    "ground_truth_origin",
    "ground_truth_version",
    "automatic_checks",
    "automatic_checks_passed",
    "review_status",
    "reviewer",
    "reviewed_at",
    "reviewer_notes",
]


def checks_passed(checks: dict[str, Any]) -> bool:
    for key, value in checks.items():
        if key == "text_presence_pypdf":
            if value is not None and value < 1.0:
                return False
        elif value is False:
            return False
    return True


def presence_nfkc(pdf: Path, segments: list[str]) -> float:
    """Share of expected word tokens found in pypdf's text after Unicode NFKC folding
    (ligatures, compatibility characters) and case folding. Bag of words: says nothing
    about reading order."""
    import re
    import unicodedata

    from pypdf import PdfReader

    def tokens(text: str) -> list[str]:
        return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())

    bag: dict[str, int] = {}
    for w in tokens(" ".join((pg.extract_text() or "") for pg in PdfReader(str(pdf)).pages)):
        bag[w] = bag.get(w, 0) + 1
    words = tokens(" ".join(segments))
    hit = 0
    for w in words:
        if bag.get(w, 0) > 0:
            bag[w] -= 1
            hit += 1
    return hit / max(1, len(words))


def render(pdf: Path, doc_id: str) -> list[str]:
    import pypdfium2 as pdfium

    out = []
    document = pdfium.PdfDocument(str(pdf))
    try:
        for i in range(len(document)):
            image = document[i].render(scale=1.0).to_pil().convert("L")
            name = f"previews/{doc_id}-p{i + 1}.png"
            image.save(REVIEW / name, optimize=True)
            out.append(name)
    finally:
        document.close()
    return out


def main() -> None:
    (REVIEW / "expected").mkdir(parents=True, exist_ok=True)
    (REVIEW / "previews").mkdir(parents=True, exist_ok=True)
    previous: dict[str, dict[str, str]] = {}
    csv_path = REVIEW / "review_manifest.csv"
    if csv_path.exists():
        with csv_path.open(encoding="utf-8", newline="") as fh:
            previous = {row["doc_id"]: row for row in csv.DictReader(fh)}
    rows: list[dict[str, Any]] = []
    previews: dict[str, list[str]] = {}
    for split in SPLITS:
        gt_dir = DATASET / split / "ground_truth"
        if not gt_dir.exists():
            continue
        records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(gt_dir.glob("*.json"))]
        records.sort(key=lambda r: (r.get("variant_of") is not None, r["doc_id"]))
        for gt in records:
            doc_id = gt["doc_id"]
            expected = REVIEW / "expected" / f"{doc_id}.txt"
            lines = [f"{i + 1:03d}  {seg}" for i, seg in enumerate(gt["expected_segments"])]
            lines += ["", "# critical fields"]
            lines += [f"{c['type']}: {c['value']}" for c in gt["critical_fields"]]
            expected.write_text("\n".join(lines) + "\n", encoding="utf-8")
            if gt.get("variant_of"):
                pages = previews.get(gt["variant_of"], [])
            elif gt["format"] == "pdf":
                pages = render(DATASET / split / gt["file"], doc_id)
            else:
                pages = []  # DOCX: open the file itself (Word exports are in sources/)
            previews[doc_id] = pages
            checks = dict(gt.get("automatic_checks", {}))
            if "text_presence_pypdf" in checks:
                # recomputed with Unicode folding; the raw value stays in the GT file
                checks["text_presence_pypdf"] = round(
                    presence_nfkc(DATASET / split / gt["file"], gt["expected_segments"]), 4
                )
            passed = checks_passed(checks)
            row = {
                "doc_id": doc_id,
                "split": gt["split"],
                "format": gt["format"],
                "producer": gt.get("producer", ""),
                "template": gt["template"],
                "domain": gt.get("domain", ""),
                "categories": ";".join(gt["categories"]),
                "drawing_order": gt.get("drawing_order", "logical"),
                "variant_of": gt.get("variant_of") or "",
                "file": f"{split}/{gt['file']}",
                "sha256": gt["sha256"],
                "expected_text_file": f"expected/{doc_id}.txt",
                "previews": ";".join(pages),
                "expected_segments": len(gt["expected_segments"]),
                "critical_fields": len(gt["critical_fields"]),
                "layout_labels": ";".join(gt["expected_layout_labels"]),
                "ground_truth_origin": gt.get("ground_truth_origin", "generated_from_spec"),
                "ground_truth_version": gt["ground_truth_version"],
                "automatic_checks": json.dumps(checks, sort_keys=True),
                "automatic_checks_passed": passed,
                "review_status": "auto_verified" if passed else "generated",
                "reviewer": "",
                "reviewed_at": "",
                "reviewer_notes": "",
            }
            old = previous.get(doc_id)
            if old and old.get("sha256") == gt["sha256"] and old.get("review_status") in HUMAN:
                for key in ("review_status", "reviewer", "reviewed_at", "reviewer_notes"):
                    row[key] = old.get(key, "")
            rows.append(row)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["review_status"]] = counts.get(row["review_status"], 0) + 1
    summary = {"documents": len(rows), "review_status_counts": counts, "rows": rows}
    (REVIEW / "review_manifest.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({"documents": len(rows), "review_status_counts": counts}), file=sys.stderr)


if __name__ == "__main__":
    main()
