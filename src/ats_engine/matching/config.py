"""Versioned matching configuration (``config/matching/vX.Y.Z.yaml``).

Strictly validated: unknown keys, unknown statuses, unknown qualification levels and
inconsistent tables are rejected at load time. The values are documented policy
choices, not calibrated parameters (``calibrated`` must be false until a calibration
study exists).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ats_engine.core.errors import ConfigurationError
from ats_engine.domain.cv import CertificationStatus, QualificationType, SkillEvidenceStatus
from ats_engine.domain.matching import MatchStatus
from ats_engine.scoring.config import SEMVER_RE

PosInt = Annotated[int, Field(gt=0)]
Positive = Annotated[float, Field(gt=0.0)]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# Skill evidence -> match status. Only statuses that are meaningful for a single skill
# may be used (a context policy can never produce "not_applicable").
_SKILL_RESULT = Literal[
    "confirmed", "partial", "related", "not_evidenced", "ambiguous", "insufficient_information"
]  # fmt: skip


class ContextPolicy(_Strict):
    """Maps an aggregated ``SkillEvidenceStatus`` to a match status."""

    demonstrated: _SKILL_RESULT
    certified: _SKILL_RESULT
    education_or_training: _SKILL_RESULT
    listed: _SKILL_RESULT
    uncertain: _SKILL_RESULT
    learning_only: _SKILL_RESULT
    third_party_only: _SKILL_RESULT
    negated_only: _SKILL_RESULT
    # Absent from v1.0.0. A mention without positive evidence is never confirmed by default.
    unclassified_only: _SKILL_RESULT = "insufficient_information"

    def status_for(self, evidence: SkillEvidenceStatus) -> MatchStatus:
        value = getattr(self, evidence.value, None)
        if value is None:  # conflicting: handled by contradiction detection
            raise KeyError(evidence.value)
        return MatchStatus(value)


class SkillPolicies(_Strict):
    technical: ContextPolicy  # technical skills, tools and domain knowledge
    soft: ContextPolicy  # soft skills: a claim alone is not demonstrated
    responsibility: ContextPolicy  # a skill named inside a responsibility statement


class RelatedSkillsConfig(_Strict):
    enabled: bool
    use_related: bool  # taxonomy "related" links
    use_parent: bool  # CV has a broader skill (parent) of the required one
    use_child: bool  # CV has a narrower skill (child) of the required one
    # Only these CV evidence statuses can support a "related" result.
    supporting_evidence: list[SkillEvidenceStatus]


class ExperienceConfig(_Strict):
    internships_count_toward_general: bool  # unless the JD says otherwise
    internship_inclusion_cues: list[str]
    part_time: Literal["count_with_note", "exclude"]
    unspecified_type: Literal["count_with_note", "exclude"]
    contract_and_freelance: Literal["count", "count_with_note", "exclude"]
    volunteer: Literal["exclude", "count_with_note"]
    explicit_cap_cues: list[str]  # max_years is a cap only with one of these cues
    role_associated_skill_duration: Literal["partial", "ambiguous"]


class ExperienceAnalysisConfig(_Strict):
    """Step 8.6: role relations, types of experience, dates of skill use, discrepancies."""

    title_aliases: list[Annotated[list[str], Field(min_length=2)]]  # the same job, other words
    # Fields that one title names: "web development" asks for a web developer, not any developer.
    field_titles: dict[str, str]
    below_title: list[str]  # before the title: "Assistant Accountant" is not yet an accountant
    other_job_after_title: list[str]  # after it: "Civil Engineer Assistant" is another job
    paid_cues: list[str]  # only paid work other than internships counts
    freelance_cues: list[str]
    volunteer_cues: list[str]
    project_cues: list[str]  # projects count, together with jobs
    # A stated length is in doubt when the dates allow less than it by more than this.
    discrepancy_months: Annotated[int, Field(ge=0, le=24)]


class SeniorityConfig(_Strict):
    # Ordered levels; a title's level comes from the first matching term.
    levels: dict[str, Annotated[int, Field(ge=0, le=10)]]
    default_level: Annotated[int, Field(ge=0, le=10)]  # titles with no seniority term


class OccupationFamily(_Strict):
    requirement_terms: list[str]  # phrases in a JD role ("software development")
    title_terms: list[str]  # words in a CV job title ("developer", "engineer")


class EducationConfig(_Strict):
    level_order: list[QualificationType]
    higher_level_satisfies: bool
    # Verbatim qualification names -> level (Sri Lankan and international).
    qualification_map: dict[str, QualificationType]
    field_families: dict[str, list[str]]
    implied_fields: dict[str, str]  # degree names that state their field (MBA)
    generic_fields: list[str]  # "Bachelor of Science": a degree name, not a field
    related_field_cues: list[str]
    equivalence_cues: list[str]  # "or equivalent": recorded, never resolved automatically

    @model_validator(mode="after")
    def _check(self) -> EducationConfig:
        if len(set(self.level_order)) != len(self.level_order):
            raise ValueError("education.level_order has duplicates")
        seen: dict[str, str] = {}
        for family, fields in self.field_families.items():
            for f in fields:
                if f in seen:
                    raise ValueError(f"field {f!r} is in two families: {seen[f]}, {family}")
                seen[f] = family
        return self


class CertificationConfig(_Strict):
    status_policy: dict[CertificationStatus, _SKILL_RESULT]
    generic_words: list[str]  # removed before name comparison ("certification")

    @model_validator(mode="after")
    def _complete(self) -> CertificationConfig:
        missing = set(CertificationStatus) - set(self.status_policy)
        if missing:
            raise ValueError(f"certification.status_policy lacks {sorted(missing)}")
        return self


class LanguageConfig(_Strict):
    level_order: list[str]  # normalized proficiency levels, low -> high
    level_terms: dict[str, str]  # verbatim term -> normalized level
    aliases: dict[str, str]  # alternative language names -> canonical name


class GroupsConfig(_Strict):
    max_depth: PosInt


class StuffingConfig(_Strict):
    max_occurrences_per_skill: PosInt  # more than this many listed mentions is flagged
    max_listed_skills_per_section: PosInt


class LimitsConfig(_Strict):
    max_requirements: PosInt
    timeout_seconds: Positive


_VisibilityKind = Literal["invisible", "same_colour", "low_contrast", "tiny"]


class HiddenTextConfig(_Strict):
    ineligible_kinds: list[_VisibilityKind]  # probe kinds that a reader cannot see
    uncertain_kinds: list[_VisibilityKind]  # probe kinds whose visibility is not established
    off_page: Literal["ineligible", "uncertain", "eligible"]
    covered_by_shape: Literal["ineligible", "uncertain", "eligible"]  # an opaque fill drawn over
    covered_by_picture: Literal["ineligible", "uncertain", "eligible"]  # transparency unknown
    tiny_font_size: Positive  # points: PDF blocks below this size are of kind "tiny"
    min_chars: PosInt  # shorter pieces are spacing or stray marks

    @model_validator(mode="after")
    def _disjoint(self) -> HiddenTextConfig:
        if set(self.ineligible_kinds) & set(self.uncertain_kinds):
            raise ValueError("a visibility kind cannot be both ineligible and uncertain")
        return self


class CopiedTextConfig(_Strict):
    min_line_words: PosInt  # shorter lines are judged only next to copied lines
    min_long_line_words: PosInt  # a copied line of this length is enough on its own
    min_shared_share: Annotated[float, Field(gt=0.0, le=1.0)]  # longest shared run / line words
    requirement_markers: list[str]  # phrases of a requirement list ("required", "nice to have")
    ownership_words: list[str]  # first words of a candidate statement ("built", "i", "my")


class KeywordCollectionConfig(_Strict):
    headings: list[str]  # section headings that announce a keyword collection
    min_run_skills: PosInt  # skill names in a row, separated by spaces only
    exempt_sections: list[str]  # CVSectionType values where lists are normal


class EligibilityConfig(_Strict):
    """Evidence eligibility (from matching policy 1.2.0). Absent: no evidence is excluded."""

    span_overlap: Annotated[float, Field(gt=0.0, le=1.0)]  # share of a span inside a region
    hidden_text: HiddenTextConfig
    copied_job_description: CopiedTextConfig
    keyword_collections: KeywordCollectionConfig
    # A requirement with one of these cues asks for practical use: a self-reported skill alone
    # gives `partial`. Requirements with a length of time are judged by their experience part.
    practical_cues: list[str]


class InterpretationConfig(_Strict):
    """Evidence interpretation (from matching policy 1.3.0). Absent: sentences are not re-read."""

    # Proficiency words and their order (1 basic … 4 expert). A requirement naming one level is
    # met by a stated level at least as high; see docs/EVIDENCE_INTERPRETATION.md.
    levels: dict[str, Annotated[int, Field(ge=1, le=4)]]
    # From this level up, a level must be stated: described use alone does not show it.
    stated_level_from: Annotated[int, Field(ge=2, le=4)]
    # Words that only praise: read as a level in the CV, never in a requirement.
    cv_only_levels: list[str]
    # Requirement words asking for a currently valid certificate, and CV words that state it.
    validity_required: list[str]
    validity_stated: list[str]
    # Requirement words that ask for experience rather than knowledge.
    experience_cues: list[str]


class MatchingConfig(_Strict):
    config_version: str
    description: str = ""
    calibrated: Literal[False]  # uncalibrated policy; never presented as measured
    limits: LimitsConfig
    skills: SkillPolicies
    related_skills: RelatedSkillsConfig
    experience: ExperienceConfig
    seniority: SeniorityConfig
    occupations: dict[str, OccupationFamily]
    education: EducationConfig
    certifications: CertificationConfig
    languages: LanguageConfig
    groups: GroupsConfig
    stuffing: StuffingConfig
    eligibility: EligibilityConfig | None = None  # absent before 1.2.0
    interpretation: InterpretationConfig | None = None  # absent before 1.3.0
    experience_analysis: ExperienceAnalysisConfig | None = None  # absent before 1.4.0

    @model_validator(mode="after")
    def _check_version(self) -> MatchingConfig:
        if not SEMVER_RE.match(self.config_version):
            raise ValueError("config_version must be MAJOR.MINOR.PATCH")
        return self


def load_matching_config(config_dir: Path, version: str) -> MatchingConfig:
    if not SEMVER_RE.match(version):
        raise ConfigurationError("Matching config version must be MAJOR.MINOR.PATCH.")
    path = config_dir / f"v{version}.yaml"
    if not path.is_file():
        raise ConfigurationError(f"Matching config version {version} not found.")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        config = MatchingConfig.model_validate(raw)
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigurationError(f"Matching config {version} is invalid: {exc}") from exc
    if config.config_version != version:
        raise ConfigurationError(f"Matching config v{version}.yaml declares another version.")
    return config
