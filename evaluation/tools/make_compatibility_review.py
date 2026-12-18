"""Make the blank review sheet for the compatibility documents.

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\make_compatibility_review.py

Writes ``datasets/compatibility_review_v1``: copies of the documents under neutral names,
``human_review.csv`` with empty answer columns, and ``key.json``, which connects the neutral
names with the original ones. The original names give the problem away, so a reviewer should not
open the key, the labels or the predictions first. Nothing is ever filled in or overwritten.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import shutil
from pathlib import Path

DATASETS = Path(__file__).resolve().parents[1] / "datasets"
SOURCE = DATASETS / "compatibility_v1"
TARGET = DATASETS / "compatibility_review_v1"
QUESTIONS = {
    "text": "Select everything, copy it into a plain text editor and compare it with the page. "
    "Is anything missing, changed or in the wrong order?",
    "hidden": "Does the copied text, or the file, hold text that you cannot see or can hardly "
    "read on the page?",
    "structure": "Can you find the contact details, the section headings and the period of every "
    "job in the copied text alone?",
    "file": "Does anything about the file itself (not about the candidate) need to be changed?",
}
ANSWERS = ("human_finding", "human_severity", "human_comments")


def main() -> None:
    if TARGET.exists():
        raise SystemExit(f"{TARGET} exists. A review sheet is never replaced.")
    documents = [
        d
        for split in ("development", "validation", "test")
        for d in json.loads((SOURCE / split / "labels.json").read_text("utf-8"))["documents"]
    ]
    random.Random(6).shuffle(documents)  # variants of one CV should not stand together
    (TARGET / "documents").mkdir(parents=True)
    key, rows = {}, []
    for number, d in enumerate(documents, 1):
        name = f"doc-{number:03}"
        file = f"documents/{name}.{d['format']}"
        shutil.copyfile(SOURCE / d["file"], TARGET / file)
        digest = hashlib.sha256((TARGET / file).read_bytes()).hexdigest()
        key[name] = {"doc_id": d["doc_id"], "split": d["split"], "sha256": digest}
        for question, text in QUESTIONS.items():
            rows.append(
                {
                    "row_id": f"{name}-{question}",
                    "document_id": name,
                    "format": d["format"],
                    "document": file,
                    "look_at": "whole document",
                    "question": text,
                    **dict.fromkeys(ANSWERS, ""),
                }
            )
    with (TARGET / "human_review.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (TARGET / "key.json").write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8")
    print(len(documents), "documents,", len(rows), "blank rows")


if __name__ == "__main__":
    main()
