"""CV information extraction pipeline (Phase 3).

Order: sections -> records (employment, education, certifications, projects) -> skills
(attached to records by span) -> achievements -> languages -> contact -> durations.
Nothing here imports FastAPI or scoring code.

Input is either a ``ParsedDocument`` (end-to-end; spans index its ``normalized_text``) or
plain text (oracle-text evaluation; spans index that text). Parser warnings and
unreadable pages are propagated, so a profile built from incomplete input is never
presented as complete.
"""

from __future__ import annotations

import time
from datetime import date
from typing import Final

from ats_engine.domain.cv import (
    CandidateProfile,
    ContactInformation,
    CVExtractionResult,
    EmploymentRecord,
    ProjectRecord,
)
from ats_engine.domain.document import ParsedDocument, ParseStatus, Severity
from ats_engine.domain.extraction import (
    ComponentVersion,
    ExtractionMetadata,
    ExtractionStatus,
    ExtractionWarning,
)
from ats_engine.extraction import (
    achievements,
    certifications,
    contact,
    dates,
    durations,
    education,
    employment,
    headless,
    languages,
    projects,
    sections,
    skills,
)
from ats_engine.extraction.config import ExtractionConfig
from ats_engine.extraction.taxonomy import Taxonomy
from ats_engine.extraction.text import Deadline, ExtractionText, evidence_is_valid

COMPONENT: Final = "cv_extraction_pipeline"
VERSION: Final = "1.1.0"


def _title_span(doc: str, start: int, end: int, title: str | None) -> tuple[int, int] | None:
    if not title:
        return None
    pos = doc.find(title, start, end + 1)
    return (pos, pos + len(title)) if pos >= 0 else None


