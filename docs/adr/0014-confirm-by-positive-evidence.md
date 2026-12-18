# ADR-0014: Confirm by positive evidence, not by default

**Status:** accepted (Phase 5.0, step 4.2). Replaces the free-text default left open by ADR-0013.

## Context

A mention that no rule understood was treated as a claim. This caused 18 false confirmations among the
112 held-out cases of step 4.1.

## Decision

1. `statements.claims` must find a claim or the candidate's own activity. Otherwise the mention gets the
   context `unclassified`. Skills sections, tables, certifications and education keep their own rules.
2. Unclassified mentions and other people's work give `insufficient_information`
   (`config/matching/v1.1.0.yaml`), not `partial`: partial would credit skills that are not shown.
3. The final gate reads the sentence itself for matches proposed by a model. Similarity never confirms.
4. Text in a job or project entry without a stated subject is still read as the candidate's work.

## Consequences

Unknown wording in a summary is now safe. Confirmed precision on new cases rose from 61% to 79%, at the
cost of 21% abstention. Decision 4 is the main remaining source of false confirmations.
