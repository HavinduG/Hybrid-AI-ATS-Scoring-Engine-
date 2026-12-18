"""The review sheet stays blank and gives nothing away."""

from __future__ import annotations

import csv
import hashlib
import json

from evaluation.tools import make_compatibility_review as tool


def test_the_sheet_is_blank_and_neutral() -> None:
    with (tool.TARGET / "human_review.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    key = json.loads((tool.TARGET / "key.json").read_text(encoding="utf-8"))
    assert len(rows) == len(key) * len(tool.QUESTIONS) == 280
    assert all(row[column] == "" for row in rows for column in tool.ANSWERS)
    shown = json.dumps(rows)
    for name, entry in key.items():
        file = next(tool.TARGET.glob(f"documents/{name}.*"))
        assert hashlib.sha256(file.read_bytes()).hexdigest() == entry["sha256"]
        assert entry["doc_id"] not in shown
    assert not any(h in c for c in rows[0] for h in ("expected", "predict", "author", "problem"))
