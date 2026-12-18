"""What counts once in a job match: requirements, logical groups, priorities and gaps.

This is the first step of the job match score and gives no credit. It reads the rule decisions only:
similarities, candidates and experimental statuses of the semantic mode cannot enter.
"""

from __future__ import annotations

from collections.abc import Iterable

from ats_engine.domain.common import DomainModel, NonEmptyStr
from ats_engine.domain.job import JobDescriptionProfile, JobRequirement, RequirementPriority
from ats_engine.domain.matching import (
    CandidateJobMatchReport,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.domain.scoring import (
    EvidenceReference,
    JobScoreCategory,
    MandatoryRequirement,
    MandatoryState,
    MandatorySummary,
)
from ats_engine.domain.semantic import scoring_report
from ats_engine.scoring.policy import CreditTreatment, JobMatchPolicy

_MODEL_METHODS = {MatchMethod.SEMANTIC, MatchMethod.CROSS_ENCODER_VERIFIED}
_OPEN = {
    MatchStatus.INSUFFICIENT_INFORMATION,
    MatchStatus.AMBIGUOUS,
    MatchStatus.NOT_APPLICABLE,
}


class ScoringUnit(DomainModel):
    """A requirement, or an outermost group with everything in it. It gets one weight."""

    unit_id: NonEmptyStr
    identities: list[str]  # what it is about; a shared identity must not count twice
    relation: str | None = None  # of a group
    min_count: int | None = None
    priority: RequirementPriority
    status: MatchStatus  # decided by the matching engine
    # Logical satisfaction. None: open. Progress is a different thing: see ``member_statuses``.
    satisfied: bool | None
    conditional: bool
    categories: list[JobScoreCategory]  # more than one for "degree or experience"
    requirement_ids: list[str]
    member_statuses: dict[str, MatchStatus]
    statements: list[str]  # section and clause, to recognise one statement extracted twice
    wording: list[str]  # the requirement's own words, normalised


def requirement_identity(requirement: JobRequirement) -> str:
    """Equal for "Python" and "3 years of Python": the same skill, asked for twice."""
    skills = [requirement.canonical_skill_id] if requirement.canonical_skill_id else []
    if requirement.experience:
        skills = requirement.experience.associated_skill_ids or skills
    return skills[0] if len(set(skills)) == 1 else requirement.requirement_id


def credit_treatment(
    status: MatchStatus, policy: JobMatchPolicy, *, cv_analysed: bool, evidence_valid: bool
) -> CreditTreatment:
    """How a status may be used. ``MEASURED`` is no number: ``job_match`` has to prove one."""
    treatment = policy.status_credit[status]
    if treatment is CreditTreatment.NONE_IF_ANALYSED:
        return CreditTreatment.NONE if cv_analysed else CreditTreatment.UNRESOLVED
    if treatment in (CreditTreatment.FULL, CreditTreatment.MEASURED) and not evidence_valid:
        return CreditTreatment.UNRESOLVED
    return treatment


def scoring_units(
    job: JobDescriptionProfile, report: CandidateJobMatchReport, policy: JobMatchPolicy
) -> list[ScoringUnit]:
    """Every requirement in exactly one unit, unless two outermost groups share it.

    Members and nested groups are inside their outermost group and get no weight of their own.
    """
    report = scoring_report(report)
    matches = {m.requirement_id: m for m in report.requirement_matches}
    groups = {g.group_id: g for g in report.group_matches}
    wanted = {r.requirement_id: r for r in job.requirements}
    if matches.keys() != wanted.keys() or groups.keys() != {g.group_id for g in job.groups}:
        raise ValueError("the matching report does not belong to this job description")
    if any(m.requirement_text not in {None, wanted[i].original_text} for i, m in matches.items()):
        raise ValueError("the matching report does not belong to this job description")
    if bad := sorted(i for i, m in matches.items() if m.method in _MODEL_METHODS):
        raise ValueError(f"decided by a model, which must not be scored: {bad}")

    def inside(group_id: str) -> set[str]:
        seen, todo = {group_id}, [group_id]
        while todo:
            new = [m for m in groups[todo.pop()].member_ids if m not in seen]
            seen.update(new)
            todo += [m for m in new if m in groups]
        return seen

    nested = {m for g in groups.values() for m in g.member_ids}
    covered: set[str] = set()
    units: list[ScoringUnit] = []
    # Outermost groups first. What remains belongs to a circular reference: it must not vanish.
    for group_id in sorted(groups, key=lambda g: (g in nested, g)):
        if group_id in covered:
            continue
        members = inside(group_id)
        covered |= members
        group = groups[group_id]
        units.append(
            _unit(
                group_id,
                group.status,
                RequirementPriority(group.priority or RequirementPriority.UNSPECIFIED),
                [r for i, r in wanted.items() if i in members],
                policy,
            ).model_copy(
                update={
                    "relation": group.relation,
                    "min_count": group.min_count,
                    "member_statuses": group.member_statuses,
                }
            )
        )
    units += [
        _unit(i, matches[i].status, r.priority, [r], policy)
        for i, r in wanted.items()
        if i not in covered
    ]
    return units


def _unit(
    unit_id: str,
    status: MatchStatus,
    priority: RequirementPriority,
    own: list[JobRequirement],
    policy: JobMatchPolicy,
) -> ScoringUnit:
    categories = {policy.requirement_categories[r.category] for r in own}
    return ScoringUnit(
        unit_id=unit_id,
        identities=list(dict.fromkeys(requirement_identity(r) for r in own)),
        priority=priority,
        status=status,
        satisfied=None if status in _OPEN else status is MatchStatus.CONFIRMED,
        conditional=any(r.condition for r in own),
        categories=[c for c in JobScoreCategory if c in categories],
        requirement_ids=[r.requirement_id for r in own],
        member_statuses={},
        statements=list(dict.fromkeys(f"{r.section_id}: {r.clause_text}" for r in own)),
        wording=[r.normalized_text for r in own],
    )


def repeated_identities(units: Iterable[ScoringUnit]) -> dict[str, list[str]]:
    """Identity -> units, where one thing is in several units. ``merge_units`` decides."""
    found: dict[str, list[str]] = {}
    for unit in units:
        for identity in unit.identities:
            found.setdefault(identity, []).append(unit.unit_id)
    return {k: v for k, v in found.items() if len(v) > 1}


def mandatory_summary(
    units: Iterable[ScoringUnit], job: JobDescriptionProfile, report: CandidateJobMatchReport
) -> MandatorySummary:
    """Units with an explicit "required". An unclear priority is not turned into a required one."""
    texts = {r.requirement_id: r.original_text for r in job.requirements}
    matches = {m.requirement_id: m for m in report.requirement_matches}
    out = []
    for unit in units:
        if (
            unit.priority is not RequirementPriority.REQUIRED
            or unit.status is MatchStatus.NOT_APPLICABLE
        ):
            continue
        if unit.satisfied:
            state = MandatoryState.CONFIRMED
        elif unit.satisfied is None or unit.conditional:
            state = MandatoryState.UNRESOLVED  # nobody knows whether the condition holds
        else:
            state = MandatoryState.UNSATISFIED
        left = [
            i
            for i in unit.requirement_ids
            if not unit.satisfied and matches[i].status is not MatchStatus.CONFIRMED
        ]
        if not unit.satisfied and not left:
            left = unit.requirement_ids  # confirmed, but the statement asks for more
        out.append(
            MandatoryRequirement(
                unit_id=unit.unit_id,
                state=state,
                match_status=unit.status.value,
                open_requirements=left,
                requirement_texts=[texts[i] for i in left],
                evidence=[e for i in unit.requirement_ids for e in evidence_references(matches[i])],
            )
        )
    return MandatorySummary(requirements=out)


def evidence_references(match: RequirementMatch) -> list[EvidenceReference]:
    return [
        EvidenceReference(
            source_id=match.requirement_id,
            page_number=e.page_number,
            record_id=e.record_id,
            span=e.span,
        )
        for e in match.cv_evidence
    ]
