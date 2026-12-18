"""Information extraction contracts."""

from __future__ import annotations

from abc import abstractmethod

from ats_engine.domain.cv import CVExtractionResult, CVSection, SkillEntity
from ats_engine.domain.document import ParsedDocument
from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult
from ats_engine.interfaces.base import EngineComponent


class CVSectionClassifier(EngineComponent):
    """Identifies CV sections (experience, education, skills...) with char spans."""

    @abstractmethod
    def classify(self, document: ParsedDocument) -> list[CVSection]: ...


class SkillExtractor(EngineComponent):
    """Finds skill mentions and normalises them (e.g. against ESCO).

    Each returned skill must carry at least one evidence span. Repeated mentions in a
    single keyword list must be collapsed into one ``SkillEntity`` (``distinct_context_count``)
    so that keyword stuffing cannot inflate downstream scores.
    """

    @abstractmethod
    def extract(self, document: ParsedDocument, sections: list[CVSection]) -> list[SkillEntity]: ...


class CVStructureExtractor(EngineComponent):
    """Builds the full CV extraction result (profile, contact, warnings)."""

    @abstractmethod
    def extract(self, document: ParsedDocument) -> CVExtractionResult: ...


class RequirementExtractor(EngineComponent):
    """Extracts requirements from a job description and classifies required/preferred.

    An optional local LLM may assist *extraction* in later phases, but its output must
    be validated into ``JobRequirement`` objects with evidence spans; it never scores.
    """

    @abstractmethod
    def extract(self, job_description: JobDescriptionInput) -> JobExtractionResult: ...
