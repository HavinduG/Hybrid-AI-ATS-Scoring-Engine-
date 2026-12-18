"""Schema for human-labelled evaluation examples.

One JSON Lines record per CV/JD pair. Files live under ``evaluation/datasets/<split>/``.
The held-out ``test`` split must never be used for calibration or threshold tuning.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from ats_engine.domain.common import DomainModel, NonEmptyStr, Score100
from ats_engine.domain.job import RequirementPriority
from ats_engine.domain.matching import MatchStatus


class DatasetSplit(StrEnum):
    TRAIN = "train"  # optional: only for learned components
    VALIDATION = "validation"  # calibration of weights/thresholds
    TEST = "test"  # held-out; reported results only


class GoldRequirementLabel(DomainModel):
    requirement_text: NonEmptyStr
    priority: RequirementPriority
    status: MatchStatus
    cv_evidence_snippets: list[str] = Field(default_factory=list)


class HumanScore(DomainModel):
    annotator_id: NonEmptyStr  # pseudonymous id, never a real name
    ats_compatibility: Score100 | None = None
    job_match: Score100 | None = None


class LabelledExample(DomainModel):
    example_id: NonEmptyStr
    split: DatasetSplit
    cv_file: NonEmptyStr  # relative path; documents must be anonymised/synthetic
    job_description_file: str | None = None
    gold_extracted_text_file: str | None = None  # for extraction accuracy (CER/WER)
    gold_skills: list[NonEmptyStr] = Field(default_factory=list)
    gold_requirements: list[GoldRequirementLabel] = Field(default_factory=list)
    human_scores: Annotated[list[HumanScore], Field(min_length=0)] = Field(default_factory=list)
    notes: str = ""
