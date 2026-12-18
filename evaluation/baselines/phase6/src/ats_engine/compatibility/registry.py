"""The rule registry. A rule is a pure function of a ``Context`` that returns a ``Finding``.

The code holds what a rule observes. Where it applies, its severity and its advice are in
the versioned configuration. No rule contains points or weights.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

from ats_engine.compatibility.context import Context, Finding
from ats_engine.domain.compatibility import CompatibilityCategory, RuleOutcome

Check = Callable[[Context], Finding]


@dataclass(frozen=True)
class Rule:
    rule_id: str
    name: str  # the property that a pass confirms
    description: str
    category: CompatibilityCategory
    problems: frozenset[RuleOutcome]  # the problem outcomes it can give
    root_cause: str  # default; a finding can name a more specific one
    limitations: str
    version: str
    evaluate: Check = field(repr=False)


RULES: Final[dict[str, Rule]] = {}
_OUTCOMES: Final = {"w": RuleOutcome.WARNING, "f": RuleOutcome.FAIL}


def rule(
    rule_id: str,
    category: CompatibilityCategory,
    name: str,
    *,
    can: str = "",
    cause: str = "",
    limits: str = "",
    version: str = "1.0.0",
) -> Callable[[Check], Check]:
    """``can``: "w" for warning, "f" for fail. The docstring is the rule's description."""

    def register(function: Check) -> Check:
        if rule_id in RULES:
            raise ValueError(f"duplicate rule id {rule_id}")
        RULES[rule_id] = Rule(
            rule_id=rule_id,
            name=name,
            description=" ".join((function.__doc__ or name).split()),
            category=category,
            problems=frozenset(_OUTCOMES[c] for c in can),
            root_cause=cause or rule_id.lower(),
            limitations=limits,
            version=version,
            evaluate=function,
        )
        return function

    return register


# Importing the modules fills the registry, in report order.
from ats_engine.compatibility.rules import files as _files  # noqa: E402, F401, I001
from ats_engine.compatibility.rules import text as _text  # noqa: E402, F401
from ats_engine.compatibility.rules import layout as _layout  # noqa: E402, F401
from ats_engine.compatibility.rules import content as _content  # noqa: E402, F401
from ats_engine.compatibility.rules import structure as _structure  # noqa: E402, F401
