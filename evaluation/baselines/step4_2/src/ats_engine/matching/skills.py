"""Skill matching: canonical/alias identity, context policy, related skills, soft skills.

* MAT-SK-001 the CV asserts the required skill; the versioned context policy maps its
  evidence status to a match status. Repetition never strengthens a decision.
* MAT-SK-002 the skill is only negated or only used by somebody else: not evidenced.
* MAT-SK-003 asserted and denied in the same scope: contradiction.
* MAT-SK-004 a denial limited to professional, production or advanced use next to other
  evidence: partial.
* MAT-SK-005 the job asks for familiarity only, and the CV states familiarity: confirmed.
* MAT-SK-006 only mentioned without a claim, or only about others: insufficient information.
* MAT-SK-010 only a taxonomy-related skill is evidenced: related, never equivalent.
* MAT-SK-020 no evidence at all.
"""

from __future__ import annotations

from typing import Final, Literal

from ats_engine.domain.cv import (
    SCOPED_DENIALS,
    CandidateProfile,
    MatchMethodKind,
    MentionQualifier,
    SkillContext,
    SkillEntity,
    SkillEvidenceStatus,
)
from ats_engine.domain.job import JobRequirement, RequirementCategory
from ats_engine.domain.matching import (
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
    SkillMatch,
)
from ats_engine.extraction.taxonomy import Taxonomy
from ats_engine.interfaces.matching import MatchInput, RequirementMatcher
from ats_engine.matching.base import MatchComponent
from ats_engine.matching.config import ContextPolicy, MatchingConfig
from ats_engine.matching.safeguards import asks_for_familiarity

PolicyName = Literal["technical", "soft", "responsibility"]
S = MatchStatus
_NON_SUPPORTING: Final = frozenset(
    {SkillContext.NEGATED, SkillContext.THIRD_PARTY, SkillContext.UNCLASSIFIED}
)
# Limited statements that still show familiarity ("avoided X" does not).
_SHOWS_FAMILIARITY: Final = frozenset(
    {
        MentionQualifier.BASIC,
        MentionQualifier.PROFESSIONAL_DENIED,
        MentionQualifier.PRODUCTION_DENIED,
    }
)
_METHODS: Final = {  # strongest identity first
    MatchMethodKind.EXACT: MatchMethod.EXACT,
    MatchMethodKind.ALIAS: MatchMethod.ALIAS,
    MatchMethodKind.ACTIVITY_PATTERN: MatchMethod.ACTIVITY_PATTERN,
    MatchMethodKind.FUZZY: MatchMethod.FUZZY,
}
_REASONS: Final = {
    SkillEvidenceStatus.DEMONSTRATED: "used in described work or project activity",
    SkillEvidenceStatus.CERTIFIED: "supported by a listed certification (not verified)",
    SkillEvidenceStatus.LISTED: "stated in the CV without a described use",
    SkillEvidenceStatus.EDUCATION_OR_TRAINING: "supported by education or training only",
    SkillEvidenceStatus.UNCERTAIN: "described with limited or uncertain wording",
    SkillEvidenceStatus.LEARNING_ONLY: "described as being learned",
    SkillEvidenceStatus.THIRD_PARTY_ONLY: "attributed to other people, not the candidate",
    SkillEvidenceStatus.UNCLASSIFIED_ONLY: "mentioned, but the text does not say that the "
    "candidate has or used it",
    SkillEvidenceStatus.NEGATED_ONLY: "explicitly denied in the CV",
}


def find_skill(profile: CandidateProfile, skill_id: str) -> SkillEntity | None:
    return next((s for s in profile.skills if s.skill_id == skill_id), None)


