"""Scoring contracts. Scorers are deterministic functions of their inputs + config."""

from __future__ import annotations

from abc import abstractmethod

from ats_engine.domain.compatibility import CompatibilityScoringInput
from ats_engine.domain.cv import CandidateProfile
from ats_engine.domain.job import JobDescriptionProfile
from ats_engine.domain.matching import RequirementMatch
from ats_engine.domain.report import Recommendation
from ats_engine.domain.scoring import ScoreResult
from ats_engine.interfaces.base import EngineComponent
from ats_engine.scoring.config import ScoringConfig


class ATSCompatibilityScorer(EngineComponent):
    """Scores whether software can read the document, never the candidate.

    ``findings`` comes from ``domain.compatibility.scoring_input``, which also documents how
    issues, unknown checks and unavailable documents must be treated.
    """

    @abstractmethod
    def score(self, findings: CompatibilityScoringInput, config: ScoringConfig) -> ScoreResult: ...


class JobMatchScorer(EngineComponent):
    """Aggregates requirement matches into a job-match score.

    ``matches`` must come from ``domain.semantic.scoring_report``: similarity, semantic
    candidates and experimental statuses never earn credit.

    Must return ``insufficient_information`` (no value) rather than guessing when, for
    example, no requirements could be extracted from the job description.
    """

    @abstractmethod
    def score(
        self,
        job: JobDescriptionProfile,
        matches: list[RequirementMatch],
        cv: CandidateProfile,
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
