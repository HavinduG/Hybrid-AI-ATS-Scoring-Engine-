# ADR-0006: Synthetic, specification-derived evaluation dataset with template-disjoint splits

**Status:** accepted (Phase 2)

## Decision
Evaluation documents are generated from fictional personas (reserved example domains and
fictional phone ranges) rendered through templates. Ground truth (text segments in
reading order, critical fields, technical terms, layout labels, page classes, expected
status) is derived from the rendering specification, never from parser output.
Validation and held-out test splits use **different templates**. Generation is
deterministic (fixed seeds, fixed ZIP timestamps, reportlab invariant mode). All ground
truth is marked `generated_from_spec` / `unreviewed` until a human reviews it.

## Consequences
* Ground truth is independent of the parser and fully reproducible, but synthetic
  documents are cleaner than real CVs; results are an upper bound for real-world quality.
* The first held-out run is frozen in `evaluation/benchmarks/results/`. After it exposed
  failures, fixes were developed on new *validation* templates; post-fix test numbers
  are reported as "test split, exposed".

## Addendum (Phase 2.1)

parsing-v2.0.0 adds three PDF producers (reportlab, headless Edge, Microsoft Word),
pixel-identical drawing-order variants that share their base document's ground truth
(never counted as independent samples, always kept in the same split), templates
disjoint across splits, and a held-out test split generated only after the code freeze
(`evaluation/benchmarks/freeze/`). Review status is tracked per document in
`evaluation/datasets/parsing_v2/review/review_manifest.csv`. Automatic checks are kept
separate from human review, and no human review has been done.
