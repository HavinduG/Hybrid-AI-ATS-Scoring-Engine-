"""Scoring contracts. Scorers are deterministic functions of their inputs + config."""

from __future__ import annotations

from abc import abstractmethod

from ats_engine.domain.cv import CVProfile
from ats_engine.domain.document import ParsedDocument
from ats_engine.domain.job import JobProfile
from ats_engine.domain.matching import RequirementMatch
from ats_engine.domain.report import Recommendation
from ats_engine.domain.scoring import ScoreResult
from ats_engine.interfaces.base import EngineComponent
from ats_engine.scoring.config import ScoringConfig


class ATSCompatibilityScorer(EngineComponent):
    """Scores parseability/formatting/structure. Must work without a job description."""

    @abstractmethod
    def score(
        self, document: ParsedDocument, cv: CVProfile, config: ScoringConfig
    ) -> ScoreResult: ...


class JobMatchScorer(EngineComponent):
    """Aggregates requirement matches into a job-match score.

    Must return ``insufficient_information`` (no value) rather than guessing when, for
    example, no requirements could be extracted from the job description.
    """

    @abstractmethod
    def score(
        self,
        job: JobProfile,
        matches: list[RequirementMatch],
        cv: CVProfile,
        config: ScoringConfig,
    ) -> ScoreResult: ...


class RecommendationGenerator(EngineComponent):
    """Turns deductions and missing requirements into evidence-backed recommendations."""

    @abstractmethod
    def generate(
        self,
        ats_score: ScoreResult,
        job_score: ScoreResult,
        matches: list[RequirementMatch],
    ) -> list[Recommendation]: ...
