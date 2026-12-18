"""Shared pieces of the matching components: versioning, evidence conversion, building."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, ClassVar, Final

from ats_engine.domain.common import ComponentInfo
from ats_engine.domain.cv import MentionQualifier
from ats_engine.domain.evidence import Evidence
from ats_engine.domain.job import JobRequirement
from ats_engine.domain.matching import (
    ComponentDescriptor,
    MatchEvidence,
    MatchMethod,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.matching.config import MatchingConfig

MAX_EVIDENCE: Final = 6  # stored per requirement; repetition adds nothing to a decision
_WORD_RE: Final = re.compile(r"[a-z0-9+#]+(?:[./][a-z0-9]+)*", re.I)


def words(text: str) -> list[str]:
    return _WORD_RE.findall(text.casefold())


def contains_phrase(haystack: list[str], phrase: list[str]) -> bool:
    """``phrase`` occurs in ``haystack`` as a contiguous token sequence."""
    n = len(phrase)
    return n > 0 and any(haystack[i : i + n] == phrase for i in range(len(haystack) - n + 1))


def dedupe(items: list[MatchEvidence]) -> list[MatchEvidence]:
    seen: set[tuple[int, int, str]] = set()
    out: list[MatchEvidence] = []
    for e in items:
        key = (e.span.start, e.span.end, "") if e.span else (-1, -1, e.snippet)
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out[:MAX_EVIDENCE]


class MatchComponent:
    """Name, version and config version of every matching component."""

    name: ClassVar[str]
    version: ClassVar[str] = "1.0.0"

    def __init__(self, config: MatchingConfig) -> None:
        self.config = config

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=self.name, version=self.version)

    @property
    def descriptor(self) -> ComponentDescriptor:
        return ComponentDescriptor(
            name=self.name, version=self.version, config_version=self.config.config_version
        )

    def evidence(
        self,
        items: Iterable[Evidence],
        *,
        record_id: str | None = None,
        context: str | None = None,
        cue: str | None = None,
        qualifier: MentionQualifier | None = None,
    ) -> list[MatchEvidence]:
        return [
            MatchEvidence(
                origin=e.origin,
                snippet=e.snippet,
                span=e.span,
                page_number=e.page_number,
                section=e.section,
                record_id=record_id,
                context=context,
                context_cue=cue,
                qualifier=qualifier,
                rule_id=getattr(e, "rule_id", None),
                component=self.name,
            )
            for e in items
        ]

    def build(
        self,
        req: JobRequirement,
        status: MatchStatus,
        explanation: str,
        rule: str,
        *,
        method: MatchMethod | None = None,
        evidence: list[MatchEvidence] | None = None,
        observations: list[MatchEvidence] | None = None,
        uncertainty: list[str] | None = None,
        **details: Any,
    ) -> RequirementMatch:
        return RequirementMatch(
            requirement_id=req.requirement_id,
            status=status,
            method=method,
            cv_evidence=dedupe(evidence or []),
            observations=dedupe(observations or []),
            jd_evidence=self.evidence(req.evidence),
            explanation=explanation,
            category=req.category.value,
            priority=req.priority.value,
            priority_basis=req.priority_basis.value,
            requirement_text=req.original_text,
            canonical_skill_id=req.canonical_skill_id,
            group_ids=list(req.group_ids),
            component=self.name,
            rule_ids=[rule],
            uncertainty=[*req.uncertainty, *(uncertainty or [])],
            **details,
        )
