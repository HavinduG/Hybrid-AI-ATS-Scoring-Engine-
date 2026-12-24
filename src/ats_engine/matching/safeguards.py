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
* MAT-SG-009 (policy 1.2.0 and later) practical experience is asked for, and the skill is only
  self-reported (skills list, summary, other statement): partial. Knowledge is not experience.
* MAT-SG-010 (policy 1.2.0 and later) professional use is asked for, and the skill is shown only
  in projects (academic or personal): partial. A project is practice, not employment.

Policy 1.3.0 and later read the sentence of every piece of evidence again (``interpretation``)
and record the reading on it. Rules, in the order they are checked:

* MAT-IN-001 only passive contact, other people's work or the setting of the work: insufficient.
* MAT-IN-002 only help, learning or training where experience is asked (learning: wherever more
  than familiarity is asked): partial. An unclassified mention read as learning: partial.
* MAT-IN-003 only a plan or an indirect denial: not evidenced.
* MAT-IN-004 the stated level is below the requested one, or an advanced or expert level is
  asked and none is stated: partial. Described use does not show a level.
* MAT-IN-005 the candidate's own evidence and an indirect denial of the same thing: contradiction.
* MAT-IN-006 the certification is only planned or booked: not evidenced.
* MAT-IN-007 a currently valid certification is asked and the CV states no validity:
  insufficient. Nothing is assumed about validity periods.
* MAT-IN-008 the only statements deny a scope (professional, production, advanced) that the
  requirement does not ask for: insufficient, not a denial of the skill.
* MAT-IN-009 the candidate describes doing it, so MAT-SG-009 does not apply to that evidence.
* MAT-IN-010 the CV says the certification has lapsed, in words extraction does not read as
  "expired": partial, as for an expired certification.

Except for MAT-IN-002 (unclassified learning), MAT-IN-003 and MAT-IN-008, which correct a
decision the matcher reached from extraction contexts, the guard still only lowers decisions.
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
    EvidenceReading,
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.extraction.skills import claimed_phrase
from ats_engine.extraction.statements import denied_phrase
from ats_engine.matching.base import MatchComponent
from ats_engine.matching.interpretation import (
    lapsed_credential,
    planned_credential,
    read_evidence,
    required_level,
    stated_level,
)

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
# Statements of the candidate that do not describe any use of the skill.
_SELF_REPORTED: Final = frozenset(
    c.value for c in (C.SKILL_LIST, C.SUMMARY_CLAIM, C.SELF_REPORTED_CLAIM, C.OTHER)
)


def asks_for_familiarity(req: JobRequirement) -> bool:
    """The job asks for familiarity or basic knowledge, and not for professional use."""
    return bool(_FAMILIARITY_RE.search(req.clause_text)) and not asks_for_professional_use(req)


def asks_for_professional_use(req: JobRequirement) -> bool:
    return _PROFESSIONAL_RE.search(req.clause_text) is not None


def asks_for_practical_use(req: JobRequirement, cues: list[str]) -> bool:
    """The job asks for experience with the skill, not only for knowledge of it."""
    text = " ".join(req.clause_text.casefold().split())
    return any(re.search(rf"(?<!\w){re.escape(c)}(?!\w)", text) for c in cues)


R = EvidenceReading
_OWN: Final = frozenset({R.OWN_PRACTICE, R.OWN_STATEMENT, R.LISTED})
_WEAK: Final = frozenset({R.ASSISTED, R.LEARNING, R.TRAINING})
_NOT_HIS: Final = frozenset({R.PASSIVE_EXPOSURE, R.ENVIRONMENT, R.OTHERS_WORK})
_NONE: Final = frozenset({R.PLANNED, R.DENIED})
_SCOPE_ASKED: Final = {
    Q.PROFESSIONAL_DENIED: re.compile(r"\b(?:professional|commercial|industry|paid)\b", re.I),
    Q.PRODUCTION_DENIED: re.compile(r"\b(?:production|live)\b", re.I),
    Q.ADVANCED_DENIED: re.compile(r"\b(?:advanced|expert|in[- ]depth|deep|extensive)\b", re.I),
}
_RECONSIDERED: Final = frozenset(
    {S.INSUFFICIENT_INFORMATION, S.PARTIAL, S.NOT_EVIDENCED, S.RELATED}
)


