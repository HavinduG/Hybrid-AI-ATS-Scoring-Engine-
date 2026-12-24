"""Matching contracts (Phase 4) and the verification contract reserved for later phases."""

from __future__ import annotations

from abc import abstractmethod
from dataclasses import dataclass
from datetime import date

from ats_engine.domain.common import DomainModel
from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.evidence import Evidence
from ats_engine.domain.job import JobExtractionResult, JobRequirement
from ats_engine.domain.matching import MatchSignals, RequirementMatch
from ats_engine.interfaces.base import EngineComponent


@dataclass(frozen=True, slots=True)
class MatchInput:
    """Everything a matcher may look at. Contact details are never used by matchers."""

    cv: CVExtractionResult
    job: JobExtractionResult
    reference_date: date
    # Source texts the evidence spans index into (None = spans cannot be checked).
    cv_text: str | None = None
    job_text: str | None = None
    # ``cv_text`` with every excluded passage blanked, so that no rule reads a date in it.
    usable_text: str | None = None


class RequirementMatcher(EngineComponent):
    """Decides one requirement of the categories it supports, from evidence only."""

    @abstractmethod
    def match(self, requirement: JobRequirement, data: MatchInput) -> RequirementMatch: ...


class VerificationResult(DomainModel):
    supported: bool
    signals: MatchSignals


class EvidenceVerifier(EngineComponent):
    """Reserved: model-based check that a CV span supports a requirement (not Phase 4)."""

    @abstractmethod
    def verify(self, requirement: JobRequirement, candidate: Evidence) -> VerificationResult: ...
