"""Document compatibility analysis: one parse, one probe, then the rules.

    validate_upload ─► [worker process] parse + probe ─► CV extraction ─► rules ─► report

No job description, no machine-learning model, no network, no score.
"""

from __future__ import annotations

import time
from collections import Counter
from contextlib import suppress
from pathlib import Path
from typing import Final, Literal

from ats_engine.compatibility.config import (
    CompatibilityConfig,
    Format,
    Need,
    RulePolicy,
    load_compatibility_config,
)
from ats_engine.compatibility.context import NO_TEXT, Context, Finding, text_layer_pages, unknown
from ats_engine.compatibility.probe import FileProbe, parse_and_probe, probe
from ats_engine.compatibility.registry import RULES, Rule
from ats_engine.compatibility.unsupported import unsupported
from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.core.errors import (
    ATSEngineError,
    ConfigurationError,
    ErrorCode,
    FileTooLargeError,
    InvalidInputError,
    PasswordProtectedError,
)
from ats_engine.core.logging import get_logger
from ats_engine.domain.common import MediaType
from ats_engine.domain.compatibility import (
    ELIGIBILITY,
    PROBLEMS,
    AnalysisCoverage,
    AnalysisStatus,
    ATSCompatibilityReport,
    CompatibilityCategory,
    CompatibilityCategoryReport,
    CompatibilityIssue,
    CompatibilityMetadata,
    CompatibilityRecommendation,
    CompatibilityRuleResult,
    CompatibilitySeverity,
    DocumentCharacteristics,
    DocumentState,
    FindingKind,
    InformationState,
    PageKind,
    Requirement,
    RuleOutcome,
    ScoringEligibility,
    TableCharacteristics,
    UnsupportedCheck,
)
from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.document import (
    DocumentSource,
    PageContentClass,
    ParsedDocument,
    ParseStatus,
)
from ats_engine.extraction.service import ExtractionService
from ats_engine.extraction.text import ExtractionTimeoutError
from ats_engine.parsing.config import ParsingConfig
from ats_engine.parsing.isolation import run_isolated
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.security.file_validation import OLE_MAGIC, validate_upload
from ats_engine.security.temp_files import secure_temp_file

ANALYZER_VERSION: Final = "1.1.0"
logger = get_logger(__name__)

_SEVERITIES: Final = list(CompatibilitySeverity)  # ascending
_UNSUPPORTED: Final = {ErrorCode.UNSUPPORTED_FILE_TYPE}
_INVALID: Final = {
    ErrorCode.EMPTY_DOCUMENT,
    ErrorCode.FILE_CONTENT_MISMATCH,
    ErrorCode.MALFORMED_DOCUMENT,
    ErrorCode.PARSING_FAILED,
    ErrorCode.PASSWORD_PROTECTED,
}
_LIMITS: Final = {
    ErrorCode.RESOURCE_LIMIT_EXCEEDED,
    ErrorCode.PAGE_LIMIT_EXCEEDED,
    ErrorCode.PARSING_TIMEOUT,
}
# A password-protected DOCX is an OLE file with this stream inside.
_ENCRYPTED_PACKAGE: Final = "EncryptedPackage".encode("utf-16-le")
_OPENING: Final = ("FILE-001", "FILE-002", "FILE-003", "FILE-004")  # work without a document
_STAGES: Final = {
    CompatibilityCategory.TEXT: "rules_text",
    CompatibilityCategory.TYPOGRAPHY: "rules_text",
    CompatibilityCategory.LAYOUT: "rules_layout",
    CompatibilityCategory.READING_ORDER: "rules_layout",
    CompatibilityCategory.TABLES: "rules_layout",
    CompatibilityCategory.STRUCTURE: "rules_structure",
    CompatibilityCategory.CONTACT: "rules_structure",
    CompatibilityCategory.DATES: "rules_structure",
}


