"""Evidence eligibility: which CV text may support a matching decision (matching policy 1.2.0)."""

from ats_engine.eligibility.assessor import (
    EligibilityMap,
    EvidenceEligibilityAssessor,
    mask_document,
    mask_text,
)

__all__ = ["EligibilityMap", "EvidenceEligibilityAssessor", "mask_document", "mask_text"]
