"""Last check before a requirement is reported as confirmed.

Every confirmed decision passes through here, whichever matcher (or, later, semantic
retriever) proposed it. The guard can only lower a decision, never raise one.

* MAT-SG-001 the job does not ask for it: not applicable.
* MAT-SG-002 no positive evidence: the text is about somebody else or another skill, is only
  learning, or does not say that the candidate has it: insufficient.
* MAT-SG-003 the sentence that should prove it denies it: not evidenced.
* MAT-SG-004 the CV also contains an unrestricted or professional denial: ambiguous.
* MAT-SG-005 professional use is asked for, and only private projects or a skills list are
  shown: partial.
* MAT-SG-006 the stated minimum of years is not shown: ambiguous.
* MAT-SG-007 the qualification is not completed: partial.
* MAT-SG-008 only limited knowledge is stated, and the job asks for more than that: partial.
"""

from __future__ import annotations

import re
from typing import Final

from ats_engine.domain.cv import (
    CertificationStatus,
    CompletionStatus,
    MentionQualifier,
    SkillContext,
)
from ats_engine.domain.job import JobRequirement, RequirementPriority
from ats_engine.domain.matching import (
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.extraction.skills import claimed_phrase
from ats_engine.extraction.statements import denied_phrase
from ats_engine.matching.base import MatchComponent

S, Q = MatchStatus, MentionQualifier
_PROFESSIONAL_RE: Final = re.compile(
    r"\b(?:professional|commercial|production|industry|enterprise)\b", re.I
)
C = SkillContext
_DURATION_RE: Final = re.compile(r"\b(?:years?|yrs?|months?)\b", re.I)
_FAMILIARITY_RE: Final = re.compile(
    r"\b(?:familiar(?:ity)?|awareness|aware of|exposure|basic|introductory|"
    r"some (?:knowledge|experience))\b",
    re.I,
)
# Contexts that cannot support a confirmation, whoever proposes it.
_NOT_SUPPORT: Final = frozenset(
    c.value for c in (C.NEGATED, C.THIRD_PARTY, C.UNCLASSIFIED, C.LEARNING)
)
_MODEL_METHODS: Final = frozenset({MatchMethod.SEMANTIC, MatchMethod.CROSS_ENCODER_VERIFIED})


def asks_for_familiarity(req: JobRequirement) -> bool:
    """The job asks for familiarity or basic knowledge, and not for professional use."""
    return bool(_FAMILIARITY_RE.search(req.clause_text)) and not asks_for_professional_use(req)


def asks_for_professional_use(req: JobRequirement) -> bool:
    return _PROFESSIONAL_RE.search(req.clause_text) is not None


class ConfirmationGuard(MatchComponent):
    name = "confirmation-guard"
    version = "1.1.0"

    def apply(
        self, match: RequirementMatch, req: JobRequirement, cv_text: str | None
    ) -> RequirementMatch:
        if match.status is not S.CONFIRMED:
            return match
        found = self._objection(match, req, cv_text)
        if found is None:
            return match
        status, rule, text = found
        unsupported = status in {S.NOT_EVIDENCED, S.NOT_APPLICABLE, S.INSUFFICIENT_INFORMATION}
        return match.model_copy(
            update={
                "status": status,
                "explanation": text,
                "rule_ids": [*match.rule_ids, rule],
                "method": None if unsupported else match.method,
                "cv_evidence": [] if unsupported else match.cv_evidence,
                "observations": [*match.observations, *(match.cv_evidence if unsupported else [])],
            }
        )

    def _objection(  # noqa: PLR0911 - one return per safeguard
        self, match: RequirementMatch, req: JobRequirement, cv_text: str | None
    ) -> tuple[MatchStatus, str, str] | None:
        if req.priority is RequirementPriority.NOT_REQUIRED:
            return S.NOT_APPLICABLE, "MAT-SG-001", "The job description says this is not required."
        support = [e for e in match.cv_evidence if self._positive(e, match, cv_text)]
        skill = match.skill
        if not support or (
            skill is not None
            and skill.cv_skill_id is not None
            and skill.cv_skill_id != skill.required_skill_id
        ):
            return (
                S.INSUFFICIENT_INFORMATION,
                "MAT-SG-002",
                "The text found does not say that the candidate has this.",
            )
        # Skill mentions were read in their sentence during extraction.
        if cv_text and all(e.context is None and self._denied(e, match, cv_text) for e in support):
            return S.NOT_EVIDENCED, "MAT-SG-003", "The CV mentions this only to deny it."
        if any(
            e.context == C.NEGATED.value and e.qualifier is not Q.CREDENTIAL_DENIED
            for e in match.observations
        ):
            return (
                S.AMBIGUOUS,
                "MAT-SG-004",
                "The CV also contains a denial, so this needs clarification.",
            )
        if asks_for_professional_use(req) and all(
            e.qualifier is Q.PERSONAL
            # With years, the experience requirement of the same clause judges the practice.
            or (e.context == C.SKILL_LIST.value and not _DURATION_RE.search(req.clause_text))
            for e in support
        ):
            return (
                S.PARTIAL,
                "MAT-SG-005",
                "Professional use was requested; only a listed skill or private projects are "
                "shown.",
            )
        if all(e.context == C.UNCERTAIN.value for e in support) and not asks_for_familiarity(req):
            return S.PARTIAL, "MAT-SG-008", "Only limited or uncertain knowledge is stated."
        exp = match.experience
        if (
            exp is not None
            and exp.required_min_years
            and (exp.candidate_months_min or 0) < round(exp.required_min_years * 12)
        ):
            return S.AMBIGUOUS, "MAT-SG-006", "The required length of experience is not shown."
        edu, cert = match.education, match.certification
        if (edu is not None and edu.completion != CompletionStatus.COMPLETED.value) or (
            cert is not None and cert.candidate_status != CertificationStatus.COMPLETED.value
        ):
            return S.PARTIAL, "MAT-SG-007", "The qualification is not shown as completed."
        return None

    @staticmethod
    def _positive(e: MatchEvidence, match: RequirementMatch, cv_text: str | None) -> bool:
        """Structured records and read skill mentions speak for themselves. A passage found by
        a model must be read here: similarity is not evidence."""
        if e.context in _NOT_SUPPORT:
            return False
        if match.method not in _MODEL_METHODS:
            return True
        if cv_text is None or e.span is None:
            return False
        return claimed_phrase(cv_text, e.span.start, e.span.end)

    @staticmethod
    def _denied(e: MatchEvidence, match: RequirementMatch, cv_text: str) -> bool:
        """The sentence around the evidence denies the named thing."""
        if e.span is None:
            return False
        named = [
            match.certification.candidate_name if match.certification else None,
            match.language.required_language if match.language else None,
            match.requirement_text,
        ]
        for name in filter(None, named):
            at = cv_text.lower().find(name.rstrip(" .").lower(), e.span.start, e.span.end)
            if at >= 0:
                return denied_phrase(cv_text, at, at + len(name.rstrip(" .")))
        return False