# Cause -> issues that it can produce by itself, for example headings that nobody recognises
# because their letters are read one by one. Only used for issues on the same pages.
_CONSEQUENCES: Final = {
    "scanned_pages": {"section_headings", "contact_details", "detached_dates", "text_as_outlines"},
    "text_as_outlines": {"section_headings", "contact_details", "detached_dates"},
    "column_order": {"stored_order", "section_headings", "detached_dates", "date_order"},
    "duplicate_text": {
        "overlapping_text", "stored_order", "column_order", "section_headings", "contact_details",
        "detached_dates", "date_format", "broken_words", "missing_spaces", "letter_spacing",
        "repeated_content",
    },
    "overlapping_text": {"stored_order", "column_order", "broken_words", "section_headings"},
    "letter_spacing": {"section_headings", "contact_details", "broken_words"},
    "missing_spaces": {"section_headings", "contact_details"},
    "broken_words": {"section_headings", "contact_details", "date_format"},
    "wrong_encoding": {"section_headings", "unmapped_text", "date_format"},
    "unmapped_text": {"section_headings", "contact_details"},
    "text_boxes": {"section_headings"},
}  # fmt: skip
_KINDS: Final = (  # strongest first
    FindingKind.DEMONSTRATED_FAILURE,
    FindingKind.COMPATIBILITY_WARNING,
    FindingKind.PORTABILITY_RISK,
    FindingKind.PRACTICAL_ADVICE,
    FindingKind.DESCRIPTIVE,
)


def _worst(severities: list[CompatibilitySeverity]) -> CompatibilitySeverity:
    return max(severities, key=_SEVERITIES.index)


class CompatibilityAnalyzer:
    def __init__(
        self,
        settings: Settings,
        extraction: ExtractionService,
        parsing_config: ParsingConfig | None = None,
    ) -> None:
        self.settings = settings
        self.extraction = extraction
        self.parser = DocumentParsingService(settings, parsing_config)
        self.config = load_compatibility_config(
            settings.compatibility_config_dir, settings.compatibility_config_version
        )

    def config_for(self, version: str | None) -> CompatibilityConfig:
        """A configuration that a request asks for. Only released versions exist."""
        if version is None or version == self.config.config_version:
            return self.config
        try:
            return load_compatibility_config(self.settings.compatibility_config_dir, version)
        except ConfigurationError as exc:
            raise InvalidInputError("This compatibility configuration is not available.") from exc

    # ------------------------------------------------------------------ entry points
    def analyze_upload(
        self, filename: str | None, content: bytes, config: CompatibilityConfig | None = None
    ) -> ATSCompatibilityReport:
        """A report for every upload. A file that cannot be read gets no compatibility claim."""
        read = self.read_upload(filename, content, config)
        if isinstance(read, ATSCompatibilityReport):
            return read
        document, found, stages, start = read
        return self.analyze_document(document, found, config, stages, start)

    def read_upload(
        self, filename: str | None, content: bytes, config: CompatibilityConfig | None = None
    ) -> tuple[ParsedDocument, FileProbe, dict[str, float], float] | ATSCompatibilityReport:
        """Parse and probe once. A file that cannot be read gives its final report instead."""
        config = config or self.config
        start = time.perf_counter()
        source: DocumentSource | None = None
        try:
            source = validate_upload(filename, content, self.settings)
            suffix = ".pdf" if source.media_type is MediaType.PDF else ".docx"
            directory = self.settings.temp_dir
            with secure_temp_file(content, suffix=suffix, directory=directory) as path:
                document, found, probe_ms = self._read(path, source, config)
        except FileTooLargeError:
            raise  # an upload limit, not a property of the document
        except ATSEngineError as exc:
            error: ATSEngineError = exc
            if content.startswith(OLE_MAGIC) and _ENCRYPTED_PACKAGE in content:
                error = PasswordProtectedError()
            if error.code not in _UNSUPPORTED | _INVALID | _LIMITS:
                raise
            return _report(Context(config, source, error=error), len(content), {}, start)
        parsing_ms = (time.perf_counter() - start) * 1000 - probe_ms
        return document, found, {"parsing": parsing_ms, "probe": probe_ms}, start

    def analyze_document(
        self,
        document: ParsedDocument,
        found: FileProbe,
        config: CompatibilityConfig | None = None,
        stages: dict[str, float] | None = None,
        started: float | None = None,
        *,
        extraction: CVExtractionResult | Literal["extract"] | None = "extract",
    ) -> ATSCompatibilityReport:
        """For a document that was parsed already. Without a probe some rules stay open.

        ``extraction``: the result of :meth:`extract` when the caller has it already."""
        start = time.perf_counter()
        if extraction == "extract":
            extraction = self.extract(document)
        stages = {**(stages or {}), "extraction": (time.perf_counter() - start) * 1000}
        ctx = Context(config or self.config, document.source, document, extraction, found)
        return _report(ctx, document.source.size_bytes, stages, started or start)

    def extract(self, document: ParsedDocument) -> CVExtractionResult | None:
        """The CV extraction the rules use. None if the document has too little text."""
        if document.status is ParseStatus.INSUFFICIENT_EXTRACTION:
            return None  # without sections and entries, only the rules that need them stay open
        with suppress(ExtractionTimeoutError):
            return self.extraction.extract_cv(document)
        return None

    def _read(
        self, path: Path, source: DocumentSource, config: CompatibilityConfig
    ) -> tuple[ParsedDocument, FileProbe, float]:
        t = config.thresholds
        limits = (t.low_contrast_ratio, t.tiny_font_size, t.overlap_min_share)
        if self.settings.parser_isolation is ParserIsolation.IN_PROCESS:
            document = self.parser.parse(path, source)
            start = time.perf_counter()
            found = probe(path, source.media_type, *limits)
            return document, found, (time.perf_counter() - start) * 1000
        answer = run_isolated(
            parse_and_probe,
            (str(path), source.model_dump_json(), self.settings.model_dump_json(), *limits),
            timeout=self.settings.parse_timeout_seconds,
            memory_limit_mb=self.settings.parser_memory_limit_mb,
        )
        return (
            ParsedDocument.model_validate_json(answer[0]),
            FileProbe.model_validate_json(answer[1]),
            answer[2],
        )


