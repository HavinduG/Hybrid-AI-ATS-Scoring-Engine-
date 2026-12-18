# ADR-0004: Non-destructive, offset-preserving normalisation

**Status:** accepted (Phase 2)

## Decision
Normalisation only canonicalises representation (Unicode NFC, ligatures, spaces, bullets,
quotes/dashes, soft hyphens, line wrapping). It never changes case, stems, lemmatises,
strips punctuation or drops stop words, because those destroy technical terms (`C++`,
`C#`, `.NET`, `Node.js`, `CI/CD`) and evidence fidelity. Every normalised character maps
to an offset in the original block text, and the original is always kept.

## Consequences
Later phases can cite evidence in the original text exactly. Matching-oriented folding
(case, aliases) belongs to the extraction/matching phases, applied to copies.
