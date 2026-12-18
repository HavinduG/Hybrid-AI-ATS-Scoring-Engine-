"""Final diagnostics of Phase 5 (step 10): PDF and DOCX time, memory and parallel requests.

Usage, from the project folder (about 10 minutes; leave the computer alone meanwhile)::

    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.phase5 --out run1

The parser stays isolated in its own process, as in the application. Every combination of
file type and mode runs in a new process. Parallel requests go through a real server on
127.0.0.1. Nothing is downloaded, and an existing result folder is never overwritten.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from evaluation.semantic.integration import OUT, WARM_RUNS, WORKLOADS, job_text, services

from ats_engine.core.config import PROJECT_ROOT, Settings

Row = dict[str, Any]
MODULE = "evaluation.semantic.phase5"
EXISTING = PROJECT_ROOT / "evaluation/datasets/matching_v1/test"
MARKER = "Zephyrine Quillfeather"  # a made-up name that must not reach any log


# ---------------------------------------------------------------------- documents
def documents(kind: str) -> dict[str, tuple[str, bytes, str]]:
    """name, content, job. The same text as PDF and DOCX; "existing" is a file of the project."""
    from evaluation.semantic import compare as step7

    docs = step7.documents()
    lines = [p["text"] for p in next(d for d in docs if d["set"] == "stress_100")["passages"]]
    needs = list(dict.fromkeys(r["text"] for d in docs for r in d["requirements"]))
    pair = json.loads((EXISTING / "pairs/pair-test-033.json").read_text(encoding="utf-8"))
    content = (EXISTING / kind / f"pair-test-033.{kind}").read_bytes()
    out = {"existing": (f"cv.{kind}", content, pair["job_text"])}
    write = pdf if kind == "pdf" else word
    for size, (passages, requirements) in WORKLOADS.items():
        out[size] = (f"cv.{kind}", write(lines[: passages - 1]), job_text(needs[:requirements]))
    return out


TITLE = "Project Officer | Example Ltd | Jan 2015 - Present"


def word(lines: list[str]) -> bytes:
    import docx

    document = docx.Document()
    document.add_paragraph(MARKER)
    document.add_heading("Experience", 1)
    document.add_paragraph(TITLE)
    for line in lines:
        document.add_paragraph(line, style="List Bullet")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def pdf(lines: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
    from reportlab.lib.styles import getSampleStyleSheet  # type: ignore[import-untyped]
    from reportlab.platypus import Paragraph, SimpleDocTemplate  # type: ignore[import-untyped]

    style = getSampleStyleSheet()
    story = [Paragraph(MARKER, style["Title"]), Paragraph("Experience", style["Heading1"])]
    story.append(Paragraph(TITLE, style["Normal"]))
    story += [Paragraph(line, style["Normal"], bulletText="•") for line in lines]
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4).build(story)
    return buffer.getvalue()


# ---------------------------------------------------------------------- time
def timing_worker(kind: str, strategy: str) -> Row:
    from evaluation.semantic.compare import machine
    from scripts.embedding_model import block_network, drop_file_cache, memory_mb, network_attempts

    from ats_engine.parsing.service import DocumentParsingService
    from ats_engine.semantic.models import get_model

    state = machine()
    files = documents(kind)
    run: Any = services()[strategy]
    parser = DocumentParsingService(Settings())
    block_network()
    drop_file_cache((get_model().folder / "model.safetensors").resolve())

    def request(size: str) -> Row:
        name, content, job = files[size]
        start = time.perf_counter()
        document = parser.parse_upload(name, content)
        parsed = time.perf_counter()
        report = run(document, job)
        end = time.perf_counter()
        stages: Row = {"parsing": (parsed - start) * 1000, "analysis": (end - parsed) * 1000}
        if strategy == "C":
            semantic = report.semantic
            assert semantic.status == "completed", semantic.reason
            stages |= {k: v for k, v in semantic.processing.stage_ms.items() if k != "total"}
            stages["evidence_units"] = semantic.retrieval.evidence_units
        stages["requirements"] = len(report.requirement_matches)
        stages["pages"] = document.page_count or 0
        return stages | {"total": (end - start) * 1000}

    first = request("small")
    warm = {}
    for size in files:
        request(size)  # not counted
        runs = [request(size) for _ in range(WARM_RUNS)]
        warm[size] = {k: round(statistics.median(r[k] for r in runs), 2) for k in runs[0]} | {
            "total_max": round(max(r["total"] for r in runs), 2)
        }
    return {
        "machine_before": state,
        "first_request_small": {k: round(v, 2) for k, v in first.items()},
        "warm_median": warm,
        "memory_end": memory_mb(),
        "network_attempts": list(network_attempts),
    }


# ---------------------------------------------------------------------- parallel requests
class Lines(logging.Handler):
    """Everything the process logs, with all attributes of every record."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.seen: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.seen.append(f"{record.getMessage()} {vars(record)}")


