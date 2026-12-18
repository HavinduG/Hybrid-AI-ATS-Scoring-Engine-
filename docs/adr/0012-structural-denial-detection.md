# ADR-0012: Denials are recognised by structure, and the held-out result stands

**Status:** accepted (Phase 4); decisions 1 and 2 replaced by ADR-0013

## Context

The first Phase 4 held-out run scored 0% on negation. The engine compared text with a list of denial phrases, and the test split used one that was not listed. Denied skills were reported as confirmed, the most harmful error this engine can make.

## Decision

1. A denial is a negator, up to four modifiers, then a knowledge noun with a preposition ("no real exposure to X") or a verb of use close to the name ("haven't personally worked with X"). A denial may also follow the name ("X: none"). The old phrase list remains as a first step.
2. Guards: a verb of use must be within two tokens of the name, so "never built a release without Docker" is not a denial.
3. The held-out result is kept as the official Phase 4 result. The rerun is stored separately and labelled exposed.
4. ADR-0010 asks for a new held-out split after such fixes. A new split by the same author would repeat the same bias, so the next split should be written or labelled by someone else.

## Consequences

Phase 4 officially misses five targets. The corrected engine has no unexposed measurement yet.
