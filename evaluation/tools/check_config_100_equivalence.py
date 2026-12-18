"""Check that the current code with parsing config 1.0.0 reproduces the Phase 2 parser.

Config 1.0.0 is immutable: every Phase 2.1 behaviour is switched on only by keys that
1.0.0 does not set. This script parses every document of the given datasets with

* the frozen Phase 2 snapshot (evaluation/baselines/phase2, via phase2_worker.py), and
* the current code with config 1.0.0,

and compares reading-order text, normalised text and layout labels. Content-stream
indices are new in Phase 2.1 and are not compared. Writes a JSON summary to
evaluation/benchmarks/results/config_100_equivalence_<timestamp>.json.

Usage::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\check_config_100_equivalence.py
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_parsing_benchmark import predicted_labels
from run_parsing_benchmark_v2 import RESULTS_DIR, load_docs, run_phase2

from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.core.errors import ATSEngineError
from ats_engine.parsing.config import load_parsing_config
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.security.file_validation import validate_upload

DATASETS = ("v1_development", "regression", "development", "validation")


def main() -> None:
    settings = Settings(parser_isolation=ParserIsolation.IN_PROCESS, parsing_config_version="1.0.0")
    svc = DocumentParsingService(
        settings, load_parsing_config(settings.parsing_config_dir, "1.0.0")
    )
    docs = [d for name in DATASETS for d in load_docs(name)]
    phase2 = run_phase2(docs)
    differences = []
    for gt in docs:
        old = phase2[gt["path"]]
        path = Path(gt["path"])
        try:
            new = svc.parse(path, validate_upload(path.name, path.read_bytes(), settings))
        except ATSEngineError as exc:
            if not old["failed"]:
                differences.append(
                    {"doc_id": gt["doc_id"], "field": "failed", "error": exc.code.value}
                )
            continue
        if old["failed"]:
            differences.append({"doc_id": gt["doc_id"], "field": "failed_in_phase2_only"})
            continue
        for field, value in (
            ("reading_order_text", new.reading_order_text),
            ("normalized_text", new.normalized_text),
            ("status", new.status.value),
            ("labels", sorted(predicted_labels(new))),
        ):
            if old[field] != value:
                differences.append({"doc_id": gt["doc_id"], "field": field})
    result = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "datasets": list(DATASETS),
        "documents": len(docs),
        "identical": len(docs) - len({d["doc_id"] for d in differences}),
        "differences": differences,
    }
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = RESULTS_DIR / f"config_100_equivalence_{stamp}.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "differences"}), differences[:10])
    print(out)


if __name__ == "__main__":
    main()
