"""Hidden and possibly hidden text, located in the normalised CV text.

The compatibility probe measures colour, render mode and coverings per drawn text object; the
parser gives each block its page, box and span. Here the two are joined: a probe observation
becomes a span of the text that extraction reads. An observation that cannot be located is kept
as an unlocated region, so that the report says so instead of pretending it was excluded.

Only measured facts are used. Text on a picture, in a nested form or in a table with a style has
an unknown background and is not judged (the compatibility analysis says so on its own).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

from ats_engine.compatibility.probe import FileProbe, TextItem
from ats_engine.domain.common import MediaType
from ats_engine.domain.document import (
    BoundingBox,
    ImageClassification,
    ParsedDocument,
    TextBlock,
)
from ats_engine.domain.eligibility import EligibilityState, EvidenceClass
from ats_engine.matching.config import HiddenTextConfig

_SPACE_RE: Final = re.compile(r"\s+")
_TOLERANCE: Final = 2.0  # points: like page_edge_tolerance of compatibility 1.1.0

# kind -> (reason code, explanation, class when ineligible)
_REASONS: Final = {
    "invisible": ("ELG-HID-001", "The text is marked as invisible."),
    "same_colour": ("ELG-HID-002", "The text has the colour of its background."),
    "off_page": ("ELG-HID-003", "The text lies completely outside the page."),
    "covered_by_shape": ("ELG-HID-004", "An opaque shape is drawn over the text."),
    "low_contrast": ("ELG-VIS-001", "The text is very pale; whether a reader sees it is unknown."),
    "tiny": ("ELG-VIS-002", "The text is extremely small; whether a reader sees it is unknown."),
    "covered_by_picture": (
        "ELG-VIS-003",
        "A picture is drawn over the text; whether it is transparent is unknown.",
    ),
}


@dataclass
class Found:
    """One hidden or possibly hidden piece of text, located or not."""

    kind: str
    state: EligibilityState
    start: int | None
    end: int | None
    page_number: int | None
    bbox: BoundingBox | None
    sources: list[str] = field(default_factory=list)

    @property
    def reason(self) -> tuple[str, str]:
        return _REASONS[self.kind]

    @property
    def evidence_class(self) -> EvidenceClass:
        if self.state is EligibilityState.UNCERTAIN:
            return EvidenceClass.UNCERTAIN_VISIBILITY
        return EvidenceClass.HIDDEN_TEXT


def _squash(text: str) -> tuple[str, list[int]]:
    """Text without whitespace and, per kept character, its index in ``text``."""
    kept = [(c, i) for i, c in enumerate(text) if not c.isspace()]
    return "".join(c for c, _ in kept), [i for _, i in kept]


def _find(block_text: str, wanted: str, start_at: int = 0) -> tuple[int, int] | None:
    """Whitespace-insensitive search; offsets into ``block_text``."""
    squashed, index = _squash(block_text)
    needle, _ = _squash(wanted)
    if not needle:
        return None
    at = squashed.find(needle, len(_squash(block_text[:start_at])[0]))
    if at < 0:
        return None
    return index[at], index[at + len(needle) - 1] + 1


def _overlaps(a: BoundingBox, b: BoundingBox) -> bool:
    return (
        a.x0 < b.x1 + _TOLERANCE
        and b.x0 < a.x1 + _TOLERANCE
        and a.top < b.bottom + _TOLERANCE
        and b.top < a.bottom + _TOLERANCE
    )


def _state(kind: str, cfg: HiddenTextConfig) -> EligibilityState | None:
    if kind in cfg.ineligible_kinds:
        return EligibilityState.INELIGIBLE
    if kind in cfg.uncertain_kinds:
        return EligibilityState.UNCERTAIN
    setting = {
        "off_page": cfg.off_page,
        "covered_by_shape": cfg.covered_by_shape,
        "covered_by_picture": cfg.covered_by_picture,
    }.get(kind, "eligible")
    return None if setting == "eligible" else EligibilityState(setting)


def scan_layer_pages(document: ParsedDocument, probe: FileProbe) -> set[int | None]:
    """Pages of a scan whose recognised text lies over the picture: a normal text layer."""
    full = {
        i.page_number for i in document.images if i.classification is ImageClassification.FULL_PAGE
    }
    marked = {i.page_number for i in probe.items if i.kind == "invisible"}
    marked |= {i.page_number for i in probe.covered if i.kind == "covered_by_picture"}
    return full & marked


def _locate_pdf(item: TextItem, blocks: list[TextBlock]) -> tuple[int, int] | None:
    candidates = [
        b
        for b in blocks
        if b.page_number == item.page_number
        and (item.bbox is None or b.bbox is None or _overlaps(item.bbox, b.bbox))
    ]
    for b in candidates:
        hit = _find(b.normalized_text, item.text)
        if hit:
            return b.norm_start + hit[0], b.norm_start + hit[1]
    return None


def _locate_docx(item: TextItem, blocks: list[TextBlock], used: set[str]) -> tuple[int, int] | None:
    """The run inside the block of its paragraph; each paragraph block is used once per text."""
    context = _SPACE_RE.sub("", item.context or "")
    for b in blocks:
        if not context or _SPACE_RE.sub("", b.normalized_text) != context:
            continue
        key = f"{b.block_id}:{item.offset}:{item.text}"
        if key in used:
            continue
        before = (item.context or "")[: item.offset or 0]
        squashed_before = len(_SPACE_RE.sub("", before))
        squashed, index = _squash(b.normalized_text)
        needle, _ = _squash(item.text)
        at = squashed.find(needle, squashed_before)
        if not needle or at < 0:
            continue
        used.add(key)
        return b.norm_start + index[at], b.norm_start + index[at + len(needle) - 1] + 1
    if item.context is None:  # no paragraph (text box, header): only a unique match is safe
        hits = [h for b in blocks if (h := _find(b.normalized_text, item.text))]
        if len(hits) == 1:
            b = next(b for b in blocks if _find(b.normalized_text, item.text))
            return b.norm_start + hits[0][0], b.norm_start + hits[0][1]
    return None


def _off_page(document: ParsedDocument) -> list[TextBlock]:
    sizes = {p.page_number: (p.width, p.height) for p in document.pages}
    out = []
    for b in document.blocks:
        if b.bbox is None or b.page_number not in sizes:
            continue
        width, height = sizes[b.page_number]
        boxes = [line.bbox for line in b.lines if line.bbox] or [b.bbox]
        if not any(
            box.x1 > 0 and box.bottom > 0 and box.x0 < width and box.top < height for box in boxes
        ):
            out.append(b)
    return out


def hidden_text(document: ParsedDocument, probe: FileProbe, cfg: HiddenTextConfig) -> list[Found]:
    """Every hidden or possibly hidden piece of text that the configuration names."""
    layer = scan_layer_pages(document, probe)
    is_pdf = document.source.media_type is MediaType.PDF
    used: set[str] = set()
    out: list[Found] = []
    for item in [*probe.items, *probe.covered]:
        state = _state(item.kind, cfg)
        if state is None or len("".join(item.text.split())) < cfg.min_chars:
            continue
        if item.page_number in layer and item.kind in {"invisible", "covered_by_picture"}:
            continue  # the text layer of a scan is what makes it readable
        hit = (
            _locate_pdf(item, document.blocks)
            if is_pdf
            else _locate_docx(item, document.blocks, used)
        )
        out.append(
            Found(
                kind=item.kind,
                state=state,
                start=hit[0] if hit else None,
                end=hit[1] if hit else None,
                page_number=item.page_number,
                bbox=item.bbox,
                sources=[f"probe:{item.kind}"],
            )
        )
    tiny = _state("tiny", cfg)
    if tiny is not None and is_pdf:  # the probe reports tiny runs for DOCX only
        for b in document.blocks:
            size = b.font.size if b.font else None
            visible_chars = len("".join(b.normalized_text.split()))
            if size and size < cfg.tiny_font_size and visible_chars >= cfg.min_chars:
                out.append(
                    Found(
                        kind="tiny",
                        state=tiny,
                        start=b.norm_start,
                        end=b.norm_end,
                        page_number=b.page_number,
                        bbox=b.bbox,
                        sources=["parser:font"],
                    )
                )
    off = _state("off_page", cfg)
    if off is not None:
        for b in _off_page(document):
            if len("".join(b.normalized_text.split())) >= cfg.min_chars:
                out.append(
                    Found(
                        kind="off_page",
                        state=off,
                        start=b.norm_start,
                        end=b.norm_end,
                        page_number=b.page_number,
                        bbox=b.bbox,
                        sources=["parser:bbox"],
                    )
                )
    return out
