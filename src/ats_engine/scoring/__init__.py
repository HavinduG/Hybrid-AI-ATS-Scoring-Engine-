"""Shared scoring foundation: policy, arithmetic, eligibility and grouping.

The compatibility score is in ``scoring.compatibility``, the job match score in
``scoring.job_match``. See docs/SCORING_ARCHITECTURE.md.
"""

from ats_engine.scoring.config import (
    ScoringConfig,
    available_versions,
    load_scoring_config,
)
from ats_engine.scoring.policy import ScoringPolicy, load_scoring_policy

__all__ = [
    "ScoringConfig",
    "ScoringPolicy",
    "available_versions",
    "load_scoring_config",
    "load_scoring_policy",
]
