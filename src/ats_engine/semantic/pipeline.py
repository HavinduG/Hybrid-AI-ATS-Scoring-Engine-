"""Deterministic matching plus optional semantic evidence retrieval. No HTTP in here.

The deterministic report is made first, by the unchanged engine. The semantic step then only
adds to it. When that step cannot run, the report says so and stays complete without it.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Sequence
from datetime import date
from typing import Final

from ats_engine.compatibility.probe import FileProbe
from ats_engine.core.config import Settings
from ats_engine.core.errors import ATSEngineError, DependencyUnavailableError
from ats_engine.core.logging import get_logger
from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.document import ParsedDocument
from ats_engine.domain.evidence import EvidenceOrigin, TextSpan
from ats_engine.domain.job import (
    JobDescriptionInput,
    JobExtractionResult,
    JobRequirement,
    RequirementCategory,
    RequirementPolarity,
    RequirementPriority,
)
from ats_engine.domain.matching import (
    CandidateJobMatchReport,
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.domain.semantic import (
    EvidenceState,
    ExperimentalDecision,
    HybridMatchReport,
    MatchingMode,
    ModelMetadata,
    ProcessingMetadata,
    RequirementEvidence,
    RetrievalMetadata,
    RetrievalSource,
    SemanticAnalysis,
    SemanticEvidenceCandidate,
    SemanticStatus,
    SemanticWarning,
)
from ats_engine.eligibility import mask_document, mask_text
from ats_engine.extraction.text import ExtractionText
from ats_engine.matching.service import MatchingService
from ats_engine.semantic.config import SemanticConfig, load_semantic_config
from ats_engine.semantic.evidence import evidence_units, merge, within_limits
from ats_engine.semantic.models import EmbeddingModel, get_model
from ats_engine.semantic.retrieval import OverTimeError, search

logger = get_logger(__name__)
S = MatchStatus
_UNSETTLED: Final = frozenset({S.NOT_EVIDENCED, S.INSUFFICIENT_INFORMATION})
_NAMED_CATEGORIES: Final = frozenset(
    {RequirementCategory.TECHNICAL_SKILL, RequirementCategory.DOMAIN_KNOWLEDGE}
)
# The rules have read a statement about the requirement, and it does not support it.
_CLOSED: Final = frozenset(
    {
        EvidenceState.DETERMINISTIC_CONTRADICTION,
        EvidenceState.INSUFFICIENT_INFORMATION,
        EvidenceState.UNCLASSIFIED,
    }
)
# No rule can check a level or the kind of practice in a passage that only a model found.
_QUALIFIED_RE: Final = re.compile(
    r"\b(?:advanced|expert|strong|good|solid|excellent|intermediate|proficien\w+|fluent|"
    r"professional|commercial|production|hands-on|practical|industry|enterprise|current|recent|"
    r"years?|months?)\b",
    re.I,
)


class _StoppedError(Exception):
    """The semantic step was not performed; the message says why."""


class _Clock:
    def __init__(self) -> None:
        self.stages: dict[str, float] = {}
        self.start = self._last = time.perf_counter()

    def lap(self, stage: str) -> None:
        now = time.perf_counter()
        self.stages[stage] = round((now - self._last) * 1000, 3)
        self._last = now


def _logged(analysis: SemanticAnalysis) -> SemanticAnalysis:
    logger.info(
        "semantic step finished",
        extra={
            "event": f"semantic_{analysis.status.value}",
            "duration_ms": analysis.processing.stage_ms["total"],
        },
    )
    return analysis


class HybridMatchingService:
    """Thread-safe. The model is loaded by the first request that needs it."""

    def __init__(
        self,
        settings: Settings,
        matching: MatchingService,
        config: SemanticConfig | None = None,
        model: EmbeddingModel | None = None,
    ) -> None:
        self.settings = settings
        self.matching = matching
        self.config = config or load_semantic_config(
            settings.semantic_config_dir, settings.semantic_config_version
        )
        self.model = model or get_model(self.config.model.name, settings.model_cache_dir)
        self._places = threading.BoundedSemaphore(self.config.limits.concurrent_requests)

    def analyze(
        self,
        cv_source: ParsedDocument | str,
        job: JobDescriptionInput,
        reference_date: date | None = None,
        mode: MatchingMode | None = None,
        probe: FileProbe | None = None,
    ) -> CandidateJobMatchReport:
        """For a parsed document or plain text. A ``HybridMatchReport`` in the semantic modes,
        and exactly the report of ``MatchingService`` in the deterministic mode.

        ``probe``: the file probe of the document, for the visibility of its text."""
        mode = mode or self.config.default_mode
        if mode is MatchingMode.DETERMINISTIC:
            if isinstance(cv_source, str):
                return self.matching.analyze_text(cv_source, job, reference_date)
            return self.matching.analyze(cv_source, job, reference_date, probe=probe)
        reason = self._switched_off(mode)
        if reason:
            self._refuse_if_configured(reason)
        extraction = self.matching.extraction
        ref = reference_date or extraction.config.reference_date or date.today()
        clock = _Clock()
        document = None if isinstance(cv_source, str) else cv_source
        if isinstance(cv_source, str):
            cv, cv_text = extraction.extract_cv_text(cv_source, ref), cv_source
        else:
            cv, cv_text = extraction.extract_cv(cv_source, ref), cv_source.normalized_text
        clock.lap("cv_extraction")
        needs = extraction.extract_job(job, ref)
        clock.lap("jd_extraction")
        report = self.matching.engine.match(
            cv, needs, ref, cv_text=cv_text, job_text=job.text, document=document, probe=probe
        )
        clock.lap("deterministic_matching")
        text = _visible_text(cv_source, report, extraction.config.limits.max_text_chars)
        analysis = self._semantic_step(mode, reason, text, cv, needs, report, clock)
        return HybridMatchReport(**dict(report), semantic=_logged(analysis))

    def advise(
        self,
        document: ParsedDocument,
        cv: CVExtractionResult,
        needs: JobExtractionResult,
        report: CandidateJobMatchReport,
    ) -> SemanticAnalysis:
        """The advisory step alone, for extractions and a report that exist already.

        Reads ``report`` and changes nothing in it. The other modes are not offered here."""
        mode = MatchingMode.SEMANTIC_ADVISORY
        reason = self._switched_off(mode)
        if reason:
            self._refuse_if_configured(reason)
        text = _visible_text(document, report)
        return _logged(self._semantic_step(mode, reason, text, cv, needs, report, _Clock()))

    # ------------------------------------------------------------------ availability
    def _switched_off(self, mode: MatchingMode) -> str | None:
        if not self.settings.semantic_matching_enabled:
            return "Semantic matching is disabled on this server."
        if mode is MatchingMode.VALIDATED_HYBRID and not self.settings.semantic_hybrid_enabled:
            return "The experimental hybrid mode is disabled on this server."
        return None

    def _refuse_if_configured(self, reason: str) -> None:
        if self.config.on_unavailable == "error":
            raise DependencyUnavailableError(reason)

    def _semantic_step(
        self,
        mode: MatchingMode,
        reason: str | None,
        text: ExtractionText,
        cv: CVExtractionResult,
        needs: JobExtractionResult,
        report: CandidateJobMatchReport,
        clock: _Clock,
    ) -> SemanticAnalysis:
        cold = not self.model.loaded
        done: SemanticAnalysis | None = None
        if reason is None:
            try:
                done = self._retrieve(mode, text, cv, needs, report, clock)
            except _StoppedError as exc:
                reason = str(exc)
            except ATSEngineError as exc:
                reason = exc.message
            except Exception as exc:  # the finished report must not be lost with the extra step
                # The type only: a message could quote the CV.
                logger.error(
                    "semantic step failed",
                    extra={"event": "semantic_failed", "error_type": type(exc).__name__},
                )
                reason = "Semantic evidence retrieval failed."
            if reason:
                self._refuse_if_configured(reason)
        total = round((time.perf_counter() - clock.start) * 1000, 3)
        processing = ProcessingMetadata(
            model_loaded_by_this_request=cold and self.model.loaded,
            stage_ms={**clock.stages, "total": total},
        )
        if done is not None:
            return done.model_copy(update={"processing": processing})
        return SemanticAnalysis(
            mode=mode,
            status=SemanticStatus.UNAVAILABLE,
            reason=reason,
            retrieval=self._retrieval_metadata(),
            processing=processing,
            warnings=[
                SemanticWarning(
                    code="SEM-001",
                    message="Semantic evidence retrieval was not performed. The deterministic "
                    "report is complete without it.",
                )
            ],
        )

    def _retrieval_metadata(self, units: int = 0, encoded: int = 0) -> RetrievalMetadata:
        return RetrievalMetadata(
            config_version=self.config.config_version,
            top_k=self.config.retrieval.top_k,
            lexical=self.config.retrieval.lexical,
            evidence_units=units,
            texts_encoded=encoded,
        )

    # ------------------------------------------------------------------ retrieval
    def _retrieve(
        self,
        mode: MatchingMode,
        text: ExtractionText,
        cv: CVExtractionResult,
        needs: JobExtractionResult,
        report: CandidateJobMatchReport,
        clock: _Clock,
    ) -> SemanticAnalysis:
        limits, model = self.config.limits, self.config.model
        lock = self.model.lock
        reqs = needs.profile.requirements
        if not self._places.acquire(timeout=limits.wait_seconds):
            raise _StoppedError("Too many semantic requests are running.")
        try:
            self.model.prepare(limits.wait_seconds, model.cpu_threads)
            clock.lap("model_load")
            deadline = time.perf_counter() + limits.timeout_seconds
            room = model.max_tokens - lock["tokenizer"]["special_tokens_added"]
            every = evidence_units(
                text, cv, self.model.offsets, room, self.config.segmentation.overlap_tokens
            )
            skipped = self._not_searched(reqs, room)
            queries = {
                r.requirement_id: r.clause_text for r in reqs if r.requirement_id not in skipped
            }
            chars = limits.max_encoded_chars - sum(map(len, set(queries.values())))
            units = within_limits(every, limits.max_evidence_units, chars)
            clock.lap("segmentation")
            found = search(
                list(queries.values()), units, self.model, self.config, deadline, clock.lap
            )
        except OverTimeError:
            raise _StoppedError(
                f"The time limit of {limits.timeout_seconds:g} s was reached."
            ) from None
        finally:
            self._places.release()
        place = {rid: n for n, rid in enumerate(queries)}
        rows = []
        for req, match in zip(reqs, report.requirement_matches, strict=True):
            n = place.get(req.requirement_id)
            candidates = merge(
                match,
                units,
                found.same,
                found.semantic[n] if n is not None else {},
                found.lexical[n] if n is not None else {},
                found.similarity[n] if n is not None else None,
            )
            rows.append(_row(req, match, candidates, skipped.get(req.requirement_id)))
        clock.lap("merge")
        groups = []
        if mode is MatchingMode.VALIDATED_HYBRID:
            rows = [
                row.model_copy(update={"experimental": self._validate(req, match, row, cv, text)})
                for row, req, match in zip(rows, reqs, report.requirement_matches, strict=True)
            ]
            engine = self.matching.engine
            groups = engine.groups.evaluate(
                needs.profile.groups,
                {r.requirement_id: r.experimental.status for r in rows if r.experimental},
                {r.requirement_id: engine._identity(r) for r in reqs},
            )
            clock.lap("validation")
        warnings = self._limit_warnings(len(every) - len(units), skipped, cv)
        limited = any(w.code in {"SEM-002", "SEM-003"} for w in warnings)
        return SemanticAnalysis(
            mode=mode,
            status=SemanticStatus.PARTIAL if limited else SemanticStatus.COMPLETED,
            model=ModelMetadata(
                model_id=lock["model_id"],
                revision=lock["revision"],
                embedding_dimension=lock["embedding_dimension"],
                max_tokens=model.max_tokens,
                device=model.device,
                cpu_threads=model.cpu_threads,
            ),
            retrieval=self._retrieval_metadata(len(units), found.texts_encoded),
            processing=ProcessingMetadata(),
            requirements=rows,
            experimental_groups=groups,
            warnings=warnings,
        )

    def _not_searched(self, reqs: Sequence[JobRequirement], room: int) -> dict[str, str]:
        """Requirement ids without a search, with the reason."""
        out = {}
        limit = self.config.limits.max_requirements
        for n, r in enumerate(reqs):
            if (
                r.priority is RequirementPriority.NOT_REQUIRED
                or r.polarity is RequirementPolarity.NEGATED
            ):
                out[r.requirement_id] = "the job does not ask for it"
            elif n >= limit:
                out[r.requirement_id] = f"over the limit of {limit} requirements"
            elif len(self.model.offsets(r.clause_text)) > room:
                out[r.requirement_id] = f"longer than {room} tokens"
        return out

    @staticmethod
    def _limit_warnings(
        left_out: int, skipped: dict[str, str], cv: CVExtractionResult
    ) -> list[SemanticWarning]:
        out = []
        if left_out:
            out.append(
                SemanticWarning(
                    code="SEM-002",
                    message=f"{left_out} CV passage(s) at the end were not searched: size limit.",
                )
            )
        over = [k for k, why in skipped.items() if why.startswith(("over", "longer"))]
        if over:
            out.append(
                SemanticWarning(
                    code="SEM-003",
                    message="Some requirements were not searched: size limit.",
                    related_ids=over,
                )
            )
        if not cv.is_complete:
            out.append(
                SemanticWarning(
                    code="SEM-004",
                    message="The CV was not read completely, so passages may be missing.",
                )
            )
        return out

    # ------------------------------------------------------------------ experimental mode
    def _validate(
        self,
        req: JobRequirement,
        match: RequirementMatch,
        row: RequirementEvidence,
        cv: CVExtractionResult,
        text: ExtractionText,
    ) -> ExperimentalDecision:
        """Confirm only what the unchanged confirmation guard accepts. Similarity plays no part."""
        skill = self.matching.extraction.taxonomy.get(req.canonical_skill_id or "")
        why = None
        if match.status not in _UNSETTLED:
            why = "The rules have decided this requirement."
        elif req.category not in _NAMED_CATEGORIES or not req.canonical_name:
            why = "No rule can check that a passage is about this requirement."
        elif skill is None or skill.ambiguous:
            # Extraction has already declined to read the word as this skill.
            why = "The name is also an ordinary word, so a passage does not identify the skill."
        elif _QUALIFIED_RE.search(req.clause_text) or req.condition:
            why = "The level, duration, practice or condition asked for cannot be checked."
        elif not cv.is_complete:
            why = "The CV was not read completely."
        elif any(c.state in _CLOSED for c in row.candidates):
            why = "The rules have read a statement about it that does not support it."
        elif proof := self._accepted(req, match, row, text.text):
            return ExperimentalDecision(
                status=S.CONFIRMED,
                changed=True,
                explanation="A retrieved passage states it, and the confirmation guard has no "
                "objection.",
                rule_ids=["SEM-HY-001"],
                evidence_ids=[proof],
            )
        return ExperimentalDecision(
            status=match.status,
            changed=False,
            explanation=why
            or "No retrieved passage passes the confirmation checks; candidates are advisory.",
        )

    def _accepted(
        self, req: JobRequirement, match: RequirementMatch, row: RequirementEvidence, text: str
    ) -> str | None:
        """Id of the first retrieved passage that names the requirement and passes the guard."""
        name = re.compile(rf"(?<![\w+#.]){re.escape(req.canonical_name or '')}(?![\w+#])", re.I)
        for c in row.candidates:
            if RetrievalSource.SEMANTIC not in c.sources or c.cautions or c.span is None:
                continue
            for m in name.finditer(c.snippet):
                start, end = c.span.start + m.start(), c.span.start + m.end()
                proof = MatchEvidence(
                    origin=EvidenceOrigin.CV,
                    snippet=text[start:end],
                    span=TextSpan(start=start, end=end),
                )
                proposal = match.model_copy(
                    update={
                        "status": S.CONFIRMED,
                        "method": MatchMethod.SEMANTIC,
                        "cv_evidence": [proof],
                    }
                )
                guard = self.matching.engine.guard
                if guard.apply(proposal, req, text).status is S.CONFIRMED:
                    return c.evidence_id
        return None


def _row(
    req: JobRequirement,
    match: RequirementMatch,
    candidates: list[SemanticEvidenceCandidate],
    skipped: str | None,
) -> RequirementEvidence:
    against = [
        c.evidence_id for c in candidates if c.state is EvidenceState.DETERMINISTIC_CONTRADICTION
    ]
    more = sum(RetrievalSource.DETERMINISTIC not in c.sources for c in candidates)
    return RequirementEvidence(
        requirement_id=req.requirement_id,
        requirement_text=req.clause_text,
        priority=req.priority.value,
        deterministic_status=match.status,
        deterministic_rule_ids=match.rule_ids,
        candidates=candidates,
        contradictory_evidence_ids=against,
        uncertainty=match.uncertainty,
        retrieval_skipped=skipped,
        explanation=f"The status comes from the rules alone. {more} further passage(s) were "
        "retrieved for reading" + (", and the CV contains a denial." if against else "."),
    )


def _visible_text(
    source: ParsedDocument | str, report: CandidateJobMatchReport, limit: int | None = None
) -> ExtractionText:
    """The text the advisory may search: without text that may not count as evidence."""
    regions = report.evidence_eligibility.regions if report.evidence_eligibility else []
    if isinstance(source, str):
        return ExtractionText.from_plain_text(mask_text(source[:limit], regions))
    return ExtractionText.from_document(mask_document(source, regions))
