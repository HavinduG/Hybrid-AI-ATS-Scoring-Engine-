from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from ats_engine.evaluation.datasets import DatasetSplit, LabelledExample

RECORD = {
    "example_id": "val-0001",
    "split": "validation",
    "cv_file": "validation/docs/val-0001.pdf",
    "job_description_file": "validation/docs/val-0001.jd.txt",
    "gold_skills": ["python", "sql"],
    "gold_requirements": [
        {
            "requirement_text": "3+ years Python",
            "priority": "required",
            "status": "confirmed",
            "cv_evidence_snippets": ["Python developer 2019-2024"],
        }
    ],
    "human_scores": [{"annotator_id": "ann-01", "ats_compatibility": 78, "job_match": 64}],
}


def test_jsonl_record_round_trips() -> None:
    example = LabelledExample.model_validate_json(json.dumps(RECORD))
    assert example.split is DatasetSplit.VALIDATION
    assert example.human_scores[0].job_match == 64


def test_human_scores_bounded() -> None:
    bad = {**RECORD, "human_scores": [{"annotator_id": "a", "job_match": 140}]}
    with pytest.raises(ValidationError):
        LabelledExample.model_validate(bad)


def test_unknown_split_rejected() -> None:
    with pytest.raises(ValidationError):
        LabelledExample.model_validate({**RECORD, "split": "everything"})
