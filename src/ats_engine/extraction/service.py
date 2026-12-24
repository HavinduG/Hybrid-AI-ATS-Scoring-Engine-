"""Extraction service: loads the versioned config and taxonomy once and runs extraction.

Independent of FastAPI and scoring. The taxonomy and config are loaded at construction
(application start-up), never per request. No model is downloaded: the rule-based engine
needs no statistical model at all.
"""

from __future__ import annotations

from datetime import date

from ats_engine.core.config import Settings
from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.document import ParsedDocument
from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult
from ats_engine.extraction.config import ExtractionConfig, load_extraction_config
from ats_engine.extraction.cv_extractor import CVExtractor
from ats_engine.extraction.dates import extended_dates
from ats_engine.extraction.jd_extractor import JobRequirementExtractor
from ats_engine.extraction.jd_statements import StatementRequirementExtractor
from ats_engine.extraction.taxonomy import Taxonomy, load_taxonomy


class ExtractionService:
    def __init__(
        self,
        settings: Settings,
        config: ExtractionConfig | None = None,
        taxonomy: Taxonomy | None = None,
    ) -> None:
        self.settings = settings
        self.config = config or load_extraction_config(
            settings.extraction_config_dir, settings.extraction_config_version
        )
        self.taxonomy = taxonomy or load_taxonomy(
            settings.taxonomy_dir, settings.taxonomy_version, settings.taxonomy_extra_sources
        )
        self.cv = CVExtractor(self.config, self.taxonomy)
        fixed = self.config.corrections is not None and self.config.corrections.job_statements
        self._dates = self.config.corrections is not None and self.config.corrections.experience
        reader = StatementRequirementExtractor if fixed else JobRequirementExtractor
        self.jobs = reader(self.config, self.taxonomy)

    def extract_cv(
        self, document: ParsedDocument, reference_date: date | None = None
    ) -> CVExtractionResult:
        with extended_dates(self._dates):
            return self.cv.extract(document, reference_date)

    def extract_cv_text(self, text: str, reference_date: date | None = None) -> CVExtractionResult:
        with extended_dates(self._dates):
            return self.cv.extract_text(text, reference_date)

    def extract_job(
        self, job: JobDescriptionInput, reference_date: date | None = None
    ) -> JobExtractionResult:
        return self.jobs.extract(job, reference_date)
