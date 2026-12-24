"""Evidence eligibility: one map of excluded text per request, used by every matcher.

    probe + parsed blocks ─► hidden text ───────────┐
    CV lines + job text   ─► copied job text ───────┼─► EligibilityMap (regions over the CV text)
    sections + skills     ─► keyword collections ───┘            │
                                                                 ▼
    CV profile ─► eligible profile (mentions and records in a region removed) ─► matching

The matching engine decides every requirement twice when a region exists: on the whole profile
and on the eligible one. The eligible decision is kept; the whole one only shows *which* evidence
was excluded, so that the report can say why. Nothing is ever raised by eligibility: a decision
can only lose support. Text of unknown visibility leaves the decision open instead of absent.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Final

from ats_engine.compatibility.probe import FileProbe
from ats_engine.domain.cv import (
    POSITIVE_SKILL_STATUSES,
    CandidateProfile,
    CVExtractionResult,
    CVSection,
    MentionQualifier,
    SkillContext,
    SkillEntity,
)
from ats_engine.domain.document import ParsedDocument
from ats_engine.domain.eligibility import (
    EligibilityState,
    EvidenceClass,
    EvidenceEligibility,
    EvidenceEligibilityReport,
    ExcludedRegion,
)
from ats_engine.domain.evidence import Evidence, TextSpan
from ats_engine.domain.matching import (
    SUPPORTING_STATUSES,
    MatchEvidence,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.eligibility.copied import copied_lines
from ats_engine.eligibility.keywords import keyword_collections
from ats_engine.eligibility.visibility import hidden_text
from ats_engine.extraction.skills import skill_evidence_status
from ats_engine.extraction.text import ExtractionText
from ats_engine.matching.config import EligibilityConfig

S = MatchStatus
C = SkillContext
E = EvidenceClass
_INELIGIBLE: Final = EligibilityState.INELIGIBLE
_UNCERTAIN: Final = EligibilityState.UNCERTAIN
_ELIGIBLE: Final = EligibilityState.ELIGIBLE
_RANK: Final = {S.CONFIRMED: 3, S.PARTIAL: 2, S.RELATED: 1}

_CONTEXT_CLASS: Final = {
    C.WORK_EXPERIENCE.value: E.PROFESSIONAL_EXPERIENCE,
    C.PROJECT.value: E.PROJECT_EXPERIENCE,
    C.DEMONSTRATED_ACTIVITY.value: E.PRACTICAL_EXPERIENCE,
    C.SKILL_LIST.value: E.SELF_REPORTED_SKILL,
    C.SUMMARY_CLAIM.value: E.SELF_REPORTED_SKILL,
    C.SELF_REPORTED_CLAIM.value: E.SELF_REPORTED_SKILL,
    C.OTHER.value: E.SELF_REPORTED_SKILL,
    C.CERTIFICATION.value: E.CREDENTIAL,
    C.EDUCATION.value: E.TRAINING_OR_LEARNING,
    C.TRAINING.value: E.TRAINING_OR_LEARNING,
    C.LEARNING.value: E.TRAINING_OR_LEARNING,
    C.UNCERTAIN.value: E.UNSUPPORTED_CLAIM,
    C.UNCLASSIFIED.value: E.UNSUPPORTED_CLAIM,
    C.THIRD_PARTY.value: E.UNSUPPORTED_CLAIM,
    C.NEGATED.value: E.UNSUPPORTED_CLAIM,
}
_COMPONENT_CLASS: Final = {  # structured records, by the matcher that used them
    "experience-matcher": E.PROFESSIONAL_EXPERIENCE,
    "responsibility-matcher": E.PROFESSIONAL_EXPERIENCE,
    "education-matcher": E.CREDENTIAL,
    "certification-matcher": E.CREDENTIAL,
    "language-matcher": E.CREDENTIAL,
}
_CLASS_TEXT: Final = {
    E.PROFESSIONAL_EXPERIENCE: "Visible text about the candidate's work.",
    E.PRACTICAL_EXPERIENCE: "Visible text describing an activity of the candidate.",
    E.PROJECT_EXPERIENCE: "Visible text about an academic or personal project.",
    E.SELF_REPORTED_SKILL: "Visible statement of the candidate; it does not describe use.",
    E.CREDENTIAL: "Visible, self-reported credential; not verified.",
    E.TRAINING_OR_LEARNING: "Visible text about education, training or learning.",
    E.UNSUPPORTED_CLAIM: "Visible text that does not say the candidate has this.",
}
_COPIED_TEXT: Final = (
    "The line repeats the job description word for word and says nothing of the candidate's own."
)
_KEYWORD_TEXT: Final = {
    "heading": "The section lists keywords without saying anything about them.",
    "run": "Skill names in a row without any statement about them.",
}


@dataclass
class EligibilityMap:
    """Excluded regions of one CV text. Immutable after ``assess``."""

    policy_version: str
    overlap: float
    visibility_checked: bool
    regions: list[ExcludedRegion] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def located(self) -> list[ExcludedRegion]:
        return [r for r in self.regions if r.span is not None]

    def region_of(self, span: TextSpan | None) -> ExcludedRegion | None:
        """The region that holds enough of ``span``; ineligible before uncertain."""
        if span is None or span.end <= span.start:
            return None
        found = []
        for r in self.regions:
            if r.span is None:
                continue
            inside = min(span.end, r.span.end) - max(span.start, r.span.start)
            if inside > 0 and inside >= self.overlap * (span.end - span.start):
                found.append(r)
        return min(found, key=lambda r: (r.state is not _INELIGIBLE, r.region_id), default=None)

    def report(self, excluded: int = 0, affected: Iterable[str] = ()) -> EvidenceEligibilityReport:
        return EvidenceEligibilityReport(
            policy_version=self.policy_version,
            visibility_checked=self.visibility_checked,
            notes=self.notes,
            regions=self.regions,
            by_reason=dict(sorted(Counter(r.reason_code for r in self.regions).items())),
            excluded_evidence_count=excluded,
            affected_requirement_ids=sorted(set(affected)),
        )


def _section_at(sections: Sequence[CVSection], at: int) -> str | None:
    found = [s for s in sections if s.char_start <= at < s.char_end]
    return min(found, key=lambda s: s.char_end - s.char_start).section_type.value if found else None


def _evidence_of_records(profile: CandidateProfile) -> list[tuple[str, Sequence[Evidence]]]:
    p = profile
    return [
        *((r.record_id, r.evidence) for r in p.employment),
        *((r.record_id, r.evidence) for r in p.projects),
        *((r.record_id, r.evidence) for r in p.education),
        *((r.record_id, r.evidence) for r in p.certifications),
        *((r.record_id, r.evidence) for r in p.languages),
    ]


def _record_ranges(profile: CandidateProfile) -> list[tuple[int, int]]:
    """Dated entries (jobs, projects, education): their lines are the candidate's own."""
    keep = {r.record_id for r in profile.employment}
    keep |= {r.record_id for r in profile.projects} | {r.record_id for r in profile.education}
    out = []
    for rid, evidence in _evidence_of_records(profile):
        spans = [e.span for e in evidence if e.span is not None]
        if rid in keep and spans:
            out.append((min(s.start for s in spans), max(s.end for s in spans)))
    return out


