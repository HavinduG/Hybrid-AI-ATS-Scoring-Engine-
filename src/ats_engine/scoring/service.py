"""Both numerical scores for one request: parse once, extract once, score each side on its own.

    job description ─► job extraction  (first: a bad description costs no parse)
    upload ─► [worker] parse + probe ─► CV extraction ─┬─► compatibility report ─► score
                                                      └─► requirement matching ─► score
                                                               └─► semantic advisory (optional)

The semantic advisory reads the finished matching report and changes nothing in it, so it
cannot change a score. Nothing is stored between requests. There is no combined score.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final, TypeVar

from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.compatibility.probe import FileProbe
from ats_engine.core.config import Settings
from ats_engine.core.errors import (
    ConfigurationError,
    InvalidInputError,
    ResourceLimitExceededError,
    UnsupportedFileTypeError,
)
from ats_engine.core.logging import get_logger, request_id_var
from ats_engine.core.privacy import fingerprint
from ats_engine.domain.compatibility import (
    ATSCompatibilityReport,
    CompatibilityIssue,
    DocumentState,
)
from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.document import ParsedDocument, ParseStatus
from ats_engine.domain.eligibility import EvidenceEligibilityReport
from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult
from ats_engine.domain.scoring import ScoreResult, ScoreStatus, ScoreType
from ats_engine.domain.scoring_response import (
    ApiWarning,
    CalibrationNotice,
    CombinedScoringResponse,
    CompatibilityScoringResponse,
    ConfigurationVersions,
    DocumentCompleteness,
    JobMatchScoringResponse,
    ScoringProcessing,
)
from ats_engine.domain.semantic import SemanticAnalysis, SemanticStatus
from ats_engine.extraction.text import ExtractionTimeoutError
from ats_engine.scoring.aggregation import empty_score
from ats_engine.scoring.compatibility import CompatibilityScorer
from ats_engine.scoring.job_match import JobMatchScorer, conditional_requirements
from ats_engine.scoring.policy import ScoringPolicy, load_scoring_policy
from ats_engine.semantic.pipeline import HybridMatchingService

logger = get_logger(__name__)
T = TypeVar("T")

API_LIMITATIONS: Final = (
    "The scores are uncalibrated arithmetic of a versioned policy over rule-based findings. "
    "They are not probabilities, not measured accuracy and not a prediction of any hiring "
    "outcome.",
    "No commercial applicant tracking system was used to validate them, and no accuracy was "
    "measured by human review.",
    "The compatibility score judges the file; the job match score judges evidence in the CV "
    "against the stated requirements. They are independent and never combined.",
    "Certifications, qualifications and experience are self-reported and not verified.",
    "Not for automated hiring, rejection or ranking of candidates.",
)


def load_api_policy(settings: Settings) -> ScoringPolicy:
    """The policy of the scoring endpoints. Startup fails on anything it cannot serve."""
    version = settings.scoring_config_version
    policy = load_scoring_policy(settings.scoring_config_dir, version)
    compatibility, job = policy.compatibility.scoring, policy.job_match.scoring
    if compatibility is None or job is None:
        raise ConfigurationError(
            f"Scoring policy {version} has no rules for both scores; the API needs 2.2.0 or later."
        )
    if settings.compatibility_config_version not in compatibility.compatibility_versions:
        raise ConfigurationError(
            f"Scoring policy {version} does not cover compatibility configuration "
            f"{settings.compatibility_config_version}."
        )
    if settings.matching_config_version not in job.matching_versions:
        raise ConfigurationError(
            f"Scoring policy {version} does not cover matching configuration "
            f"{settings.matching_config_version}."
        )
    return policy


@dataclass
class _Run:
    """Counts and durations of one request."""

    start: float = field(default_factory=time.perf_counter)
    last: float = 0.0
    stages: dict[str, float] = field(default_factory=dict)
    parser_runs: int = 0
    cv_extractions: int = 0
    job_extractions: int = 0
    requirements: int | None = None

    def lap(self, stage: str) -> None:
        now = time.perf_counter()
        self.stages[stage] = round((now - (self.last or self.start)) * 1000, 3)
        self.last = now


@dataclass
class _Outcome:
    document: DocumentCompleteness
    compatibility: ScoreResult | None = None
    issues: list[CompatibilityIssue] = field(default_factory=list)
    job_match: ScoreResult | None = None
    semantic: SemanticAnalysis | None = None
    eligibility: EvidenceEligibilityReport | None = None


class ScoringService:
    """Request-scoped orchestration of the existing components. Holds no request data."""

    def __init__(
        self,
        settings: Settings,
        analyzer: CompatibilityAnalyzer,
        matching: HybridMatchingService,
        policy: ScoringPolicy,
        *,
        parse_slots: asyncio.Semaphore,
        extract_slots: asyncio.Semaphore,
    ) -> None:
        self.settings = settings
        self.analyzer = analyzer
        self.matching = matching
        self.extraction = analyzer.extraction
        self.policy = policy
        self.parse_slots = parse_slots
        self.extract_slots = extract_slots
        self.compatibility_scorer = CompatibilityScorer()
        self.job_scorer = JobMatchScorer()

    # ------------------------------------------------------------------ endpoints
    async def compatibility(
        self, filename: str | None, content: bytes, *, reference_date: date | None = None
    ) -> CompatibilityScoringResponse:
        run = _Run()
        outcome = await self._run(filename, content, None, run, reference_date, compatibility=True)
        return CompatibilityScoringResponse(
            **self._common(outcome, run, semantic=False),
            compatibility=_given(outcome.compatibility),
            compatibility_issues=outcome.issues,
        )

    async def job_match(
        self,
        filename: str | None,
        content: bytes,
        job: JobDescriptionInput,
        *,
        reference_date: date | None = None,
        semantic: bool = False,
        applicability: Mapping[str, bool] | None = None,
    ) -> JobMatchScoringResponse:
        run = _Run()
        outcome = await self._run(
            filename,
            content,
            job,
            run,
            reference_date,
            semantic=semantic,
            applicability=applicability,
        )
        return JobMatchScoringResponse(
            **self._common(outcome, run, semantic=semantic),
            job_match=_given(outcome.job_match),
            requirement_count=_given(run.requirements),
            semantic=outcome.semantic,
            evidence_eligibility=outcome.eligibility,
        )

    async def analyze(
        self,
        filename: str | None,
        content: bytes,
        job: JobDescriptionInput | None,
        *,
        reference_date: date | None = None,
        semantic: bool = False,
        applicability: Mapping[str, bool] | None = None,
    ) -> CombinedScoringResponse:
        run = _Run()
        outcome = await self._run(
            filename,
            content,
            job,
            run,
            reference_date,
            compatibility=True,
            semantic=semantic and job is not None,
            applicability=applicability,
        )
        return CombinedScoringResponse(
            **self._common(outcome, run, semantic=semantic and job is not None),
            compatibility=_given(outcome.compatibility),
            compatibility_issues=outcome.issues,
            job_match=outcome.job_match
            or self.job_scorer.score(None, None, self.policy),  # not_applicable: no value
            requirement_count=run.requirements,
            semantic=outcome.semantic,
            evidence_eligibility=outcome.eligibility,
        )

    # ------------------------------------------------------------------ one request
    async def _run(
        self,
        filename: str | None,
        content: bytes,
        job: JobDescriptionInput | None,
        run: _Run,
        reference_date: date | None,
        *,
        compatibility: bool = False,
        semantic: bool = False,
        applicability: Mapping[str, bool] | None = None,
    ) -> _Outcome:
        ref = reference_date or self.extraction.config.reference_date or date.today()
        needs = None
        if job is not None:
            async with self.extract_slots:
                needs = await asyncio.to_thread(self.extraction.extract_job, job, ref)
            run.job_extractions += 1
            run.lap("jd_extraction")
            self._check_job(needs, applicability)
            run.requirements = len(needs.profile.requirements)
        async with self.parse_slots:
            read = await asyncio.to_thread(self.analyzer.read_upload, filename, content)
        run.parser_runs += 1
        run.lap("parsing")
        if isinstance(read, ATSCompatibilityReport):
            if read.document_state is DocumentState.UNSUPPORTED:
                raise UnsupportedFileTypeError()
            outcome = self._unreadable(read, needs, compatibility=compatibility)
        else:
            document, found, stages, _ = read
            run.stages |= {f"parsing.{k}": round(v, 3) for k, v in stages.items()}
            async with self.extract_slots:
                outcome = await asyncio.to_thread(
                    self._score,
                    document,
                    found,
                    (job, needs),
                    ref,
                    run,
                    compatibility,
                    semantic,
                    applicability,
                )
        run.stages["total"] = round((time.perf_counter() - run.start) * 1000, 3)
        logger.info(
            "scoring completed",
            extra={
                "event": "scoring_completed",
                "document_fingerprint": fingerprint(content),
                "compatibility_status": outcome.compatibility.status.value
                if outcome.compatibility
                else None,
                "job_match_status": outcome.job_match.status.value if outcome.job_match else None,
                "duration_ms": run.stages["total"],
            },
        )
        return outcome

    def _check_job(
        self, needs: JobExtractionResult, applicability: Mapping[str, bool] | None
    ) -> None:
        limit = self.matching.matching.engine.config.limits.max_requirements
        if len(needs.profile.requirements) > limit:
            raise ResourceLimitExceededError(
                f"The job description has more than {limit} requirements."
            )
        known = {r.requirement_id for r in needs.profile.requirements}
        if not applicability:
            return
        help_ = "POST /api/v1/jobs/extract with the same text lists the ids that have a condition."
        if not applicability.keys() <= known:
            raise InvalidInputError(
                "The applicability names requirements that are not in the job description. " + help_
            )
        if needs.completeness is None:
            return  # extraction 1.0.0 reads no conditions
        # Ids count the requirements of one text: a map of another text would switch these off.
        if applicability.keys() - conditional_requirements(needs, self.policy.job_match):
            raise InvalidInputError(
                "The applicability names requirements that have no condition in this job "
                "description. " + help_
            )

    def _score(  # noqa: PLR0917 - runs in a worker thread
        self,
        document: ParsedDocument,
        found: FileProbe,
        job: tuple[JobDescriptionInput | None, JobExtractionResult | None],
        ref: date,
        run: _Run,
        compatibility: bool,
        semantic: bool,
        applicability: Mapping[str, bool] | None,
    ) -> _Outcome:
        source, needs = job
        insufficient = document.status is ParseStatus.INSUFFICIENT_EXTRACTION
        cv: CVExtractionResult | None = None
        if needs is not None or not insufficient:
            run.cv_extractions += 1
            try:
                cv = self.extraction.extract_cv(document, ref)
            except ExtractionTimeoutError:
                if needs is not None:
                    raise  # like the matching endpoint: no report without the CV
            run.lap("cv_extraction")
        outcome = _Outcome(document=_completeness(document, cv))
        if compatibility:
            report = self.analyzer.analyze_document(
                document, found, extraction=None if insufficient else cv
            )
            outcome.compatibility = self.compatibility_scorer.score(report, self.policy)
            outcome.issues = list(report.issues)
            run.lap("compatibility")
        if needs is not None and source is not None and cv is not None:
            matched = self.matching.matching.engine.match(
                cv,
                needs,
                ref,
                cv_text=document.normalized_text,
                job_text=source.text,
                document=document,
                probe=found,
            )
            if matched.evidence_eligibility is not None:  # no CV text in a scoring response
                outcome.eligibility = matched.evidence_eligibility.without_text()
            run.lap("matching")
            outcome.job_match = self.job_scorer.score(
                needs, matched, self.policy, applicability=applicability
            )
            run.lap("job_match_score")
            if semantic:
                outcome.semantic = self.matching.advise(document, cv, needs, matched)
                run.lap("semantic")
        return outcome

    def _unreadable(
        self,
        report: ATSCompatibilityReport,
        needs: JobExtractionResult | None,
        *,
        compatibility: bool,
    ) -> _Outcome:
        """A file that could not be read: each requested score says so, without a value."""
        outcome = _Outcome(
            document=DocumentCompleteness(
                readable=False,
                document_state=report.document_state,
                media_type=report.media_type,
                complete=False,
            )
        )
        if compatibility:
            outcome.compatibility = self.compatibility_scorer.score(report, self.policy)
            outcome.issues = list(report.issues)
        if needs is not None:
            outcome.job_match = empty_score(
                ScoreType.JOB_MATCH,
                ScoreStatus.UNAVAILABLE,
                "The CV could not be read.",
                self.policy,
            )
        return outcome

    # ------------------------------------------------------------------ response parts
    def _common(self, outcome: _Outcome, run: _Run, *, semantic: bool) -> dict[str, Any]:
        s, p = self.settings, self.policy
        warnings = []
        if semantic and (
            outcome.semantic is None or outcome.semantic.status is SemanticStatus.UNAVAILABLE
        ):
            warnings.append(
                ApiWarning(
                    code="API-001",
                    message="The semantic advisory was requested but not performed. The scores "
                    "never use it.",
                )
            )
        if outcome.document.readable and not outcome.document.complete:
            warnings.append(
                ApiWarning(
                    code="API-002",
                    message="Part of the file could not be read. What it may contain is unknown, "
                    "not absent.",
                )
            )
        return {
            "request_id": request_id_var.get(),
            "document": outcome.document,
            "configuration": ConfigurationVersions(
                scoring_policy=p.config_version,
                scoring_algorithm=p.algorithm_version,
                matching=s.matching_config_version,
                compatibility=s.compatibility_config_version,
                extraction=s.extraction_config_version,
                parsing=s.parsing_config_version,
                taxonomy=s.taxonomy_version,
                semantic=s.semantic_config_version,
            ),
            "calibration": CalibrationNotice(
                status=p.calibration.status,
                human_reviewed=p.calibration.human_reviewed,
                intended_use=p.calibration.intended_use,
                limitations=p.calibration.limitations,
            ),
            "processing": ScoringProcessing(
                parser_runs=run.parser_runs,
                cv_extractions=run.cv_extractions,
                job_extractions=run.job_extractions,
                semantic_requested=semantic,
                duration_ms=run.stages,
            ),
            "warnings": warnings,
            "limitations": list(API_LIMITATIONS),
        }


def _given(value: T | None) -> T:
    if value is None:
        raise RuntimeError("a requested part of the response is missing")
    return value


def _completeness(document: ParsedDocument, cv: CVExtractionResult | None) -> DocumentCompleteness:
    unread = sorted(set(document.ocr.pages_requiring_ocr) - set(document.ocr.pages_processed))
    return DocumentCompleteness(
        readable=True,
        document_state=DocumentState.VALID,
        media_type=document.source.media_type,
        page_count=document.page_count,
        unread_pages=unread,
        parse_status=document.status,
        extraction_status=cv.status if cv else None,
        complete=document.status is ParseStatus.SUCCESS
        and not unread
        and cv is not None
        and cv.is_complete,
    )
