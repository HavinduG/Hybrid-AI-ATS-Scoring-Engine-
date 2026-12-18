"""Time and memory of the compatibility analysis, by document and by stage.

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\measure_compatibility_performance.py run1

Every document: one warm-up, then 10 runs through the isolated parser process, the way the API
works. Reports medians. Memory is the working set of this process and the peak of one parser
process. The documents are made here and are not part of the evaluation data.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import platform
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evaluation" / "benchmarks" / "compatibility_v1"
RUNS = 10


def documents() -> dict[str, tuple[str, bytes]]:
    """Small, medium and large files plus one with columns, tables and boxes."""
    sys.path.insert(0, str(ROOT))
    import docx
    from tests.compatibility import cases
    from tests.parsing.builders import append_xml, pdf_bytes, text_box_run

    def pdf(pages: int) -> bytes:
        return pdf_bytes(*([cases.draw_cv] * pages))

    def word(copies: int, *, complex_layout: bool = False) -> bytes:
        d = docx.Document()
        for n in range(copies):
            for text, size, _ in cases.CV:
                d.add_heading(text, 1) if size == 13 else d.add_paragraph(text)
            if complex_layout:
                table = d.add_table(rows=20, cols=3)
                for i, cell in enumerate(c for row in table.rows for c in row.cells):
                    cell.text = f"Entry {n}-{i}"
                append_xml(d.add_paragraph(), text_box_run(["Languages", "Welsh"]))
        buffer = io.BytesIO()
        d.save(buffer)
        return buffer.getvalue()

    return {
        "PDF, small (1 page)": ("cv.pdf", pdf(1)),
        "PDF, medium (3 pages)": ("cv.pdf", pdf(3)),
        "PDF, large (15 pages)": ("cv.pdf", pdf(15)),
        "PDF, two columns": ("cv.pdf", cases.two_columns(40)),
        "PDF, text as outlines": ("cv.pdf", cases.outlined()),
        "PDF, scan without OCR": ("cv.pdf", cases.scanned_pdf()),
        "DOCX, small": ("cv.docx", word(1)),
        "DOCX, medium": ("cv.docx", word(4)),
        "DOCX, large": ("cv.docx", word(25)),
        "DOCX, tables and text boxes": ("cv.docx", word(4, complex_layout=True)),
    }


def child_peaks(stop: threading.Event, peaks: list[float]) -> None:
    """Highest working set of the direct child processes, sampled every 20 ms."""
    import ctypes
    from ctypes import wintypes
    from multiprocessing import active_children

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "e", "f")
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    while not stop.wait(0.02):
        for process in active_children():
            handle = kernel.OpenProcess(0x1000 | 0x0010, False, process.pid or 0)
            if handle:
                c = Counters(cb=ctypes.sizeof(Counters))
                if kernel.K32GetProcessMemoryInfo(handle, ctypes.byref(c), c.cb):
                    peaks.append(c.peak / 1024 / 1024)
                kernel.CloseHandle(handle)


def measure() -> dict[str, Any]:
    from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
    from ats_engine.core.config import Settings
    from ats_engine.extraction.service import ExtractionService

    sys.path.insert(0, str(ROOT / "scripts"))
    from embedding_model import memory_mb
    from evaluation.semantic.compare import machine

    before = memory_mb()
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    start = time.perf_counter()
    analyzer = CompatibilityAnalyzer(settings, ExtractionService(settings))
    startup = time.perf_counter() - start
    rows = {}
    for name, (filename, data) in documents().items():
        start = time.perf_counter()
        analyzer.analyze_upload(filename, data)
        first = (time.perf_counter() - start) * 1000
        stop, peaks = threading.Event(), [0.0]
        watcher = threading.Thread(target=child_peaks, args=(stop, peaks))
        watcher.start()
        stages: list[dict[str, float]] = []
        for _ in range(RUNS):
            report = analyzer.analyze_upload(filename, data)
            stages.append(report.metadata.duration_ms)
        stop.set()
        watcher.join()
        median = {k: round(statistics.median(s[k] for s in stages), 2) for k in stages[0]}
        rules = sum(v for k, v in median.items() if k.startswith("rules_"))
        rows[name] = {
            "size_kb": round(len(data) / 1024, 1),
            "first_ms": round(first, 1),
            "median_ms": median,
            "analysis_ms": round(rules + median["extraction"] + median["probe"], 2),
            "total_max_ms": round(max(s["total"] for s in stages), 1),
            "parser_process_peak_mb": round(max(peaks), 1) or None,
            "report_kb": round(len(report.model_dump_json()) / 1024, 1),
        }
        print(name, rows[name], flush=True)
    return {
        "machine": machine(),
        "python": platform.python_version(),
        "processors": os.cpu_count(),
        "runs": RUNS,
        "analyzer_startup_seconds": round(startup, 2),
        "memory_mb": {"before": before, "after": memory_mb()},
        "ml_modules_loaded": [m for m in ("torch", "sentence_transformers") if m in sys.modules],
        "documents": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    target = RESULTS / f"performance_{parser.parse_args().name}.json"
    if target.exists():
        raise SystemExit(f"{target} exists. Results are never replaced.")
    result = measure()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "documents"}, indent=1))


if __name__ == "__main__":
    main()
