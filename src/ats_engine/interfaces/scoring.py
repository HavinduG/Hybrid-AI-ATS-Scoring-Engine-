"""Scoring contracts. Scorers are deterministic functions of their inputs and the policy.

The two scores are independent. Neither reads the other, and there is no combined score.
"""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Mapping

from ats_engine.domain.compatibility import ATSCompatibilityReport
from ats_engine.domain.job import JobExtractionResult
from ats_engine.domain.matching import CandidateJobMatchReport, RequirementMatch
from ats_engine.domain.report import Recommendation
from ats_engine.domain.scoring import ScoreResult
from ats_engine.interfaces.base import EngineComponent
from ats_engine.scoring.policy import ScoringPolicy


class ATSCompatibilityScorer(EngineComponent):
    """Scores whether software can read the document, never the candidate.

    ``domain.compatibility.scoring_input`` documents how issues, unknown checks and unavailable
    documents must be treated. Neither the file nor a job description is needed.
    """

    @abstractmethod
    def score(self, report: ATSCompatibilityReport, policy: ScoringPolicy) -> ScoreResult: ...


class JobMatchScorer(EngineComponent):
    """Aggregates requirement matches into a job-match score.

    Only ``domain.semantic.scoring_report(report)`` may be read: similarity, semantic
    candidates and experimental statuses never earn credit.

    Returns ``not_applicable`` without a job description, never zero. Must return
    ``insufficient_information`` (no value) rather than guessing when, for example, no
    requirements could be extracted from the job description. ``applicability`` says for which
    requirements somebody knows whether their condition holds.
    """

    @abstractmethod
    def score(
        self,
        job: JobExtractionResult | None,
        report: CandidateJobMatchReport | None,
        policy: ScoringPolicy,
        *,
        applicability: Mapping[str, bool] | None = None,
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