# ---------------------------------------------------------------------- rules
def _finding(rule: Rule, policy: RulePolicy, ctx: Context) -> Finding:
    not_evaluated = RuleOutcome.NOT_EVALUATED
    if ctx.error is not None and rule.rule_id not in _OPENING:
        return Finding(not_evaluated, "The file could not be read.")
    media = ctx.source.media_type if ctx.source else None
    if media is not None and Format(media.name.lower()) not in policy.formats:
        if rule.category in (CompatibilityCategory.LAYOUT, CompatibilityCategory.HIDDEN_TEXT):
            return Finding(
                not_evaluated,
                "A DOCX file has no page positions until it is rendered.",
                requires=(Requirement.RENDERING,),
            )
        return Finding(RuleOutcome.NOT_APPLICABLE, f"Not for {media.name} files.")
    if Need.PROBE in policy.needs and not ctx.probe.available:
        return Finding(not_evaluated, "The file properties could not be examined.")
    if {Need.TEXT, Need.EXTRACTION} & set(policy.needs) and not ctx.has_text:
        return unknown("There is no readable text to judge.", blocked_by=ctx.text_cause or NO_TEXT)
    if Need.EXTRACTION in policy.needs and ctx.extraction is None:
        return Finding(not_evaluated, "Reading the sections and entries took too long.")
    try:
        return rule.evaluate(ctx)
    except Exception as exc:  # one odd document must not cost the whole report
        logger.error(
            "compatibility rule failed",
            extra={
                "event": "rule_failed",
                "component": rule.rule_id,
                "error_type": type(exc).__name__,
            },
        )
        return Finding(not_evaluated, "The check stopped with an internal error.")


def _kind(rule: Rule, policy: RulePolicy, outcome: RuleOutcome) -> FindingKind:
    if outcome is RuleOutcome.FAIL:
        return policy.kind.fail
    if outcome is RuleOutcome.WARNING:
        return policy.kind.warning
    if outcome is RuleOutcome.PASS:
        return FindingKind.NO_PROBLEM_SEEN if rule.problems else FindingKind.DESCRIPTIVE
    return FindingKind(outcome.value)


