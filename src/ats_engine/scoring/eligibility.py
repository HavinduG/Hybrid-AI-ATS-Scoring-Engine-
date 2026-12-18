"""Which compatibility problems a score may use: each cause once, and only if eligible.

Grouping by cause is the work of the compatibility analysis and is not repeated here. This
module turns its issues into two separate types, so that a finding that must not count cannot be
passed to a function that asks for an ``EligibleCause``.
"""

from __future__ import annotations

from collections import Counter
from typing import Annotated, Literal

from pydantic import Field

from ats_engine.domain.common import DomainModel, NonEmptyStr
from ats_engine.domain.compatibility import (
    CompatibilityIssue,
    CompatibilityScoringInput,
    ScoringEligibility,
)
from ats_engine.domain.scoring import CompatibilityScoreCategory, EvidenceReference
from ats_engine.scoring.policy import CompatibilityPolicy


class _Cause(DomainModel):
    root_cause_id: NonEmptyStr
    category: CompatibilityScoreCategory
    primary_rule_id: NonEmptyStr
    rule_ids: Annotated[list[str], Field(min_length=1)]
    evidence: list[EvidenceReference]


class EligibleCause(_Cause):
    """A demonstrated failure with a cause of its own. Step 7.2 decides what it costs."""

    eligibility: Literal[ScoringEligibility.ELIGIBLE]
    # Other issues that this one may have produced. They are named here and cost nothing extra.
    possible_consequences: list[str]


class WithheldCause(_Cause):
    """Shown in the breakdown, never part of a calculation."""

    eligibility: Literal[ScoringEligibility.NEEDS_POLICY, ScoringEligibility.EXCLUDED]
    possible_consequence_of: list[str]


class RootCauses(DomainModel):
    eligible: list[EligibleCause]
    withheld: list[WithheldCause]


def group_root_causes(
    findings: CompatibilityScoringInput, policy: CompatibilityPolicy
) -> RootCauses:
    """One entry per root cause, sorted by category and id.

    A cause has exactly one category, whichever rules found it. Two issues with one cause, a cause
    without a category and lists that disagree with the issues are errors, not guesses.
    """
    issues = findings.issues
    if twice := sorted(c for c, n in Counter(i.root_cause_id for i in issues).items() if n > 1):
        raise ValueError(f"more than one issue for a root cause: {twice}")
    marked = {
        i.root_cause_id for i in issues if i.scoring_eligibility is ScoringEligibility.ELIGIBLE
    }
    if marked != set(findings.eligible):
        raise ValueError("the list of eligible causes disagrees with the issues")
    place = list(CompatibilityScoreCategory)

    def order(issue: CompatibilityIssue) -> tuple[int, str]:
        return place.index(policy.category_of_cause(issue.root_cause_id)), issue.root_cause_id

    out = RootCauses(eligible=[], withheld=[])
    for issue in sorted(issues, key=order):
        common = {
            "root_cause_id": issue.root_cause_id,
            "category": policy.category_of_cause(issue.root_cause_id),
            "primary_rule_id": issue.primary_rule_id,
            "rule_ids": issue.rule_ids,
            "eligibility": issue.scoring_eligibility,
            "evidence": _evidence(findings, issue),
        }
        if issue.root_cause_id in marked:
            later = sorted(
                i.root_cause_id for i in issues if issue.root_cause_id in i.possible_consequence_of
            )
            out.eligible.append(
                EligibleCause.model_validate({**common, "possible_consequences": later})
            )
        else:
            before = sorted(issue.possible_consequence_of)
            out.withheld.append(
                WithheldCause.model_validate({**common, "possible_consequence_of": before})
            )
    return out


def _evidence(
    findings: CompatibilityScoringInput, issue: CompatibilityIssue
) -> list[EvidenceReference]:
    return [
        EvidenceReference(
            source_id=f.rule_id, page_number=e.page_number, block_id=e.block_id, span=e.span
        )
        for f in findings.findings
        if f.rule_id in issue.rule_ids
        for e in f.evidence
    ]
