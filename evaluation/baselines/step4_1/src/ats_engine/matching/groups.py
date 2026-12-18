"""Logical requirement groups: AND, OR, minimum counts, nesting and alternatives.

Member decisions are never changed. Unknowns (``ambiguous`` / ``insufficient_information``)
propagate whenever they could change the outcome. Two members naming the same requirement
count once, so a redundant alternative cannot inflate a group.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from ats_engine.domain.job import GroupRelation, RequirementGroup
from ats_engine.domain.matching import LogicalGroupMatch, MatchStatus
from ats_engine.matching.base import MatchComponent

S = MatchStatus
_UNKNOWN: Final = frozenset({S.AMBIGUOUS, S.INSUFFICIENT_INFORMATION})


def _unknown_status(statuses: Sequence[MatchStatus]) -> MatchStatus:
    return S.INSUFFICIENT_INFORMATION if S.INSUFFICIENT_INFORMATION in statuses else S.AMBIGUOUS


def _weaker(statuses: Sequence[MatchStatus]) -> MatchStatus:
    """Outcome of a group that is not satisfied and whose unknowns cannot change that."""
    if S.CONFIRMED in statuses or S.PARTIAL in statuses:
        return S.PARTIAL
    return next((s for s in (S.RELATED, S.CONTRADICTION) if s in statuses), S.NOT_EVIDENCED)


def all_of(statuses: Sequence[MatchStatus]) -> MatchStatus:
    st = [s for s in statuses if s is not S.NOT_APPLICABLE]
    if not st:
        return S.NOT_APPLICABLE
    if all(s is S.CONFIRMED for s in st):
        return S.CONFIRMED
    if all(s is S.CONFIRMED or s in _UNKNOWN for s in st):
        return _unknown_status(st)
    weaker = _weaker(st)
    if weaker is not S.PARTIAL and _UNKNOWN & set(st):
        return _unknown_status(st)  # an unknown member could still make it partial
    return weaker


def any_of(statuses: Sequence[MatchStatus], need: int) -> MatchStatus:
    st = [s for s in statuses if s is not S.NOT_APPLICABLE]
    if not st:
        return S.NOT_APPLICABLE
    confirmed = sum(s is S.CONFIRMED for s in st)
    if confirmed >= need:
        return S.CONFIRMED
    unknown = sum(s in _UNKNOWN for s in st)
    if unknown and (confirmed + unknown >= need or _weaker(st) is not S.PARTIAL):
        return _unknown_status(st)
    return _weaker(st)


class LogicalGroupEvaluator(MatchComponent):
    name = "logical-group-evaluator"

    def evaluate(
        self,
        groups: Sequence[RequirementGroup],
        statuses: Mapping[str, MatchStatus],
        keys: Mapping[str, str] | None = None,
    ) -> list[LogicalGroupMatch]:
        """``keys`` maps a requirement id to its identity (same identity = same thing)."""
        by_id = {g.group_id: g for g in groups}
        keys = keys or {}
        done: dict[str, LogicalGroupMatch] = {}

        def visit(gid: str, path: tuple[str, ...]) -> LogicalGroupMatch:
            if gid in done:
                return done[gid]
            group = by_id[gid]
            problem = None
            members: dict[str, MatchStatus] = {}
            if len(path) >= self.config.groups.max_depth:
                problem = "nesting is too deep"
            for mid in group.member_ids:
                if mid in by_id:
                    if problem or mid in path or mid == gid:
                        problem = problem or "circular group reference"
                        members[mid] = S.AMBIGUOUS
                    else:
                        child = visit(mid, (*path, gid))
                        members[mid] = child.status
                        if any("circular" in w for w in child.warnings):
                            problem = "circular group reference"
                else:
                    members[mid] = statuses.get(mid, S.INSUFFICIENT_INFORMATION)
            result = self._decide(group, members, keys, problem)
            # A result computed inside a cycle depends on the entry point; every member of
            # a cycle is ambiguous, so caching it is safe.
            done[gid] = result
            return result

        for g in groups:
            visit(g.group_id, ())
        return [done[g.group_id] for g in groups]

    def _decide(
        self,
        group: RequirementGroup,
        members: dict[str, MatchStatus],
        keys: Mapping[str, str],
        problem: str | None,
    ) -> LogicalGroupMatch:
        order = list(S)  # the strongest decision represents a duplicated requirement
        distinct: dict[str, MatchStatus] = {}
        for mid, status in members.items():
            key = keys.get(mid, mid)
            if key not in distinct or order.index(status) < order.index(distinct[key]):
                distinct[key] = status
        st = list(distinct.values())
        confirmed = sum(s is S.CONFIRMED for s in st)
        need = group.min_count or 1
        warnings: list[str] = []
        if len(distinct) < len(members):
            warnings.append("members naming the same requirement were counted once")
        if problem:
            status, text = S.AMBIGUOUS, f"The group cannot be evaluated: {problem}."
            warnings.append(problem)
        elif group.relation is GroupRelation.ALL_OF:
            status = all_of(st)
            text = f"All {len(st)} requirements are needed; {confirmed} confirmed."
        elif group.relation is GroupRelation.AMBIGUOUS:
            both = {all_of(st), any_of(st, 1)}
            status = both.pop() if len(both) == 1 else S.AMBIGUOUS
            text = "The job description mixes 'and' and 'or'; " + (
                "every reading gives the same result."
                if status is not S.AMBIGUOUS
                else "the readings give different results."
            )
        else:
            status = any_of(st, need)
            if need > len(st):
                warnings.append("fewer distinct alternatives than the required number")
            text = f"At least {need} of {len(st)} alternatives needed; {confirmed} confirmed."
        return LogicalGroupMatch(
            group_id=group.group_id,
            relation=group.relation.value,
            min_count=group.min_count,
            member_ids=list(group.member_ids),
            member_statuses=members,
            distinct_satisfied=confirmed,
            status=status,
            priority=group.priority.value,
            explanation=text,
            warnings=warnings,
        )