class EvidenceEligibilityAssessor:
    def __init__(self, config: EligibilityConfig, policy_version: str) -> None:
        self.config = config
        self.policy_version = policy_version

    # ------------------------------------------------------------------ the map
    def assess(
        self,
        cv: CVExtractionResult,
        cv_text: str | None,
        job_text: str | None,
        document: ParsedDocument | None = None,
        probe: FileProbe | None = None,
    ) -> EligibilityMap:
        cfg = self.config
        emap = EligibilityMap(
            self.policy_version,
            cfg.span_overlap,
            visibility_checked=document is not None and probe is not None and probe.available,
        )
        if cv_text is None:
            emap.notes.append("The CV text was not available; nothing was checked.")
            return emap
        sections = cv.profile.sections
        raw: list[tuple[int | None, int | None, dict[str, object]]] = []
        if document is not None and probe is not None and probe.available:
            for f in hidden_text(document, probe, cfg.hidden_text):
                code, text = f.reason
                raw.append(
                    (
                        f.start,
                        f.end,
                        {
                            "state": f.state,
                            "evidence_class": f.evidence_class,
                            "reason_code": code,
                            "explanation": text,
                            "page_number": f.page_number,
                            "bbox": f.bbox,
                            "sources": f.sources,
                        },
                    )
                )
            if probe.unknown_background or probe.nested_text_pages:
                pages = sorted({*probe.unknown_background, *probe.nested_text_pages} - {0})
                where = f" on page(s) {', '.join(map(str, pages))}" if pages else ""
                emap.notes.append(
                    f"The background of some text{where} is not known (a picture, shape or table "
                    "style); its visibility was not judged and it counts as visible."
                )
        elif document is not None:
            emap.notes.append("The file could not be probed; the visibility of text is unknown.")
        else:
            emap.notes.append("Plain text: the visibility of text cannot be checked.")
        if job_text:
            lines = (
                ExtractionText.from_document(document).lines
                if document is not None
                else ExtractionText.from_plain_text(cv_text).lines
            )
            ranges = _record_ranges(cv.profile)
            for c in copied_lines(lines, job_text, cfg.copied_job_description, ranges):
                raw.append(
                    (
                        c.start,
                        c.end,
                        {
                            "state": _INELIGIBLE,
                            "evidence_class": E.COPIED_JOB_DESCRIPTION,
                            "reason_code": "ELG-JD-001",
                            "explanation": _COPIED_TEXT,
                            "sources": [f"eligibility:copied:{c.shared}/{c.words} words"],
                        },
                    )
                )
        for k in keyword_collections(cv_text, sections, cv.profile.skills, cfg.keyword_collections):
            raw.append(
                (
                    k.start,
                    k.end,
                    {
                        "state": _INELIGIBLE,
                        "evidence_class": E.KEYWORD_COLLECTION,
                        "reason_code": "ELG-KW-001" if k.reason == "heading" else "ELG-KW-002",
                        "explanation": _KEYWORD_TEXT[k.reason],
                        "sources": [f"eligibility:keywords:{k.reason}"],
                    },
                )
            )
        raw.sort(key=lambda r: (r[0] is None, r[0] or 0, r[1] or 0, str(r[2]["reason_code"])))
        for i, (start, end, values) in enumerate(raw, start=1):
            span = TextSpan(start=start, end=end) if start is not None and end is not None else None
            emap.regions.append(
                ExcludedRegion(
                    region_id=f"elg-{i:03d}",
                    located=span is not None,
                    span=span,
                    section=_section_at(sections, start) if start is not None else None,
                    characters=0 if span is None else len("".join(cv_text[start:end].split())),
                    snippet=None if span is None else cv_text[span.start : span.end][:300] or None,
                    **values,
                )
            )
        if any(not r.located for r in emap.regions):
            emap.notes.append(
                "Some hidden text was found in the file but not in the extracted text, so it "
                "could not be excluded."
            )
        return emap

    # ------------------------------------------------------------------ the eligible profile
    def eligible_profile(self, cv: CVExtractionResult, emap: EligibilityMap) -> CVExtractionResult:
        """The profile without mentions and records that lie in a region."""
        if not emap.located:
            return cv
        p = cv.profile

        def out(items: Sequence[Evidence]) -> bool:
            """Most of the record's text lies in regions."""
            spans = [e.span for e in items if e.span is not None]
            inside = sum(emap.region_of(s) is not None for s in spans)
            return bool(spans) and inside * 2 > len(spans)

        records = _evidence_of_records(p)
        dropped = {rid for rid, evidence in records if out(evidence)}
        skills = [s for s in (self._skill(s, emap, dropped) for s in p.skills) if s is not None]
        profile = p.model_copy(
            update={
                "skills": skills,
                "employment": [r for r in p.employment if r.record_id not in dropped],
                "education": [r for r in p.education if r.record_id not in dropped],
                "certifications": [r for r in p.certifications if r.record_id not in dropped],
                "projects": [r for r in p.projects if r.record_id not in dropped],
                "languages": [r for r in p.languages if r.record_id not in dropped],
                "achievements": [
                    a
                    for a in p.achievements
                    if a.parent_record_id not in dropped and not out([a.evidence])
                ],
            }
        )
        return cv.model_copy(update={"profile": profile})

    @staticmethod
    def _skill(skill: SkillEntity, emap: EligibilityMap, dropped: set[str]) -> SkillEntity | None:
        kept = [
            o
            for o in skill.occurrences
            if emap.region_of(o.evidence.span) is None and o.record_id not in dropped
        ]
        if len(kept) == len(skill.occurrences):
            return skill
        if not kept:
            return None
        status = skill_evidence_status(kept)
        levels = sorted({o.proficiency_text for o in kept if o.proficiency_text})
        # An explicit length ("Python, 5 years") survives only if a kept mention states one.
        stated = any(any(ch.isdigit() for ch in level) for level in levels)
        return skill.model_copy(
            update={
                "occurrences": kept,
                "evidence_status": status,
                "is_asserted": status in POSITIVE_SKILL_STATUSES,
                "distinct_context_count": len(
                    {(o.context, o.section_type, o.record_id) for o in kept}
                ),
                "self_reported_proficiency": levels,
                "experience": [
                    x
                    for x in skill.experience
                    if (x.record_id not in dropped) and (x.kind != "explicit_duration" or stated)
                ],
                "explicit_skill_duration": skill.explicit_skill_duration if stated else None,
            }
        )

    # ------------------------------------------------------------------ decisions
    def classify(self, e: MatchEvidence, emap: EligibilityMap | None) -> EvidenceEligibility:
        region = emap.region_of(e.span) if emap else None
        if region is not None:
            return EvidenceEligibility(
                state=region.state,
                evidence_class=region.evidence_class,
                reason_code=region.reason_code,
                explanation=region.explanation,
                region_id=region.region_id,
                sources=region.sources,
            )
        kind = _CONTEXT_CLASS.get(e.context or "") or _COMPONENT_CLASS.get(
            e.component or "", E.PROFESSIONAL_EXPERIENCE
        )
        if kind is E.PROFESSIONAL_EXPERIENCE and e.qualifier is MentionQualifier.PERSONAL:
            kind = E.PROJECT_EXPERIENCE
        return EvidenceEligibility(
            state=EligibilityState.ELIGIBLE,
            evidence_class=kind,
            reason_code="ELG-OK-001",
            explanation=_CLASS_TEXT[kind],
            sources=[f"context:{e.context}" if e.context else f"component:{e.component}"],
        )

    def merge(
        self, eligible: RequirementMatch, whole: RequirementMatch | None, emap: EligibilityMap
    ) -> tuple[RequirementMatch, int]:
        """The eligible decision, with the evidence the whole profile would have used and that
        lies in a region. Returns the decision and the number of evidence items excluded."""

        def marked(items: Sequence[MatchEvidence]) -> list[MatchEvidence]:
            return [e.model_copy(update={"eligibility": self.classify(e, emap)}) for e in items]

        support, seen = marked(eligible.cv_evidence), marked(eligible.observations)
        keep = [e for e in support if e.eligibility and e.eligibility.state is _ELIGIBLE]
        moved = [e for e in support if e not in keep]
        earlier = [] if whole is None else [*whole.cv_evidence, *whole.observations]
        own = {(e.span.start, e.span.end) for e in [*support, *seen] if e.span}
        for e in marked([e for e in earlier if e.span and emap.region_of(e.span)]):
            if e.span and (e.span.start, e.span.end) not in own:
                moved.append(e)
                own.add((e.span.start, e.span.end))
        update: dict[str, object] = {"cv_evidence": keep, "observations": [*seen, *moved]}
        if not moved:
            return eligible.model_copy(update=update), 0
        status = eligible.status
        unsure = any(e.eligibility and e.eligibility.state is _UNCERTAIN for e in moved)
        lost = status in SUPPORTING_STATUSES and not keep
        # Would the text of unknown visibility have given a stronger decision?
        stronger = whole is not None and _RANK.get(whole.status, 0) > _RANK.get(status, 0)
        if unsure and (lost or stronger or status in {S.NOT_EVIDENCED, S.RELATED}):
            # Unknown visibility: the decision stays open, it is not turned into an absence.
            update |= {
                "status": S.INSUFFICIENT_INFORMATION,
                "cv_evidence": [],
                "method": None,
                "explanation": "Text that may show this could not be checked for visibility: "
                + _first(moved, _UNCERTAIN),
                "rule_ids": [*eligible.rule_ids, "MAT-EL-002"],
                "uncertainty": [*eligible.uncertainty, "visibility of the evidence is unknown"],
            }
        elif lost:
            update |= {
                "status": S.NOT_EVIDENCED,
                "cv_evidence": [],
                "method": None,
                "explanation": "The only supporting text was not counted: "
                + _first(moved, _INELIGIBLE),
                "rule_ids": [*eligible.rule_ids, "MAT-EL-001"],
            }
        elif status is S.CONFIRMED:
            # Other visible text supports it; the excluded text is shown as an observation.
            update["rule_ids"] = [*eligible.rule_ids, "MAT-EL-001"]
        else:
            said = (
                "Nothing that counts as evidence shows this."
                if status is S.NOT_EVIDENCED
                else eligible.explanation
            )
            update |= {
                "explanation": f"{said} Text that mentions it was not counted: "
                + _first(moved, _INELIGIBLE),
                "rule_ids": [*eligible.rule_ids, "MAT-EL-001"],
            }
        return eligible.model_copy(update=update), len(moved)


