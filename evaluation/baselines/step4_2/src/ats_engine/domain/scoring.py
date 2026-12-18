"""Score schemas.

Invariants enforced here (so no implementation can bypass them):

* A score value exists **only** when ``status == computed``; otherwise it is ``None``
  and ``missing_information`` explains why. No arbitrary fallback numbers.
* A computed score equals the sum of its computed components' weighted points.
* Every deduction carries a rule id, a human-readable reason and evidence.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr, Score100, UnitInterval
from ats_engine.domain.evidence import Evidence

SCORE_SUM_TOLERANCE = 0.05


class ScoreType(StrEnum):
    ATS_COMPATIBILITY = "ats_compatibility"
    JOB_MATCH = "job_match"


class ScoreStatus(StrEnum):
    COMPUTED = "computed"
    INSUFFICIENT_INFORMATION = "insufficient_information"
    NOT_APPLICABLE = "not_applicable"  # e.g. job match requested without a JD


class Deduction(DomainModel):
    rule_id: NonEmptyStr  # stable id defined in the scoring config
    component: NonEmptyStr
    points: Annotated[float, Field(gt=0.0, le=100.0)]
    reason: NonEmptyStr
    evidence: Annotated[list[Evidence], Field(min_length=1)]


class ScoreComponent(DomainModel):
    name: NonEmptyStr
    status: ScoreStatus
    weight: UnitInterval  # effective weight after any re-normalisation
    raw_value: UnitInterval | None = None  # component quality in [0, 1]
    weighted_points: Annotated[float, Field(ge=0.0, le=100.0)] | None = None
    explanation: NonEmptyStr

    @model_validator(mode="after")
    def _check(self) -> ScoreComponent:
        computed = self.status is ScoreStatus.COMPUTED
        if computed != (self.raw_value is not None) or computed != (
            self.weighted_points is not None
        ):
            raise ValueError("raw_value/weighted_points must be set iff component is computed")
        if self.raw_value is not None and self.weighted_points is not None:
            expected = self.raw_value * self.weight * 100.0
            if abs(expected - self.weighted_points) > SCORE_SUM_TOLERANCE:
                raise ValueError("weighted_points must equal raw_value * weight * 100")
        return self


class ScoreResult(DomainModel):
    score_type: ScoreType
    status: ScoreStatus
    value: Score100 | None = None
    components: list[ScoreComponent] = Field(default_factory=list)
    deductions: list[Deduction] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    algorithm_version: NonEmptyStr
    config_version: NonEmptyStr

    @model_validator(mode="after")
    def _check(self) -> ScoreResult:
        if self.status is ScoreStatus.COMPUTED:
            if self.value is None:
                raise ValueError("a computed score requires a value")
            computed = [c for c in self.components if c.status is ScoreStatus.COMPUTED]
            if not computed:
                raise ValueError("a computed score requires at least one computed component")
            total = sum(c.weighted_points or 0.0 for c in computed)
            if abs(total - self.value) > SCORE_SUM_TOLERANCE:
                raise ValueError("score value must equal the sum of component weighted points")
        else:
            if self.value is not None:
                raise ValueError(f"a score with status {self.status.value} must not have a value")
            if not self.missing_information:
                raise ValueError("a non-computed score must state the missing information")
        return self

    @classmethod
    def not_applicable(
        cls, score_type: ScoreType, reason: str, *, algorithm_version: str, config_version: str
    ) -> ScoreResult:
        return cls(
            score_type=score_type,
            status=ScoreStatus.NOT_APPLICABLE,
            missing_information=[reason],
            algorithm_version=algorithm_version,
            config_version=config_version,
        )