class Server:
    """The application behind uvicorn on a free local port."""

    def __init__(self, **settings: Any) -> None:
        import uvicorn

        from ats_engine.api.app import create_app

        self.app = create_app(Settings(semantic_matching_enabled=True, **settings))
        self.server = uvicorn.Server(
            uvicorn.Config(self.app, host="127.0.0.1", port=0, log_config=None)
        )
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        while not self.server.started:
            time.sleep(0.05)
        self.port = self.server.servers[0].sockets[0].getsockname()[1]

    def post(self, file: tuple[str, bytes, str], mode: str) -> Row:
        import http.client

        name, content, job = file
        mark = uuid.uuid4().hex
        body = (
            f'--{mark}\r\nContent-Disposition: form-data; name="job_description"\r\n\r\n{job}\r\n'
            f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode() + content + f"\r\n--{mark}--\r\n".encode()  # fmt: skip
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
        start = time.perf_counter()
        link.request(
            "POST", f"/api/v1/matching/analyze?mode={mode}", body,
            {"Content-Type": f"multipart/form-data; boundary={mark}"},
        )  # fmt: skip
        answer = link.getresponse()
        data = json.loads(answer.read())
        took = (time.perf_counter() - start) * 1000
        link.close()
        semantic = data.get("semantic") or {}
        return {
            "mode": mode,
            "http": answer.status,
            "ms": round(took, 1),
            "semantic": semantic.get("status"),
            "reason": semantic.get("reason"),
            "matches": data.get("requirement_matches"),
            "loaded": (semantic.get("processing") or {}).get("model_loaded_by_this_request"),
        }

    def together(self, file: tuple[str, bytes, str], *modes: str, late: str = "") -> list[Row]:
        """All at once; the ``late`` one 0.3 s after the others."""
        got: list[Row] = []
        threads = [
            threading.Thread(target=lambda m=m: got.append(self.post(file, m))) for m in modes
        ]
        for t in threads:
            t.start()
        if late:
            time.sleep(0.3)
            got.append(self.post(file, late))
        for t in threads:
            t.join()
        return got

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join()


def concurrency_worker() -> Row:
    import yaml
    from evaluation.semantic.compare import machine
    from scripts.embedding_model import file_state

    from ats_engine.semantic import models

    logs = Lines()
    state = machine()
    file = documents("docx")["large"]
    rules, semantic = "deterministic", "semantic_advisory"
    loads: list[float] = []
    real_load = models.load

    def counted(*args: Any) -> Any:
        loads.append(time.perf_counter())
        return real_load(*args)

    vars(models)["load"] = counted
    server = Server()

    def listen() -> None:  # every new application sets up logging again
        logging.getLogger().addHandler(logs)
        logging.getLogger().setLevel(logging.DEBUG)

    listen()
    cache = server.app.state.matching_service.model.cache
    before = file_state(cache)
    out: Row = {"machine_before": state}
    reference = server.post(file, rules)["matches"]
    same: list[bool] = []

    def record(name: str, rounds: int, act: Callable[[], list[Row]]) -> None:
        rows = [r for _ in range(rounds) for r in act()]
        same.extend(r["matches"] == reference for r in rows if r["http"] == 200)
        out[name] = {
            mode: {
                "requests": len(part),
                "median_ms": round(statistics.median(r["ms"] for r in part), 1),
                "max_ms": max(r["ms"] for r in part),
                "http": dict(Counter(str(r["http"]) for r in part)),
                "semantic": dict(Counter(str(r["semantic"]) for r in part)),
                "reasons": dict(Counter(r["reason"] for r in part if r["reason"])),
            }
            for mode in dict.fromkeys(r["mode"] for r in rows)
            if (part := [r for r in rows if r["mode"] == mode])
        }

    # Rule-only requests while the model is loaded for the first time, by two requests at once.
    record("first_load_two_semantic_one_rules", 1,
           lambda: server.together(file, semantic, semantic, rules))  # fmt: skip
    out["model_loads_after_parallel_start"] = len(loads)
    record("one_rules", 8, lambda: [server.post(file, rules)])
    record("one_semantic", 8, lambda: [server.post(file, semantic)])
    record("two_rules", 8, lambda: server.together(file, rules, rules))
    record("two_semantic", 8, lambda: server.together(file, semantic, semantic))
    record("one_rules_one_semantic", 8, lambda: server.together(file, rules, semantic))
    record("one_rules_seven_semantic", 4, lambda: server.together(file, rules, *[semantic] * 7))
    record("seven_semantic_then_one_rules", 4,
           lambda: server.together(file, *[semantic] * 7, late=rules))  # fmt: skip
    record("seven_rules_then_one_rules", 4,
           lambda: server.together(file, *[rules] * 7, late=rules))  # fmt: skip
    out["model_loads"] = len(loads)
    out["model_files_unchanged"] = file_state(cache) == before
    too_long = (file[0], file[1], "x" * 50_001)
    record("job_text_over_the_limit", 1, lambda: [server.post(too_long, semantic)])
    server.stop()

    # The analysis alone, without HTTP and parsing: is a rule-only analysis slower meanwhile?
    service = server.app.state.matching_service
    out["analysis_only"] = interference(service, "\n".join(documents_text()), file[2])

    # A tight limit: one semantic request at a time and no patience.
    raw = yaml.safe_load((PROJECT_ROOT / "config/semantic/v1.0.0.yaml").read_text("utf-8"))
    raw["limits"] |= {"concurrent_requests": 1, "wait_seconds": 0.05}
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "v1.0.0.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
        tight = Server(semantic_config_dir=Path(folder), max_concurrent_parses=4)
        listen()
        record("overload_with_tight_limits", 4,
               lambda: tight.together(file, *[semantic] * 4))  # fmt: skip
        tight.stop()
        empty = Path(folder) / "models"
        empty.mkdir()
        missing = Server(model_cache_dir=empty)
        listen()
        record("model_missing", 2, lambda: missing.together(file, semantic, semantic))
        out["files_created_in_the_empty_model_folder"] = len(list(empty.iterdir()))
        missing.stop()
    out["all_rule_decisions_equal"] = all(same)
    text = "\n".join(logs.seen)
    private = [MARKER, "Quillfeather", *[w for w in documents_text() if len(w) > 20]]
    out["log"] = {"records": len(logs.seen), "with_private_text": sum(p in text for p in private)}
    return out


def documents_text() -> list[str]:
    from evaluation.semantic import compare as step7

    docs = step7.documents()
    return [p["text"] for p in next(d for d in docs if d["set"] == "stress_100")["passages"]]


def interference(service: Any, cv: str, job: str) -> Row:
    from ats_engine.domain.job import JobDescriptionInput
    from ats_engine.domain.semantic import MatchingMode as Mode

    wanted = JobDescriptionInput(text=job)

    def rules() -> float:
        start = time.perf_counter()
        service.analyze(cv, wanted)
        return (time.perf_counter() - start) * 1000

    rules()
    alone = [rules() for _ in range(40)]
    stop = threading.Event()
    finished: list[int] = []

    def busy() -> None:
        while not stop.is_set():
            service.analyze(cv, wanted, None, Mode.SEMANTIC_ADVISORY)
            finished.append(1)

    thread = threading.Thread(target=busy)
    thread.start()
    time.sleep(0.5)
    during = [rules() for _ in range(40)]
    stop.set()
    thread.join()
    return {
        name: {"median_ms": round(statistics.median(v), 1), "max_ms": round(max(v), 1)}
        for name, v in (("rules_alone", alone), ("rules_during_semantic_inference", during))
    } | {"semantic_analyses_meanwhile": len(finished)}


# ---------------------------------------------------------------------- run
def worker(*args: str) -> Row:
    done = subprocess.run(
        [sys.executable, "-m", MODULE, "--worker", *args], cwd=PROJECT_ROOT, check=True,
        stdout=subprocess.PIPE, encoding="utf-8", env=os.environ | {"ATS_LOG_LEVEL": "INFO"},
    )  # fmt: skip
    # The application logs to the same stream; the result is the last line.
    result: Row = json.loads(re.split(r"\r?\n", done.stdout.strip())[-1])
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", help="write a new result folder under this name")
    parser.add_argument("--worker", nargs="+", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        got = concurrency_worker() if args.worker == ["parallel"] else timing_worker(*args.worker)
        print(json.dumps(got))
        return 0
    target: Path | None = OUT.parent / "phase5_final" / args.out if args.out else None
    if target and target.exists():
        sys.exit(f"{target} exists; results are never overwritten")
    result = {
        "cpu": platform.processor(),
        "python": platform.python_version(),
        "warm_runs": WARM_RUNS,
        "timing": {
            f"{kind}_{name}": worker(kind, strategy)
            for kind in ("pdf", "docx")
            for name, strategy in (("deterministic", "B"), ("semantic_advisory", "C"))
        },
        "parallel": worker("parallel"),
    }
    text = json.dumps(result, indent=1, ensure_ascii=False)
    print(text)
    if target:
        target.mkdir(parents=True)
        (target / "results.json").write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
