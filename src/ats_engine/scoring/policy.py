"""Scoring policy from version 2.0.0: what both scores share, and what each has of its own.

The values are in ``config/scoring``. Policies that must not be switched by accident accept a
single value here: a new behaviour needs new code, a new configuration version and a review.
"""

from __future__ import annotations

import re
from collections.abc import Container
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, Literal

from pydantic import Field, field_validator, model_validator

from ats_engine.domain.job import RequirementCategory, RequirementPriority
from ats_engine.domain.matching import MatchStatus
from ats_engine.domain.scoring import (
    CalibrationMetadata,
    CompatibilityScoreCategory,
    JobScoreCategory,
)
from ats_engine.scoring.config import (
    SEMVER_RE,
    Unit,
    _Strict,
    check_excluded,
    check_weight_sum,
    load_versioned,
)

PositiveUnit = Annotated[float, Field(gt=0.0, le=1.0, allow_inf_nan=False)]


def _complete(values: Container[object], names: type[StrEnum], label: str) -> None:
    if missing := sorted(n.value for n in names if n not in values):
        raise ValueError(f"{label}: missing {missing}")


class CategoryWeight(_Strict):
    weight: Unit
    rationale: Annotated[str, Field(min_length=1)]


class SharedPolicy(_Strict):
    unresolved_criteria: Literal["lower_coverage"]
    not_applicable_criteria: Literal["exclude_from_denominator"]
    bounds: Literal["conditional_on_known_criteria"]
    display_decimals: Annotated[int, Field(ge=0, le=2)]


class CriterionPolicy(_Strict):
    property: Annotated[str, Field(min_length=1)]  # what a pass establishes
    rules: Annotated[list[str], Field(min_length=1)]


class NotScoredPolicy(_Strict):
    rules: Annotated[list[str], Field(min_length=1)]
    reason: Annotated[str, Field(min_length=1)]


class PrerequisitePolicy(_Strict):
    causes: Annotated[list[str], Field(min_length=1)]
    rules: Annotated[list[str], Field(min_length=1)]  # all have to pass
    minimum_words: Annotated[int, Field(ge=1)]
    maximum_unread_page_share: Unit


class CompatibilityScoringPolicy(_Strict):
    """The criterion universe of the compatibility score (from version 2.1.0)."""

    compatibility_versions: Annotated[list[str], Field(min_length=1)]
    credit: Literal["binary"]
    criterion_weighting: Literal["equal_in_category"]
    warning_on_criterion: Literal["unresolved"]
    possible_consequence: Literal["unresolved"]
    advice_on_criterion: Literal["ignored"]
    prerequisites: PrerequisitePolicy
    criteria: Annotated[dict[str, CriterionPolicy], Field(min_length=1)]  # by root cause
    not_scored: dict[str, NotScoredPolicy]  # by root cause
    descriptive_rules: list[str]


class CompatibilityPolicy(_Strict):
    categories: dict[CompatibilityScoreCategory, CategoryWeight]
    minimum_coverage: PositiveUnit
    needs_policy_findings: Literal["exclude"]
    rule_categories: dict[CompatibilityScoreCategory, list[str]]
    root_cause_categories: dict[CompatibilityScoreCategory, list[str]]
    scoring: CompatibilityScoringPolicy | None = None  # version 2.0.0 has none

    @model_validator(mode="after")
    def _check(self) -> CompatibilityPolicy:
        _complete(self.categories, CompatibilityScoreCategory, "compatibility.categories")
        check_weight_sum((c.weight for c in self.categories.values()), "compatibility")
        for label, mapping in (
            ("rule_categories", self.rule_categories),
            ("root_cause_categories", self.root_cause_categories),
        ):
            members = [m for ids in mapping.values() for m in ids]
            if len(members) != len(set(members)):
                raise ValueError(f"{label}: an id has more than one category")
        if self.scoring:
            self._check_universe(self.scoring)
        return self

    def _check_universe(self, scoring: CompatibilityScoringPolicy) -> None:
        """Every cause and every rule has exactly one role, so that nothing is dropped silently."""
        used = [r for c in scoring.criteria.values() for r in c.rules]
        used += [r for n in scoring.not_scored.values() for r in n.rules]
        used += scoring.prerequisites.rules + scoring.descriptive_rules
        causes = [*scoring.criteria, *scoring.not_scored, *scoring.prerequisites.causes]
        for label, found, mapping in (
            ("rules", used, self.rule_categories),
            ("causes", causes, self.root_cause_categories),
        ):
            if sorted(found) != sorted(i for ids in mapping.values() for i in ids):
                raise ValueError(f"scoring: the {label} do not have exactly one role each")
        for cause, criterion in scoring.criteria.items():
            if {self.category_of_rule(r) for r in criterion.rules} != {
                self.category_of_cause(cause)
            }:
                raise ValueError(f"scoring.criteria: {cause} has a rule of another category")
        if {self.category_of_cause(c) for c in scoring.criteria} != set(self.categories):
            raise ValueError("scoring.criteria: a category has no criterion")

    def category_of_cause(self, root_cause_id: str) -> CompatibilityScoreCategory:
        return _category(self.root_cause_categories, root_cause_id)

    def category_of_rule(self, rule_id: str) -> CompatibilityScoreCategory:
        return _category(self.rule_categories, rule_id)


def _category(
    mapping: dict[CompatibilityScoreCategory, list[str]], wanted: str
) -> CompatibilityScoreCategory:
    for category, members in mapping.items():
        if wanted in members:
            return category
    raise ValueError(f"{wanted!r} has no scoring category")