class ConfirmationGuard(MatchComponent):
    name = "confirmation-guard"
    version = "1.1.0"

    def apply(
        self, match: RequirementMatch, req: JobRequirement, cv_text: str | None
    ) -> RequirementMatch:
        if self.config.interpretation is not None and cv_text:
            match = self._read(match, cv_text)
            if match.status in _RECONSIDERED:
                found = self._reconsider(match, req, cv_text)
                if found is not None and found[0] is S.PARTIAL:
                    # Unclassified mentions read as learning now support the partial decision.
                    learnt = [e for e in match.observations if e.reading in _WEAK]
                    return match.model_copy(
                        update={
                            "status": S.PARTIAL,
                            "method": match.method or MatchMethod.RULE,
                            "explanation": found[2],
                            "rule_ids": [*match.rule_ids, found[1]],
                            "cv_evidence": learnt,
                            "observations": [e for e in match.observations if e not in learnt],
                        }
                    )
                return match if found is None else self._lower(match, found)
        if match.status is not S.CONFIRMED:
            return match
        found = self._objection(match, req, cv_text)
        return match if found is None else self._lower(match, found)

    @staticmethod
    def _lower(match: RequirementMatch, found: tuple[MatchStatus, str, str]) -> RequirementMatch:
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
        read = self._interpret(match, req, support, cv_text)
        if read is not None:
            return read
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
        policy = self.config.eligibility
        if (
            policy is not None
            and skill is not None
            and asks_for_professional_use(req)
            and not _DURATION_RE.search(req.clause_text)
            and all(e.context == C.PROJECT.value for e in support)
        ):
            return (
                S.PARTIAL,
                "MAT-SG-010",
                "Professional use was requested; the skill is shown in projects, not in a job.",
            )
        if (
            policy is not None
            and skill is not None
            and asks_for_practical_use(req, policy.practical_cues)
            and not asks_for_familiarity(req)
            # With years, the experience requirement of the same clause judges the practice.
            and not _DURATION_RE.search(req.clause_text)
            and all(e.context in _SELF_REPORTED for e in support)
            # MAT-IN-009: a described use is not a self-report, wherever it is written.
            and not any(e.reading is R.OWN_PRACTICE for e in support)
        ):
            return (
                S.PARTIAL,
                "MAT-SG-009",
                "Practical experience was requested; the CV states the skill but describes no "
                "use of it.",
            )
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

    # ------------------------------------------------------------------ interpretation (1.3.0)
    def _read(self, match: RequirementMatch, cv_text: str) -> RequirementMatch:
        """Record how each sentence relates the candidate to the named thing."""

        def one(e: MatchEvidence) -> MatchEvidence:
            if e.span is None or e.context in {C.NEGATED.value, C.THIRD_PARTY.value}:
                return e
            reading, cue = read_evidence(cv_text, e.span.start, e.span.end, e.context)
            return e.model_copy(update={"reading": reading, "reading_cue": cue})

        if (
            match.skill is None
            and match.certification is None
            and match.category != "responsibility"
        ):
            return match
        return match.model_copy(
            update={
                "cv_evidence": [one(e) for e in match.cv_evidence],
                "observations": [one(e) for e in match.observations],
            }
        )

    def _asks_experience(self, req: JobRequirement) -> bool:
        cfg = self.config.interpretation
        assert cfg is not None  # noqa: S101 - only called with an interpretation policy
        return asks_for_practical_use(req, cfg.experience_cues)

    def _interpret(  # noqa: PLR0911 - one return per rule
        self,
        match: RequirementMatch,
        req: JobRequirement,
        support: list[MatchEvidence],
        cv_text: str | None,
    ) -> tuple[MatchStatus, str, str] | None:
        cfg = self.config.interpretation
        if cfg is None or not cv_text:
            return None
        cert = match.certification
        if cert is not None:
            texts = self._cert_lines(match, cv_text)
            if any(planned_credential(t) for t in texts):
                return S.NOT_EVIDENCED, "MAT-IN-006", "The certification is only planned or booked."
            if any(lapsed_credential(t) for t in texts):
                return S.PARTIAL, "MAT-IN-010", "The CV says the certification has lapsed."
            asked = [
                w
                for w in cfg.validity_required
                if re.search(rf"\b{re.escape(w)}\b", req.clause_text, re.I)
            ]
            stated = any(
                re.search(rf"\b{re.escape(w)}\b", t, re.I)
                for t in texts
                for w in cfg.validity_stated
            )
            if asked and not stated:
                return (
                    S.INSUFFICIENT_INFORMATION,
                    "MAT-IN-007",
                    "A currently valid certification is asked; the CV does not state its validity.",
                )
            return None
        readings = [e.reading for e in support if e.reading is not None]
        if not readings:
            return None
        own = [r for r in readings if r in _OWN]
        experience = self._asks_experience(req)
        # An unclassified mention of the same thing may be an indirect denial ("X is new to me").
        denied = R.DENIED in readings or any(
            e.reading is R.DENIED and e.context == C.UNCLASSIFIED.value for e in match.observations
        )
        if own:
            if denied:
                return (
                    S.CONTRADICTION,
                    "MAT-IN-005",
                    "The CV states this and also rules it out; the statements need clarification.",
                )
            return self._level(match, req, support, cv_text)
        if any(r is R.TRAINING for r in readings) and not experience:
            return self._level(match, req, support, cv_text)  # a completed course shows knowledge
        weak = [r for r in readings if r in _WEAK]
        if weak and (experience or (R.LEARNING in weak and not asks_for_familiarity(req))):
            return (
                S.PARTIAL,
                "MAT-IN-002",
                f"Only {self._kinds(weak)} is shown, not the candidate's own use.",
            )
        if weak:
            return self._level(match, req, support, cv_text)
        if any(r in _NOT_HIS for r in readings):
            return (
                S.INSUFFICIENT_INFORMATION,
                "MAT-IN-001",
                f"The CV shows only {self._kinds([r for r in readings if r in _NOT_HIS])}, "
                "not the candidate's own use.",
            )
        return (
            S.NOT_EVIDENCED,
            "MAT-IN-003",
            f"The CV mentions this only as {self._kinds(readings)}.",
        )

    def _level(
        self,
        match: RequirementMatch,
        req: JobRequirement,
        support: list[MatchEvidence],
        cv_text: str,
    ) -> tuple[MatchStatus, str, str] | None:
        cfg = self.config.interpretation
        if cfg is None or match.skill is None or match.category == "soft_skill":
            return None
        wanted = required_level(req.clause_text, cfg.levels, cfg.cv_only_levels)
        if wanted is None or wanted < 2:
            return None
        stated = [
            n
            for e in support
            if e.span is not None
            and (n := stated_level(cv_text, e.span.start, e.span.end, cfg.levels)) is not None
        ]
        if stated and max(stated) >= wanted:
            return None
        if stated:
            return (
                S.PARTIAL,
                "MAT-IN-004",
                "The level stated in the CV is below the level asked for.",
            )
        shown = any(
            e.reading is R.OWN_PRACTICE or e.context in {C.WORK_EXPERIENCE.value, C.PROJECT.value}
            for e in support
        )
        if wanted < cfg.stated_level_from and shown:
            return None
        return (
            S.PARTIAL,
            "MAT-IN-004",
            "A proficiency level is asked for; the CV does not state one.",
        )

    def _reconsider(  # noqa: PLR0911 - one return per correction
        self, match: RequirementMatch, req: JobRequirement, cv_text: str
    ) -> tuple[MatchStatus, str, str] | None:
        """Decisions reached from extraction contexts that the sentence contradicts."""
        cert = match.certification
        if cert is not None:
            texts = self._cert_lines(match, cv_text)
            if match.status is S.PARTIAL and any(planned_credential(t) for t in texts):
                return S.NOT_EVIDENCED, "MAT-IN-006", "The certification is only planned or booked."
            return None
        if match.skill is None:
            return None
        if match.status is S.NOT_EVIDENCED:
            scopes = {e.qualifier for e in match.observations if e.context == C.NEGATED.value}
            if (
                "MAT-SK-002" in match.rule_ids
                and scopes
                and all(
                    q in _SCOPE_ASKED and not _SCOPE_ASKED[q].search(req.clause_text)
                    for q in scopes
                )
            ):
                return (
                    S.INSUFFICIENT_INFORMATION,
                    "MAT-IN-008",
                    "The CV denies only a kind of use the job does not ask for; whether the "
                    "candidate has it is not stated.",
                )
            return None
        if match.status is S.RELATED:
            # As for an explicit denial, a related skill does not soften an indirect one.
            mine = [e.reading for e in match.observations if e.reading is not None]
            if mine and all(r in _NONE for r in mine):
                return (
                    S.NOT_EVIDENCED,
                    "MAT-IN-003",
                    f"The CV mentions this only as {self._kinds(mine)}.",
                )
            return None
        pool = match.cv_evidence if match.status is S.PARTIAL else match.observations
        readings = [
            e.reading
            for e in pool
            if e.reading is not None
            and (match.status is S.PARTIAL or e.context == C.UNCLASSIFIED.value)
        ]
        if not readings:
            return None
        if all(r in _NONE for r in readings):
            return (
                S.NOT_EVIDENCED,
                "MAT-IN-003",
                f"The CV mentions this only as {self._kinds(readings)}.",
            )
        if match.status is S.INSUFFICIENT_INFORMATION and all(
            r in {R.LEARNING, R.TRAINING} for r in readings
        ):
            return S.PARTIAL, "MAT-IN-002", f"Only {self._kinds(readings)} is shown."
        return None

    @staticmethod
    def _cert_lines(match: RequirementMatch, cv_text: str) -> list[str]:
        """The lines of the certification evidence, where dates and status words are written."""
        out = [match.certification.candidate_name or ""] if match.certification else []
        for e in match.cv_evidence:
            out.append(e.snippet)
            if e.span is not None:
                a = cv_text.rfind("\n", 0, e.span.start) + 1
                b = cv_text.find("\n", e.span.end)
                out.append(cv_text[a : b if b >= 0 else len(cv_text)])
        return out

    @staticmethod
    def _kinds(readings: list[EvidenceReading]) -> str:
        words = {
            R.ASSISTED: "help with others' work",
            R.LEARNING: "learning",
            R.TRAINING: "training",
            R.PLANNED: "a plan",
            R.DENIED: "an indirect denial",
            R.PASSIVE_EXPOSURE: "passive contact",
            R.ENVIRONMENT: "the setting of the work",
            R.OTHERS_WORK: "other people's work",
        }
        return " and ".join(sorted({words.get(r, r.value) for r in readings}))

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
