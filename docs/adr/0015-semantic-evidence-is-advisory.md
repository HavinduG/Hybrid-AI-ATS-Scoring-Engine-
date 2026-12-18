# ADR-0015: Semantic evidence is advisory and separate

**Status:** accepted (Phase 5.0, step 9).

## Context

The rules miss paraphrased duties. MiniLM finds them, but it ranks denials, learning and wrong amounts just as
high, and neither a Cross-Encoder (step 8) nor an NLI model (step 8.1) could sort that out.

## Decision

1. The rules make the whole report first. The semantic step only adds a `semantic` object and is off by default.
2. No similarity threshold. Similarity is a raw cosine that orders passages for a reader.
3. What the rules found is always listed, also when it is outside the top 10.
4. An experimental status is a separate field, behind its own switch, and needs the unchanged confirmation guard.
5. If the step fails, the report stays complete and says why. Nothing is downloaded.
6. `ats_engine.semantic` holds the one implementation; experiments import it, and it never imports them. The
   rejected models stay in `evaluation/` and cannot be switched on.

## Consequences

Existing answers are unchanged. Semantic retrieval corrects none of the rules' mistakes. The experimental
status currently adds nothing: its first version made one change in 745 reports, and that was wrong.
