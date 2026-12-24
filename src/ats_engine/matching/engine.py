"""The matching engine: extracted profiles in, evidence-based decisions out.

Pure Python: no HTTP, no files, no network, no model. The order is fixed (validate,
match, propagate uncertainty, check contradictions and evidence, evaluate groups,
explain), so the same input always gives the same decisions.
"""

from __future__ import annotations

import dataclasses
import re
import time
from collections import Counter
from collections.abc import Sequence
from datetime import date
from typing import Final

from ats_engine import __version__
from ats_engine.compatibility.probe import FileProbe
from ats_engine.domain.cv import CVExtractionResult, SkillEvidenceStatus
from ats_engine.domain.document import ParsedDocument
from ats_engine.domain.evidence import EvidenceOrigin, TextSpan
from ats_engine.domain.extraction import ExtractionStatus
from ats_engine.domain.job import (
    JobExtractionResult,
    JobRequirement,
    RequirementCategory,
    RequirementPolarity,
)
from ats_engine.domain.matching import (
    CandidateJobMatchReport,
    LogicalGroupMatch,
    MatchEvidence,
    MatchingMetadata,
    MatchingSummary,
    MatchingWarning,
    MatchMethod,
    MatchRecommendation,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.eligibility import EligibilityMap, EvidenceEligibilityAssessor
from ats_engine.extraction.taxonomy import Taxonomy
from ats_engine.extraction.text import Deadline
from ats_engine.interfaces.matching import MatchInput, RequirementMatcher
from ats_engine.matching.base import MatchComponent, contains_phrase, words
from ats_engine.matching.checks import (
    ContradictionDetector,
    EvidenceValidator,
    KeywordStuffingDetector,
)
from ats_engine.matching.config import MatchingConfig
from ats_engine.matching.credentials import (
    CertificationMatcher,
    EducationMatcher,
    LanguageMatcher,
)
from ats_engine.matching.experience import ExperienceMatcher, OccupationMapper
from ats_engine.matching.experience_analysis import experience_totals
from ats_engine.matching.groups import LogicalGroupEvaluator
from ats_engine.matching.safeguards import ConfirmationGuard
from ats_engine.matching.skills import SkillMatcher

S = MatchStatus
C = RequirementCategory
_SKILL_CATEGORIES: Final = frozenset({C.TECHNICAL_SKILL, C.SOFT_SKILL, C.DOMAIN_KNOWLEDGE})
_UNRESOLVED: Final = frozenset({S.INSUFFICIENT_INFORMATION, S.AMBIGUOUS})


class ResponsibilityMatcher(MatchComponent):
    """Job duties. Without semantic matching only two things can be established:

    * MAT-RE-001 the CV describes the same duty in the same words: confirmed;
    * MAT-RE-002 the skills the duty names are evidenced: at most partial.

    A duty that names no known skill is reported as ``insufficient_information``.
    """

    name = "responsibility-matcher"

    def match_duty(
        self, req: JobRequirement, data: MatchInput, named: Sequence[RequirementMatch]
    ) -> RequirementMatch:
        duty = words(req.original_text)
        for record in data.cv.profile.employment:
            for text in record.responsibilities:
                if len(duty) >= 4 and contains_phrase(words(text), duty):
                    evidence = self._locate(text, data.cv_text, record.record_id) or self.evidence(
                        record.evidence[:1], record_id=record.record_id
                    )
                    if evidence:
                        return self.build(
                            req, S.CONFIRMED, "The CV describes the same duty.", "MAT-RE-001",
                            method=MatchMethod.NORMALIZED_TEXT, evidence=evidence,
                        )  # fmt: skip
        if not named:
            return self.build(
                req,
                S.INSUFFICIENT_INFORMATION,
                "This duty names no known skill, so rules alone cannot compare it with the CV.",
                "MAT-RE-003",
            )
        support = [m for m in named if m.status in {S.CONFIRMED, S.PARTIAL}]
        related = [m for m in named if m.status is S.RELATED]
        chosen = support or related
        if not chosen:
            return self.build(
                req,
                S.NOT_EVIDENCED,
                "None of the skills named in this duty is evidenced in the CV.",
                "MAT-RE-002",
            )
        return self.build(
            req,
            S.PARTIAL if support else S.RELATED,
            f"{len(support)} of {len(named)} skill(s) named in this duty are evidenced; the duty "
            "itself is not described.",
            "MAT-RE-002",
            method=MatchMethod.RULE,
            evidence=[e for m in chosen for e in m.cv_evidence[:1]],
        )

    def _locate(self, text: str, source: str | None, record_id: str) -> list[MatchEvidence]:
        start = source.find(text) if source else -1
        if start < 0:
            return []
        return [
            MatchEvidence(
                origin=EvidenceOrigin.CV,
                snippet=text,
                span=TextSpan(start=start, end=start + len(text)),
                record_id=record_id,
                component=self.name,
            )
        ]


class UncertaintyPropagator(MatchComponent):
    """An unread part of a CV is not evidence of absence (MAT-UN-001)."""

    name = "uncertainty-propagator"

    def apply(self, match: RequirementMatch, cv: CVExtractionResult) -> RequirementMatch:
        if cv.is_complete and cv.status is not ExtractionStatus.UNAVAILABLE:
            return match
        denied = (
            match.skill is not None
            and match.skill.cv_evidence_status == SkillEvidenceStatus.NEGATED_ONLY.value
        )
        # A shortfall in years may come from a job on an unread page.
        short = match.status is S.PARTIAL and "MAT-EX-010" in match.rule_ids
        if (match.status is S.NOT_EVIDENCED and not denied) or short:
            return match.model_copy(
                update={
                    "status": S.INSUFFICIENT_INFORMATION,
                    "explanation": "Part of the CV could not be read, so this cannot be decided.",
                    "rule_ids": [*match.rule_ids, "MAT-UN-001"],
                    "uncertainty": [*match.uncertainty, "the CV was not read completely"],
                }
            )
        return match


class ExplanationGenerator(MatchComponent):
    """Deterministic suggestions. Each is conditional on the statement being true."""

    name = "explanation-generator"

    def recommend(self, match: RequirementMatch) -> str | None:  # noqa: PLR0911
        what = match.requirement_text or match.requirement_id
        m = match
        if m.status is S.NOT_EVIDENCED:
            return (
                f"If you genuinely have '{what}', state it with where and how you used or earned "
                "it. Do not add it otherwise."
            )
        if m.status is S.RELATED:
            return (
                f"If you have also worked with '{what}' itself, say so explicitly. Do not present "
                "a related skill as the same skill."
            )
        if m.status is S.CONTRADICTION:
            return f"Clarify the conflicting statements about '{what}'; keep only the true one."
        if m.status is S.INSUFFICIENT_INFORMATION and "MAT-UN-001" in m.rule_ids:
            return "Provide a CV whose text can be selected, so that every page can be read."
        if m.status is S.AMBIGUOUS or (m.status is S.PARTIAL and m.experience is not None):
            return f"If accurate, state the exact dates, duration or status relevant to '{what}'."
        if m.status is S.PARTIAL and m.skill is not None and m.skill.claim_only:
            return f"If accurate, describe a concrete situation that shows '{what}'."
        if m.status is S.PARTIAL and m.skill is not None:
            return f"If accurate, describe how you have used '{what}' in practice."
        return None


class MatchingEngine:
    """``match(cv, job)`` for already extracted profiles. Thread-safe: holds no state."""

    def __init__(self, config: MatchingConfig, taxonomy: Taxonomy) -> None:
        self.config = config
        self.taxonomy = taxonomy
        self.skills = SkillMatcher(config, taxonomy)
        self.occupations = OccupationMapper(config)
        self.responsibilities = ResponsibilityMatcher(config)
        self.groups = LogicalGroupEvaluator(config)
        self.evidence = EvidenceValidator(config)
        self.guard = ConfirmationGuard(config)
        self.contradictions = ContradictionDetector(config)
        self.stuffing = KeywordStuffingDetector(config)
        self.uncertainty = UncertaintyPropagator(config)
        self.explanations = ExplanationGenerator(config)
        self.eligibility = (
            EvidenceEligibilityAssessor(config.eligibility, config.config_version)
            if config.eligibility is not None
            else None
        )
        experience = ExperienceMatcher(config, self.skills, self.occupations)
        education = EducationMatcher(config)
        certifications = CertificationMatcher(config)
        languages = LanguageMatcher(config)
        self.matchers: dict[RequirementCategory, RequirementMatcher] = {
            **dict.fromkeys(_SKILL_CATEGORIES, self.skills),
            C.WORK_EXPERIENCE: experience,
            C.EDUCATION: education,
            C.CERTIFICATION: certifications,
            C.LANGUAGE: languages,
        }
        self.components: list[MatchComponent] = [
            self.skills, self.skills.related, experience, self.occupations, education,
            certifications, languages, self.responsibilities, self.groups, self.uncertainty,
            self.guard, self.contradictions, self.evidence, self.stuffing, self.explanations,
        ]  # fmt: skip

    def match(
        self,
        cv: CVExtractionResult,
        job: JobExtractionResult,
        reference_date: date | None = None,
        *,
        cv_text: str | None = None,
        job_text: str | None = None,
        document: ParsedDocument | None = None,
        probe: FileProbe | None = None,
    ) -> CandidateJobMatchReport:
        """``document`` and ``probe`` let evidence eligibility (policy 1.2.0 and later) find text
        that a reader cannot see; without them only copied and keyword text is checked."""
        started = time.perf_counter()
        deadline = Deadline(self.config.limits.timeout_seconds)
        data = MatchInput(cv, job, reference_date or cv.metadata.reference_date, cv_text, job_text)
        warnings = self._validate(data)
        timings: dict[str, float] = {}

        emap: EligibilityMap | None = None
        excluded, affected = 0, []
        if self.eligibility is None:
            matches, invalid = self._decide_all(data, deadline, timings)
        else:
            t0 = time.perf_counter()
            emap = self.eligibility.assess(cv, cv_text, job_text, document, probe)
            timings["evidence-eligibility"] = (time.perf_counter() - t0) * 1000
            whole: list[RequirementMatch | None]
            if emap.located:
                # The whole profile only shows which evidence the eligible one has lost.
                whole = list(self._decide_all(data, deadline, {})[0])
                eligible = dataclasses.replace(
                    data,
                    cv=self.eligibility.eligible_profile(cv, emap),
                    usable_text=self._without(cv_text, emap),
                )
                matches, invalid = self._decide_all(eligible, deadline, timings)
            else:
                matches, invalid = self._decide_all(data, deadline, timings)
                whole = [None] * len(matches)
            merged = []
            for one, w in zip(matches, whole, strict=True):
                kept, n = self.eligibility.merge(one, w, emap)
                excluded += n
                if n:
                    affected.append(kept.requirement_id)
                merged.append(kept)
            matches = merged
        matches = [
            m.model_copy(update={"recommendation": self.explanations.recommend(m)}) for m in matches
        ]
        if invalid:
            warnings.append(
                MatchingWarning(
                    code="MAT-004",
                    message=f"{invalid} evidence span(s) did not match the source text and were "
                    "dropped.",
                    component=self.evidence.name,
                )
            )
        shown = self.eligibility.eligible_profile(cv, emap) if self.eligibility and emap else cv
        groups = self.groups.evaluate(
            job.profile.groups,
            {m.requirement_id: m.status for m in matches},
            {r.requirement_id: self._identity(r) for r in job.profile.requirements},
        )
        conflicts = self.contradictions.collect(matches)
        flags = self.stuffing.detect(cv)
        return CandidateJobMatchReport(
            metadata=MatchingMetadata(
                engine_version=__version__,
                matching_config_version=self.config.config_version,
                matching_config_calibrated=self.config.calibrated,
                taxonomy_version=self.taxonomy.version,
                extraction_config_version=cv.metadata.extraction_config_version,
                components=[c.descriptor for c in self.components],
                reference_date=data.reference_date,
                cv_extraction_status=cv.status.value,
                cv_is_complete=cv.is_complete,
                cv_text_basis=cv.metadata.text_basis.value,
                job_extraction_status=job.status.value,
                evidence_validation="checked"
                if cv_text is not None and job_text is not None
                else "not_checked",
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
                component_timings_ms={k: round(v, 3) for k, v in sorted(timings.items())},
            ),
            summary=self._summary(matches, groups, len(conflicts), len(flags)),
            requirement_matches=matches,
            group_matches=groups,
            contradictions=conflicts,
            stuffing_flags=flags,
            recommendations=self._recommendations(matches),
            warnings=warnings,
            evidence_eligibility=emap.report(excluded, affected) if emap is not None else None,
            experience_totals=experience_totals(shown.profile, data.reference_date)
            if self.config.experience_analysis is not None
            else [],
        )

    @staticmethod
    def _without(text: str | None, emap: EligibilityMap) -> str | None:
        """``text`` with the excluded regions blanked; offsets stay the same."""
        if text is None:
            return None
        for region in emap.regions:
            if region.span is not None:
                a, b = region.span.start, region.span.end
                text = text[:a] + re.sub(r"[^\n]", " ", text[a:b]) + text[b:]
        return text

    def _decide_all(
        self, data: MatchInput, deadline: Deadline, timings: dict[str, float]
    ) -> tuple[list[RequirementMatch], int]:
        """Every requirement in a fixed order; duties after the skills they name."""
        cv = data.cv
        requirements = data.job.profile.requirements
        limit = self.config.limits.max_requirements
        decided: dict[str, RequirementMatch] = {}
        duties: list[JobRequirement] = []
        for i, req in enumerate(requirements):
            deadline.check()
            if req.category is C.RESPONSIBILITY and i < limit:
                duties.append(req)
                continue
            t0 = time.perf_counter()
            m = self._decide(req, data) if i < limit else self._over_limit(req)
            m = self.contradictions.apply(self.uncertainty.apply(m, cv), cv)
            decided[req.requirement_id] = m
            key = m.component or "engine"
            timings[key] = timings.get(key, 0.0) + (time.perf_counter() - t0) * 1000
        for req in duties:
            deadline.check()
            named = [
                decided[r.requirement_id]
                for r in requirements
                if r.category in _SKILL_CATEGORIES
                and r.requirement_id in decided
                and r.clause_text == req.clause_text
            ]
            decided[req.requirement_id] = self.uncertainty.apply(
                self.responsibilities.match_duty(req, data, named), cv
            )
        invalid = 0
        matches: list[RequirementMatch] = []
        for req in requirements:
            m = self.guard.apply(decided[req.requirement_id], req, data.cv_text)
            m, bad = self.evidence.validate(m, data.cv_text, data.job_text)
            invalid += bad
            matches.append(m)
        return matches, invalid

    # ------------------------------------------------------------------ steps
    def _validate(self, data: MatchInput) -> list[MatchingWarning]:
        out: list[MatchingWarning] = []

        def warn(code: str, message: str, ids: list[str] | None = None) -> None:
            out.append(
                MatchingWarning(
                    code=code, message=message, component="input-validator", related_ids=ids or []
                )
            )

        cv, job = data.cv, data.job
        if not cv.is_complete or cv.status is ExtractionStatus.UNAVAILABLE:
            warn("MAT-001", "The CV was not read completely; missing evidence is not absence.")
        if not job.profile.requirements:
            warn("MAT-002", "No requirement was found in the job description.")
        if len(job.profile.requirements) > self.config.limits.max_requirements:
            warn("MAT-003", "The job description has more requirements than can be processed.")
        if cv.metadata.taxonomy_version != self.taxonomy.version:
            warn("MAT-005", "The CV was extracted with a different taxonomy version.")
        unknown = sorted(
            {
                r.canonical_skill_id
                for r in job.profile.requirements
                if r.canonical_skill_id and self.taxonomy.get(r.canonical_skill_id) is None
            }
        )
        if unknown:
            warn("MAT-006", "Some required skill ids are not in the taxonomy.", unknown)
        return out

    def _decide(self, req: JobRequirement, data: MatchInput) -> RequirementMatch:
        if req.polarity is RequirementPolarity.NEGATED and req.category is not C.WORK_EXPERIENCE:
            return self.skills.build(
                req,
                S.NOT_APPLICABLE,
                "The job description says this is not required.",
                "MAT-EN-001",
            )
        matcher = self.matchers.get(req.category)
        if matcher is None:
            return self.skills.build(
                req,
                S.INSUFFICIENT_INFORMATION,
                "This requirement names nothing that the rules can compare with the CV.",
                "MAT-EN-002",
            )
        return matcher.match(req, data)

    def _over_limit(self, req: JobRequirement) -> RequirementMatch:
        return self.skills.build(
            req,
            S.INSUFFICIENT_INFORMATION,
            "Not processed: the job description exceeds the requirement limit.",
            "MAT-EN-003",
        )

    @staticmethod
    def _identity(req: JobRequirement) -> str:
        if req.canonical_skill_id and req.category in _SKILL_CATEGORIES:
            return req.canonical_skill_id
        return f"{req.category.value}:{' '.join(words(req.normalized_text))}"

    @staticmethod
    def _recommendations(matches: list[RequirementMatch]) -> list[MatchRecommendation]:
        merged: dict[str, list[str]] = {}
        for m in matches:
            if m.recommendation:
                merged.setdefault(m.recommendation, []).append(m.requirement_id)
        return [
            MatchRecommendation(recommendation_id=f"rec-{i:03d}", requirement_ids=ids, message=text)
            for i, (text, ids) in enumerate(merged.items(), start=1)
        ]

    @staticmethod
    def _summary(
        matches: list[RequirementMatch],
        groups: list[LogicalGroupMatch],
        conflicts: int,
        flags: int,
    ) -> MatchingSummary:
        def table(attr: str) -> dict[str, dict[str, int]]:
            out: dict[str, Counter[str]] = {}
            for m in matches:
                out.setdefault(str(getattr(m, attr)), Counter())[m.status.value] += 1
            return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}

        required = [m for m in matches if m.priority == "required"]
        return MatchingSummary(
            requirement_count=len(matches),
            by_status={s.value: sum(m.status is s for m in matches) for s in S},
            by_priority=table("priority"),
            by_category=table("category"),
            required_not_evidenced=[
                m.requirement_id for m in required if m.status is S.NOT_EVIDENCED
            ],
            required_unresolved=[m.requirement_id for m in required if m.status in _UNRESOLVED],
            group_count=len(groups),
            groups_by_status=dict(sorted(Counter(g.status.value for g in groups).items())),
            contradiction_count=conflicts,
            stuffing_flag_count=flags,
        )
