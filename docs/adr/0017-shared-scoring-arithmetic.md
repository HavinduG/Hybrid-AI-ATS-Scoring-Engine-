# ADR-0017: One arithmetic for two scores, with coverage and bounds

**Status:** accepted (Phase 7.1).

## Context

Two scores are needed. The Phase 1 configuration has rules that no longer exist, a fixed half credit for partial matches and
thresholds for semantic similarity. A single number also hides how much could not be checked.

## Decision

1. Both scores use the same pure functions and the same result model. They share no input and are never combined.
2. A new configuration version with its own schema. Version 1.0.0 stays as it is, and the API still loads it.
3. A category's weight is divided among its criteria. Open criteria stay in the coverage; what does not apply leaves it.
4. A value comes with coverage and bounds. Below a minimum coverage there is no value.
5. Open criteria are averaged out, not counted as zero. The bounds and the status `incomplete` show the difference.
6. Only `confirmed` can earn full credit. `partial` has no default number.
7. Findings that must not count have another type than findings that may.
8. A logical group is one unit. The matching engine's decision is final; progress is shown apart.
9. Unmet required units are listed next to the value. There is no cap.

## Rejected

* **Unknown = 0.** It punishes a CV for the limits of this engine.
* **A cap for missing requirements.** Any number would be arbitrary, and it would work like a rejection.
* **Migrating the API to 2.0.0 now.** No endpoint calculates a score, and the readiness answer is a contract.

## Consequences

An incomplete score can be higher than the final one would be, so it must always be shown with its coverage and bounds. Every number
is uncalibrated. Steps 7.2 and 7.3 only have to turn findings and units into criteria.
