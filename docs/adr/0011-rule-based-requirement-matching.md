# ADR-0011: Rule-based requirement matching with statuses, not scores

**Status:** accepted (Phase 4)

## Context

Later phases need requirement decisions that a person can check. Similarity percentages hide the reason for a decision and invite false precision.

## Decision

1. Each requirement gets one of eight statuses, with evidence, rule ids and an explanation. There are no percentages or weights.
2. Related skills are a separate status and never count as equivalent.
3. Durations are intervals. When dates cannot decide, the answer is `ambiguous`.
4. The length of a job is never reported as the length of a skill.
5. Occupations, education levels and fields come from explicit, versioned tables. Anything outside them is unknown, not guessed.
6. Missing or unread information is different from absence, and the difference survives into groups.
7. The engine is pure Python and independent of HTTP. The reference date is an input.

## Consequences

Decisions are reproducible and fast (about 2 ms), and errors can be traced to a rule. Coverage is limited to the tables and phrasings that were written down. Paraphrased duties stay undecided until semantic matching is added, which must add evidence and not override these rules.
