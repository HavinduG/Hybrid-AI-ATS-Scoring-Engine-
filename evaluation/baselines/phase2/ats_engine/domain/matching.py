"""Requirement-to-CV matching results."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, NonEmptyStr, UnitInterval
from ats_engine.domain.evidence import Evidence, EvidenceOrigin


class MatchStatus(StrEnum):
    CONFIRMED = "confirmed"  # strong, verified CV evidence
    PARTIAL = "partial"  # related / weaker evidence (e.g. fewer years, adjacent skill)
    MISSING = "missing"  # CV was analysable and contains no supporting evidence
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"  # cannot decide (e.g. unreadable CV)


class MatchMethod(StrEnum):
    EXACT = "exact"
    ALIAS = "alias"
    FUZZY = "fuzzy"
    SEMANTIC = "semantic"
    CROSS_ENCODER_VERIFIED = "cross_encoder_verified"
    RULE = "rule"  # e.g. years-of-experience or degree-level comparison


class MatchSignals(DomainModel):
    """Raw model/heuristic outputs, kept separate from the final decision.

    ``semantic_similarity`` is a cosine similarity in [-1, 1]; it is an input to
    calibrated thresholds and is never reported as an accuracy or a percentage.
    """

    lexical_score: UnitInterval | None = None
    semantic_similarity: Annotated[float, Field(ge=-1.0, le=1.0)] | None = None
    cross_encoder_logit: float | None = None
    calibrated_probability: UnitInterval | None = None


class RequirementMatch(DomainModel):
    requirement_id: NonEmptyStr
    status: MatchStatus
    method: MatchMethod | None = None
    cv_evidence: list[Evidence] = Field(default_factory=list)
    signals: MatchSignals = Field(default_factory=MatchSignals)
    explanation: NonEmptyStr

    @model_validator(mode="after")
    def _evidence_rules(self) -> RequirementMatch:
        if self.status in {MatchStatus.CONFIRMED, MatchStatus.PARTIAL}:
            if not self.cv_evidence:
                raise ValueError(f"a {self.status.value} match requires CV evidence")
            if self.method is None:
                raise ValueError(f"a {self.status.value} match requires a match method")
        if any(e.origin is not EvidenceOrigin.CV for e in self.cv_evidence):
            raise ValueError("cv_evidence must originate from the CV")
        if self.status is MatchStatus.MISSING and self.cv_evidence:
            raise ValueError("a missing requirement cannot carry CV evidence")
        return self
