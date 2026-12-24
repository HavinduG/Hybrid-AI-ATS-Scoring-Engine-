"""Matching service: existing extraction results or documents in, match report out.

Loads the versioned config once. The taxonomy is the one the extraction service loaded,
so both sides always use the same skill ids.
"""

from __future__ import annotations

from datetime import date

from ats_engine.compatibility.probe import FileProbe
from ats_engine.core.config import Settings
from ats_engine.domain.document import ParsedDocument
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import CandidateJobMatchReport
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.config import MatchingConfig, load_matching_config
from ats_engine.matching.engine import MatchingEngine


class MatchingService:
    def __init__(
        self,
        settings: Settings,
        extraction: ExtractionService,
        config: MatchingConfig | None = None,
    ) -> None:
        self.extraction = extraction
        self.config = config or load_matching_config(
            settings.matching_config_dir, settings.matching_config_version
        )
        self.engine = MatchingEngine(self.config, extraction.taxonomy)

    def analyze(
        self,
        document: ParsedDocument,
        job: JobDescriptionInput,
        reference_date: date | None = None,
        *,
        probe: FileProbe | None = None,
    ) -> CandidateJobMatchReport:
        """Extract both sides and match them (parsed document). ``probe``: the file probe of the
        same file, so that evidence eligibility can see which text a reader cannot see."""
        ref = reference_date or self.extraction.config.reference_date or date.today()
        return self.engine.match(
            self.extraction.extract_cv(document, ref),
            self.extraction.extract_job(job, ref),
            ref,
            cv_text=document.normalized_text,
            job_text=job.text,
            document=document,
            probe=probe,
        )

    def analyze_text(
        self, cv_text: str, job: JobDescriptionInput, reference_date: date | None = None
    ) -> CandidateJobMatchReport:
        """Same for plain CV text."""
        ref = reference_date or self.extraction.config.reference_date or date.today()
        return self.engine.match(
            self.extraction.extract_cv_text(cv_text, ref),
            self.extraction.extract_job(job, ref),
            ref,
            cv_text=cv_text,
            job_text=job.text,
        )
