"""Regression guard on the *validation* split only (the held-out test split is never used
by tests, so it is not tuned against). Thresholds are the Phase 2 targets for clean docs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.evaluation.parsing_metrics import (
    cer,
    critical_recall,
    eval_normalize,
    reading_order,
    wer,
)
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.security.file_validation import validate_upload
from tests.conftest import PROJECT_ROOT

SPLIT = PROJECT_ROOT / "evaluation" / "datasets" / "parsing_v1" / "validation"
GROUND_TRUTH = sorted((SPLIT / "ground_truth").glob("*.json")) if SPLIT.exists() else []


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


@pytest.fixture(scope="module")
def service() -> DocumentParsingService:
    return DocumentParsingService(
        Settings(_env_file=None, parser_isolation=ParserIsolation.IN_PROCESS)
    )  # type: ignore[call-arg]


@pytest.mark.skipif(not GROUND_TRUTH, reason="validation dataset not generated")
@pytest.mark.parametrize("gt_path", GROUND_TRUTH, ids=[p.stem for p in GROUND_TRUTH])
def test_validation_document(gt_path: Path, service: DocumentParsingService) -> None:
    gt = _load(gt_path)
    path = SPLIT / gt["file"]
    content = path.read_bytes()
    doc = service.parse(path, validate_upload(path.name, content, service.settings))
    assert doc.status.value == gt["expected_status_without_ocr"]
    if "clean" not in gt["categories"]:
        return  # scanned documents need OCR, which is measured separately
    ref = eval_normalize("\n".join(gt["expected_segments"]))
    hyp = eval_normalize(doc.normalized_text)
    assert cer(ref, hyp) < 0.01
    assert wer(ref, hyp) < 0.02
    recall, missing = critical_recall(
        [eval_normalize(c["value"]) for c in gt["critical_fields"]], hyp
    )
    assert recall > 0.98, missing
    order = reading_order([eval_normalize(s) for s in gt["expected_segments"]], hyp)
    assert order.accuracy is None or order.accuracy > 0.95
    for term in gt["technical_terms"]:
        assert eval_normalize(term) in hyp
