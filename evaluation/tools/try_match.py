"""Print the match decisions for two plain-text files (development aid; local only).

.\\.venv\\Scripts\\python.exe evaluation\\tools\\try_match.py cv.txt job.txt
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from ats_engine.core.config import Settings
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService


def main() -> int:
    cv, job = (Path(p).read_text(encoding="utf-8") for p in sys.argv[1:3])
    settings = Settings()
    service = MatchingService(settings, ExtractionService(settings))
    report = service.analyze_text(cv, JobDescriptionInput(text=job), date(2026, 6, 30))
    for m in report.requirement_matches:
        print(f"{m.status.value:26} {m.priority:11} {m.requirement_text!r}\n    {m.explanation}")
    for g in report.group_matches:
        print(f"GROUP {g.relation} {g.member_ids} -> {g.status.value}: {g.explanation}")
    for w in (*report.warnings, *report.stuffing_flags):
        print("NOTE", w)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
