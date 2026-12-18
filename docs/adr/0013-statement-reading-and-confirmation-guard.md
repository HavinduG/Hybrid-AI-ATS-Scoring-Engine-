# ADR-0013: Read the whole statement, and guard every confirmation

**Status:** accepted (Phase 5.0, step 4.1). Replaces decisions 1 and 2 of ADR-0012.

## Context

Step 4 showed 10 of 17 denied skills reported as confirmed. Denials were found by phrase lists close to
the name, and anything not recognised counted as a claim.

## Decision

1. One module (`extraction/statements.py`) interprets the sentence around a name from word classes and
   clause boundaries. It records what a denial is limited to. An unknown negated verb is uncertain.
2. A guard (`matching/safeguards.py`) checks every confirmed decision last, and can only lower it.
3. Requirements that the job calls unnecessary get the priority `not_required`. Older frozen labels are
   not changed, so their priority score drops slightly.
4. spaCy stays out of the core: the same word classes would be needed on top of its parse.
5. The first held-out result stands, including the missed targets.

## Consequences

Known denials are handled, unseen ones only partly (74% recall). The default "unrecognised means
claimed" still exists in free text and is the main remaining risk.