def _first(items: Sequence[MatchEvidence], state: EligibilityState) -> str:
    for e in items:
        if e.eligibility is not None and e.eligibility.state is state:
            return e.eligibility.explanation
    return next((e.eligibility.explanation for e in items if e.eligibility), "")


# ---------------------------------------------------------------------- masking
def mask_text(text: str, regions: Iterable[ExcludedRegion]) -> str:
    """``text`` with every located region blanked (line breaks kept, so offsets do not move)."""
    chars = list(text)
    for r in regions:
        if r.span is None:
            continue
        for i in range(max(0, r.span.start), min(len(chars), r.span.end)):
            if chars[i] != "\n":
                chars[i] = " "
    return "".join(chars)


def mask_document(document: ParsedDocument, regions: Sequence[ExcludedRegion]) -> ParsedDocument:
    """The document as a reader may count it: excluded text blanked in the normalised text.

    Used for the semantic advisory, so that it cannot propose a passage that may not count."""
    if not any(r.span is not None for r in regions):
        return document
    text = mask_text(document.normalized_text, regions)
    blocks = [
        b.model_copy(update={"normalized_text": text[b.norm_start : b.norm_end]})
        for b in document.blocks
    ]
    return document.model_copy(update={"normalized_text": text, "blocks": blocks})
