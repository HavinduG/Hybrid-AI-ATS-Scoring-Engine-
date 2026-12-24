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

Policy 1.4.0 and later (``experience_analysis``; docs/EXPERIENCE_MATCHING_POLICY.md):

* a named job title counts for the same title and its listed aliases; another title of the same
  field is only related (MAT-EX-012), whatever the title is and whether or not it is listed;
* the wording decides which types of experience count (paid, freelance, volunteer, projects);
* MAT-EX-030 the use of a skill is documented by dates: a stated period, a dated project, or a
  job in which the use lasted.
* MAT-EX-031 the dates do not even allow the minimum: a certain shortfall.
* MAT-EX-032 a stated length and the dated records disagree on the outcome: ambiguous.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final

from ats_engine.domain.cv import (
    CandidateProfile,
    EmploymentRecord,
    EmploymentType,
    SkillEntity,
)
from ats_engine.domain.job import ExperienceRequirement, JobRequirement
from ats_engine.domain.matching import (
    ExperienceAnalysis,
    ExperienceMatch,
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.extraction.durations import period_intervals, union_duration
from ats_engine.extraction.segments import TITLE_NOUNS
from ats_engine.extraction.text import NUMBER
from ats_engine.interfaces.matching import MatchInput, RequirementMatcher
from ats_engine.matching.base import MatchComponent, contains_phrase, words
from ats_engine.matching.config import MatchingConfig
from ats_engine.matching.experience_analysis import (
    PAID,
    PROJECTS,
    STUDY,
    SkillUse,
    Span,
    Work,
    bounds,
    documented_work,
    interval,
    length_mention,
    overlap_months,
    skill_use,
    stated_total,
)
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
# "More than 3 years" is not met by exactly 3 years.
_ABOVE_MIN_RE: Final = re.compile(
    rf"\b(?:more than|over|exceeding|in excess of)\s+{NUMBER}\b", re.I
)
# How the title of a job compares with the requested role, closest first.
_RELATIONS: Final = ("exact", "alias", "same_field", "related", "unknown", "unrelated")
_ARTICLES: Final = frozenset({"a", "an", "the"})
_ROLE_NOUNS: Final = frozenset({"role", "roles", "position", "positions", "capacity", "job"})
_COMPLEMENT_RE: Final = re.compile(r"\bexperience\s+(?:in|with|of|within)\s+(?P<c>.+)$", re.I)
_FIELD_RE: Final = re.compile(
    r"\b(?:years?|yrs?|months?)['\u2019]?\s+(?:of\s+)?(?:(?:professional|commercial|relevant|proven|"
    r"hands-on|practical|paid)\s+)*(?P<c>[^,;.]+?)\s+experience$",
    re.I,
)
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


def short_months(months: int) -> str:
    return format_months(months) if months >= 12 or not months else f"{months} month(s)"


class OccupationMapper(MatchComponent):
    """Explicit, versioned title/role table. Unknown titles stay unknown."""

    name = "occupation-mapper"

    def __init__(self, config: MatchingConfig) -> None:
        super().__init__(config)
        occ = config.occupations.items()
        self._titles = [(words(t), fam) for fam, o in occ for t in o.title_terms]
        self._roles = [(words(t), fam) for fam, o in occ for t in o.requirement_terms]
        cfg = config.experience_analysis
        self._aliases = [[words(t) for t in same] for same in cfg.title_aliases] if cfg else []
        # An alias belongs to the family of the titles it stands for.
        for same in self._aliases:
            fam = next((f for t, f in self._titles if t in same), None)
            if fam is not None:
                self._titles += [(t, fam) for t in same if (t, fam) not in self._titles]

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

    def same_titles(self, term: list[str]) -> list[list[str]]:
        """``term`` first, then its listed aliases."""
        return [term, *(t for same in self._aliases if term in same for t in same if t != term)]

    def asked_title(self, text: str | None, *, named: bool) -> list[str] | None:
        """The job title a role phrase asks for; None when it names a field of work.

        ``named``: the job asks for years "as a ...", so an unlisted phrase is a title too.
        """
        toks = [t for t in title_words(text) if t not in _ARTICLES]
        while toks and toks[-1] in _ROLE_NOUNS:
            toks.pop()
        if len(toks) > 1 and toks[0] in self.config.seniority.levels:
            toks = toks[1:]
        cfg = self.config.experience_analysis
        if cfg is not None and (title := cfg.field_titles.get(" ".join(toks))):
            return words(title)
        listed = [t for t, _ in self._titles if contains_phrase(toks, t)]
        if listed:
            return max(listed, key=len)
        return toks if toks and (named or toks[-1] in TITLE_NOUNS) else None

    def seniority(self, text: str | None) -> tuple[str | None, int]:
        """Leading seniority word of a title and its level (default level when absent)."""
        cfg = self.config.seniority
        toks = [t for t in words(text or "") if t not in {"a", "an", "the"}]
        if toks and toks[0] in cfg.levels:
            return toks[0], cfg.levels[toks[0]]
        return None, cfg.default_level


def bounds_high(spans: list[Span]) -> int:
    return bounds(spans)[1]


def title_words(text: str | None) -> list[str]:
    return words((text or "").replace("/", " "))


@dataclass(slots=True)
class _Pool:
    """Records split by whether they may count toward a requirement."""

    counted: list[EmploymentRecord] = field(default_factory=list)
    unknown: list[EmploymentRecord] = field(default_factory=list)  # relevance not known
    close: list[EmploymentRecord] = field(default_factory=list)  # family only
    excluded: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    # Policy 1.4.0 and later.
    relations: dict[str, str] = field(default_factory=dict)  # record id -> how the title compares
    kinds: list[str] = field(default_factory=list)  # types of experience that may count
    work: Work | None = None


class ExperienceMatcher(MatchComponent, RequirementMatcher):
    name = "experience-matcher"
    version = "1.2.0"

    def __init__(
        self, config: MatchingConfig, skills: SkillMatcher, occupations: OccupationMapper
    ) -> None:
        super().__init__(config)
        self.skills = skills
        self.occupations = occupations
        self.analysis = config.experience_analysis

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
        if self.analysis is not None:
            exp = self._restated(exp)
        if exp.experience_type == "internship" and (self.analysis is None or not exp.min_years):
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

    def _periods(
        self, req: JobRequirement, exp: ExperienceRequirement, data: MatchInput
    ) -> RequirementMatch:
        if self.analysis is None:
            pool = self._eligible(data.cv.profile.employment, req)
            return self._by_dates(req, exp, data, pool)
        pool = self._eligible_kinds(req, exp, data)
        return self._explained(req, exp, data, pool, self._by_dates(req, exp, data, pool))

    def _by_dates(  # noqa: PLR0912, PLR0915 - one branch per documented outcome
        self, req: JobRequirement, exp: ExperienceRequirement, data: MatchInput, pool: _Pool
    ) -> RequirementMatch:
        role, family = exp.associated_role, None
        generic = _GENERIC_ROLE_RE.search(f"{role or ''} {exp.original_text}") is not None
        if role is not None or generic:
            family = self.occupations.family(data.job.profile.title if generic else role)
            if self.analysis is None:
                pool = self._by_role(pool, exp, None if generic else role, family)
            else:
                self._relate(pool, exp, None if generic else role, family)

        ref = data.reference_date
        lo, est, hi, _ = self._interval(pool.counted, ref)
        _, _, hi_all, undated = self._interval([*pool.counted, *pool.unknown], ref)
        required = self._required(exp)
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
        need = (
            "some experience"
            if exp.min_years is None
            else f"{exp.min_years:g} year(s)"
            if self.analysis is None
            else short_months(required)
        )
        show = format_months if self.analysis is None else short_months
        span = show(lo) if lo == hi else f"between {show(lo)} and {show(hi)}"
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
        elif evidence and self._related_may_reach(pool, ref, required):
            # Another title of the same field: a person has to decide if it counts.
            status, rule = S.PARTIAL, "MAT-EX-012"
            text = (
                f"Documented experience in the requested role is {span}; required: {need}. Roles "
                "with another title in the same field may add to it."
            )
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

    # ------------------------------------------------------------------ policy 1.4.0
    def _required(self, exp: ExperienceRequirement) -> int:
        months = round((exp.min_years or 0) * 12)
        more = self.analysis is not None and _ABOVE_MIN_RE.search(exp.original_text)
        return months + 1 if months and more else months

    def _restated(self, exp: ExperienceRequirement) -> ExperienceRequirement:
        """Read the role phrase again: a job title in it, and words that only name a type."""
        cfg = self.analysis
        if cfg is None:
            return exp
        if exp.experience_type == "skill_specific":
            # "5 years in a QA Engineer role", "3+ years DevOps Engineer experience"
            title = self._title_in(exp.original_text)
            if title is None:
                return exp
            return exp.model_copy(
                update={
                    "experience_type": "role_specific",
                    "associated_role": title,
                    "associated_skill_ids": [],
                }
            )
        if exp.associated_role is None or exp.experience_type == "internship":
            return exp
        role = exp.associated_role
        for cue in (*cfg.paid_cues, *cfg.freelance_cues, *cfg.volunteer_cues):
            role = re.sub(rf"(?<!\w){re.escape(cue)}(?!\w)", " ", role, flags=re.I)
        left = [t for t in words(role) if t not in _ARTICLES | _ROLE_NOUNS | {"work", "working"}]
        return exp.model_copy(update={"associated_role": " ".join(role.split()) if left else None})

    def _title_in(self, text: str) -> str | None:
        for m in re.finditer(
            r"\b(?:as|in|of)\s+an?\s+(?P<a>[^,;.]+)|(?P<b>[^,;.]+?)\s+(?:experience|roles?|positions?)\b",
            text,
            re.I,
        ):
            term = self.occupations.title_term((m["a"] or m["b"]).replace("/", " "))
            if term is not None:
                return " ".join(term)
        return None

    def _asked_kinds(self, req: JobRequirement, exp: ExperienceRequirement) -> frozenset[str]:
        """The types of experience the wording lets count. Nothing said: paid work."""
        cfg = self.analysis
        assert cfg is not None  # noqa: S101 - only called with an analysis policy
        text = " ".join(f"{req.clause_text} {exp.original_text}".casefold().split())

        def says(cues: list[str]) -> bool:
            return any(re.search(rf"(?<!\w){re.escape(c)}(?!\w)", text) for c in cues)

        if exp.experience_type == "internship":
            return frozenset({"internship"})

        def added(cues: list[str]) -> bool:
            # "including voluntary work" widens what counts; "volunteering experience" names it.
            return any(
                re.search(
                    rf"\b(?:includ\w+|or|and)\s+(?:\w+\s+){{0,2}}{re.escape(c)}(?!\w)"
                    rf"|(?<!\w){re.escape(c)}\s+(?:\w+\s+){{0,2}}(?:or|counts?|welcome|accepted)\b",
                    text,
                )
                for c in cues
            )

        for cues, kind in ((cfg.freelance_cues, "freelance"), (cfg.volunteer_cues, "volunteer")):
            if says(cues) and not added(cues):
                return frozenset({kind})
        kinds = PAID | ({"volunteer"} if says(cfg.volunteer_cues) else set())
        if says(self.config.experience.internship_inclusion_cues):
            kinds |= {"internship"}
        if says(cfg.project_cues):
            kinds |= PROJECTS
        return kinds

    def _eligible_kinds(
        self, req: JobRequirement, exp: ExperienceRequirement, data: MatchInput
    ) -> _Pool:
        kinds = self._asked_kinds(req, exp)
        profile = data.cv.profile
        work = documented_work(profile, data.reference_date)
        pool = _Pool(excluded=dict(work.excluded), kinds=sorted(kinds), work=work)
        kind_of = {s.record_id: s.kind for s in work.spans}
        records = list(profile.employment)
        if kinds & PROJECTS:
            records += [
                EmploymentRecord(
                    record_id=p.record_id, job_title=p.role, period=p.period, evidence=p.evidence
                )
                for p in profile.projects
            ]
        for r in records:
            if r.record_id in work.excluded:
                continue
            label = r.employment_type.value.replace("_", " ")
            kind = kind_of.get(r.record_id) or (
                "employment"
                if r.employment_type in {EmploymentType.UNSPECIFIED, EmploymentType.FULL_TIME}
                else "freelance"
                if r.employment_type is EmploymentType.SELF_EMPLOYED
                else r.employment_type.value
            )
            if kind not in kinds:
                pool.excluded[r.record_id] = f"{label} not counted"
                continue
            pool.counted.append(r)
            if kind == "part_time":
                note = "part time role counted as calendar time; hours are unknown"
            elif kind in PROJECTS:
                note = "projects counted as calendar time; the job accepts project experience"
            elif r.employment_type is EmploymentType.UNSPECIFIED:
                note = "employment type not stated for some roles"
            else:
                continue
            if note not in pool.notes:
                pool.notes.append(note)
        return pool

    def _relate(
        self, pool: _Pool, exp: ExperienceRequirement, role: str | None, family: str | None
    ) -> None:
        """Keep the records of the requested role; say how every other title compares."""
        records, pool.counted = pool.counted, []
        named = exp.experience_type == "role_specific"
        # "as a DevOps Engineer or Cloud Engineer": each alternative counts.
        asked = [p for p in re.split(r"\s+or\s+|\s*/\s*", role or "", flags=re.I) if p.strip()]
        options = [
            (self.occupations.asked_title(p, named=named), self.occupations.family(p) or family)
            for p in asked
        ] or [(None, family)]
        wanted, wanted_level = self.occupations.seniority(role)
        for r in records:
            relation = min(
                (self._relation(r.job_title, term, fam) for term, fam in options),
                key=_RELATIONS.index,
            )
            if (
                relation in {"exact", "alias", "same_field"}
                and wanted is not None
                and self.occupations.seniority(r.job_title)[1] < wanted_level
            ):
                relation = "lower_seniority"
            pool.relations[r.record_id] = relation
            if relation in {"exact", "alias", "same_field"}:
                pool.counted.append(r)
            elif relation == "unknown":
                pool.unknown.append(r)
            else:
                pool.excluded[r.record_id] = {
                    "related": "same occupation family, different title",
                    "lower_seniority": "lower seniority than requested",
                }.get(relation, "different occupation")
                if relation != "unrelated":
                    pool.close.append(r)
        if pool.unknown:
            pool.notes.append("relevance of some roles to the requirement is not known")

    def _relation(self, title: str | None, term: list[str] | None, family: str | None) -> str:
        cfg = self.analysis
        toks = title_words(title)
        if cfg is not None and term is not None and toks:
            for i, t in enumerate(self.occupations.same_titles(term)):
                at = next(
                    (k for k in range(len(toks) - len(t) + 1) if toks[k : k + len(t)] == t), None
                )
                if at is None:
                    continue
                if {*toks[:at]} & {*cfg.below_title} or {*toks[at + len(t) :][:1]} & {
                    *cfg.other_job_after_title
                }:
                    return "related"
                return "alias" if i else "exact"
        found = self.occupations.family(" ".join(toks))
        if family is None or found is None:
            return "unknown"
        if found != family:
            return "unrelated"
        return "same_field" if term is None else "related"

    def _related_may_reach(self, pool: _Pool, ref: date, required: int) -> bool:
        related = [r for r in pool.close if pool.relations.get(r.record_id) == "related"]
        return bool(related) and self._interval([*pool.counted, *related], ref)[2] >= required

    def _explained(
        self,
        req: JobRequirement,
        exp: ExperienceRequirement,
        data: MatchInput,
        pool: _Pool,
        match: RequirementMatch,
    ) -> RequirementMatch:
        """Attach the calculation, and compare it with a total the candidate states."""
        cfg, work, found = self.analysis, pool.work, match.experience
        if cfg is None or work is None or found is None:
            return match
        counted = {r.record_id for r in pool.counted}
        possible = {r.record_id for r in (*pool.unknown, *pool.close)}
        spans = [s for s in work.spans if s.record_id in counted]
        maybe = [s for s in work.spans if s.record_id in possible]
        low, _ = bounds(spans)
        high = bounds_high([*spans, *maybe])
        undated = [i for i in (*counted, *possible) if i in work.undated]
        term = (
            self.occupations.asked_title(exp.associated_role, named=True)
            if exp.associated_role
            else None
        )
        text = data.usable_text if data.usable_text is not None else data.cv_text
        claim = stated_total(data.cv.profile, text, term)
        analysis = self._account(
            exp, found, pool.kinds, spans, maybe, low, None if undated else high,
            pool.excluded | {i: work.undated[i] for i in undated}, pool.relations,
        )  # fmt: skip
        update: dict[str, Any] = {}
        if claim is not None:
            reach = bounds([*spans, *maybe])[1]
            analysis = analysis.model_copy(
                update={"stated_months": claim[0], "stated_evidence": claim[1]}
            )
            if not undated and claim[0] - reach > cfg.discrepancy_months:
                note = (
                    f"the CV states {short_months(claim[0])}, its dated records allow at most "
                    f"{short_months(reach)}"
                )
                analysis = analysis.model_copy(update={"discrepancy": note})
                update["uncertainty"] = [*match.uncertainty, note]
                if reach < self._required(exp) <= claim[0]:
                    update |= {
                        "status": S.AMBIGUOUS,
                        "rule_ids": [*match.rule_ids, "MAT-EX-032"],
                        "method": MatchMethod.DURATION_RULE,
                        "cv_evidence": match.cv_evidence or [claim[1]],
                        "explanation": f"{match.explanation} But {note}; the two need "
                        "clarification.",
                    }
        titles = [r.job_title for r in pool.counted if r.job_title]
        levels = [self.occupations.seniority(t) for t in titles]
        update["experience"] = found.model_copy(
            update={
                "analysis": analysis,
                "candidate_seniority": max(levels, key=lambda x: x[1])[0] if levels else None,
            }
        )
        return match.model_copy(update=update)

    def _account(  # noqa: PLR0917
        self,
        exp: ExperienceRequirement,
        found: ExperienceMatch,
        kinds: list[str],
        spans: list[Span],
        maybe: list[Span],
        low: int,
        high: int | None,
        excluded: dict[str, str],
        relations: dict[str, str] | None = None,
        skill_evidence: str | None = None,
    ) -> ExperienceAnalysis:
        need = self._required(exp) or None
        return ExperienceAnalysis(
            experience_kinds=kinds,
            required_months_min=need,
            required_months_max=round(exp.max_years * 12) if exp.max_years is not None else None,
            documented_months_min=low,
            documented_months_max=bounds_high(spans),
            possible_months_max=high,
            difference_months_min=low - need if need else None,
            difference_months_max=high - need if need and high is not None else None,
            precision="unknown"
            if not spans
            else "month"
            if low == bounds_high(spans)
            else "approximate",
            skill_evidence=skill_evidence,
            role_relations=relations or {},
            counted_intervals=[interval(s) for s in spans],
            possible_intervals=[interval(s) for s in maybe],
            overlap_months=overlap_months(spans),
            excluded_records=excluded,
        )

    def _dated_skill(  # noqa: PLR0915 - one branch per documented outcome
        self,
        req: JobRequirement,
        exp: ExperienceRequirement,
        base: RequirementMatch,
        skill: SkillEntity,
        data: MatchInput,
    ) -> RequirementMatch:
        """Years with one skill, from what the CV states and what its dates document."""
        cfg = self.analysis
        assert cfg is not None  # noqa: S101 - only called with an analysis policy
        profile, name = data.cv.profile, skill.canonical_name
        kinds = self._asked_kinds(req, exp)
        said = " ".join(req.clause_text.casefold().split())
        limited = any(
            re.search(rf"(?<!\w){re.escape(c)}(?!\w)", said)
            for c in (*cfg.paid_cues, *cfg.freelance_cues)
        )
        wanted = (
            kinds if limited else kinds | PROJECTS | STUDY | {"internship", "statement"}
            if kinds & PROJECTS
            else None
        )  # fmt: skip
        work = documented_work(profile, data.reference_date)
        text = data.usable_text if data.usable_text is not None else data.cv_text
        use = skill_use(skill, profile, work, data.reference_date, text, wanted)
        low, shown = bounds(use.dated)
        high = self._most(use, work, wanted, data.reference_date)
        high = max(high, low) if high is not None else None
        stated = skill.explicit_skill_duration
        claim = stated.months_min if stated is not None else None
        need, most = self._required(exp), max(low, claim or 0)
        detail = self._detail(req, exp)
        over = self._above_cap(exp, detail)
        note = None
        if (
            claim is not None
            and high is not None
            and claim - high > cfg.discrepancy_months
            and not self._study_explains(profile, claim, data.reference_date)
        ):
            note = (
                f"the CV states {short_months(claim)} with {name}, its dated records allow at "
                f"most {short_months(high)}"
            )
        span = (
            short_months(low)
            if low == shown
            else f"between {short_months(low)} and {short_months(shown)}"
        )
        asked = f"required: {short_months(need)}" if need else "no minimum is stated"
        source = "role_associated" if use.spans else "none"
        months: tuple[int | None, int | None] = (None, None)
        confirmed = base.status if base.status is S.PARTIAL else S.CONFIRMED
        if note is not None and high is not None and high < need <= most:
            status, rule, source = S.AMBIGUOUS, "MAT-EX-032", "explicit"
            why = f"{note[0].upper()}{note[1:]}; the two need clarification ({asked})."
        elif most and over(most):
            status, rule = S.PARTIAL, "MAT-EX-020" if most == claim else "MAT-EX-030"
            why, months = (
                (
                    f"{short_months(most)} with {name} exceeds the stated maximum of "
                    f"{exp.max_years:g} year(s)."
                ),
                (most, most),
            )
        elif claim is not None and claim >= need and claim >= low:
            status, rule, source, months = confirmed, "MAT-EX-020", "explicit", (claim, None)
            why = f"The CV states {short_months(claim)} with {name} (self-reported); {asked}."
        elif low and low >= need and (exp.min_years or (high is not None and not over(high))):
            status, rule, source, months = confirmed, "MAT-EX-030", "dated", (low, high)
            why = f"Dated use of {name} covers {span}; {asked}."
        elif claim is not None and (high is None or high < need or claim >= high):
            status, rule, source, months = S.PARTIAL, "MAT-EX-020", "explicit", (most, None)
            why = f"The CV states {short_months(claim)} with {name} (self-reported); {asked}."
        elif need and high is not None and high < need and use.spans:
            status, rule, months = S.PARTIAL, "MAT-EX-031", (low, high)
            source = "dated" if use.dated else source
            why = f"The dates allow at most {short_months(high)} with {name}; {asked}."
        elif shown >= need > low:
            status, rule, source, months = S.AMBIGUOUS, "MAT-EX-030", "dated", (low, high)
            why = (
                f"Dated use of {name} covers {span}; {asked}. The dates are not precise enough "
                "to decide."
            )
        else:
            status, rule = S(self.config.experience.role_associated_skill_duration), "MAT-EX-021"
            roles = [s for s in use.spans if s.source == "employment_associated"]
            why = f"Dated use of {name} covers {short_months(low)}; {asked}. " if low else ""
            if roles:
                why += (
                    f"{name} is used in roles spanning {short_months(bounds_high(roles))}, but "
                    "the CV does not state how long the skill itself was used."
                )
            elif use.spans and not low:
                why += f"{name} is used only in work that does not count as such experience."
            else:
                why += f"{name} is present, but no duration is stated for the rest."
        analysis = self._account(
            exp, detail, sorted(kinds) if limited else ["any use of the skill"],
            [s for s in use.spans if s.counts], [s for s in use.spans if not s.counts], low, high,
            use.other_kinds, None, use.kind if claim is None else "explicit_duration",
        )  # fmt: skip
        mention = length_mention(skill, text)
        analysis = analysis.model_copy(
            update={
                "stated_months": claim,
                "stated_evidence": self.evidence([mention.evidence])[0]
                if claim is not None and mention is not None
                else None,
                "discrepancy": note,
            }
        )
        hints = ["a role's length is not the skill's length"] if rule == "MAT-EX-021" else []
        return base.model_copy(
            update={
                "component": self.name,
                "status": status,
                "method": MatchMethod.DURATION_RULE if rule != "MAT-EX-021" else base.method,
                "rule_ids": [rule],
                "explanation": why,
                "uncertainty": [*base.uncertainty, *hints, *([note] if note else [])],
                "experience": detail.model_copy(
                    update={
                        "skill_duration_source": source,
                        "candidate_months_min": months[0],
                        "candidate_months_estimate": months[0],
                        "candidate_months_max": months[1],
                        "counted_record_ids": sorted(
                            {s.record_id for s in use.spans if s.counts and s.record_id}
                        ),
                        "excluded_records": use.other_kinds,
                        "basis": stated.basis
                        if source == "explicit" and stated is not None
                        else "calendar time of dated use, overlaps counted once",
                        "analysis": analysis,
                    }
                ),
            }
        )

    @staticmethod
    def _most(
        use: SkillUse, work: Work, wanted: frozenset[str] | None, reference: date
    ) -> int | None:
        """The most months the dates allow; None when something is undated."""
        if use.undated:
            return None
        if use.first_use is not None and all(s.high[0] >= use.first_use for s in use.spans):
            return reference.year * 12 + reference.month - use.first_use
        if use.spans and all(s.source in {"dated_statement", "dated_project"} for s in use.spans):
            return bounds_high(use.spans)
        # Other jobs may have used it without saying so: only the whole history is a limit.
        spans = [s for s in work.spans if wanted is None or s.kind in wanted]
        return bounds_high([*spans, *use.spans]) if spans and not work.undated else None

    @staticmethod
    def _study_explains(profile: CandidateProfile, claim: int, reference: date) -> bool:
        """A course that ended inside the stated length can account for the undated part."""
        first = reference.year * 12 + reference.month - 1 - claim
        return any(
            r.period is None
            or r.period.is_current
            or r.period.end is None
            or r.period.end.year * 12 + (r.period.end.month or 12) - 1 >= first
            for r in profile.education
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
        if m is None and self.analysis is not None:  # "2 years of web development experience"
            m = _FIELD_RE.search(exp.original_text)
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
        if self.analysis is not None and (exp.min_years or exp.max_years):
            return self._dated_skill(req, exp, base, skill, data)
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