def _result(
    rule: Rule, policy: RulePolicy, finding: Finding, limit: int, still_open: list[str]
) -> CompatibilityRuleResult:
    problem = finding.outcome in PROBLEMS
    severity = getattr(policy.severity, finding.outcome.value) if problem else None
    return CompatibilityRuleResult(
        rule_id=rule.rule_id,
        rule_version=rule.version,
        name=rule.name,
        category=rule.category,
        outcome=finding.outcome,
        severity=severity or CompatibilitySeverity.INFORMATIONAL,
        message=finding.message,
        basis=finding.basis,
        evidence=finding.evidence[:limit],
        evidence_total=len(finding.evidence),
        root_cause_id=(finding.root_cause or rule.root_cause) if problem else None,
        blocked_by=finding.blocked_by,
        requires=list(finding.requires),
        limitations=rule.limitations,
        kind=_kind(rule, policy, finding.outcome),
        open_checks=still_open if finding.outcome is RuleOutcome.PASS else [],
    )


# ---------------------------------------------------------------------- report
def _report(
    ctx: Context, size: int, stages: dict[str, float], started: float
) -> ATSCompatibilityReport:
    config = ctx.config
    results: list[CompatibilityRuleResult] = []
    pages: dict[str, set[int]] = {}  # rule -> pages of all its evidence
    beyond = unsupported(ctx)
    end = time.perf_counter() + config.limits.timeout_seconds
    for rule in RULES.values():
        policy = config.rules[rule.rule_id]
        if not policy.enabled:
            continue
        start = time.perf_counter()
        if start < end:
            finding = _finding(rule, policy, ctx)
        else:
            finding = Finding(RuleOutcome.NOT_EVALUATED, "The time limit was reached.")
        pages[rule.rule_id] = {e.page_number for e in finding.evidence if e.page_number}
        still_open = [
            c.check_id
            for c in beyond
            if rule.rule_id in c.limits_rules and c.outcome is not RuleOutcome.NOT_APPLICABLE
        ]
        limit = config.limits.max_evidence_per_rule
        result = _result(rule, policy, finding, limit, still_open)
        if rule.rule_id == "TEXT-001":
            ctx.text_cause = result.root_cause_id
        ctx.outcomes[rule.rule_id] = finding.outcome
        results.append(result)
        stage = _STAGES.get(rule.category, "rules_other")
        stages[stage] = stages.get(stage, 0.0) + (time.perf_counter() - start) * 1000
    issues = _issues(results, pages, readable=ctx.document_or_none is not None)
    document = ctx.document_or_none
    characteristics = _characteristics(ctx) if document else None
    stages["total"] = (time.perf_counter() - started) * 1000
    return ATSCompatibilityReport(
        document_id=ctx.source.document_id if ctx.source else None,
        media_type=ctx.source.media_type if ctx.source else None,
        size_bytes=size,
        document_state=_state(ctx),
        analysis_status=_status(ctx),
        characteristics=characteristics,
        rules=results,
        categories=_categories(results),
        issues=issues,
        recommendations=_recommendations(issues, results, config),
        coverage=_coverage(results, config, beyond),
        uncertainty=_uncertainty(ctx, results),
        metadata=CompatibilityMetadata(
            analyzer_version=ANALYZER_VERSION,
            config_version=config.config_version,
            config_calibrated=config.calibrated,
            parser=document.processing.parser if document else None,
            parser_version=document.processing.parser_version if document else None,
            parsing_config_version=document.processing.parsing_config_version if document else None,
            duration_ms={k: round(v, 2) for k, v in stages.items()},
        ),
    )


def _causes(
    groups: dict[str, list[CompatibilityRuleResult]], pages: dict[str, set[int]]
) -> dict[str, list[str]]:
    """For every issue, the other issues that can have produced it.

    Both have to touch the same page. Without a page (DOCX, document-wide counts) they may.
    """
    where = {cause: set().union(*(pages[m.rule_id] for m in ms)) for cause, ms in groups.items()}
    return {
        cause: [
            other
            for other in groups
            if cause in _CONSEQUENCES.get(other, ())
            and not (where[cause] and where[other] and where[cause].isdisjoint(where[other]))
        ]
        for cause in groups
    }


