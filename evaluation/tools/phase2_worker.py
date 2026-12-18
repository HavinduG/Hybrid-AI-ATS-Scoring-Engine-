"""Run the frozen Phase 2 parser (evaluation/baselines/phase2) on a list of documents.

Invoked by run_parsing_benchmark_v2.py in a separate process, so the snapshot's
``ats_engine`` package is imported instead of the current one. Reads a JSON list of file
paths on stdin and writes one JSON object per document to stdout.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

SNAPSHOT = Path(__file__).resolve().parents[1] / "baselines" / "phase2"
sys.path.insert(0, str(SNAPSHOT))

from ats_engine.core.config import Settings  # noqa: E402
from ats_engine.core.errors import ATSEngineError  # noqa: E402
from ats_engine.domain.document import (  # noqa: E402
    LayoutType,
    PageContentClass,
    StructuralElement,
)
from ats_engine.parsing.config import load_parsing_config  # noqa: E402
from ats_engine.parsing.service import DocumentParsingService  # noqa: E402
from ats_engine.security.file_validation import validate_upload  # noqa: E402

assert str(SNAPSHOT) in str(Path(sys.modules["ats_engine"].__file__ or "")), "snapshot not loaded"


def labels(doc: object) -> list[str]:
    s = doc.layout  # type: ignore[attr-defined]
    out: set[str] = set()
    if s.layout_type is LayoutType.MULTI_COLUMN:
        out.add("multi_column")
    for flag, name in (
        (s.has_tables, "tables"),
        (s.has_nested_tables, "nested_tables"),
        (s.has_text_boxes, "text_boxes"),
        (s.has_images, "images"),
        (s.has_hyperlinks, "hyperlinks"),
    ):
        if flag:
            out.add(name)
    if any(
        b.structural_element in (StructuralElement.HEADER, StructuralElement.FOOTER)
        for b in doc.blocks  # type: ignore[attr-defined]
    ):
        out.add("header_footer_text")
    classes = {p.classification for p in doc.pages}  # type: ignore[attr-defined]
    if PageContentClass.SCANNED in classes:
        out.add("scanned_pages")
    if PageContentClass.MIXED in classes or (
        PageContentClass.SCANNED in classes and PageContentClass.TEXT in classes
    ):
        out.add("mixed_content")
    return sorted(out)


def main() -> None:
    settings = Settings(
        parser_isolation="in_process",
        parsing_config_dir=SNAPSHOT / "config" / "parsing",
        scoring_config_dir=SNAPSHOT / "config" / "scoring",
        parsing_config_version="1.0.0",
    )
    svc = DocumentParsingService(
        settings, load_parsing_config(settings.parsing_config_dir, "1.0.0")
    )
    for raw in json.loads(sys.stdin.read()):
        path = Path(raw)
        content = path.read_bytes()
        out: dict[str, object] = {"path": raw}
        t0 = time.perf_counter()
        try:
            source = validate_upload(path.name, content, settings)
            doc = svc.parse(path, source)
            out.update(
                failed=False,
                status=doc.status.value,
                reading_order_text=doc.reading_order_text,
                normalized_text=doc.normalized_text,
                labels=labels(doc),
            )
        except ATSEngineError as exc:
            out.update(failed=True, status="failed", error=exc.code.value)
        out["duration_ms"] = (time.perf_counter() - t0) * 1000
        sys.stdout.write(json.dumps(out) + "\n")


if __name__ == "__main__":
    main()
