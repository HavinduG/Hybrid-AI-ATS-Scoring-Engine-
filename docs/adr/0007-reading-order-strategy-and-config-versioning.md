# ADR-0007: Reading-order strategy selection and versioned layout behaviour

**Status:** accepted (Phase 2.1)

## Context

Phase 2's held-out run exposed reading-order errors in row layouts and in mixed row/column
pages (test-001/002, test-011/012). The parsing-v1 dataset could not tell a parser that
reads the layout from one that follows the order in which the file draws its text,
because every PDF drew its text in reading order. Phase 2.1 had to improve the layout
analysis, decide whether a hybrid of content-stream and geometric order is worth it,
and keep the Phase 2 results reproducible.

## Decision

1. **Every new behaviour is a versioned config switch.** Config `1.0.0` is immutable and
   does not set the new keys, so the current code reproduces Phase 2 exactly (checked over
   130 documents by `evaluation/tools/check_config_100_equivalence.py`). Config
   `1.1.0` (the new default) turns them on:
   * font-split word joining (`pdf.rejoin_font_splits`);
   * row pairing (`layout.row_pair_alignment_tolerance`, `row_pair_min_rows`);
   * column gutter evidence (`layout.column_min_support`), which also enables header-row
     detection, sub-columns inside a column and section headings after columns;
   * unruled-grid detection (`layout.grid_detection`);
   * the reading-order strategy (`layout.reading_order_strategy`);
   * dash line-break joining (`normalization.join_dash_line_breaks`).
2. **Content-stream order is recorded as evidence** (`RawBlock.content_order`) but is not
   used by default.
3. **Default strategy: `geometric`.** `content_stream` and `hybrid` remain selectable.
   `hybrid` uses observable signals only: it accepts the drawing order when it has no
   backward jumps and no more column switches than the geometric order. It never uses
   ground truth or per-document scores, and reports LAY-004 when it follows the drawing order.

## Rationale

* On development and validation (after fixes), geometric and hybrid were identical, so
  hybrid showed no measured gain. Geometric output does not depend on the drawing order
  (all variants identical to their base), and hybrid gives that up.
* Content-stream order is accurate only when the producer draws in reading order. That is
  true for the generators' base documents and false for the drawing-order variants (45%
  CER on the held-out variants).
* After the freeze, the held-out run showed hybrid better on base documents (1.11% vs
  3.40% CER) and slightly worse on variants (4.48% vs 4.08%). This was **not** used to
  change the decision (that would tune on the test split). It is a candidate for
  re-evaluation on new held-out data.

## Consequences

* New parsing behaviour needs a new config version. Old versions stay reproducible.
* Parser, analyser and normaliser versions are now 1.2.0 / 1.2.0 / 1.1.0.
* `RawBlock` has a new optional field, `content_order`.