def _issues(
    results: list[CompatibilityRuleResult], pages: dict[str, set[int]], *, readable: bool
) -> list[CompatibilityIssue]:
    """One issue per root cause. ``readable=False``: there is no assessment, so nothing counts."""
    groups: dict[str, list[CompatibilityRuleResult]] = {}
    for r in results:
        if r.root_cause_id:
            groups.setdefault(r.root_cause_id, []).append(r)
    issues = []
    parents = _causes(groups, pages)
    for cause, members in groups.items():
        severity = _worst([m.severity for m in members])
        failed = any(m.outcome is RuleOutcome.FAIL for m in members)
        kind = min((m.kind for m in members), key=_KINDS.index)
        eligibility = ELIGIBILITY.get(kind, ScoringEligibility.EXCLUDED)
        if not readable:
            eligibility = ScoringEligibility.EXCLUDED
        elif parents[cause] and eligibility is ScoringEligibility.ELIGIBLE:
            eligibility = ScoringEligibility.NEEDS_POLICY
        issues.append(
            CompatibilityIssue(
                root_cause_id=cause,
                primary_rule_id=next(m.rule_id for m in members if m.severity is severity),
                rule_ids=[m.rule_id for m in members],
                outcome=RuleOutcome.FAIL if failed else RuleOutcome.WARNING,
                severity=severity,
                categories=list(dict.fromkeys(m.category for m in members)),
                blocked_rule_ids=[r.rule_id for r in results if r.blocked_by == cause],
                kind=kind,
                possible_consequence_of=parents[cause],
                scoring_eligibility=eligibility,
            )
        )
    return sorted(issues, key=lambda i: -_SEVERITIES.index(i.severity))


def _recommendations(
    issues: list[CompatibilityIssue],
    results: list[CompatibilityRuleResult],
    config: CompatibilityConfig,
) -> list[CompatibilityRecommendation]:
    """One per issue, from its most severe rule."""
    by_id = {r.rule_id: r for r in results}
    out = []
    for issue in issues:
        text = config.rules[issue.primary_rule_id].recommendation
        if text is not None:
            out.append(
                CompatibilityRecommendation(
                    root_cause_id=issue.root_cause_id,
                    rule_ids=issue.rule_ids,
                    severity=issue.severity,
                    finding=by_id[issue.primary_rule_id].message,
                    impact=text.impact,
                    action=text.action,
                )
            )
    return out


def _categories(results: list[CompatibilityRuleResult]) -> list[CompatibilityCategoryReport]:
    out = []
    for category in CompatibilityCategory:
        members = [r for r in results if r.category is category]
        problems = [r.severity for r in members if r.outcome in PROBLEMS]
        if members:
            out.append(
                CompatibilityCategoryReport(
                    category=category,
                    outcomes=dict(Counter(r.outcome for r in members)),
                    highest_severity=_worst(problems) if problems else None,
                )
            )
    return out


def _coverage(
    results: list[CompatibilityRuleResult],
    config: CompatibilityConfig,
    beyond: list[UnsupportedCheck],
) -> AnalysisCoverage:
    outcomes = Counter(r.outcome for r in results)
    return AnalysisCoverage(
        rules_total=len(results),
        performed=sum(outcomes[o] for o in (*PROBLEMS, RuleOutcome.PASS)),
        outcomes={o: outcomes[o] for o in RuleOutcome},
        requires={q: [r.rule_id for r in results if q in r.requires] for q in Requirement},
        disabled_rules=[k for k, p in config.rules.items() if not p.enabled],
        unsupported_checks=config.unsupported_checks,
        unsupported=beyond,
    )


def _state(ctx: Context) -> DocumentState:
    if ctx.error is None:
        return DocumentState.VALID
    if ctx.error.code in _UNSUPPORTED:
        return DocumentState.UNSUPPORTED
    return DocumentState.INVALID if ctx.error.code in _INVALID else DocumentState.NOT_PROCESSED


def _status(ctx: Context) -> AnalysisStatus:
    if ctx.document_or_none is None:
        return AnalysisStatus.UNAVAILABLE
    read = ctx.document.status is ParseStatus.SUCCESS and not ctx.blocked
    complete = read and ctx.extraction is not None
    return AnalysisStatus.COMPLETE if complete else AnalysisStatus.INCOMPLETE


def _uncertainty(ctx: Context, results: list[CompatibilityRuleResult]) -> list[str]:
    if ctx.error is not None:
        return ["The content was not read. Nothing is known about its compatibility."]
    out = [f"{r.rule_id}: {r.message}" for r in results if r.outcome is RuleOutcome.UNKNOWN]
    if missing := sorted({*ctx.unread_pages, *ctx.outline_pages, *ctx.drawing_pages}):
        out.insert(0, f"Page(s) {missing} were not read. Their content is not known.")
    return out


