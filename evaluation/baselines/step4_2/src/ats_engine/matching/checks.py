"""Evidence validation, contradiction detection and keyword-stuffing flags."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from ats_engine.domain.cv import (
    CertificationStatus,
    CompletionStatus,
    CVExtractionResult,
    SkillContext,
)
from ats_engine.domain.matching import (
    SUPPORTING_STATUSES,
    ContradictoryEvidence,
    KeywordStuffingFlag,
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.matching.base import MatchComponent, words

S = MatchStatus
_LIST_CONTEXTS: Final = frozenset({SkillContext.SKILL_LIST, SkillContext.SUMMARY_CLAIM})


class EvidenceValidator(MatchComponent):
    """Each snippet must be exactly the referenced source text.

    An invalid span is dropped. A supporting decision that loses all of its evidence
    becomes ``insufficient_information``.
    """

    name = "evidence-validator"

    @staticmethod
    def _checked(items: list[MatchEvidence], text: str | None) -> tuple[list[MatchEvidence], int]:
        if text is None:
            return items, 0
        good = [
            e.model_copy(update={"valid": True})
            for e in items
            if e.span is not None and text[e.span.start : e.span.end] == e.snippet
        ]
        return good, len(items) - len(good)

    def validate(
        self, match: RequirementMatch, cv_text: str | None, job_text: str | None
    ) -> tuple[RequirementMatch, int]:
        support, bad1 = self._checked(match.cv_evidence, cv_text)
        seen, bad2 = self._checked(match.observations, cv_text)
        jd, bad3 = self._checked(match.jd_evidence, job_text)
        update: dict[str, object] = {
            "cv_evidence": support,
            "observations": seen,
            "jd_evidence": jd,
        }
        needs = match.status in SUPPORTING_STATUSES or match.status is S.CONTRADICTION
        if (needs and not support) or (match.status is S.CONTRADICTION and not seen):
            update |= {
                "status": S.INSUFFICIENT_INFORMATION,
                "method": None,
                "explanation": "The supporting text could not be located in the document.",
            }
        return match.model_copy(update=update), bad1 + bad2 + bad3


class ContradictionDetector(MatchComponent):
    """Contradictions that concern the job's requirements.

    Skill contradictions are decided by the skill matcher (scope-aware). Records are
    contradictory when the same credential is listed as completed and as unfinished.
    """

    name = "contradiction-detector"

    def records(self, cv: CVExtractionResult) -> dict[str, tuple[str, str]]:
        """record id -> (completed id, unfinished id) for self-contradicting records."""
        p = cv.profile
        rows = [
            (
                " ".join(words(c.name)),
                c.record_id,
                c.certification_status is CertificationStatus.COMPLETED,
                c.certification_status is CertificationStatus.IN_PROGRESS,
            )
            for c in p.certifications
        ] + [
            (
                " ".join(words(f"{e.qualification} {e.field_of_study} {e.institution}")),
                e.record_id,
                e.completion_status is CompletionStatus.COMPLETED,
                e.completion_status in {CompletionStatus.ONGOING, CompletionStatus.INCOMPLETE},
            )
            for e in p.education
            if e.qualification and e.institution
        ]
        out: dict[str, tuple[str, str]] = {}
        for name, rid, completed, _ in rows:
            for other, oid, _, unfinished in rows:
                if completed and unfinished and name == other:
                    out[rid] = out[oid] = (rid, oid)
        return out

    def apply(self, match: RequirementMatch, cv: CVExtractionResult) -> RequirementMatch:
        detail = match.certification or match.education
        rid = detail.candidate_record_id if detail else None
        pair = self.records(cv).get(rid) if rid else None
        if pair is None:
            return match
        by_id = {c.record_id: c.evidence for c in cv.profile.certifications}
        by_id |= {e.record_id: e.evidence for e in cv.profile.education}
        yes, no = (self.evidence(by_id[r][:1], record_id=r) for r in pair)
        if not yes or not no:
            return match
        return match.model_copy(
            update={
                "status": S.CONTRADICTION,
                "cv_evidence": yes,
                "observations": no,
                "method": match.method or MatchMethod.RULE,
                "explanation": "The CV lists the same credential as completed and as unfinished.",
                "rule_ids": [*match.rule_ids, "MAT-CO-001"],
            }
        )

    def collect(self, matches: Sequence[RequirementMatch]) -> list[ContradictoryEvidence]:
        out: dict[str, ContradictoryEvidence] = {}
        for m in matches:
            if m.status is not S.CONTRADICTION:
                continue
            record = m.cv_evidence[0].record_id
            subject = (m.skill.required_skill_id if m.skill else record) or m.requirement_id
            kind = "skill" if m.skill else "education" if m.education else "certification"
            if subject not in out:
                out[subject] = ContradictoryEvidence(
                    contradiction_id=f"con-{len(out) + 1:03d}",
                    subject=subject,
                    kind=kind,
                    asserting=m.cv_evidence,
                    denying=m.observations,
                    explanation=m.explanation,
                )
        return list(out.values())


class KeywordStuffingDetector(MatchComponent):
    """Flags unusual repetition. Flags never change a decision."""

    name = "keyword-stuffing-detector"

    def detect(self, cv: CVExtractionResult) -> list[KeywordStuffingFlag]:
        cfg = self.config.stuffing
        flags: list[KeywordStuffingFlag] = []
        per_section: dict[str, list[str]] = {}
        for skill in cv.profile.skills:
            listed = [o for o in skill.occurrences if o.context in _LIST_CONTEXTS]
            for key in {o.evidence.section_id or "" for o in listed}:
                per_section.setdefault(key, []).append(skill.skill_id)
            if len(listed) > cfg.max_occurrences_per_skill:
                flags.append(
                    KeywordStuffingFlag(
                        flag_id=f"stf-{len(flags) + 1:03d}",
                        kind="repeated_skill",
                        skill_ids=[skill.skill_id],
                        count=len(listed),
                        evidence=self.evidence([o.evidence for o in listed[:6]]),
                        explanation=f"{skill.canonical_name} is listed {len(listed)} times; it was "
                        "counted once.",
                    )
                )
        for _, ids in sorted(per_section.items()):
            if len(ids) > cfg.max_listed_skills_per_section:
                flags.append(
                    KeywordStuffingFlag(
                        flag_id=f"stf-{len(flags) + 1:03d}",
                        kind="long_keyword_list",
                        skill_ids=sorted(ids),
                        count=len(ids),
                        explanation=f"One section lists {len(ids)} different skills.",
                    )
                )
        return flags
