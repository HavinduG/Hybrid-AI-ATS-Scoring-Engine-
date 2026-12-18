from __future__ import annotations

from abc import ABC, abstractmethod

from ats_engine.domain.common import ComponentInfo


class EngineComponent(ABC):
    """Base for all pipeline components."""

    @property
    @abstractmethod
    def info(self) -> ComponentInfo:
        """Stable component name and semantic version (bump on behaviour change)."""