class CreditTreatment(StrEnum):
    FULL = "full"
    NONE = "none"
    NONE_IF_ANALYSED = "none_if_analysed"
    MEASURED = "measured"  # no number without validated quantities (step 7.3)
    UNRESOLVED = "unresolved"
    EXCLUDED = "excluded"


_T = CreditTreatment
# What a configuration may choose. No status but ``confirmed`` can ever earn full credit, and an
# open status can never become a success or a failure.
_ALLOWED: Final = {
    MatchStatus.CONFIRMED: {_T.FULL},
    MatchStatus.PARTIAL: {_T.MEASURED, _T.NONE, _T.UNRESOLVED},
    MatchStatus.RELATED: {_T.NONE, _T.UNRESOLVED},
    MatchStatus.NOT_EVIDENCED: {_T.NONE_IF_ANALYSED, _T.UNRESOLVED},
    MatchStatus.CONTRADICTION: {_T.NONE, _T.UNRESOLVED},
    MatchStatus.INSUFFICIENT_INFORMATION: {_T.UNRESOLVED},
    MatchStatus.AMBIGUOUS: {_T.UNRESOLVED},
    MatchStatus.NOT_APPLICABLE: {_T.EXCLUDED},
}


class LogicalGroupPolicy(_Strict):
    weighting: Literal["outermost_group_once"]
    satisfaction: Literal["matching_status"]
    progress: Literal["reported_separately"]
    conditional: Literal["unresolved"]


class JobPrerequisitePolicy(_Strict):
    minimum_units: Annotated[int, Field(ge=1)]


class JobScoringPolicy(_Strict):
    """How requirements are merged and credited (from version 2.2.0)."""

    matching_versions: Annotated[list[str], Field(min_length=1)]
    experience_credit: Literal["proportional", "binary"]
    qualitative_partial: Literal["unresolved"]
    unmet_qualification: Literal["none"]
    group_credit: Literal["binary", "member_share"]
    cross_category_group: Literal["first_stated_requirement"]
    duplicates: Literal["count_once"]
    subsumption: Literal["stronger_requirement_counts"]
    skill_with_duration: Literal["counted_as_experience"]
    priority_conflict: Literal["ambiguous"]
    unknown_condition: Literal["unresolved"]
    unverifiable_levels: list[Annotated[str, Field(min_length=1)]]
    unverifiable_validity: list[Annotated[str, Field(min_length=1)]]
    condition_patterns: list[Annotated[str, Field(min_length=1)]]
    prerequisites: JobPrerequisitePolicy
    limitations: Annotated[dict[str, str], Field(min_length=1)]

    @field_validator("condition_patterns")
    @classmethod
    def _compiles(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as error:
                raise ValueError(f"condition_patterns: {pattern!r}: {error}") from error
        return patterns


class JobMatchPolicy(_Strict):
    categories: dict[JobScoreCategory, CategoryWeight]
    minimum_coverage: PositiveUnit
    requirement_categories: dict[RequirementCategory, JobScoreCategory]
    skill_specific_experience: Literal["same_identity_as_skill"]
    priority_importance: dict[RequirementPriority, Unit]
    status_credit: dict[MatchStatus, CreditTreatment]
    logical_groups: LogicalGroupPolicy
    mandatory_gaps: Literal["reported_separately"]
    scoring: JobScoringPolicy | None = None  # versions before 2.2.0 have none

    @model_validator(mode="after")
    def _check(self) -> JobMatchPolicy:
        _complete(self.categories, JobScoreCategory, "job_match.categories")
        _complete(self.requirement_categories, RequirementCategory, "requirement_categories")
        _complete(self.priority_importance, RequirementPriority, "priority_importance")
        _complete(self.status_credit, MatchStatus, "status_credit")
        check_weight_sum((c.weight for c in self.categories.values()), "job_match")
        for status, treatment in self.status_credit.items():
            if treatment not in _ALLOWED[status]:
                raise ValueError(f"status_credit: {status} cannot be {treatment}")
        p, importance = RequirementPriority, self.priority_importance
        if importance[p.NOT_REQUIRED] != 0:
            raise ValueError("priority_importance: what is not required must weigh nothing")
        if not importance[p.REQUIRED] >= importance[p.PREFERRED] >= importance[p.OPTIONAL]:
            raise ValueError("priority_importance: required >= preferred >= optional")
        if max(importance[p.UNSPECIFIED], importance[p.AMBIGUOUS]) >= importance[p.REQUIRED]:
            raise ValueError("priority_importance: an unclear priority must be below required")
        return self


class ScoringPolicy(_Strict):
    config_version: Annotated[str, Field(pattern=SEMVER_RE.pattern)]
    algorithm_version: Annotated[str, Field(pattern=SEMVER_RE.pattern)]
    released: date
    description: str
    calibration: CalibrationMetadata
    shared: SharedPolicy
    compatibility: CompatibilityPolicy
    job_match: JobMatchPolicy
    excluded_attributes: frozenset[str]

    @model_validator(mode="after")
    def _check(self) -> ScoringPolicy:
        check_excluded(self.excluded_attributes)
        return self


def load_scoring_policy(config_dir: Path, version: str) -> ScoringPolicy:
    """Load and validate a policy. Raises ``ConfigurationError`` on any problem."""
    return load_versioned(config_dir, version, ScoringPolicy)
