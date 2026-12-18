# ADR-0008: Rule-based, evidence-first information extraction

**Status:** accepted (Phase 3)

## Context

Phase 3 must turn parsed CVs and job descriptions into structured data that later phases can match and score. The result must be explainable and reproducible, must never invent facts, and must run locally without cloud services, paid APIs, transformer models or LLMs. CVs and JDs are untrusted input.

## Decision

1. **Deterministic rules plus a versioned lexicon and taxonomy, not statistical models.**
   * Sections come from a heading lexicon plus layout cues.
   * Fields come from separator-aware segmentation.
   * Dates use bounded regular expressions.
   * Skills use a custom token matcher over the taxonomy.
   
   spaCy is used only as a comparison baseline, because its tokeniser splits `C#` and its tagger mis-reads `Go`. It is never loaded by the application.
2. **Evidence first.** Every entity carries `SourceEvidence`: a verbatim snippet, span, rule id and extractor version. Every span is validated at the end of extraction, and an invalid span is a bug that raises. DOCX evidence never claims coordinates.
3. **Occurrence context, then aggregation.** A skill's evidence status (demonstrated, certified, education or training, listed, uncertain, third party, learning, negated, conflicting) is derived from the contexts of its occurrences. It is never a single keyword hit. Related skills are never equivalents.
4. **Unknown over guessed.** Missing fields stay `null`, with an `uncertainty` note and an item status. Unreadable or OCR-needing documents give `partial` or `unavailable` results with warnings.
5. **Fixed reference date.** Duration and status logic take an explicit `reference_date`. Evaluation uses a constant one, never the system clock.
6. **Contact data is separate.** It is redacted at the API by default, never logged, and not part of the profile used for scoring.
7. **No parser changes.** Visual lines lost when the parser joins a block's lines are recovered in the extractor (`ExtractionText.from_document`), so the geometric parser and its frozen Phase 2.1 results stay unchanged.

## Consequences

* Behaviour is predictable, testable and auditable rule by rule. Coverage is limited to the patterns the rules know: new layouts or phrasings need new rules, and held-out evaluation shows where coverage ends.
* Accuracy on real CVs is unknown until real, reviewed data exists.
* Rules must be written with linear-time guarantees: bounded regular expressions, caps and deadlines. These are covered by security tests.
