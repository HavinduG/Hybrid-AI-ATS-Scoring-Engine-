"""The job match score: requirements and their match decisions in, a ``ScoreResult`` out.

Three steps. ``evaluate_units`` gives every requirement or outermost group a credit, or leaves it
open. ``merge_units`` counts repeated and implied statements once. ``calculate_score`` does the
arithmetic. A credit can only be lower than the decision of the matching engine, never higher,
and that decision stays visible. Nothing semantic is read.

Description and examples: docs/JOB_MATCH_SCORING.md.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Final

from ats_engine.domain.common import ComponentInfo
from ats_engine.domain.cv import (
    CompletionStatus,
    MentionQualifier,
    SkillContext,
    SkillEvidenceStatus,
)
from ats_engine.domain.extraction import ExtractionStatus
from ats_engine.domain.job import (
    GroupRelation,
    JobExtractionResult,
    JobRequirement,
    RequirementCategory,
    RequirementPriority,
)
from ats_engine.domain.matching import (
    CandidateJobMatchReport,
    LogicalGroupMatch,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.domain.scoring import (
    CriterionState,
    JobCriterionDetail,
    JobScoreCategory,
    MandatorySummary,
    MergedRequirement,
    MergeKind,
    Prerequisite,
    ScoreCriterion,
    ScoreLimitation,
    ScoreResult,
    ScoreStatus,
    ScoreType,
    ScoringWarning,
)
from ats_engine.domain.semantic import scoring_report
from ats_engine.interfaces.scoring import JobMatchScorer as JobMatchScorerInterface
from ats_engine.matching.safeguards import asks_for_professional_use
from ats_engine.scoring.aggregation import calculate_score, empty_score
from ats_engine.scoring.normalization import (
    SKILL_CATEGORIES,
    Key,
    Leaf,
    asked_level,
    group_key,
    implies,
    requirement_key,
    subjects,
)
from ats_engine.scoring.policy import (
    CreditTreatment,
    JobMatchPolicy,
    JobScoringPolicy,
    ScoringPolicy,
)
from ats_engine.scoring.requirements import (
    ScoringUnit,
    credit_treatment,
    evidence_references,
    mandatory_summary,
    scoring_units,
)

# The API still loads 1.0.0 for its readiness answer. This score never uses that version.
JOB_POLICY_VERSION: Final = "2.2.0"

_S, _P, _T = CriterionState, RequirementPriority, CreditTreatment
# The engine has no rule that could decide these: no known skill, name or level.
_NO_RULE: Final = frozenset(
    {"MAT-EN-002", "MAT-EN-003", "MAT-SK-000", "MAT-RE-003", "MAT-ED-000", "MAT-CE-000"}
)
_CUT_OFF: Final = frozenset({"JDX-001", "JDX-003"})  # part of the job description was not read
_YEARS_RE: Final = re.compile(r"\b(?:years?|yrs?|months?)\b", re.I)
_KNOWN_SKILL: Final = frozenset({"demonstrated", "certified", "listed"})
_UNFINISHED: Final = frozenset({CompletionStatus.ONGOING.value, CompletionStatus.EXPECTED.value})
_MET: Final = "Confirmed by the matching engine, with evidence."


@dataclass(frozen=True, slots=True)
class _Decision:
    state: CriterionState
    reason: str
    credit: float | None = None
    satisfied: bool | None = None
    required_months: int | None = None
    evidenced_months: int | None = None
    conditional: bool = False


@dataclass(slots=True)
class JobUnit:
    """A unit of weight, its credit and what was merged into it."""

    unit: ScoringUnit
    key: Key
    category: JobScoreCategory
    decision: _Decision
    recommendation: str | None = None
    member_credits: dict[str, float | None] = field(default_factory=dict)
    merged: list[MergedRequirement] = field(default_factory=list)

    @property
    def applies(self) -> bool:
        return self.decision.state is not _S.NOT_APPLICABLE


class JobMatchScorer(JobMatchScorerInterface):
    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name="job-match-scorer", version=JOB_POLICY_VERSION)

    def score(
        self,
        job: JobExtractionResult | None,
        report: CandidateJobMatchReport | None,
        policy: ScoringPolicy,
        *,
        applicability: Mapping[str, bool] | None = None,
    ) -> ScoreResult:
        part = policy.job_match
        if part.scoring is None:
            raise ValueError(f"policy {policy.config_version} has no job match rules")
        if job is None:
            return empty_score(
                ScoreType.JOB_MATCH, ScoreStatus.NOT_APPLICABLE, "No job description.", policy
            )
        if report is None:
            return empty_score(
                ScoreType.JOB_MATCH, ScoreStatus.UNAVAILABLE, "No matching report.", policy
            )
        units = evaluate_units(job, report, part, applicability=applicability)
        units, warnings = merge_units(units, part)
        warnings += _warnings(units)
        readable = report.metadata.cv_extraction_status != ExtractionStatus.UNAVAILABLE.value
        conditions = _prerequisites(units, part, readable=readable)
        missing = [p.reason for p in conditions if not p.met]
        cut_off = any(w.code in _CUT_OFF for w in job.warnings) or any(
            "MAT-EN-003" in m.rule_ids for m in report.requirement_matches
        )
        return calculate_score(
            ScoreType.JOB_MATCH,
            criteria(units, part, report),
            policy,
            uncertain_categories=list(JobScoreCategory) if cut_off else (),
            gaps=_gaps(job, units),
            mandatory=_mandatory(units, job, report),
            warnings=warnings,
            withheld=(
                ScoreStatus.INSUFFICIENT_INFORMATION if readable else ScoreStatus.UNAVAILABLE,
                missing,
            )
            if missing
            else None,
            prerequisites=conditions,
            limitations=[
                ScoreLimitation(limitation_id=k, description=v, state="known")
                for k, v in part.scoring.limitations.items()
            ],
        )


# ------------------------------------------------------------------------- credit of one unit
def evaluate_units(
    job: JobExtractionResult,
    report: CandidateJobMatchReport,
    policy: JobMatchPolicy,
    *,
    applicability: Mapping[str, bool] | None = None,
) -> list[JobUnit]:
    """Every requirement and outermost group with its credit, before repetitions are merged.

    ``applicability``: requirement id -> whether its condition holds, if somebody knows it.
    """
    return _Evaluator(job, scoring_report(report), policy, applicability or {}).units()


class _Evaluator:
    def __init__(
        self,
        job: JobExtractionResult,
        report: CandidateJobMatchReport,
        policy: JobMatchPolicy,
        applicability: Mapping[str, bool],
    ) -> None:
        if policy.scoring is None:
            raise ValueError("the policy has no job match rules")
        self.scoring: JobScoringPolicy = policy.scoring
        version = report.metadata.matching_config_version
        if version not in self.scoring.matching_versions:
            raise ValueError(f"reports of matching configuration {version} cannot be scored")
        self.partition = scoring_units(job.profile, report, policy)
        self.policy = policy
        self.known = applicability
        self.requirements = {r.requirement_id: r for r in job.profile.requirements}
        if unknown := sorted(applicability.keys() - self.requirements.keys()):
            raise ValueError(f"applicability names unknown requirements: {unknown}")
        self.matches = {m.requirement_id: m for m in report.requirement_matches}
        self.groups = {g.group_id: g for g in report.group_matches}
        self.cv_read = (
            report.metadata.cv_is_complete
            and report.metadata.cv_extraction_status != ExtractionStatus.UNAVAILABLE.value
        )
        self.conditions = [re.compile(p, re.I) for p in self.scoring.condition_patterns]
        self.read_clauses = {r.clause_text for r in self.requirements.values() if r.condition}
        self.dated = {
            (r.section_id, r.clause_text)
            for r in self.requirements.values()
            if r.experience and (r.experience.min_years or r.experience.max_years)
        }
        self.skilled = {
            (r.section_id, r.clause_text)
            for r in self.requirements.values()
            if r.category is RequirementCategory.TECHNICAL_SKILL and r.is_explicit
        }
        self.credits: dict[str, float | None] = {}

    def units(self) -> list[JobUnit]:
        out = []
        for unit in self.partition:
            key, decision = self._evaluate(unit.unit_id, ())
            group = self.groups.get(unit.unit_id)
            first = min(unit.requirement_ids, key=self._position)
            if self.policy.priority_importance[unit.priority] == 0 and (
                decision.state is not _S.NOT_APPLICABLE
            ):
                decision = replace(
                    decision,
                    state=_S.NOT_APPLICABLE,
                    credit=None,
                    reason=f"The job description calls it {unit.priority.value}. It has no weight.",
                )
            advice = None
            if decision.satisfied is not True and group is None:
                advice = self.matches[unit.unit_id].recommendation
            out.append(
                JobUnit(
                    unit=unit,
                    key=key,
                    category=self.policy.requirement_categories[self.requirements[first].category],
                    decision=decision,
                    recommendation=advice,
                    member_credits={m: self.credits.get(m) for m in group.member_ids}
                    if group
                    else {},
                )
            )
        self._join_duties(out)
        return sorted(out, key=lambda u: min(map(self._position, u.unit.requirement_ids)))

    def _position(self, requirement_id: str) -> tuple[int, str]:
        span = self.requirements[requirement_id].evidence[0].span
        return (span.start if span else 0, requirement_id)

    def _evaluate(self, item: str, path: tuple[str, ...]) -> tuple[Key, _Decision]:
        if item in self.groups:
            key, decision = self._group(self.groups[item], path)
        else:
            req, match = self.requirements[item], self.matches[item]
            condition = self._condition(req)
            unshown = self._unshown(req)
            key = requirement_key(req, unshown=unshown, condition=condition)
            decision = self._requirement(req, match, unshown, conditional=condition is not None)
        self.credits[item] = decision.credit
        return key, decision

    def _condition(self, req: JobRequirement) -> str | None:
        """The statement, if it has a visible condition that nobody has decided."""
        if self.known.get(req.requirement_id):
            return None
        return stated_condition(req, self.conditions, self.read_clauses)

    # ------------------------------------------------------------------ one requirement
    def _requirement(
        self,
        req: JobRequirement,
        match: RequirementMatch,
        unshown: str | None,
        *,
        conditional: bool,
    ) -> _Decision:
        exp = match.experience
        required = round(exp.required_min_years * 12) if exp and exp.required_min_years else None
        treatment = credit_treatment(
            match.status,
            self.policy,
            cv_analysed=self.cv_read,
            evidence_valid=any(e.valid for e in match.cv_evidence),
        )
        credit: float | None = None
        state: CriterionState | None = None
        if self.known.get(req.requirement_id) is False:
            state, reason = _S.NOT_APPLICABLE, "The condition of this requirement does not hold."
        elif treatment is _T.EXCLUDED:
            state, reason = _S.NOT_APPLICABLE, match.explanation
        elif conditional:
            reason = "Open: it depends on a condition, and nobody knows if it holds."
        elif treatment is _T.UNRESOLVED:
            state = _S.UNSUPPORTED if _NO_RULE & {*match.rule_ids} else None
            reason = f"Open: {match.explanation}"
        elif treatment is _T.FULL:
            if unshown:
                reason = f"Open: the statement asks for more than the report shows: {unshown}."
            elif self._private_only(req, match):
                reason = "Open: professional use is asked for, and the evidence is not from a job."
            else:
                credit, reason = 1.0, _MET
        elif not self.cv_read and match.status is not MatchStatus.CONTRADICTION:
            reason = "Open: a part of the CV that was not read can show more."
        elif treatment is _T.MEASURED:
            credit, reason = self._partial(req, match, unshown, required)
        else:
            credit, reason = 0.0, match.explanation
        return _Decision(
            state=state or (_S.UNKNOWN if credit is None else _S.EVALUATED),
            reason=reason,
            credit=credit,
            satisfied=None if credit is None else credit == 1,
            required_months=required,
            evidenced_months=exp.candidate_months_min if exp else None,
            conditional=conditional,
        )

    def _unshown(self, req: JobRequirement) -> str | None:
        """What the statement asks for beyond the thing itself, if no matching report shows it."""
        statement = (req.section_id, req.clause_text)
        if level := asked_level(req, self.scoring.unverifiable_levels):
            return f"level '{level}'"
        if req.category in SKILL_CATEGORIES and req.is_explicit:
            if _YEARS_RE.search(req.clause_text) and statement not in self.dated:
                return "a length of time that was not extracted"
        elif req.category is RequirementCategory.CERTIFICATION:
            words = {*re.findall(r"\w+", req.clause_text.casefold())}
            if words & {*self.scoring.unverifiable_validity}:
                return "current validity"
        elif (
            req.experience
            and req.experience.min_years
            and not req.experience.associated_skill_ids
            and statement in self.skilled
        ):
            return "a length of time that may be meant for the skill named next to it"
        return None

    @staticmethod
    def _private_only(req: JobRequirement, match: RequirementMatch) -> bool:
        """Years with a skill, professional ones wanted, and no use of it in a job."""
        return (
            match.experience is not None
            and match.experience.skill_duration_source is not None
            and asks_for_professional_use(req)
            and not any(
                e.context == SkillContext.WORK_EXPERIENCE.value
                and e.qualifier is not MentionQualifier.PERSONAL
                for e in match.cv_evidence
            )
        )

    def _partial(
        self,
        req: JobRequirement,
        match: RequirementMatch,
        unshown: str | None,
        required: int | None,
    ) -> tuple[float | None, str]:
        """A number only for measured months, 0 only for a qualification that is clearly not met."""
        if match.experience is not None:
            return self._months(req, match, unshown, required)
        edu, cert, language = match.education, match.certification, match.language
        if (
            (edu and (edu.completion in _UNFINISHED or False in {edu.level_met, edu.field_met}))
            or (cert and cert.candidate_status in {"in_progress", "expired"})
            or (language and language.proficiency_met is False)
        ):
            return 0.0, f"Not met: {match.explanation}"
        return None, f"Open, without a measurable quantity: {match.explanation}"

    def _months(
        self,
        req: JobRequirement,
        match: RequirementMatch,
        unshown: str | None,
        required: int | None,
    ) -> tuple[float | None, str]:
        exp, wanted = match.experience, req.experience
        months = exp.candidate_months_min if exp else None
        if exp is None or wanted is None or months is None:
            return None, f"Open: {match.explanation}"
        if exp.max_is_explicit_cap and exp.required_max_years and months >= (required or 0):
            return 0.0, f"Not met: {match.explanation}"
        if (
            not required
            or max(months, exp.candidate_months_max or 0) >= required  # no certain shortfall
            or len(wanted.associated_skill_ids) > 1  # the months of one skill say nothing more
            or "MAT-EX-012" in match.rule_ids
            or (match.skill and match.skill.cv_evidence_status not in _KNOWN_SKILL)
            or unshown
            or self._private_only(req, match)
        ):
            return None, f"Open, without a comparable quantity: {match.explanation}"
        credit = months / required if self.scoring.experience_credit == "proportional" else 0.0
        return credit, f"{months} of {required} months are documented. The minimum is not met."

    # ------------------------------------------------------------------ groups
    def _group(self, group: LogicalGroupMatch, path: tuple[str, ...]) -> tuple[Key, _Decision]:
        broken = group.group_id in path or any(
            "circular" in w or "nesting" in w for w in group.warnings
        )
        if broken:
            key: Key = Leaf("group", group.group_id)
            return key, _Decision(_S.UNKNOWN, f"Open: {group.explanation}")
        # One thing named twice is one member.
        members = dict(self._evaluate(m, (*path, group.group_id)) for m in group.member_ids)
        everything = group.relation == GroupRelation.ALL_OF.value
        mixed = group.relation == GroupRelation.AMBIGUOUS.value
        need = None if everything or mixed else group.min_count or 1
        key = group_key(need, list(members))
        if mixed:
            key = Leaf("mixed group", str(key))
        own = [d for d in members.values() if d.state is not _S.NOT_APPLICABLE]
        conditional = any(d.conditional for d in own)
        if not own:
            return key, _Decision(_S.NOT_APPLICABLE, "No member of the group applies.")
        needs = {len(own), 1} if mixed else {need or len(own)}
        answers = {_enough(own, n) for n in needs}
        satisfied = answers.pop() if len(answers) == 1 else None
        credit = None if satisfied is None else float(satisfied)
        if credit == 0 and self.scoring.group_credit == "member_share":
            shares = sorted((d.credit or 0.0 for d in own), reverse=True)[: max(needs)]
            known = all(d.credit is not None for d in own)
            credit = sum(shares) / max(needs) if known else None
        met = sum(d.satisfied is True for d in own)
        open_ = sum(d.satisfied is None for d in own)
        wanted = "all or one (the wording mixes 'and' and 'or')" if mixed else max(needs)
        return key, _Decision(
            state=_S.UNKNOWN if credit is None else _S.EVALUATED,
            reason=f"{'Open: ' if satisfied is None else ''}{met} of {len(own)} members are met, "
            f"{open_} open; needed: {wanted}.",
            credit=credit,
            satisfied=satisfied,
            conditional=conditional,
        )

    # ------------------------------------------------------------------ duties
    def _join_duties(self, units: list[JobUnit]) -> None:
        """A duty that names skills is judged by these skills, so it is counted as them.

        Decided by the job description alone: the CV cannot change how many units there are.
        """
        owner = {i: u for u in units for i in u.unit.requirement_ids}
        for req in self.requirements.values():
            if req.category is not RequirementCategory.RESPONSIBILITY:
                continue
            duty = owner[req.requirement_id]
            named = [
                owner[r.requirement_id]
                for r in self.requirements.values()
                if not r.is_explicit
                and (r.section_id, r.clause_text) == (req.section_id, req.clause_text)
            ]
            if named and duty.applies and any(u.applies for u in named):
                target = next(u for u in named if u.applies)
                _absorb(target, duty, MergeKind.EXTRACTION_ARTIFACT)
                units.remove(duty)


def _enough(members: Sequence[_Decision], need: int) -> bool | None:
    """At least ``need`` members satisfied? None: an open member can still decide it."""
    if need > len(members):
        return None  # nobody could satisfy it; more likely a reading error
    met = sum(d.satisfied is True for d in members)
    if met >= need:
        return True
    return None if met + sum(d.satisfied is None for d in members) >= need else False


# --------------------------------------------------------------------------- repetitions
def _absorb(target: JobUnit, other: JobUnit, kind: MergeKind) -> None:
    target.merged += [
        MergedRequirement(
            unit_id=other.unit.unit_id,
            requirement_ids=other.unit.requirement_ids,
            priority=other.unit.priority.value,
            kind=kind,
        ),
        *other.merged,
    ]


def merge_units(
    units: Sequence[JobUnit], policy: JobMatchPolicy
) -> tuple[list[JobUnit], list[ScoringWarning]]:
    """Count equal requirements once, and leave out what a stronger one already asks for."""
    warnings: list[ScoringWarning] = []
    importance = policy.priority_importance

    def one_statement(strong: JobUnit, weak: JobUnit) -> bool:
        return not set(strong.unit.statements).isdisjoint(weak.unit.statements)

    def as_important(strong: JobUnit, weak: JobUnit) -> bool:
        return importance[strong.unit.priority] >= importance[weak.unit.priority]

    # First what one statement yielded twice: "3 years of Python" is no second wish for Python.
    single = _fold(units, one_statement, MergeKind.EXTRACTION_ARTIFACT)
    same: dict[Key, list[JobUnit]] = {}
    for unit in single:
        same.setdefault(unit.key, []).append(unit)
    distinct = [_merge_equal(found, policy, warnings) for found in same.values()]
    kept = _fold(distinct, as_important, MergeKind.SUBSUMED)

    seen: dict[str, list[str]] = {}
    for unit in kept:
        for theme in sorted(subjects(unit.key)) if unit.applies else ():
            seen.setdefault(theme, []).append(unit.unit.unit_id)
    for ids in dict.fromkeys(tuple(v) for v in seen.values() if len(v) > 1):
        warnings.append(
            ScoringWarning(
                code="SCO-103",
                message="These requirements share a subject but ask for different things. They are "
                "counted separately, and one piece of evidence can influence each of them.",
                related_ids=list(ids),
            )
        )
    return kept, warnings


def _fold(
    units: Sequence[JobUnit], allowed: Callable[[JobUnit, JobUnit], bool], kind: MergeKind
) -> list[JobUnit]:
    """Put every unit into one that asks for at least as much, where ``allowed``."""
    left = list(units)
    themes = {id(u): subjects(u.key) for u in units}
    for weak in units:
        for strong in left:
            if (
                strong is not weak
                and strong.applies
                and weak.applies
                and not themes[id(strong)].isdisjoint(themes[id(weak)])
                and strong.key != weak.key
                and allowed(strong, weak)
                and implies(strong.key, weak.key)
            ):
                _absorb(strong, weak, kind)
                left = [u for u in left if u is not weak]
                break
    return left


def _merge_equal(
    found: list[JobUnit], policy: JobMatchPolicy, warnings: list[ScoringWarning]
) -> JobUnit:
    importance = policy.priority_importance
    # What applies represents the others; between equals the first statement does.
    first = max(found, key=lambda u: (u.applies, importance[u.unit.priority]))
    others = [u for u in found if u is not first]
    if not others:
        return first
    for other in others:
        alias = first.unit.wording != other.unit.wording
        _absorb(first, other, MergeKind.ALIAS_DUPLICATE if alias else MergeKind.EXACT_DUPLICATE)
    ids = [u.unit.unit_id for u in found]
    said = {u.unit.priority for u in found} - {_P.UNSPECIFIED}
    if len(said) > 1 and any(importance[p] > 0 for p in said):
        first.unit = first.unit.model_copy(update={"priority": _P.AMBIGUOUS})
        warnings.append(
            ScoringWarning(
                code="SCO-101",
                message="The job description gives one requirement different priorities: "
                f"{', '.join(sorted(said))}. It counts once, as ambiguous and not as required. "
                "Coverage and bounds use the provisional weight of an ambiguous priority.",
                related_ids=ids,
            )
        )
    elif said and first.unit.priority is _P.UNSPECIFIED:
        first.unit = first.unit.model_copy(update={"priority": said.pop()})
    if len({u.decision.credit for u in found if u.applies}) > 1:
        first.decision = replace(
            first.decision,
            state=_S.UNKNOWN,
            credit=None,
            satisfied=None,
            reason="Open: equal statements were decided differently.",
        )
    return first


# ----------------------------------------------------------------------------- the result
def criteria(
    units: Iterable[JobUnit], policy: JobMatchPolicy, report: CandidateJobMatchReport
) -> list[ScoreCriterion]:
    matches = {m.requirement_id: m for m in report.requirement_matches}
    out = []
    for u in units:
        d, own = u.decision, u.unit
        found = [matches[i] for i in own.requirement_ids]
        out.append(
            ScoreCriterion(
                criterion_id=own.unit_id,
                category=u.category.value,
                state=d.state,
                weight=policy.priority_importance[own.priority],
                credit=d.credit,
                reason=d.reason,
                evidence=[e for m in found for e in evidence_references(m)],
                rule_ids=list(dict.fromkeys(r for m in found for r in m.rule_ids)),
                recommendation=u.recommendation,
                job=JobCriterionDetail(
                    requirement_ids=own.requirement_ids,
                    identity=str(u.key),
                    priority=own.priority.value,
                    match_status=own.status.value,
                    satisfied=d.satisfied,
                    relation=own.relation,
                    min_count=own.min_count,
                    member_statuses={k: v.value for k, v in own.member_statuses.items()},
                    member_credits=u.member_credits,
                    required_months=d.required_months,
                    evidenced_months=d.evidenced_months,
                    conditional=d.conditional,
                    merged=u.merged,
                ),
            )
        )
    return out


def _prerequisites(
    units: Sequence[JobUnit], policy: JobMatchPolicy, *, readable: bool
) -> list[Prerequisite]:
    count = sum(u.applies and policy.priority_importance[u.unit.priority] > 0 for u in units)
    needed = policy.scoring.prerequisites.minimum_units if policy.scoring else 1
    return [
        Prerequisite(
            prerequisite_id="candidate_document",
            met=readable,
            reason="The CV was read." if readable else "The CV could not be read.",
        ),
        Prerequisite(
            prerequisite_id="usable_requirements",
            met=count >= needed,
            reason=f"{count} requirement(s) with weight were found; at least {needed} needed.",
        ),
    ]


def stated_condition(
    req: JobRequirement, patterns: Iterable[re.Pattern[str]], read: Container[str] = ()
) -> str | None:
    """The condition the extraction read, else the statement if its wording shows one.

    ``read``: statements whose condition was read. There it belongs to the requirements that carry
    it: in "SQL, and Docker where required" SQL has none.
    """
    if req.condition:
        return req.condition
    if req.clause_text not in read and any(p.search(req.clause_text) for p in patterns):
        return req.clause_text
    return None


def conditional_requirements(job: JobExtractionResult, policy: JobMatchPolicy) -> set[str]:
    """Ids of the requirements whose applicability somebody can decide."""
    patterns = [
        re.compile(p, re.I) for p in (policy.scoring.condition_patterns if policy.scoring else ())
    ]
    needs = job.profile.requirements
    read = {r.clause_text for r in needs if r.condition}
    return {r.requirement_id for r in needs if stated_condition(r, patterns, read)}


def _gaps(job: JobExtractionResult, units: Iterable[JobUnit]) -> list[str]:
    """Reasons to expect requirements that nobody sees. They withhold the bounds."""
    out = []
    if job.status is ExtractionStatus.PARTIAL:
        out.append("The job description has no headings. Requirements may have been missed.")
    if job.completeness and (
        left := job.completeness.not_evaluated + job.completeness.partially_extracted
    ):
        out.append(f"{left} statement(s) of the job description were not fully read.")
    unclear = sum(
        u.applies and isinstance(u.key, Leaf) and u.key.kind == RequirementCategory.OTHER.value
        for u in units
    )
    if unclear:
        out.append(
            f"{unclear} statement(s) of the job description were not understood. Their category, "
            "and so their weight, is not known."
        )
    return out


def _mandatory(
    units: Iterable[JobUnit], job: JobExtractionResult, report: CandidateJobMatchReport
) -> MandatorySummary:
    by_id = {u.unit.unit_id: u for u in units if u.applies}
    denied = {
        m.requirement_id
        for m in report.requirement_matches
        if m.status is MatchStatus.CONTRADICTION
        or (m.skill and m.skill.cv_evidence_status == SkillEvidenceStatus.NEGATED_ONLY.value)
    }
    summary = mandatory_summary(
        [
            u.unit.model_copy(
                update={"satisfied": u.decision.satisfied, "conditional": u.decision.conditional}
            )
            for u in by_id.values()
        ],
        job.profile,
        report,
    )
    return MandatorySummary(
        requirements=[
            r.model_copy(
                update={
                    "contradicted": by_id[r.unit_id].decision.satisfied is False
                    and not denied.isdisjoint(by_id[r.unit_id].unit.requirement_ids),
                    "conditional": by_id[r.unit_id].decision.conditional,
                    "required_months": by_id[r.unit_id].decision.required_months,
                    "evidenced_months": by_id[r.unit_id].decision.evidenced_months,
                    "reason": by_id[r.unit_id].decision.reason,
                }
            )
            for r in summary.requirements
        ]
    )


def _warnings(units: Sequence[JobUnit]) -> list[ScoringWarning]:
    own = [u for u in units if u.applies]
    required = [u for u in own if u.unit.priority is _P.REQUIRED]
    groups = (
        (
            "SCO-102",
            "The wording contains a condition. Whether it holds is not known.",
            [u for u in own if u.decision.conditional],
        ),
        (
            "SCO-104",
            "Required, and not met by the documented evidence. The score does not hide this.",
            [u for u in required if u.decision.satisfied is False],
        ),
        (
            "SCO-105",
            "Confirmed by the matching engine, but the statement asks for more than the report "
            "shows. The score leaves it open.",
            [
                u
                for u in own
                if u.unit.status is MatchStatus.CONFIRMED
                and u.decision.satisfied is None
                and not u.decision.conditional
            ],
        ),
    )
    return [
        ScoringWarning(code=code, message=text, related_ids=[u.unit.unit_id for u in found])
        for code, text, found in groups
        if found
    ]
