"""The two configuration sets the suite is run with.

A test that states what one version does selects that version here. Every other test uses
``Settings()``, so it follows the environment: run the suite once without ATS_* variables (the code
defaults, HISTORICAL) and once with ACTIVE exported (docs/EXPERIENCE_EVALUATION.md).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Final

from ats_engine.core.config import Environment, Settings
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService

ROOT: Final = Path(__file__).resolve().parents[1]
FIELDS: Final = ("extraction", "matching", "compatibility", "scoring")
HISTORICAL: Final = {
    "extraction_config_version": "1.0.0",
    "matching_config_version": "1.1.0",
    "compatibility_config_version": "1.1.0",
    "scoring_config_version": "2.2.0",
}
# Fixed sets, for tests that name a step. They do not move when the active versions do.
STEP_8_5: Final = {
    "extraction_config_version": "1.1.0",
    "matching_config_version": "1.3.0",
    "compatibility_config_version": "1.1.0",
    "scoring_config_version": "2.4.0",
}
EXPERIENCE: Final = {
    **STEP_8_5,
    "extraction_config_version": "1.2.0",
    "matching_config_version": "1.4.0",
    "scoring_config_version": "2.5.0",
}
# The committed example is the active configuration; .env itself is never read by tests.
ACTIVE: Final = {
    f"{f}_config_version": re.search(
        rf"^ATS_{f.upper()}_CONFIG_VERSION=(\S+)",
        (ROOT / ".env.example").read_text(encoding="utf-8"),
        re.M,
    ).group(1)  # type: ignore[union-attr]
    for f in FIELDS
}


def matching_service(versions: dict[str, Any]) -> MatchingService:
    settings = Settings(_env_file=None, environment=Environment.TEST, **versions)  # type: ignore[call-arg]
    return MatchingService(settings, ExtractionService(settings))