def _characteristics(ctx: Context) -> DocumentCharacteristics:
    doc = ctx.document
    words = len(doc.normalized_text.split())
    sections = list(dict.fromkeys(s.section_type.value for s in ctx.sections if s.heading))
    tables = []
    for t in doc.tables:
        ids = {i for c in t.cells for i in c.block_ids}
        found = (ctx.section_at(b.norm_start) for b in doc.blocks if b.block_id in ids)
        tables.append(
            TableCharacteristics(
                table_id=t.table_id,
                rows=t.row_count,
                columns=t.column_count,
                nested=t.nesting_level > 0,
                sections=sorted({s.section_type.value for s in found if s}),
            )
        )
    return DocumentCharacteristics(
        page_count=doc.page_count,
        word_count=words,
        words_per_page=round(words / doc.page_count, 1) if doc.page_count else None,
        section_count=sum(1 for s in ctx.sections if s.heading),
        text_block_count=len(doc.blocks),
        column_count=doc.layout.max_column_count,
        image_count=len(doc.images),
        empty_pages=[
            p.page_number for p in doc.pages if p.classification is PageContentClass.EMPTY
        ],
        page_kinds=_page_kinds(ctx),
        tables=tables,
        sections=sections,
        information=_information(ctx),
        likely_english=ctx.likely_english if ctx.has_text else None,
    )


def _page_kinds(ctx: Context) -> dict[int, PageKind]:
    layered = text_layer_pages(ctx)
    plain = {
        PageContentClass.TEXT: PageKind.TEXT,
        PageContentClass.MIXED: PageKind.TEXT_AND_PICTURE,
        PageContentClass.SCANNED: PageKind.SCAN,
        PageContentClass.INSUFFICIENT_TEXT: PageKind.LITTLE_TEXT,
        PageContentClass.EMPTY: PageKind.EMPTY,
    }
    out = {}
    for p in ctx.document.pages:
        n = p.page_number
        kind = plain[p.classification]
        if n in layered:
            kind = PageKind.SCAN_WITH_TEXT_LAYER
        elif n in ctx.picture_pages:
            kind = PageKind.PICTURE
        elif n in ctx.outline_pages:
            kind = PageKind.OUTLINED_TEXT
        elif n in ctx.drawing_pages or (kind is PageKind.EMPTY and ctx.probe.path_counts.get(n, 0)):
            kind = PageKind.DRAWING
        out[n] = kind
    return out


def _information(ctx: Context) -> dict[str, InformationState]:
    """Which kinds of information software can find. Never which of them a CV should have."""
    profile = ctx.extraction.profile if ctx.extraction else None
    contact = ctx.extraction.contact if ctx.extraction else None
    found = {
        "name": contact and contact.name,
        "email": contact and contact.emails,
        "phone": contact and contact.phones,
        "profile_url": contact
        and (contact.linkedin_urls or contact.github_urls or contact.websites),
        "employment": profile and profile.employment,
        "employment_dates": profile and any(e.period for e in profile.employment),
        "education": profile and profile.education,
        "skills": profile and profile.skills,
        "projects": profile and profile.projects,
        "certifications": profile and profile.certifications,
    }
    links = [h.uri.lower() for h in ctx.document.hyperlinks]
    link_only = {
        "email": any(u.startswith("mailto:") for u in links),
        "phone": any(u.startswith("tel:") for u in links),
        "profile_url": any("linkedin.com/" in u or "github.com/" in u for u in links),
    }
    headed = {s.section_type.value for s in ctx.sections if s.heading}
    section = {"employment": "experience", "employment_dates": "experience"}
    open_text = bool(ctx.blocked) or ctx.likely_english is False
    out = {}
    for kind, present in found.items():
        if present:
            state = InformationState.DETECTED
        elif link_only.get(kind):
            state = InformationState.INACCESSIBLE
        elif open_text or section.get(kind, kind) in headed:
            state = InformationState.UNCERTAIN
        else:
            state = InformationState.NOT_DETECTED
        out[kind] = state
    return out
