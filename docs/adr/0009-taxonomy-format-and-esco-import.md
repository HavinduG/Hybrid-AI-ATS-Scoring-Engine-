# ADR-0009: Taxonomy format, restricted fuzzy matching and ESCO import

**Status:** accepted (Phase 3)

## Context

Skill extraction needs a vocabulary with canonical ids, aliases, ambiguity markers and a hierarchy. ESCO is the obvious large public source. However, it is broad: its labels include ordinary words. Its licence must be checked by the user, and it must not be downloaded automatically. Fuzzy matching helps with spelling variants, but over a large vocabulary it creates false positives.

## Decision

1. **A curated, versioned, human-readable taxonomy** (`data/taxonomy/curated/1.0.0/skills.psv`, pipe-separated, with a manifest). Flags `cs`, `amb`, `abstract` and `nofuzzy`, and alias prefixes `^`, `?` and `~`, make case sensitivity, ambiguity and deprecation explicit. The loader rejects duplicate slugs, unknown references and unmarked alias collisions.
2. **Ambiguous names need technical context.** Ambiguous names (`Go`, `R`, `C`, `Rust`, `PLC`) need a skills section, a skill label or a technical list neighbour. They are rejected in fixed non-skill patterns, such as "go to" or "Bank PLC".
3. **Fuzzy matching is restricted.** It applies only to long n-grams, only against long, unambiguous, fuzzy-allowed aliases with the same token count, only at similarity ≥ 92, and never from a role noun to an activity. The similarity is reported and never treated as accuracy. Fuzzy matching is never applied across the whole taxonomy.
4. **ESCO by reproducible manual import.** `python -m ats_engine.extraction.esco_import` converts a user-downloaded ESCO CSV into the same format. The conversion is deterministic, and the input checksum is recorded in the manifest. Imported records are `nofuzzy`, single-word labels are ambiguous, long labels are dropped, and curated aliases take precedence. Imported sources are enabled explicitly with `ATS_TAXONOMY_EXTRA_SOURCES`.

## Consequences

* The bundled vocabulary is small (276 records). Out-of-taxonomy skills are not extracted, which is visible as `skills_all` recall below `skills` recall.
* The ESCO import is tested only on a synthetic CSV. The project makes **no claim** that ESCO is integrated until the real export has been imported, reviewed and evaluated.
