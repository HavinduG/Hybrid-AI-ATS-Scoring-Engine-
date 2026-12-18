"""Document compatibility analysis: one parse, one probe, then the rules.

    validate_upload ─► [worker process] parse + probe ─► CV extraction ─► rules ─► report

No job description, no machine-learning model, no network, no score.
"""

from __future__ import annotations

import time
from collections import Counter
from contextlib import suppress
from pathlib import Path
from typing import Final

from ats_engine.compatibility.config import (
    CompatibilityConfig,
    Format,
    Need,
    RulePolicy,
    load_compatibility_config,
)
from ats_engine.compatibility.context import NO_TEXT, Context, Finding, unknown
from ats_engine.compatibility.probe import FileProbe, parse_and_probe, probe
from ats_engine.compatibility.registry import RULES, Rule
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
    InformationState,
    Requirement,
    RuleOutcome,
    TableCharacteristics,
)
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

ANALYZER_VERSION: Final = "1.0.0"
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
        stages = {"parsing": parsing_ms, "probe": probe_ms}
        return self.analyze_document(document, found, config, stages, start)

    def analyze_document(
        self,
        document: ParsedDocument,
        found: FileProbe,
        config: CompatibilityConfig | None = None,
        stages: dict[str, float] | None = None,
        started: float | None = None,
    ) -> ATSCompatibilityReport:
        """For a document that was parsed already. Without a probe some rules stay open."""
        start = time.perf_counter()
        extraction = None
        if document.status is not ParseStatus.INSUFFICIENT_EXTRACTION:
            # Without sections and entries, only the rules that need them stay open.
            with suppress(ExtractionTimeoutError):
                extraction = self.extraction.extract_cv(document)
        stages = {**(stages or {}), "extraction": (time.perf_counter() - start) * 1000}
        ctx = Context(config or self.config, document.source, document, extraction, found)
        return _report(ctx, document.source.size_bytes, stages, started or start)

    def _read(
        self, path: Path, source: DocumentSource, config: CompatibilityConfig
    ) -> tuple[ParsedDocument, FileProbe, float]:
        limits = (config.thresholds.low_contrast_ratio, config.thresholds.tiny_font_size)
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


def _result(
    rule: Rule, policy: RulePolicy, finding: Finding, limit: int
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
    )


# ---------------------------------------------------------------------- report
def _report(
    ctx: Context, size: int, stages: dict[str, float], started: float
) -> ATSCompatibilityReport:
    config = ctx.config
    results: list[CompatibilityRuleResult] = []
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
        result = _result(rule, policy, finding, config.limits.max_evidence_per_rule)
        if rule.rule_id == "TEXT-001":
            ctx.text_cause = result.root_cause_id
        ctx.outcomes[rule.rule_id] = finding.outcome
        results.append(result)
        stage = _STAGES.get(rule.category, "rules_other")
        stages[stage] = stages.get(stage, 0.0) + (time.perf_counter() - start) * 1000
    issues = _issues(results)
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
        coverage=_coverage(results, config),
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


def _issues(results: list[CompatibilityRuleResult]) -> list[CompatibilityIssue]:
    groups: dict[str, list[CompatibilityRuleResult]] = {}
    for r in results:
        if r.root_cause_id:
            groups.setdefault(r.root_cause_id, []).append(r)
    issues = []
    for cause, members in groups.items():
        severity = _worst([m.severity for m in members])
        failed = any(m.outcome is RuleOutcome.FAIL for m in members)
        issues.append(
            CompatibilityIssue(
                root_cause_id=cause,
                primary_rule_id=next(m.rule_id for m in members if m.severity is severity),
                rule_ids=[m.rule_id for m in members],
                outcome=RuleOutcome.FAIL if failed else RuleOutcome.WARNING,
                severity=severity,
                categories=list(dict.fromkeys(m.category for m in members)),
                blocked_rule_ids=[r.rule_id for r in results if r.blocked_by == cause],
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
    results: list[CompatibilityRuleResult], config: CompatibilityConfig
) -> AnalysisCoverage:
    outcomes = Counter(r.outcome for r in results)
    return AnalysisCoverage(
        rules_total=len(results),
        performed=sum(outcomes[o] for o in (*PROBLEMS, RuleOutcome.PASS)),
        outcomes={o: outcomes[o] for o in RuleOutcome},
        requires={q: [r.rule_id for r in results if q in r.requires] for q in Requirement},
        disabled_rules=[k for k, p in config.rules.items() if not p.enabled],
        unsupported_checks=config.unsupported_checks,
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
    if ctx.unread_pages:
        out.insert(0, f"Page(s) {ctx.unread_pages} were not read. Their content is not known.")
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
        tables=tables,
        sections=sections,
        information=_information(ctx),
        likely_english=ctx.likely_english if ctx.has_text else None,
    )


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
