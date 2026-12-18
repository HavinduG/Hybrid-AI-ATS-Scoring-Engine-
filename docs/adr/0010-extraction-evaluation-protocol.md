# ADR-0010: Extraction evaluation protocol

**Status:** accepted (Phase 3)

## Context

Extraction quality must be measured without fooling ourselves. No real CVs may be used without permission, and none may be scraped. The same author writes the engine and the synthetic data. Oracle-text accuracy is not application accuracy, and a held-out split stops being independent once you tune against it.

## Decision

1. **Synthetic data from structured specs, and gold from the spec.** The generator (`evaluation/tools/generate_extraction_dataset.py`) writes text, PDF, DOCX and annotations from the same spec. Gold labels, including skill statuses, come from the spec's own ledger. They are never derived from the engine's output, and annotations are never edited to match predictions.
2. **Splits with distinct roles.** dev is for tuning. val is examined before the freeze, and val-informed changes are documented. test is generated after the freeze, from its own seed and heading variants.
3. **Freeze before the held-out run.** `freeze.py record phase3 --profile phase3` hashes the engine, configurations, taxonomy, generator, baselines and runner, plus package versions. The held-out runner refuses to run unless the freeze verifies, and refuses to overwrite an existing result. The first held-out result is the result of record. Fixes found from it go into a later version with a new held-out split.
4. **Two modes and attribution.** Mode A (oracle text) isolates extraction. Mode B (PDF and DOCX through the real parser) measures the application. Skill misses present only in Mode B are attributed to parsing. Mode A figures are never reported as end-to-end accuracy.
5. **Baselines.** Baseline A (regex and exact dictionary) and Baseline B (spaCy PhraseMatcher and NER) are run on the same data with the same taxonomy.
6. **Honest labels.** Every reported number is labelled synthetic, not human-reviewed, not independent (same author), and, for test, exposed. A human-review manifest lists every document as `not_reviewed`. No document is claimed to be reviewed.

## Consequences

* The numbers show how well the engine handles the generator's patterns, and where it fails on unseen variants (held-out heading and grouping misses). They say nothing reliable about real-world CVs.
* Real, consented, reviewed data and an independent annotator are prerequisites for accuracy claims in later phases.
