"""What the rules can read, and how they report it."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from typing import Final

from ats_engine.compatibility.config import CompatibilityConfig, Thresholds
from ats_engine.compatibility.probe import FileProbe, TextItem
from ats_engine.core.errors import ATSEngineError
from ats_engine.domain.compatibility import (
    PROBLEMS,
    CompatibilityEvidence,
    FindingBasis,
    Requirement,
    RuleOutcome,
)
from ats_engine.domain.cv import CVExtractionResult, CVSection
from ats_engine.domain.document import (
    BoundingBox,
    DocumentSource,
    ImageClassification,
    LayoutFinding,
    PageContentClass,
    ParsedDocument,
    ParseStatus,
    StructuralElement,
    TextBlock,
)
from ats_engine.domain.evidence import TextSpan
from ats_engine.extraction.contact import EMAIL_RE, PHONE_RE, URL_RE
from ats_engine.extraction.sections import section_for

SCANNED: Final = "scanned_pages"
NO_TEXT: Final = "no_text"
OUTLINES: Final = "text_as_outlines"
# Not a root cause: nobody knows whether there is a problem. Only used in ``blocked_by``.
UNREAD: Final = "graphics_not_read"
RUNNING: Final = frozenset({StructuralElement.HEADER, StructuralElement.FOOTER})
WORD_RE: Final = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
# Frequent in English prose, rare as words of other Latin-script languages.
_ENGLISH: Final = frozenset(
    WORD_RE.findall("the and of to in for with by from on at as is was were that this which")
)


@dataclass(frozen=True)
class Finding:
    outcome: RuleOutcome
    message: str
    evidence: list[CompatibilityEvidence] = field(default_factory=list)
    root_cause: str | None = None
    blocked_by: str | None = None
    inferred: bool = False
    requires: tuple[Requirement, ...] = ()

    @property
    def basis(self) -> FindingBasis:
        return FindingBasis.INFERRED if self.inferred else FindingBasis.OBSERVED


def ok(message: str) -> Finding:
    return Finding(RuleOutcome.PASS, message)


def skip(message: str) -> Finding:
    return Finding(RuleOutcome.NOT_APPLICABLE, message)


def unknown(message: str, *requires: Requirement, blocked_by: str | None = None) -> Finding:
    return Finding(RuleOutcome.UNKNOWN, message, requires=requires, blocked_by=blocked_by)


def warn(
    message: str,
    evidence: list[CompatibilityEvidence],
    *,
    inferred: bool = False,
    root_cause: str | None = None,
) -> Finding:
    return Finding(RuleOutcome.WARNING, message, evidence, root_cause, inferred=inferred)


def fail(
    message: str, evidence: list[CompatibilityEvidence], *, root_cause: str | None = None
) -> Finding:
    return Finding(RuleOutcome.FAIL, message, evidence, root_cause)


def note(observation: str, source: str, **place: object) -> CompatibilityEvidence:
    """Evidence without a quote: technical metadata."""
    return CompatibilityEvidence.model_validate(
        {"observation": observation, "source": source, **place}
    )


def compact(text: str) -> str:
    return "".join(text.split())


@dataclass
class Context:
    """``document_or_none`` is None when the file could not be opened; ``error`` says why."""

    config: CompatibilityConfig
    source: DocumentSource | None
    document_or_none: ParsedDocument | None = None
    extraction: CVExtractionResult | None = None
    probe: FileProbe = field(default_factory=lambda: FileProbe(available=False))
    error: ATSEngineError | None = None
    outcomes: dict[str, RuleOutcome] = field(default_factory=dict)  # of the rules before
    text_cause: str | None = None  # why TEXT-001 failed

    @property
    def limits(self) -> Thresholds:
        return self.config.thresholds

    @property
    def document(self) -> ParsedDocument:
        assert self.document_or_none is not None  # noqa: S101 - the analyzer checks first
        return self.document_or_none

    @property
    def cv(self) -> CVExtractionResult:
        assert self.extraction is not None  # noqa: S101 - the analyzer checks first
        return self.extraction

    # ------------------------------------------------------------------ text
    @cached_property
    def has_text(self) -> bool:
        return self.document.status is not ParseStatus.INSUFFICIENT_EXTRACTION

    @cached_property
    def unread_pages(self) -> list[int]:
        """Pages with a large picture and hardly any text. Scan, photo and chart alike."""
        return [
            p.page_number
            for p in self.document.pages
            if p.classification is PageContentClass.SCANNED and not p.ocr_applied
        ]

    def looks_like_text(self, page_number: int) -> bool:
        """Rows of marks hold most of the ink, and more of it if they are few."""
        look = self.probe.picture_text.get(page_number)
        t = self.limits
        return look is not None and (
            (look.rows >= t.picture_text_rows and look.ink_share >= t.picture_text_ink_share)
            or (look.rows >= t.picture_text_few_rows and look.ink_share >= t.picture_text_few_share)
        )

    @cached_property
    def scanned_pages(self) -> list[int]:
        return [n for n in self.unread_pages if self.looks_like_text(n)]

    @cached_property
    def picture_pages(self) -> list[int]:
        """The content of these pictures is not known: a photo, a chart or an unclear scan."""
        return [n for n in self.unread_pages if not self.looks_like_text(n)]

    @cached_property
    def _bare_pages(self) -> list[int]:
        few = (PageContentClass.EMPTY, PageContentClass.INSUFFICIENT_TEXT)
        return [p.page_number for p in self.document.pages if p.classification in few]

    @cached_property
    def outline_pages(self) -> list[int]:
        paths = self.probe.path_counts
        return [n for n in self._bare_pages if paths.get(n, 0) and self.looks_like_text(n)]

    @cached_property
    def drawing_pages(self) -> list[int]:
        """Many drawn shapes that do not look like text."""
        paths, least = self.probe.path_counts, self.limits.outline_min_paths
        done = self.outline_pages
        return [n for n in self._bare_pages if paths.get(n, 0) >= least and n not in done]

    @property
    def blocked(self) -> str | None:
        """Why content may be missing, so that "nothing found" proves nothing."""
        if self.scanned_pages:
            return SCANNED
        if self.outline_pages:
            return OUTLINES
        if not self.has_text:
            return NO_TEXT
        return UNREAD if self.picture_pages or self.drawing_pages else None

    @cached_property
    def words(self) -> list[str]:
        return WORD_RE.findall(self.document.normalized_text)

    @cached_property
    def likely_english(self) -> bool | None:
        """None: too little text to tell."""
        if len(self.words) < self.limits.min_words_for_structure:
            return None
        share = sum(w.lower() in _ENGLISH for w in self.words) / len(self.words)
        return share >= self.limits.min_english_share

    @cached_property
    def body(self) -> list[TextBlock]:
        return [b for b in self.document.blocks if b.structural_element not in RUNNING]

    @cached_property
    def running(self) -> list[TextBlock]:
        return [b for b in self.document.blocks if b.structural_element in RUNNING]

    @cached_property
    def sections(self) -> list[CVSection]:
        return self.extraction.profile.sections if self.extraction else []

    def section_at(self, offset: int) -> CVSection | None:
        return section_for(self.sections, offset)

    def layout(self, *rule_ids: str) -> list[LayoutFinding]:
        return [f for f in self.document.findings if f.rule_id in rule_ids]

    def had_problem(self, *rule_ids: str) -> bool:
        return any(self.outcomes.get(r) in PROBLEMS for r in rule_ids)

    # ------------------------------------------------------------------ evidence
    @cached_property
    def _name(self) -> str | None:
        contact = self.extraction.contact if self.extraction else None
        return contact.name if contact else None

    def span(
        self, start: int, end: int, observation: str, source: str, *, withhold: bool = False
    ) -> CompatibilityEvidence:
        """Evidence for ``normalized_text[start:end]``, shortened to the snippet limit."""
        text = self.document.normalized_text
        block = next((b for b in self.document.blocks if b.norm_start <= start < b.norm_end), None)
        end = min(end, start + self.config.limits.max_snippet_chars)
        quote = text[start:end]
        # The whole block decides: a cut could leave half of a phone number.
        around = block.normalized_text if block else quote
        withhold = (
            withhold
            or any(p.search(around) for p in (EMAIL_RE, PHONE_RE, URL_RE))
            or bool(self._name and self._name in around)
        )
        return CompatibilityEvidence(
            observation=observation,
            snippet=None if withhold else quote,
            snippet_withheld=withhold,
            span=TextSpan(start=start, end=end),
            page_number=block.page_number if block else None,
            block_id=block.block_id if block else None,
            bbox=block.bbox if block else None,
            source=source,
        )

    def block(self, block: TextBlock, observation: str, source: str) -> CompatibilityEvidence:
        if block.norm_end <= block.norm_start:
            return note(observation, source, block_id=block.block_id, page_number=block.page_number)
        return self.span(block.norm_start, block.norm_end, observation, source)

    def item(self, item: TextItem, observation: str, source: str) -> CompatibilityEvidence:
        """Evidence for a probe observation, quoted when the text is found in a block."""
        wanted = " ".join(item.text.split())
        for b in self.document.blocks:
            if item.page_number in (None, b.page_number):
                at = b.normalized_text.find(wanted)
                if at >= 0 and wanted:
                    start = b.norm_start + at
                    return self.span(start, start + len(wanted), observation, source)
        return note(observation, source, page_number=item.page_number, bbox=item.bbox)


def text_layer_pages(ctx: Context) -> set[int | None]:
    """Scanned pages whose recognised text lies invisibly over the picture."""
    full = {
        i.page_number
        for i in ctx.document.images
        if i.classification is ImageClassification.FULL_PAGE
    }
    return full & {i.page_number for i in ctx.probe.items if i.kind == "invisible"}


def inside(box: BoundingBox, width: float, height: float, tolerance: float) -> tuple[bool, bool]:
    """(completely inside the page, at least partly visible)."""
    whole = (
        box.x0 >= -tolerance
        and box.top >= -tolerance
        and box.x1 <= width + tolerance
        and box.bottom <= height + tolerance
    )
    visible = box.x1 > 0 and box.bottom > 0 and box.x0 < width and box.top < height
    return whole, visible
