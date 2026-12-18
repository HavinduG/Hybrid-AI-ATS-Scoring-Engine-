# ADR-0003: Deterministic XY-cut reading order with row-layout handling

**Status:** accepted (Phase 2)

## Context
CVs mix full-width headers, sidebars, multi-column bands and title | date rows. Plain
`extract_text()` interleaves columns line by line (baseline CER ≈ 50 % on sidebar
templates). ML layout models were out of scope (no large model downloads).

## Decision
A geometric, deterministic recursive XY-cut over blocks: vertical gutters first, then
horizontal bands merged only when they preserve the same gutters; side-by-side short,
aligned, right-aligned or date-like items are read row by row; tables are ordered as
units; running headers/footers first/last per page. Thresholds live in the versioned
parsing config and were tuned on the validation split only.

## Consequences
Explainable and fast. Known failure modes (measured on the held-out split): pages
mixing rows and columns without clear gutters. Uncertain regions are reported (LAY-002)
rather than hidden.

## Addendum (Phase 2.1)

The XY-cut is kept. Config 1.1.0 adds, behind config switches (see ADR 0007):
* row pairing (title | date, organisation | location, date | title) before any cut;
* gutter evidence (a band with content on both sides, or ≥ 2 blocks per side) before
  merged bands count as columns;
* detection of a misaligned or right-aligned header row above columns;
* sub-columns inside one column (a date column within the main column);
* unruled grids read row by row, unless each column has its own heading or continues
  above or below;
* section headings after columns.

Known remaining weakness (held-out): band merging across a full-width gap that falls by
chance where both columns pause (docs/EVALUATION.md section 20).
