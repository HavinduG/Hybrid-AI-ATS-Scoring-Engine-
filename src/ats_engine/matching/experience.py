"""Experience matching: documented periods, skill-specific and role-specific duration.

* MAT-EX-001 no prior experience required: not applicable.
* MAT-EX-002 internship experience requested.
* MAT-EX-010 general / role experience: overlap-aware union of dated periods. The
  candidate figure is an interval, because month precision is often missing: the whole
  interval must reach the minimum to confirm, and lie below it to report a shortfall.
* MAT-EX-011 "equivalent experience": equivalence is never decided automatically.
* MAT-EX-012 same occupation family, but another title or a lower seniority.
* MAT-EX-013 "experience in customer service" names an occupation as well as a domain
  skill: dated roles of that occupation count, as in MAT-EX-010.
* MAT-EX-020 skill duration stated in the CV ("5 years of Python").
* MAT-EX-021 skill used in dated roles, no stated skill duration: a role's length is
  never taken as the skill's length.
* MAT-EX-014 only a maximum is stated and no employment is documented: not applicable.
* MAT-EX-022 only a maximum is stated for a skill the CV does not show: ambiguous.
* A range maximum ("3-5 years") is not a cap unless the wording says so.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final

from ats_engine.domain.cv import EmploymentRecord, EmploymentType
from ats_engine.domain.job import ExperienceRequirement, JobRequirement
from ats_engine.domain.matching import (
    ExperienceMatch,
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.extraction.durations import period_intervals, union_duration
from ats_engine.extraction.text import NUMBER
from ats_engine.interfaces.matching import MatchInput, RequirementMatcher
from ats_engine.matching.base import MatchComponent, contains_phrase, words
from ats_engine.matching.config import MatchingConfig
from ats_engine.matching.skills import SkillMatcher, find_skill

S = MatchStatus
# "in a similar role", "relevant experience": the occupation is that of the job itself.
_GENERIC_ROLE_RE: Final = re.compile(
    r"\b(?:similar|related|relevant|comparable|same)\s+(?:\w+\s+)?"
    r"(?:role|position|field|capacity|industry|area|experience|work)s?\b",
    re.I,
)
# "Less than 5 years" excludes exactly 5 years, unlike "up to 5 years".
_BELOW_MAX_RE: Final = re.compile(rf"\b(?:less than|fewer than|under|below)\s+{NUMBER}\b", re.I)
_COMPLEMENT_RE: Final = re.compile(r"\bexperience\s+(?:in|with|of|within)\s+(?P<c>.+)$", re.I)
_SELF_EMPLOYED: Final = (
    EmploymentType.CONTRACT,
    EmploymentType.FREELANCE,
    EmploymentType.SELF_EMPLOYED,
)
# Combining "Java and Spring" / "Java or Kotlin" skill durations: strongest first.
_ORDER: Final = (
    S.CONFIRMED, S.PARTIAL, S.AMBIGUOUS, S.CONTRADICTION, S.RELATED,
    S.INSUFFICIENT_INFORMATION, S.NOT_EVIDENCED,
)  # fmt: skip


def format_months(months: int) -> str:
    y, m = divmod(months, 12)
    return f"{y} year(s)" + (f" {m} month(s)" if m else "")


class OccupationMapper(MatchComponent):
    """Explicit, versioned title/role table. Unknown titles stay unknown."""

    name = "occupation-mapper"

    def __init__(self, config: MatchingConfig) -> None:
        super().__init__(config)
        occ = config.occupations.items()
        self._titles = [(words(t), fam) for fam, o in occ for t in o.title_terms]
        self._roles = [(words(t), fam) for fam, o in occ for t in o.requirement_terms]

    def family(self, text: str | None) -> str | None:
        """Family of a job title or role phrase (longest listed term wins)."""
        toks = words(text or "")
        hits = [(len(t), f) for t, f in (*self._titles, *self._roles) if contains_phrase(toks, t)]
        longest = max((n for n, _ in hits), default=0)
        families = {f for n, f in hits if n == longest}
        return families.pop() if len(families) == 1 else None

    def is_role_phrase(self, phrase: list[str]) -> bool:
        return any(phrase == t for t, _ in self._roles)

    def title_term(self, text: str | None) -> list[str] | None:
        """The listed job title named in ``text`` (tokens), if any."""
        toks = words(text or "")
        return max((t for t, _ in self._titles if contains_phrase(toks, t)), key=len, default=None)

    def seniority(self, text: str | None) -> tuple[str | None, int]:
        """Leading seniority word of a title and its level (default level when absent)."""
        cfg = self.config.seniority
        toks = [t for t in words(text or "") if t not in {"a", "an", "the"}]
        if toks and toks[0] in cfg.levels:
            return toks[0], cfg.levels[toks[0]]
        return None, cfg.default_level


@dataclass(slots=True)
class _Pool:
    """Records split by whether they may count toward a requirement."""

    counted: list[EmploymentRecord] = field(default_factory=list)
    unknown: list[EmploymentRecord] = field(default_factory=list)  # relevance not known
    close: list[EmploymentRecord] = field(default_factory=list)  # family only
    excluded: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


class ExperienceMatcher(MatchComponent, RequirementMatcher):
    name = "experience-matcher"
    version = "1.1.0"

    def __init__(
        self, config: MatchingConfig, skills: SkillMatcher, occupations: OccupationMapper
    ) -> None:
        super().__init__(config)
        self.skills = skills
        self.occupations = occupations

    def match(  # noqa: PLR0911 - one return per requirement type
        self, requirement: JobRequirement, data: MatchInput
    ) -> RequirementMatch:
        exp = requirement.experience
        if exp is None:
            return self.build(
                requirement,
                S.INSUFFICIENT_INFORMATION,
                "The experience requirement could not be interpreted.",
                "MAT-EX-000",
            )
        if exp.experience_type == "none_required":
            return self.build(
                requirement,
                S.NOT_APPLICABLE,
                "The job description does not require prior experience.",
                "MAT-EX-001",
                experience=self._detail(requirement, exp),
            )
        if exp.experience_type == "internship":
            return self._internship(requirement, exp, data)
        if exp.experience_type == "skill_specific" and exp.associated_skill_ids:
            role = self._occupation_named(exp)
            if role is None:
                return self._skill_specific(requirement, exp, data)
            as_role = exp.model_copy(update={"experience_type": "general", "associated_role": role})
            found = self._periods(requirement, as_role, data)
            return found.model_copy(update={"rule_ids": [*found.rule_ids, "MAT-EX-013"]})
        if exp.min_years is None and (exp.associated_role or "").lower().startswith("equivalent"):
            return self._equivalent(requirement, exp, data)
        return self._periods(requirement, exp, data)

    # ------------------------------------------------------------------ general / role
    def _equivalent(
        self, req: JobRequirement, exp: ExperienceRequirement, data: MatchInput
    ) -> RequirementMatch:
        evidence = self._record_evidence(self._eligible(data.cv.profile.employment, req).counted)
        return self.build(
            req,
            S.AMBIGUOUS if evidence else S.NOT_EVIDENCED,
            "The CV documents employment, but whether it is equivalent is a human decision."
            if evidence
            else "No employment was found that could be considered as equivalent experience.",
            "MAT-EX-011",
            method=MatchMethod.RULE if evidence else None,
            evidence=evidence,
            experience=self._detail(req, exp),
        )

    def _periods(  # noqa: PLR0912 - one branch per documented outcome
        self, req: JobRequirement, exp: ExperienceRequirement, data: MatchInput
    ) -> RequirementMatch:
        pool = self._eligible(data.cv.profile.employment, req)
        role, family = exp.associated_role, None
        generic = _GENERIC_ROLE_RE.search(f"{role or ''} {exp.original_text}") is not None
        if role is not None or generic:
            family = self.occupations.family(data.job.profile.title if generic else role)
            pool = self._by_role(pool, exp, None if generic else role, family)

        ref = data.reference_date
        lo, est, hi, _ = self._interval(pool.counted, ref)
        _, _, hi_all, undated = self._interval([*pool.counted, *pool.unknown], ref)
        required = round((exp.min_years or 0) * 12)
        cap = round(exp.max_years * 12) if exp.max_years is not None else None
        detail = self._detail(req, exp).model_copy(
            update={
                "candidate_months_min": lo,
                "candidate_months_estimate": est,
                "candidate_months_max": hi,
                "basis": "calendar time of dated roles, overlaps counted once",
                "counted_record_ids": [r.record_id for r in pool.counted],
                "excluded_records": pool.excluded,
                "occupation_family": family,
            }
        )
        evidence = self._record_evidence(pool.counted)
        unknown_ev = self._record_evidence(pool.unknown)
        need = f"{exp.min_years:g} year(s)" if exp.min_years is not None else "some experience"
        span = (
            format_months(lo)
            if lo == hi
            else f"between {format_months(lo)} and {format_months(hi)}"
        )
        rule, method = "MAT-EX-010", MatchMethod.DURATION_RULE
        too_long = self._above_cap(exp, detail)
        if exp.min_years is None and cap is not None and not evidence and not unknown_ev:
            return self.build(
                req,
                S.NOT_APPLICABLE,
                "Only an upper limit is stated, and no documented experience exceeds it.",
                "MAT-EX-014",
                uncertainty=pool.notes,
                experience=detail,
            )
        if evidence and lo >= required and not too_long(lo) and undated and too_long(None):
            status = S.INSUFFICIENT_INFORMATION
            text = f"{undated} role(s) have no usable dates, so the maximum cannot be checked."
        elif evidence and lo >= required and not too_long(lo) and too_long(hi_all):
            status = S.AMBIGUOUS
            text = f"Documented experience is {span}; it may exceed {exp.max_years:g} year(s)."
        elif evidence and lo >= required:
            status, text = S.CONFIRMED, f"Documented experience is {span}; required: {need}."
            if cap is not None and (lo > cap or too_long(lo)):
                if detail.max_is_explicit_cap:
                    status = S.PARTIAL
                    text = (
                        f"Documented experience ({span}) exceeds the explicitly stated maximum "
                        f"of {exp.max_years:g} year(s)."
                    )
                else:
                    pool.notes.append(
                        "above the stated range; a range maximum is not treated as a cap"
                    )
        elif undated:
            status = S.INSUFFICIENT_INFORMATION
            text = f"{undated} role(s) have no usable dates, so {need} cannot be checked."
        elif hi_all >= required and (evidence or unknown_ev):
            status = S.AMBIGUOUS
            why = (
                "it is not known whether some roles belong to the requested occupation"
                if pool.unknown
                else "the dates are not precise enough to decide"
            )
            text = f"Documented experience may reach {need}, but {why}."
        elif evidence:
            status, text = S.PARTIAL, f"Documented experience is {span}; required: {need}."
        elif pool.close:
            status, rule, method = S.PARTIAL, "MAT-EX-012", MatchMethod.OCCUPATION_MAPPING
            evidence = self._record_evidence(pool.close)
            text = (
                "The CV shows roles in the same occupation family, but not the requested role "
                "or seniority."
            )
        else:
            status = S.NOT_EVIDENCED
            text = f"No relevant documented experience was found; required: {need}."
        return self.build(
            req,
            status,
            text,
            rule,
            method=method if evidence else None,
            evidence=evidence,
            observations=unknown_ev,
            uncertainty=pool.notes,
            experience=detail,
        )

    @staticmethod
    def _above_cap(
        exp: ExperienceRequirement, detail: ExperienceMatch
    ) -> Callable[[int | None], bool]:
        """Test for a number of months against an explicit maximum; None = any length."""
        if exp.max_years is None or not detail.max_is_explicit_cap:
            return lambda _: False
        limit = round(exp.max_years * 12)
        if _BELOW_MAX_RE.search(exp.original_text):
            limit -= 1
        return lambda months: months is None or months > limit

    def _eligible(self, records: list[EmploymentRecord], req: JobRequirement) -> _Pool:
        cfg = self.config.experience
        text = req.clause_text.casefold()
        with_interns = cfg.internships_count_toward_general or any(
            cue in text for cue in cfg.internship_inclusion_cues
        )
        rules: dict[EmploymentType, str] = {
            EmploymentType.PART_TIME: cfg.part_time,
            EmploymentType.UNSPECIFIED: cfg.unspecified_type,
            EmploymentType.VOLUNTEER: cfg.volunteer,
            EmploymentType.INTERNSHIP: "count" if with_interns else "exclude",
            **dict.fromkeys(_SELF_EMPLOYED, cfg.contract_and_freelance),
        }
        pool = _Pool()
        for r in records:
            rule = rules.get(r.employment_type, "count")
            label = r.employment_type.value.replace("_", " ")
            if rule == "exclude":
                pool.excluded[r.record_id] = f"{label} not counted"
                continue
            pool.counted.append(r)
            if rule == "count_with_note":
                note = (
                    "employment type not stated for some roles"
                    if r.employment_type is EmploymentType.UNSPECIFIED
                    else f"{label} role counted as calendar time; hours are unknown"
                )
                if note not in pool.notes:
                    pool.notes.append(note)
        return pool

    def _by_role(
        self, pool: _Pool, exp: ExperienceRequirement, role: str | None, family: str | None
    ) -> _Pool:
        out = _Pool(excluded=dict(pool.excluded), notes=list(pool.notes))
        specific = exp.experience_type == "role_specific"
        term = self.occupations.title_term(role) if specific else None
        wanted, wanted_level = self.occupations.seniority(role)
        for r in pool.counted:
            found = self.occupations.family(r.job_title)
            if family is None or found is None:
                out.unknown.append(r)
            elif found != family:
                out.excluded[r.record_id] = "different occupation"
            elif term is not None and not contains_phrase(words(r.job_title or ""), term):
                out.close.append(r)
                out.excluded[r.record_id] = "same occupation family, different title"
            elif wanted is not None and self.occupations.seniority(r.job_title)[1] < wanted_level:
                out.close.append(r)
                out.excluded[r.record_id] = "lower seniority than requested"
            else:
                out.counted.append(r)
        if out.unknown:
            out.notes.append("relevance of some roles to the requirement is not known")
        return out

    @staticmethod
    def _interval(records: list[EmploymentRecord], reference: date) -> tuple[int, int, int, int]:
        """(min, estimate, max) months, and the number of records without usable dates."""
        dated = [
            (r.record_id, r.period)
            for r in records
            if r.period is not None and period_intervals(r.period, reference) is not None
        ]
        d = union_duration(dated, reference, "matching")
        lo, est, hi = d.months_min or 0, d.months_estimate or 0, d.months_max or 0
        return min(lo, est), est, max(hi, est), len(records) - len(dated)

    # ------------------------------------------------------------------ internship
    def _internship(
        self, req: JobRequirement, exp: ExperienceRequirement, data: MatchInput
    ) -> RequirementMatch:
        found = [
            r for r in data.cv.profile.employment if r.employment_type is EmploymentType.INTERNSHIP
        ]
        return self.build(
            req,
            S.CONFIRMED if found else S.NOT_EVIDENCED,
            "An internship is documented." if found else "No internship is documented in the CV.",
            "MAT-EX-002",
            method=MatchMethod.RULE if found else None,
            evidence=self._record_evidence(found),
            experience=self._detail(req, exp).model_copy(
                update={"counted_record_ids": [r.record_id for r in found]}
            ),
        )

    # ------------------------------------------------------------------ skill-specific
    def _occupation_named(self, exp: ExperienceRequirement) -> str | None:
        """The role phrase when the whole complement is a listed occupation phrase."""
        m = _COMPLEMENT_RE.search(exp.original_text)
        phrase = words(m.group("c")) if m else []
        # "in a customer support role": the article and the generic noun carry no meaning.
        if phrase[:1] and phrase[0] in {"a", "an", "the"}:
            phrase = phrase[1:]
        if phrase[-1:] and phrase[-1] in {"role", "roles", "position", "positions", "capacity"}:
            phrase = phrase[:-1]
        return " ".join(phrase) if self.occupations.is_role_phrase(phrase) else None

    def _skill_specific(
        self, req: JobRequirement, exp: ExperienceRequirement, data: MatchInput
    ) -> RequirementMatch:
        parts = sorted(
            (self._one_skill(req, exp, sid, data) for sid in exp.associated_skill_ids),
            key=lambda m: _ORDER.index(m.status),
        )
        best, worst = parts[0], parts[-1]
        if best.status is worst.status or re.search(r"\bor\b|/", exp.original_text, re.I):
            return best  # alternatives: the best supported skill decides
        if best.status in {S.CONFIRMED, S.PARTIAL}:
            text = " ".join(p.explanation for p in parts)
            return best.model_copy(
                update={
                    "status": S.PARTIAL,
                    "explanation": f"Only part of the skill experience is supported. {text}",
                }
            )
        return worst

    def _one_skill(
        self, req: JobRequirement, exp: ExperienceRequirement, skill_id: str, data: MatchInput
    ) -> RequirementMatch:
        profile = data.cv.profile
        base = self.skills.assess(req, skill_id, profile, "technical")
        detail = self._detail(req, exp).model_dump() | {"skill_duration_source": "none"}
        skill = find_skill(profile, skill_id)
        update: dict[str, Any] = {"component": self.name}
        if base.status is S.NOT_EVIDENCED and exp.min_years is None and exp.max_years is not None:
            update |= {
                "status": S.AMBIGUOUS,
                "rule_ids": ["MAT-EX-022"],
                "explanation": f"{base.explanation} Only an upper limit is stated; whether no "
                "experience is acceptable is not said.",
            }
        if skill is None or base.status not in {S.CONFIRMED, S.PARTIAL}:
            update["experience"] = ExperienceMatch(**detail)
            return base.model_copy(update=update)
        stated = skill.explicit_skill_duration
        if stated is not None and stated.months_min is not None:
            months, need = stated.months_min, round((exp.min_years or 0) * 12)
            over = self._above_cap(exp, self._detail(req, exp))(months)
            met = months >= need and not over and base.status is S.CONFIRMED
            detail |= {
                "skill_duration_source": "explicit",
                "candidate_months_min": months,
                "candidate_months_estimate": stated.months_estimate,
                "basis": stated.basis,
            }
            update |= {
                "status": S.CONFIRMED if met else S.PARTIAL,
                "method": MatchMethod.DURATION_RULE,
                "rule_ids": ["MAT-EX-020"],
                "explanation": f"The CV states {format_months(months)} with "
                f"{skill.canonical_name} (self-reported); required: {exp.min_years or 0:g} "
                "year(s)" + (f", at most {exp.max_years:g}." if over else "."),
            }
        else:
            used = {e.record_id for e in skill.experience if e.record_id}
            roles = [r for r in profile.employment if r.record_id in used]
            if roles:
                detail |= {
                    "skill_duration_source": "role_associated",
                    "counted_record_ids": sorted(r.record_id for r in roles),
                }
                _, est, _, _ = self._interval(roles, data.reference_date)
                text = (
                    f"{skill.canonical_name} is used in roles spanning {format_months(est)}, but "
                    "the CV does not state how long the skill itself was used."
                )
            else:
                text = f"{skill.canonical_name} is present, but no duration is stated for it."
            update |= {
                "status": S(self.config.experience.role_associated_skill_duration),
                "rule_ids": ["MAT-EX-021"],
                "explanation": text,
                "uncertainty": [*base.uncertainty, "a role's length is not the skill's length"],
            }
        update["experience"] = ExperienceMatch(**detail)
        return base.model_copy(update=update)

    # ------------------------------------------------------------------ helpers
    def _detail(self, req: JobRequirement, exp: ExperienceRequirement) -> ExperienceMatch:
        text = f"{req.clause_text} {exp.original_text}".casefold()
        cap = exp.max_years is not None and (
            any(c in text for c in self.config.experience.explicit_cap_cues)
            or _BELOW_MAX_RE.search(exp.original_text) is not None
        )
        return ExperienceMatch(
            experience_type=exp.experience_type,
            required_min_years=exp.min_years,
            required_max_years=exp.max_years,
            max_is_explicit_cap=cap,
            required_role=exp.associated_role,
            required_seniority=self.occupations.seniority(exp.associated_role)[0],
        )

    def _record_evidence(self, records: list[EmploymentRecord]) -> list[MatchEvidence]:
        return [e for r in records for e in self.evidence(r.evidence[:1], record_id=r.record_id)]
