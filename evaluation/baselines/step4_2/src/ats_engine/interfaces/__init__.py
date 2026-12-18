"""Abstract component contracts (ports).

Each pipeline stage is an abstract base class so implementations (rule-based, ML,
optional LLM-assisted *extraction*) are swappable and independently benchmarkable.
Every component exposes ``info`` (name + version) which is recorded in reports so a
score can always be traced to the exact component versions that produced it.

Phase 2 implements the parsing ports (see ``ats_engine.parsing``).
"""

from ats_engine.interfaces.base import EngineComponent
from ats_engine.interfaces.extraction import (
    CVSectionClassifier,
    CVStructureExtractor,
    RequirementExtractor,
    SkillExtractor,
)
from ats_engine.interfaces.matching import EvidenceVerifier, RequirementMatcher, VerificationResult
from ats_engine.interfaces.parsing import (
    DocumentParser,
    LayoutAnalyzer,
    OCREngine,
    ScannedPageDetector,
    TextNormalizer,
)
from ats_engine.interfaces.scoring import (
    ATSCompatibilityScorer,
    JobMatchScorer,
    RecommendationGenerator,
)

__all__ = [
    "ATSCompatibilityScorer",
    "CVSectionClassifier",
    "CVStructureExtractor",
    "DocumentParser",
    "EngineComponent",
    "EvidenceVerifier",
    "JobMatchScorer",
    "LayoutAnalyzer",
    "OCREngine",
    "RecommendationGenerator",
    "RequirementExtractor",
    "RequirementMatcher",
    "ScannedPageDetector",
    "SkillExtractor",
    "TextNormalizer",
    "VerificationResult",
]