class RelatedSkillAnalyzer(MatchComponent):
    """Finds evidenced skills linked to the required one in the taxonomy."""

    name = "related-skill-analyzer"

    def __init__(self, config: MatchingConfig, taxonomy: Taxonomy) -> None:
        super().__init__(config)
        self.taxonomy = taxonomy

    def find(self, profile: CandidateProfile, skill_id: str) -> list[tuple[SkillEntity, str]]:
        cfg = self.config.related_skills
        rec = self.taxonomy.get(skill_id)
        if not cfg.enabled or rec is None:
            return []
        out: list[tuple[SkillEntity, str]] = []
        for skill in profile.skills:
            if skill.evidence_status not in cfg.supporting_evidence or skill.skill_id == skill_id:
                continue
            other = self.taxonomy.get(skill.skill_id)
            if cfg.use_parent and skill.skill_id in rec.parent_ids:
                out.append((skill, "parent"))
            elif cfg.use_child and other is not None and skill_id in other.parent_ids:
                out.append((skill, "child"))
            elif cfg.use_related and (
                skill.skill_id in rec.related_ids
                or (other is not None and skill_id in other.related_ids)
            ):
                out.append((skill, "related"))
        return sorted(out, key=lambda p: p[0].skill_id)


class SkillMatcher(MatchComponent, RequirementMatcher):
    name = "skill-matcher"
    version = "1.2.0"

    def __init__(self, config: MatchingConfig, taxonomy: Taxonomy) -> None:
        super().__init__(config)
        self.taxonomy = taxonomy
        self.related = RelatedSkillAnalyzer(config, taxonomy)

    def match(self, requirement: JobRequirement, data: MatchInput) -> RequirementMatch:
        skill_id = requirement.canonical_skill_id
        if skill_id is None:
            return self.build(
                requirement,
                S.INSUFFICIENT_INFORMATION,
                "The required skill is not in the taxonomy, so it cannot be matched reliably.",
                "MAT-SK-000",
            )
        if requirement.category is RequirementCategory.SOFT_SKILL:
            policy: PolicyName = "soft"
        else:
            policy = "technical" if requirement.is_explicit else "responsibility"
        return self.assess(requirement, skill_id, data.cv.profile, policy)

    def assess(
        self, req: JobRequirement, skill_id: str, profile: CandidateProfile, policy: PolicyName
    ) -> RequirementMatch:
        rec = self.taxonomy.get(skill_id)
        name = rec.canonical_name if rec else (req.canonical_name or skill_id)
        skill = find_skill(profile, skill_id)
        table: ContextPolicy = getattr(self.config.skills, policy)
        if skill is None:
            return self._without_direct(req, skill_id, name, profile, [], None)
        support = self._occurrences(skill, supporting=True)
        against = self._occurrences(skill, supporting=False)
        if skill.evidence_status is SkillEvidenceStatus.CONFLICTING:
            return self._conflicting(req, skill, name, support, against)
        status = table.status_for(skill.evidence_status)
        reason = _REASONS[skill.evidence_status]
        limits = {o.qualifier for o in skill.occurrences if o.context is SkillContext.NEGATED}
        if skill.evidence_status is SkillEvidenceStatus.NEGATED_ONLY and limits <= SCOPED_DENIALS:
            reason = f"mentioned only with a limit ({self._limits(limits)}); nothing else is shown"
        if status in {S.NOT_EVIDENCED, S.INSUFFICIENT_INFORMATION}:
            return self._without_direct(
                req, skill_id, name, profile, against or support, skill, reason, status
            )
        rule = "MAT-SK-001"
        if (
            policy == "technical"
            and skill.evidence_status is SkillEvidenceStatus.UNCERTAIN
            and asks_for_familiarity(req)
            and any(o.qualifier in _SHOWS_FAMILIARITY for o in skill.occurrences)
        ):
            status, rule = S.CONFIRMED, "MAT-SK-005"
            reason = "stated as familiarity, which is what the job asks for"
        method = self._method(skill)
        fuzzy = method is MatchMethod.FUZZY
        return self.build(
            req,
            status,
            f"{name} is {reason}.",
            rule,
            method=method,
            # A policy may give credit to a mention that states no claim; it must show that text.
            evidence=support or against,
            observations=against if support else [],
            uncertainty=["matched through a spelling-tolerant comparison"] if fuzzy else [],
            skill=self._detail(
                skill_id, skill, claim_only=policy == "soft" and status is S.PARTIAL
            ),
        )

    # ------------------------------------------------------------------ helpers
    def _conflicting(
        self,
        req: JobRequirement,
        skill: SkillEntity,
        name: str,
        support: list[MatchEvidence],
        against: list[MatchEvidence],
    ) -> RequirementMatch:
        negated = [e for e in against if e.context == SkillContext.NEGATED.value]
        scopes = {e.qualifier for e in negated}
        scoped = bool(scopes) and scopes <= SCOPED_DENIALS
        work = any(o.context is SkillContext.WORK_EXPERIENCE for o in skill.occurrences)
        # "No production use" does not contradict other work; "no professional use" does.
        resolved = scoped and not (work and MentionQualifier.PROFESSIONAL_DENIED in scopes)
        status = S.PARTIAL if resolved else S.CONTRADICTION if support and negated else S.AMBIGUOUS
        return self.build(
            req,
            status,
            f"{name} is evidenced, but the CV limits it ({self._limits(scopes)})."
            if resolved
            else f"The CV both states and denies {name}; the statements need clarification.",
            "MAT-SK-004" if resolved else "MAT-SK-003",
            method=self._method(skill),
            evidence=support,
            observations=against,
            skill=self._detail(skill.skill_id, skill),
        )

    @staticmethod
    def _limits(scopes: set[MentionQualifier | None]) -> str:
        words = {q.value.removesuffix("_denied") for q in scopes if q}
        return ", ".join(f"no {w} use" for w in sorted(words))

    def _without_direct(  # noqa: PLR0917
        self,
        req: JobRequirement,
        skill_id: str,
        name: str,
        profile: CandidateProfile,
        observations: list[MatchEvidence],
        skill: SkillEntity | None,
        reason: str | None = None,
        status: MatchStatus = S.NOT_EVIDENCED,
    ) -> RequirementMatch:
        # An explicit denial is an answer: a related skill does not soften it.
        denied = skill is not None and skill.evidence_status is SkillEvidenceStatus.NEGATED_ONLY
        related = [] if denied else self.related.find(profile, skill_id)
        if related:
            names = ", ".join(s.canonical_name for s, _ in related)
            return self.build(
                req,
                S.RELATED,
                f"{name} itself is not evidenced. Related, not equivalent: {names}.",
                "MAT-SK-010",
                method=MatchMethod.RELATED_SKILL,
                evidence=[e for s, _ in related for e in self._occurrences(s, supporting=True)[:1]],
                observations=observations,
                skill=SkillMatch(
                    required_skill_id=skill_id,
                    related_skill_ids=[s.skill_id for s, _ in related],
                    relation=related[0][1],
                ),
            )
        return self.build(
            req,
            status,
            f"{name} is {reason}." if reason else f"No evidence of {name} was found in the CV.",
            "MAT-SK-006"
            if status is S.INSUFFICIENT_INFORMATION
            else "MAT-SK-002"
            if reason
            else "MAT-SK-020",
            observations=observations,
            skill=self._detail(skill_id, skill)
            if skill
            else SkillMatch(required_skill_id=skill_id),
        )

    def _occurrences(self, skill: SkillEntity, *, supporting: bool) -> list[MatchEvidence]:
        out: list[MatchEvidence] = []
        # Described use first, then claims, so the stored evidence is the strongest.
        rank = {SkillContext.WORK_EXPERIENCE: 0, SkillContext.PROJECT: 1}
        for o in sorted(skill.occurrences, key=lambda o: rank.get(o.context, 2)):
            if (o.context not in _NON_SUPPORTING) is supporting:
                out += self.evidence(
                    [o.evidence],
                    record_id=o.record_id,
                    context=o.context.value,
                    cue=o.context_cue,
                    qualifier=o.qualifier,
                )
        return out

    @staticmethod
    def _method(skill: SkillEntity) -> MatchMethod:
        kinds = {o.match_method for o in skill.occurrences if o.context not in _NON_SUPPORTING}
        return next((m for k, m in _METHODS.items() if k in kinds), MatchMethod.RULE)

    @staticmethod
    def _detail(skill_id: str, skill: SkillEntity, *, claim_only: bool = False) -> SkillMatch:
        return SkillMatch(
            required_skill_id=skill_id,
            cv_skill_id=skill.skill_id,
            cv_evidence_status=skill.evidence_status.value,
            contexts=sorted({o.context.value for o in skill.occurrences}),
            claim_only=claim_only,
            occurrence_count=len(skill.occurrences),
        )
