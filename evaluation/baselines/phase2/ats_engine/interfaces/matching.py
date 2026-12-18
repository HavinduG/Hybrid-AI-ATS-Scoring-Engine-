"""Matching contracts: lexical / alias / fuzzy / semantic matching and verification."""

from __future__ import annotations

from abc import abstractmethod

from ats_engine.domain.common import DomainModel
from ats_engine.domain.cv import CVProfile
from ats_engine.domain.document import ParsedDocument
from ats_engine.domain.evidence import Evidence
from ats_engine.domain.job import JobRequirement
from ats_engine.domain.matching import MatchSignals, RequirementMatch
from ats_engine.interfaces.base import EngineComponent


class RequirementMatcher(EngineComponent):
    """Matches one requirement against the CV.

    Matchers are composed as a cascade (exact -> alias -> fuzzy -> semantic) by the
    matching service. A matcher returns ``None`` when it has no opinion, letting the
    next stage try; it returns a ``RequirementMatch`` when it reaches a decision.
    """

    @abstractmethod
    def match(
        self, requirement: JobRequirement, cv: CVProfile, document: ParsedDocument
    ) -> RequirementMatch | None: ...


class VerificationResult(DomainModel):
    supported: bool
    signals: MatchSignals


class EvidenceVerifier(EngineComponent):
    """Cross-encoder check that a candidate CV span really supports a requirement."""

    @abstractmethod
    def verify(self, requirement: JobRequirement, candidate: Evidence) -> VerificationResult: ...