class CVExtractor:
    """Implements the ``CVStructureExtractor`` contract (plus a plain-text entry point)."""

    def __init__(self, config: ExtractionConfig, taxonomy: Taxonomy) -> None:
        self.config = config
        self.taxonomy = taxonomy
        self.section_detector = sections.SectionDetector(config)
        self.skill_extractor = skills.SkillExtractor(taxonomy, config)

    def components(self) -> list[ComponentVersion]:
        cv = self.config.config_version
        tv = self.taxonomy.version
        return [
            ComponentVersion(name=COMPONENT, version=VERSION, config_version=cv),
            ComponentVersion(name=sections.COMPONENT, version=sections.VERSION, config_version=cv),
            ComponentVersion(
                name=skills.COMPONENT, version=skills.VERSION, config_version=f"{cv}; taxonomy {tv}"
            ),
            ComponentVersion(
                name=employment.COMPONENT, version=employment.VERSION, config_version=cv
            ),
            ComponentVersion(name=dates.COMPONENT, version=dates.VERSION),
            ComponentVersion(name=durations.COMPONENT, version=durations.VERSION),
            ComponentVersion(name=education.COMPONENT, version=education.VERSION),
            ComponentVersion(name=certifications.COMPONENT, version=certifications.VERSION),
            ComponentVersion(name=projects.COMPONENT, version=projects.VERSION),
            ComponentVersion(name=achievements.COMPONENT, version=achievements.VERSION),
            ComponentVersion(name=languages.COMPONENT, version=languages.VERSION),
            ComponentVersion(name=contact.COMPONENT, version=contact.VERSION),
        ]

    # ------------------------------------------------------------------ entry points
    def extract(
        self, document: ParsedDocument, reference_date: date | None = None
    ) -> CVExtractionResult:
        ref = reference_date or self.config.reference_date or date.today()
        parser_warnings = [f"{f.rule_id}: {f.category.value}" for f in document.findings
                           if f.severity in {Severity.WARNING, Severity.ERROR}]  # fmt: skip
        parser_warnings += [f"parser: {w}" for w in document.warnings]
        unreadable = [p.page_number for p in document.pages if p.needs_ocr and not p.ocr_applied]
        if (
            document.status in {ParseStatus.FAILED, ParseStatus.UNSUPPORTED}
            or not document.normalized_text.strip()
        ):
            return self._unavailable(
                document.document_id, ref, parser_warnings, "the document has no readable text"
            )
        text = ExtractionText.from_document(document)
        result = self._run(text, ref, document.document_id, parser_warnings)
        extra: list[ExtractionWarning] = []
        complete = result.is_complete
        if unreadable or document.status in {
            ParseStatus.PARTIAL,
            ParseStatus.INSUFFICIENT_EXTRACTION,
        }:
            complete = False
            extra.append(
                ExtractionWarning(
                    code="EXT-001",
                    message=f"{len(unreadable)} page(s) could not be read (OCR required or failed); "
                    "the profile is incomplete.",
                    component=COMPONENT,
                )
            )
        status = result.status
        if not complete and status is ExtractionStatus.CLEAR:
            status = ExtractionStatus.PARTIAL
        return result.model_copy(
            update={
                "is_complete": complete,
                "status": status,
                "warnings": [*extra, *result.warnings],
            }
        )

    def extract_text(self, text: str, reference_date: date | None = None) -> CVExtractionResult:
        """Oracle-text mode: extraction over caller-supplied plain text."""
        ref = reference_date or self.config.reference_date or date.today()
        if not text.strip():
            return self._unavailable(None, ref, [], "empty text")
        return self._run(
            ExtractionText.from_plain_text(text[: self.config.limits.max_text_chars]), ref, None, []
        )

    # ------------------------------------------------------------------ pipeline
    def _metadata(
        self, ref: date, basis: ExtractionText | None, duration_ms: float | None
    ) -> ExtractionMetadata:
        from ats_engine.domain.extraction import EvidenceTextBasis

        return ExtractionMetadata(
            extraction_config_version=self.config.config_version,
            taxonomy_version=self.taxonomy.version,
            taxonomy_sources=self.taxonomy.sources,
            components=self.components(),
            reference_date=ref,
            text_basis=basis.basis if basis else EvidenceTextBasis.DOCUMENT_NORMALIZED_TEXT,
            duration_ms=duration_ms,
        )

    def _unavailable(
        self, doc_id: str | None, ref: date, parser_warnings: list[str], reason: str
    ) -> CVExtractionResult:
        return CVExtractionResult(
            document_id=doc_id,
            status=ExtractionStatus.UNAVAILABLE,
            is_complete=False,
            profile=CandidateProfile(),
            contact=None,
            warnings=[
                ExtractionWarning(
                    code="EXT-002",
                    message=f"Extraction unavailable: {reason}.",
                    component=COMPONENT,
                )
            ],
            parser_warnings=parser_warnings,
            metadata=self._metadata(ref, None, 0.0),
        )

    def _run(
        self, text: ExtractionText, ref: date, doc_id: str | None, parser_warnings: list[str]
    ) -> CVExtractionResult:
        started = time.perf_counter()
        deadline = Deadline(self.config.limits.timeout_seconds)
        warnings: list[ExtractionWarning] = []
        if len(text.lines) > self.config.limits.max_lines:
            text.lines = text.lines[: self.config.limits.max_lines]
            warnings.append(
                ExtractionWarning(
                    code="EXT-003",
                    message="Line limit reached; the rest of the text was not analysed.",
                    component=COMPONENT,
                )
            )
        timings: dict[str, float] = {}
        mark = time.perf_counter()

        def lap(name: str) -> None:
            nonlocal mark
            now = time.perf_counter()
            timings[name] = round((now - mark) * 1000, 3)
            mark = now

        secs = self.section_detector.detect(text, deadline)
        lap("sections")
        if not any(s.heading for s in secs):
            warnings.append(
                ExtractionWarning(
                    code="EXT-004",
                    message="No section headings found; records were searched in unlabelled text.",
                    component=COMPONENT,
                )
            )
            secs = headless.infer_headless_sections(text, secs)
        fixes = self.config.corrections
        emp_spans = employment.EmploymentExtractor(
            ref, fixes is not None and fixes.experience
        ).extract(text, secs, deadline)
        lap("employment")
        fixed = fixes is not None and fixes.cv_records
        edu_spans = education.EducationExtractor(ref, fixed).extract(text, secs, deadline)
        lap("education")
        cert_spans = certifications.CertificationExtractor(ref, fixed).extract(text, secs, deadline)
        lap("certifications")
        proj_spans = projects.ProjectExtractor().extract(text, secs, deadline)
        lap("projects")
        records = (
            [
                skills.RecordSpan(
                    s.record.record_id,
                    "employment",
                    s.start,
                    s.end,
                    s.record.duration,
                    title_span=_title_span(text.text, s.start, s.end, s.record.job_title),
                    name_span=_title_span(text.text, s.start, s.end, s.record.employer),
                )
                for s in emp_spans
            ]
            + [skills.RecordSpan(s.record.record_id, "project", s.start, s.end) for s in proj_spans]
            + [
                skills.RecordSpan(s.record.record_id, "education", s.start, s.end)
                for s in edu_spans
            ]
            + [
                skills.RecordSpan(
                    s.record.record_id,
                    "certification",
                    s.start,
                    s.end,
                    subtype=s.record.certification_status.value,
                    name_span=_title_span(text.text, s.start, s.end, s.record.issuer),
                )
                for s in cert_spans
            ]
        )
        skill_entities, skill_warnings = self.skill_extractor.extract(text, secs, records, deadline)
        warnings += skill_warnings
        lap("skills")
        parents = {(s.start, s.end): s.record.record_id for s in emp_spans}
        parents |= {(s.start, s.end): s.record.record_id for s in proj_spans}
        achievement_records = achievements.AchievementExtractor().extract(
            text, secs, parents, deadline
        )
        lap("achievements")
        language_records = languages.LanguageExtractor().extract(text, secs, deadline)
        lap("languages")
        contact_info: ContactInformation = contact.ContactExtractor().extract(text, secs)
        lap("contact")
        deadline.check()

        by_record: dict[str, set[str]] = {}
        for ent in skill_entities:
            for occ in ent.occurrences:
                if occ.record_id and occ.context.value in {
                    "work_experience",
                    "project",
                    "certification",
                    "education",
                }:
                    by_record.setdefault(occ.record_id, set()).add(ent.skill_id)
        ach_by_parent: dict[str, list[str]] = {}
        for ach in achievement_records:
            if ach.parent_record_id:
                ach_by_parent.setdefault(ach.parent_record_id, []).append(ach.record_id)
        emp_records: list[EmploymentRecord] = [
            s.record.model_copy(update={
                "skill_ids": sorted(by_record.get(s.record.record_id, set())),
                "achievement_ids": ach_by_parent.get(s.record.record_id, []),
            }) for s in emp_spans
        ]  # fmt: skip
        proj_records: list[ProjectRecord] = [
            s.record.model_copy(update={
                "technologies": sorted(by_record.get(s.record.record_id, set())),
                "achievement_ids": ach_by_parent.get(s.record.record_id, []),
            }) for s in proj_spans
        ]  # fmt: skip
        cert_records = [
            s.record.model_copy(
                update={"skill_ids": sorted(by_record.get(s.record.record_id, set()))}
            )
            for s in cert_spans
        ]
        profile = CandidateProfile(
            sections=secs,
            skills=skill_entities,
            employment=emp_records,
            education=[s.record for s in edu_spans],
            certifications=cert_records,
            projects=proj_records,
            achievements=achievement_records,
            languages=language_records,
            experience_durations=durations.employment_durations(emp_records, ref),
        )
        invalid = _invalid_evidence(text.text, profile, contact_info)
        if invalid:  # defensive: a fabricated quote must never leave the engine
            raise RuntimeError(f"{invalid} evidence span(s) do not match the source text")
        lap("linking_durations_evidence_check")
        status = ExtractionStatus.CLEAR
        if any(r.status is not ExtractionStatus.CLEAR for r in emp_records) or not secs:
            status = ExtractionStatus.PARTIAL
        if not any(s.heading for s in secs):
            status = ExtractionStatus.PARTIAL
        duration_ms = (time.perf_counter() - started) * 1000
        return CVExtractionResult(
            document_id=doc_id,
            status=status,
            is_complete=True,
            profile=profile,
            contact=contact_info,
            warnings=warnings,
            parser_warnings=parser_warnings,
            metadata=self._metadata(ref, text, duration_ms).model_copy(
                update={"component_timings_ms": timings}
            ),
        )


def iter_evidence(profile: CandidateProfile, contact_info: ContactInformation | None = None):  # type: ignore[no-untyped-def]
    for s in profile.sections:
        yield from s.evidence
    for sk in profile.skills:
        for o in sk.occurrences:
            yield o.evidence
    for group in (
        profile.employment,
        profile.education,
        profile.certifications,
        profile.projects,
        profile.languages,
    ):
        for r in group:
            yield from r.evidence
    for a in profile.achievements:
        yield a.evidence
    if contact_info is not None:
        yield from contact_info.evidence


def _invalid_evidence(
    text: str, profile: CandidateProfile, contact_info: ContactInformation
) -> int:
    return sum(1 for ev in iter_evidence(profile, contact_info) if not evidence_is_valid(text, ev))
