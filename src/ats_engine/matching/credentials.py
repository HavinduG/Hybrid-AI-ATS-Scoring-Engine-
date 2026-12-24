"""Education, certification and language matching.

Education (MAT-ED): level order and field families come from the versioned config. A
professional or vocational qualification is never converted into an academic level, and
"or equivalent" is reported for human review, not resolved.

Certifications (MAT-CE): names are compared after removing generic words. Completed,
expired, in-progress and training records stay distinct. Nothing is verified externally.

Languages (MAT-LA): only explicit statements count. Nothing is inferred from a name,
nationality, location, or the language the CV is written in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from ats_engine.domain.cv import (
    CertificationStatus,
    CompletionStatus,
    EducationRecord,
    QualificationType,
)
from ats_engine.domain.extraction import SourceEvidence
from ats_engine.domain.job import JobRequirement
from ats_engine.domain.matching import (
    CertificationMatch,
    EducationMatch,
    LanguageMatch,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.extraction.languages import LANGUAGE_RE, normalize_level
from ats_engine.interfaces.matching import MatchInput, RequirementMatcher
from ats_engine.matching.base import MatchComponent, contains_phrase, words
from ats_engine.matching.config import MatchingConfig

S = MatchStatus
_DEGREE_RE: Final = re.compile(r"\bdegree\b", re.I)
_FIELD_RE: Final = re.compile(r"\b(?:in|of)\s+(?P<f>[A-Z][\w&,/ ]+)")
_PAREN_RE: Final = re.compile(r"\(([^)]{2,40})\)")
_ADVANCED_RE: Final = re.compile(r"\badvanced[- ]levels?\b|\bA/L\b|\bA[- ]levels?\b", re.I)
_ORDINARY_RE: Final = re.compile(r"\bordinary[- ]levels?\b|\bO/L\b|\bO[- ]levels?\b", re.I)
_FIELD_IN_RE: Final = re.compile(r"\bin\s+([A-Za-z][A-Za-z &'-]*?)\s*(?:[,(\-\u2013\u2014|]|$)")
_STRONG_LEVEL_RE: Final = re.compile(
    r"\b(?:excellent|strong|very good|good|high level|command of)\b", re.I
)


@dataclass(frozen=True, slots=True)
class _Verdict:
    status: MatchStatus
    text: str
    level_met: bool | None = None
    field_met: bool | None = None
    note: str | None = None


# Best record wins; a tie keeps CV order.
_RANK: Final = {
    S.CONFIRMED: 0, S.CONTRADICTION: 1, S.AMBIGUOUS: 2, S.PARTIAL: 3, S.RELATED: 4,
    S.NOT_EVIDENCED: 5,
}  # fmt: skip


class EducationMatcher(MatchComponent, RequirementMatcher):
    name = "education-matcher"

    def __init__(self, config: MatchingConfig) -> None:
        super().__init__(config)
        edu = config.education
        self._order = {q: i for i, q in enumerate(edu.level_order)}
        self._families = {f: fam for fam, fields in edu.field_families.items() for f in fields}
        self._field_terms = sorted(
            ((words(f), f) for f in self._families), key=lambda p: -len(p[0])
        )
        self._names = sorted(
            ((words(n), q) for n, q in edu.qualification_map.items()), key=lambda p: -len(p[0])
        )

    # ------------------------------------------------------------------ reading
    def level_of(self, text: str | None) -> QualificationType | None:
        toks = words(text or "")
        return next((q for name, q in self._names if contains_phrase(toks, name)), None)

    def fields_in(self, text: str) -> list[str]:
        """Known fields of study named in ``text`` (longest names first, no overlaps)."""
        toks, out = words(text), []
        for name, label in self._field_terms:
            if contains_phrase(toks, name):
                out.append(label)
                i = next(k for k in range(len(toks)) if toks[k : k + len(name)] == name)
                toks[i : i + len(name)] = ["\0"]
        return sorted(out)

    def match(self, requirement: JobRequirement, data: MatchInput) -> RequirementMatch:
        edu = self.config.education
        text = requirement.qualification or requirement.original_text
        clause = requirement.clause_text.casefold()
        level = (
            QualificationType(requirement.qualification_level)
            if requirement.qualification_level
            else self.level_of(text)
        )
        if level is None and _DEGREE_RE.search(text):
            level = QualificationType.BACHELOR  # "a degree in X" without a named level
        fields = self.fields_in(text)
        if not fields and (m := _FIELD_RE.search(text)):
            fields = [m.group("f").strip(" ,").casefold()]
        related_ok = any(c in clause for c in edu.related_field_cues)
        equivalent_ok = any(c in clause for c in edu.equivalence_cues)
        advanced = _ADVANCED_RE.search(text) is not None
        detail = EducationMatch(
            required_text=text,
            required_level=level.value if level else None,
            required_fields=fields,
            related_field_accepted=related_ok,
        )
        records = data.cv.profile.education
        if level is None and not fields:
            return self.build(
                requirement,
                S.INSUFFICIENT_INFORMATION,
                "The required qualification level could not be interpreted.",
                "MAT-ED-000",
                education=detail,
            )
        judged = sorted(
            (
                (self._judge(r, level, fields, related_ok, equivalent_ok, advanced), r)
                for r in records
            ),
            key=lambda p: _RANK[p[0].status],
        )
        if not judged:
            return self.build(
                requirement,
                S.NOT_EVIDENCED,
                "No education record was found in the CV.",
                "MAT-ED-001",
                education=detail,
            )
        verdict, rec = judged[0]
        items = self.evidence(rec.evidence[:1], record_id=rec.record_id)
        status = verdict.status if items else S.AMBIGUOUS
        found = status is not S.NOT_EVIDENCED
        return self.build(
            requirement,
            status,
            verdict.text,
            "MAT-ED-001",
            method=MatchMethod.QUALIFICATION_MAPPING if found else None,
            evidence=items if found else [],
            observations=[] if found else items,
            uncertainty=[verdict.note] if verdict.note else [],
            education=detail.model_copy(
                update={
                    "candidate_record_id": rec.record_id,
                    "candidate_level": self._level(rec).value,
                    "candidate_field": self._field(rec),
                    "completion": rec.completion_status.value,
                    "level_met": verdict.level_met,
                    "field_met": verdict.field_met,
                }
            ),
        )

    # ------------------------------------------------------------------ deciding
    def _level(self, rec: EducationRecord) -> QualificationType:
        if rec.qualification_type is QualificationType.OTHER:
            return self.level_of(rec.qualification) or QualificationType.OTHER
        return rec.qualification_type

    def _field(self, rec: EducationRecord) -> str | None:
        generic = self.config.education.generic_fields
        if rec.field_of_study and " ".join(words(rec.field_of_study)) not in generic:
            return rec.field_of_study
        toks = words(rec.qualification or "")
        implied = self.config.education.implied_fields
        found = next((f for name, f in implied.items() if contains_phrase(toks, words(name))), None)
        if found is None and self.config.interpretation is not None:
            # Policy 1.3.0: "Bachelor of Science in Accounting" names its field after "in".
            m = _FIELD_IN_RE.search(rec.qualification or "")
            found = m.group(1).strip() if m else None
        return found

    def _field_met(self, field: str | None, wanted: list[str], related_ok: bool) -> bool | None:
        if not wanted:
            return True
        if not field:
            return None
        toks = words(field)
        if any(contains_phrase(toks, words(w)) for w in wanted):
            return True
        own = {self._families[f] for f in self.fields_in(field)}
        return related_ok and bool(own & {self._families.get(w) for w in wanted})

    def _judge(  # noqa: PLR0911, PLR0912, PLR0917 - one branch per documented rule
        self,
        rec: EducationRecord,
        level: QualificationType | None,
        fields: list[str],
        related_ok: bool,
        equivalent_ok: bool,
        advanced: bool,
    ) -> _Verdict:
        own = self._level(rec)
        label = own.value.replace("_", " ")
        if rec.completion_status is CompletionStatus.INCOMPLETE:
            return _Verdict(S.NOT_EVIDENCED, f"The {label} qualification was not completed.")
        field_met = self._field_met(self._field(rec), fields, related_ok)
        if level is not None and (own not in self._order or level not in self._order):
            if own is level:
                level_met = True
            elif equivalent_ok and own is not QualificationType.OTHER:
                return _Verdict(
                    S.AMBIGUOUS,
                    f"A {label} qualification is listed; whether it is equivalent to the required "
                    "level is a human decision.",
                    field_met=field_met,
                )
            else:
                return _Verdict(
                    S.NOT_EVIDENCED,
                    f"A {label} qualification is listed; no academic level is derived from it.",
                )
        elif level is None:
            level_met = True
        elif own is level is QualificationType.SCHOOL and advanced:
            # O/L and A/L share the school level, but O/L does not meet an A/L requirement.
            level_met = not _ORDINARY_RE.search(rec.qualification or "")
        else:
            diff = self._order[own] - self._order[level]
            level_met = diff >= 0 if self.config.education.higher_level_satisfies else diff == 0
        if not level_met:
            # A lower tertiary award in the field is partial evidence; school is not.
            tertiary = self._order[own] >= self._order[QualificationType.DIPLOMA]
            return _Verdict(
                S.PARTIAL if tertiary and field_met else S.NOT_EVIDENCED,
                f"The highest comparable qualification found is a {label}, below the required "
                "level.",
                False,
                field_met,
            )
        if field_met is None:
            return _Verdict(
                S.AMBIGUOUS,
                "The level is met, but the CV does not state the field of study.",
                True,
            )
        if not field_met:
            return _Verdict(
                S.PARTIAL, "The level is met in a different field of study.", True, False
            )
        if rec.completion_status in {CompletionStatus.ONGOING, CompletionStatus.EXPECTED}:
            return _Verdict(
                S.PARTIAL, "A matching qualification is in progress, not completed.", True, True
            )
        if rec.completion_status is CompletionStatus.UNKNOWN:
            return _Verdict(
                S.AMBIGUOUS,
                "A matching qualification is listed, but its completion is not stated.",
                True,
                True,
            )
        return _Verdict(
            S.CONFIRMED, "A completed qualification meets the level and field.", True, True
        )


_CERT_TEXT: Final = {
    CertificationStatus.COMPLETED: "The certification is listed as completed (not verified).",
    CertificationStatus.EXPIRED: "The certification is listed but has expired.",
    CertificationStatus.IN_PROGRESS: "The certification is in progress, not completed.",
    CertificationStatus.TRAINING_COURSE: "Only a related training course is listed, not the "
    "credential.",
    CertificationStatus.WORKSHOP: "Only a related workshop is listed, not the credential.",
    CertificationStatus.PARTICIPATION: "Only participation is listed, not the credential.",
    CertificationStatus.UNKNOWN: "The certification is named, but its completion is not stated.",
}


class CertificationMatcher(MatchComponent, RequirementMatcher):
    name = "certification-matcher"

    def __init__(self, config: MatchingConfig) -> None:
        super().__init__(config)
        self._generic = set(config.certifications.generic_words)

    def _names(self, text: str) -> list[list[str]]:
        """Distinctive token lists of a name: the full name and any acronym in brackets."""
        acronyms = [m.group(1) for m in _PAREN_RE.finditer(text)]
        parts = [_PAREN_RE.sub(" ", text), *acronyms]
        return [core for p in parts if (core := [w for w in words(p) if w not in self._generic])]

    def _same(self, wanted: list[list[str]], found: list[list[str]]) -> str | None:
        """ "same" when every distinctive word asked for is present; "broader" when the CV
        names a less specific credential than the one required."""
        for w in wanted:
            if any(set(w) <= set(f) for f in found):
                return "same"
        long = [f for f in found if len(f) >= 2]
        return "broader" if any(set(f) < set(w) for w in wanted for f in long) else None

    def match(self, requirement: JobRequirement, data: MatchInput) -> RequirementMatch:
        text = requirement.certification or requirement.original_text
        wanted = [n for alt in re.split(r"\s+or\s+", text) for n in self._names(alt)]
        detail = CertificationMatch(required_text=text)
        if not wanted:
            return self.build(
                requirement,
                S.INSUFFICIENT_INFORMATION,
                "The job description does not name a specific certification.",
                "MAT-CE-000",
                certification=detail,
            )
        profile = data.cv.profile
        # Professional-body awards are sometimes listed under education.
        awards = {
            CompletionStatus.COMPLETED: CertificationStatus.COMPLETED,
            CompletionStatus.ONGOING: CertificationStatus.IN_PROGRESS,
            CompletionStatus.EXPECTED: CertificationStatus.IN_PROGRESS,
        }
        candidates: list[tuple[str, str, CertificationStatus, list[SourceEvidence]]] = [
            (c.record_id, c.name, c.certification_status, c.evidence)
            for c in profile.certifications
        ] + [
            (
                e.record_id,
                e.qualification or "",
                awards.get(e.completion_status, CertificationStatus.UNKNOWN),
                e.evidence,
            )
            for e in profile.education
            if e.completion_status is not CompletionStatus.INCOMPLETE
        ]
        found = []
        for rid, name, cert_status, evidence in candidates:
            kind = self._same(wanted, self._names(name))
            if kind is None or not evidence:
                continue
            status = S(self.config.certifications.status_policy[cert_status])
            message = _CERT_TEXT[cert_status]
            if kind == "broader" and status is S.CONFIRMED:
                status = S.AMBIGUOUS
                message = "A less specific credential is listed than the one required."
            found.append((status, message, rid, name, cert_status, evidence))
        if not found:
            return self.build(
                requirement,
                S.NOT_EVIDENCED,
                "The required certification was not found in the CV.",
                "MAT-CE-001",
                certification=detail,
            )
        status, message, rid, name, cert_status, evidence = min(found, key=lambda f: _RANK[f[0]])
        detail = detail.model_copy(
            update={
                "candidate_record_id": rid,
                "candidate_name": name,
                "candidate_status": cert_status.value,
            }
        )
        return self.build(
            requirement,
            status,
            message,
            "MAT-CE-001",
            method=MatchMethod.NORMALIZED_TEXT,
            evidence=self.evidence(evidence[:1], record_id=rid),
            certification=detail,
        )


class LanguageMatcher(MatchComponent, RequirementMatcher):
    name = "language-matcher"

    def _canonical(self, language: str) -> str:
        low = language.casefold().strip()
        return self.config.languages.aliases.get(low, low)

    def _rank(self, level: str | None) -> int | None:
        cfg = self.config.languages
        name = cfg.level_terms.get((level or "").casefold())
        return cfg.level_order.index(name) if name else None

    def _required_level(self, req: JobRequirement) -> tuple[str | None, int | None, bool]:
        """(wording, rank, unmapped): the level stated for this language in its clause."""
        clause, language = req.clause_text, req.language or req.original_text
        mentions = list(LANGUAGE_RE.finditer(clause))
        me = next((i for i, m in enumerate(mentions) if m.group() == language), None)
        if me is None:
            segments = [clause]
        else:
            before = mentions[me - 1].end() if me else 0
            after = mentions[me + 1].start() if me + 1 < len(mentions) else len(clause)
            own = mentions[me]
            # Own wording first ("basic Tamil", "Tamil (native)"), then a shared lead
            # ("fluent in English and Sinhala").
            segments = [clause[before : own.start()], clause[own.end() : after]]
            segments += [clause[: mentions[0].start()]] if me else []
        for seg in segments:
            level = normalize_level(seg)
            if level is not None:
                return level, self._rank(level), False
        strong = next((m for s in segments if (m := _STRONG_LEVEL_RE.search(s))), None)
        return (strong.group(), None, True) if strong else (None, None, False)

    def match(self, requirement: JobRequirement, data: MatchInput) -> RequirementMatch:
        language = requirement.language or requirement.original_text
        wording, need, unmapped = self._required_level(requirement)
        detail = LanguageMatch(required_language=language, required_proficiency=wording)
        rec = next(
            (
                r
                for r in data.cv.profile.languages
                if self._canonical(r.language) == self._canonical(language) and r.evidence
            ),
            None,
        )
        if rec is None:
            return self.build(
                requirement,
                S.NOT_EVIDENCED,
                f"{language} is not listed as a language in the CV.",
                "MAT-LA-001",
                language=detail,
            )
        have = self._rank(rec.normalized_proficiency)
        fluent = self.config.languages.level_order.index("fluent")
        notes: list[str] = []
        met: bool | None = None
        if wording is None:
            status, text = S.CONFIRMED, f"{language} is listed; no level was requested."
        elif have is None:
            status = S.PARTIAL
            text = f"{language} is listed without a proficiency level; '{wording}' was requested."
        elif unmapped or need is None:
            # "Excellent English" has no defined level: only a top level clearly meets it.
            met = True if have >= fluent else None
            status = S.CONFIRMED if met else S.AMBIGUOUS
            text = f"{language} is listed as '{rec.proficiency_text}'; '{wording}' was requested."
            notes.append("the requested proficiency wording has no defined level")
        else:
            met = have >= need
            status = S.CONFIRMED if met else S.PARTIAL
            text = f"{language} is listed as '{rec.proficiency_text}'; '{wording}' was requested."
        return self.build(
            requirement,
            status,
            text,
            "MAT-LA-001",
            method=MatchMethod.NORMALIZED_TEXT,
            evidence=self.evidence(rec.evidence[:1], record_id=rec.record_id),
            uncertainty=notes,
            language=detail.model_copy(
                update={
                    "candidate_record_id": rec.record_id,
                    "candidate_proficiency_text": rec.proficiency_text,
                    "proficiency_met": met,
                }
            ),
        )
