"""The ATS compatibility score: a finished compatibility report in, a ``ScoreResult`` out.

The criteria are a fixed list in the policy. A document decides the state of each one, never
which ones exist. A pass needs rules that ran and found nothing; everything open stays open.
Nothing is parsed, and no job description, candidate property or model is read.

Description and examples: docs/ATS_COMPATIBILITY_SCORING.md.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Final

from ats_engine.domain.common import ComponentInfo
from ats_engine.domain.compatibility import (
    PROBLEMS,
    AnalysisStatus,
    ATSCompatibilityReport,
    CompatibilityRuleResult,
    FindingKind,
    PageKind,
    RuleOutcome,
    ScoringEligibility,
    scoring_input,
)
from ats_engine.domain.scoring import (
    UNRESOLVED,
    CriterionState,
    ExcludedFinding,
    Prerequisite,
    RecommendationBasis,
    ScoreCriterion,
    ScoreLimitation,
    ScoreRecommendation,
    ScoreResult,
    ScoreStatus,
    ScoreType,
)
from ats_engine.interfaces.scoring import ATSCompatibilityScorer
from ats_engine.scoring.aggregation import calculate_score
from ats_engine.scoring.eligibility import EligibleCause, WithheldCause, group_root_causes
from ats_engine.scoring.policy import (
    CompatibilityPolicy,
    CompatibilityScoringPolicy,
    CriterionPolicy,
    ScoringPolicy,
)

# The API still loads 1.0.0 for its readiness answer. This score never uses that version.
POLICY_VERSION: Final = "2.1.0"

_S = CriterionState
_Rules = Mapping[str, CompatibilityRuleResult]
_Resolved = tuple[CriterionState, float | None, str]
_UNREAD_TEXT: Final = {PageKind.SCAN, PageKind.OUTLINED_TEXT}  # pages that do show text


class CompatibilityScorer(ATSCompatibilityScorer):
    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name="ats-compatibility-scorer", version=POLICY_VERSION)

    def score(self, report: ATSCompatibilityReport, policy: ScoringPolicy) -> ScoreResult:
        part = policy.compatibility
        if part.scoring is None:
            raise ValueError(f"policy {policy.config_version} has no compatibility criteria")
        rules = _checked_rules(report, part, part.scoring)
        causes = group_root_causes(scoring_input(report), part)
        conditions = _prerequisites(report, rules, part.scoring)
        missing = [p.reason for p in conditions if not p.met]
        readable = report.analysis_status is not AnalysisStatus.UNAVAILABLE
        found: dict[str, EligibleCause | WithheldCause] = {
            c.root_cause_id: c for c in causes.eligible
        }
        found |= {c.root_cause_id: c for c in causes.withheld}
        actions = {r.root_cause_id: r.action for r in report.recommendations}
        # Without a document nobody knows which criteria apply to it.
        criteria = [
            _criterion(
                cause,
                part.category_of_cause(cause).value,
                criterion,
                rules,
                found.get(cause),
                action=actions.get(cause),
            )
            for cause, criterion in part.scoring.criteria.items()
            if readable
        ]
        states = {c.criterion_id: c.state for c in criteria}
        blocked = ScoreStatus.INSUFFICIENT_INFORMATION if readable else ScoreStatus.UNAVAILABLE
        return calculate_score(
            ScoreType.ATS_COMPATIBILITY,
            criteria,
            policy,
            gaps=_gaps(report, criteria),
            withheld=(blocked, missing) if missing else None,
            prerequisites=conditions,
            excluded_findings=_excluded(found.values(), part.scoring, states),
            recommendations=_recommendations(report, part.scoring, states),
            limitations=[
                ScoreLimitation(
                    limitation_id=c.check_id,
                    description=c.description,
                    state=c.outcome.value,
                    limits_criteria=[
                        k
                        for k, v in part.scoring.criteria.items()
                        if set(v.rules) & {*c.limits_rules}
                    ],
                )
                for c in report.coverage.unsupported
                if c.outcome is not RuleOutcome.NOT_APPLICABLE
            ],
        )


def _checked_rules(
    report: ATSCompatibilityReport, part: CompatibilityPolicy, scoring: CompatibilityScoringPolicy
) -> dict[str, CompatibilityRuleResult]:
    version = report.metadata.config_version
    if version not in scoring.compatibility_versions:
        raise ValueError(f"reports of compatibility configuration {version} cannot be scored")
    rules = {r.rule_id: r for r in report.rules}
    known = {r for ids in part.rule_categories.values() for r in ids}
    if len(rules) != len(report.rules) or rules.keys() | {*report.coverage.disabled_rules} != known:
        raise ValueError("the rules of the report are not the rules of the scoring policy")
    return rules


def _prerequisites(
    report: ATSCompatibilityReport, rules: _Rules, scoring: CompatibilityScoringPolicy
) -> list[Prerequisite]:
    policy = scoring.prerequisites
    out = [
        Prerequisite(
            prerequisite_id=rule_id,
            met=rule_id in rules and rules[rule_id].outcome is RuleOutcome.PASS,
            reason=f"{rules[rule_id].name}: {rules[rule_id].message}"
            if rule_id in rules
            else "This check is switched off.",
        )
        for rule_id in policy.rules
    ]
    facts = report.characteristics
    if facts is None:
        return out
    out.append(
        Prerequisite(
            prerequisite_id="minimum_words",
            met=facts.word_count >= policy.minimum_words,
            reason=f"{facts.word_count} words were read; at least {policy.minimum_words} are "
            "needed for an assessment.",
        )
    )
    if facts.page_count:
        unread = _unread_pages(report)
        share = min(1.0, unread / facts.page_count)
        out.append(
            Prerequisite(
                prerequisite_id="maximum_unread_page_share",
                met=share <= policy.maximum_unread_page_share,
                reason=f"{unread} of {facts.page_count} page(s) show text that was not read; at "
                f"most {policy.maximum_unread_page_share:.0%} are accepted.",
            )
        )
    return out


def _unread_pages(report: ATSCompatibilityReport) -> int:
    """Pages that show text which was not read. Photos, charts and drawings are not counted."""
    kinds = report.characteristics.page_kinds.values() if report.characteristics else ()
    failed = sum(r.evidence_total for r in report.rules if r.root_cause_id == "page_failed")
    return sum(kind in _UNREAD_TEXT for kind in kinds) + failed


def _gaps(report: ATSCompatibilityReport, criteria: list[ScoreCriterion]) -> list[str]:
    if unread := _unread_pages(report):
        return [
            f"{unread} page(s) with text were not read. All other criteria describe only the rest "
            "of the document."
        ]
    if report.analysis_status is AnalysisStatus.COMPLETE or any(
        c.state in UNRESOLVED for c in criteria
    ):
        return []
    return ["The analysis of the document is incomplete."]


def _criterion(
    cause_id: str,
    category: str,
    criterion: CriterionPolicy,
    rules: _Rules,
    cause: EligibleCause | WithheldCause | None,
    *,
    action: str | None,
) -> ScoreCriterion:
    state, credit, why = _resolve(criterion, rules, cause)
    own = [rules[r] for r in criterion.rules if r in rules]
    problem = cause is not None and (credit == 0 or state is _S.UNKNOWN)
    return ScoreCriterion(
        criterion_id=cause_id,
        category=category,
        state=state,
        credit=credit,
        reason=f"{criterion.property} {why}",
        root_cause_id=cause_id if problem else None,
        rule_ids=list(dict.fromkeys([*criterion.rules, *(cause.rule_ids if cause else [])])),
        evidence=cause.evidence if cause and problem else [],
        occurrences=sum(rules[r].evidence_total for r in cause.rule_ids)
        if cause and problem
        else 0,
        requires=sorted({q.value for r in own for q in r.requires}),
        recommendation=action if problem else None,
    )


def _resolve(
    criterion: CriterionPolicy, rules: _Rules, cause: EligibleCause | WithheldCause | None
) -> _Resolved:
    """State, credit and reason. In doubt the criterion stays open; see the table in the docs."""
    if isinstance(cause, EligibleCause):
        return _S.EVALUATED, 0.0, "Broken: a demonstrated failure with a cause of its own."
    if any(r not in rules for r in criterion.rules):
        return _S.DISABLED, None, "A check is switched off."
    if cause is not None and cause.eligibility is ScoringEligibility.NEEDS_POLICY:
        if cause.possible_consequence_of:
            names = ", ".join(cause.possible_consequence_of)
            return _S.UNKNOWN, None, f"Open: the problem can be a consequence of {names}."
        return _S.UNKNOWN, None, "Open: there is a warning, but no demonstrated failure."
    return _from_rules(criterion, rules)


def _from_rules(criterion: CriterionPolicy, rules: _Rules) -> _Resolved:
    """No issue has this cause. Only rules that ran and found nothing establish a pass."""
    relevant = [
        r
        for r in (rules[i] for i in criterion.rules)
        if r.kind not in (FindingKind.NOT_APPLICABLE, FindingKind.PRACTICAL_ADVICE)
    ]
    if not relevant:
        return _S.NOT_APPLICABLE, None, f"Does not apply: {rules[criterion.rules[0]].message}"
    # A rule can name a more specific cause. That cause has its own criterion.
    if other := [f"{r.rule_id} found {r.root_cause_id}" for r in relevant if r.outcome in PROBLEMS]:
        return _S.UNKNOWN, None, f"Open: {', '.join(other)}."
    open_ = [r for r in relevant if r.outcome is not RuleOutcome.PASS]
    if not open_:
        return _S.EVALUATED, 1.0, "Established by: " + ", ".join(r.rule_id for r in relevant) + "."
    reason = "Open: " + " ".join(dict.fromkeys(r.message for r in open_))
    if any(r.outcome is RuleOutcome.UNKNOWN for r in open_):
        return _S.UNKNOWN, None, reason
    return (_S.UNSUPPORTED if any(r.requires for r in open_) else _S.NOT_EVALUATED), None, reason


def _excluded(
    causes: Iterable[EligibleCause | WithheldCause],
    scoring: CompatibilityScoringPolicy,
    states: Mapping[str, CriterionState],
) -> list[ExcludedFinding]:
    out = []
    for c in causes:
        if c.root_cause_id in scoring.not_scored:
            reason = scoring.not_scored[c.root_cause_id].reason
        elif c.root_cause_id in scoring.prerequisites.causes or not states:
            reason = "A missing prerequisite: there is no score to deduct from."
        elif c.eligibility is ScoringEligibility.EXCLUDED:
            reason = "Advice for the candidate. It is no reading problem."
        else:
            continue  # it is the criterion of the same name
        out.append(
            ExcludedFinding(
                root_cause_id=c.root_cause_id,
                category=c.category.value,
                rule_ids=c.rule_ids,
                reason=reason,
                evidence=c.evidence,
            )
        )
    return out


def _recommendations(
    report: ATSCompatibilityReport,
    scoring: CompatibilityScoringPolicy,
    states: Mapping[str, CriterionState],
) -> list[ScoreRecommendation]:
    """The advice of the analysis, most important first. None is added or changed."""
    basis = RecommendationBasis
    eligible = {
        i.root_cause_id
        for i in report.issues
        if i.scoring_eligibility is ScoringEligibility.ELIGIBLE
    }

    def why(cause: str, rule_ids: list[str]) -> RecommendationBasis:
        if {*rule_ids} & {*scoring.prerequisites.rules}:
            return basis.PREREQUISITE
        if cause in eligible:
            return basis.DEMONSTRATED_FAILURE
        return basis.UNRESOLVED if states.get(cause) is _S.UNKNOWN else basis.NOT_SCORED

    out = [
        ScoreRecommendation(
            root_cause_id=r.root_cause_id,
            basis=why(r.root_cause_id, r.rule_ids),
            impact=r.impact,
            action=r.action,
        )
        for r in report.recommendations
    ]
    return sorted(out, key=lambda r: list(basis).index(r.basis))  # stable: severity stays second
