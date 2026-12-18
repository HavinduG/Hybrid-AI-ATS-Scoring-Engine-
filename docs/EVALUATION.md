# Parsing evaluation (Phase 2 and Phase 2.1)

> Phase 3 (information extraction) evaluation is documented separately in
> [EXTRACTION_EVALUATION.md](EXTRACTION_EVALUATION.md). The parsing results below are unchanged.

Part A (sections 1–10) is the Phase 2 evaluation, kept unchanged as it was reported.
Part B (sections 11–22) is the Phase 2.1 evaluation on the new dataset `parsing-v2.0.0`
and its new held-out test split.

# Part A: Phase 2

Results and method for the parsing and layout stage. All figures here were measured by
`evaluation/tools/run_parsing_benchmark.py` on the synthetic dataset `parsing-v1.1.0`
(Windows 11, Python 3.13.1, pdfplumber 0.11.11, pypdf 6.21.4, python-docx 1.2.0).
Raw results: `evaluation/benchmarks/results/parsing_parsing-v1.1.0_20261214T110119Z.json`;
generated report: `evaluation/metrics_reports/parsing_parsing-v1.1.0.md`.

> **Read this first.** The dataset is small (40 documents), synthetic, and its ground
> truth has **not been reviewed by a human**. These are measurements of this engine on
> these documents, not a general accuracy claim. OCR accuracy was **not measured**
> (Tesseract is not installed). A unit-test pass rate is not an accuracy figure.

## 1. Dataset

* 20 templates × 2 fictional personas = **40 documents** (28 PDF, 12 DOCX), 12 occupational
  domains. Generator: `evaluation/tools/generate_parsing_dataset.py` (deterministic,
  byte-identical on re-run). Details: [evaluation/datasets/README.md](../evaluation/datasets/README.md).
* **Validation (22 docs, 11 templates)**: used for development and threshold tuning.
* **Test (18 docs, 9 different templates)**: never used for tuning. Templates are
  disjoint from validation (e.g. right sidebar, three columns, row-based "modern" layout,
  header-table DOCX, two-column DOCX section, field-code hyperlinks).
* Categories: single/multi-column, sidebars, tables (ruled PDF, DOCX, nested), headers and
  footers, multi-page with running headers/page numbers, text boxes, hyperlinks (annotation,
  relationship and field-code), Unicode and technical terms, scanned (image-only) and
  mixed (text + scanned page) PDFs. Hard documents are included in every aggregate.
* Ground truth is generated **from the rendering specification** (what the generator
  drew, in the intended reading order), never from parser output. Every record is marked
  `ground_truth_origin: generated_from_spec`, `review_status: unreviewed`.

### Held-out protocol and its one breach

1. The test split was run **once** with parser 1.0.0. That result is frozen, unchanged,
   in `evaluation/benchmarks/results/heldout_first_run_parsing-v1.0.0.json`.
2. That run exposed failures (row layouts, three columns, complex order). The causes were
   reproduced with **two new validation templates** (`pdf_rows_compact`,
   `pdf_banded_columns`) and fixed there. No test document or test ground truth was edited.
3. The test split was then run again. **Post-fix test numbers are no longer a clean
   held-out estimate**, because the failure categories were seen. They are labelled
   "test (exposed)" below. The clean held-out figures are the first-run column.

## 2. Systems compared

| System | What it is |
|---|---|
| **Baseline (pdfplumber)** | `page.extract_text()` per page for PDF; python-docx paragraphs followed by all table cells for DOCX. This was the naive approach before Phase 2 |
| **Baseline (pypdf)** | `PdfReader.extract_text()` (content-stream order). PDF only. Benchmarked as the alternative dependency |
| **Improved** | The Phase 2 parser (blocks, layout analysis, reading order, normalisation), run in-process for metrics; the isolated path was checked to give identical output |

## 3. Metric definitions

Implemented in `src/ats_engine/evaluation/parsing_metrics.py` (unit-tested against
hand-computed values; a pure-Python fallback gives identical results without RapidFuzz).

| Metric | Definition |
|---|---|
| CER | Levenshtein(ref, hyp) / len(ref) over characters. **Not clipped**, so it can exceed 100% |
| WER | The same over whitespace tokens |
| Character accuracy | (N − substitutions − deletions) / N |
| Raw vs normalised | Raw: whitespace runs collapsed only. Normalised: also NFKC, quote/dash/bullet canonicalisation. Case and punctuation are kept |
| Critical-field recall | Share of critical fields (name, email, phone, links, job titles, organisations, dates, degrees, headings) found verbatim (normalised) in the output |
| Technical-term recall | Share of the persona's technical terms (`C++`, `.NET`, `CI/CD`, …) found verbatim |
| Completeness | Bag-of-words recall of reference tokens |
| Duplicate rate | Excess occurrences of reference words in the output / reference words |
| Reading order | Pairwise concordance of ground-truth segments that occur exactly once in both reference and output ("anchored" segments; the anchored share is reported) |
| Layout P/R/F1 | Over document labels: multi_column, tables, nested_tables, text_boxes, header_footer_text, images, hyperlinks, scanned_pages, mixed_content |
| Page-class accuracy | Predicted page class vs expected (text/scanned/mixed/…) |
| Status match | `status` equals the expected status without OCR |
| Repeatability | Two parses give identical `deterministic_view()` |
| Pooled | Corpus-level ratio (Σ edits / Σ reference length), which weights long documents more. Per-document values are in the JSON |

"Clean" means every document except scanned and mixed-scanned ones. **Target thresholds apply to clean documents.**

## 4. Results: main table

CER, WER and reading order are pooled. Validation and test are reported separately.

### Validation split (22 docs; used for development)

| Metric | Baseline (pdfplumber) | Baseline (pypdf, PDF only) | Improved | Target | Status |
|---|---|---|---|---|---|
| CER, clean (raw = normalised) | 9.56% | 0.00% | **0.00%** | < 1% | met |
| WER, clean | 10.42% | 0.00% | **0.00%** | < 2% | met |
| Critical-field recall, clean | 95.60% | 100% | **100%** | > 98% | met |
| Reading order, clean | 95.01% | 100% | **100%** | > 95% | met |
| Layout F1 (all 22) | n/a | n/a | **100%** (26 TP, 0 FP, 0 FN) | > 90% | met |
| Duplicate rate (mean) | 0.00% | 0.00% | 0.00% | n/a | n/a |
| CER, all docs incl. scanned | 16.26% | 10.32% (16 PDFs) | 7.41% | n/a | scanned docs unread without OCR |
| Failures / unexpected status | 0 / n/a | 0 / n/a | 0 / 0 | n/a | n/a |

### Test split, first held-out run (parser 1.0.0; clean held-out estimate)

| Metric | Baseline (pdfplumber) | Improved 1.0.0 | Target | Status |
|---|---|---|---|---|
| CER, clean | 19.29% | **6.02%** | < 1% | **not met** |
| WER, clean | 18.31% | **6.92%** | < 2% | **not met** |
| Critical-field recall, clean | 95.07% | **100%** | > 98% | met |
| Reading order, clean | 91.30% | **98.18%** | > 95% | met (min document 92.59%) |
| Layout F1 (all 18) | n/a | **97.06%** (33 TP, 2 FP, 0 FN) | > 90% | met |
| Duplicate rate | 0.00% | 0.00% | n/a | n/a |

(pypdf was added as a baseline after this run, so it has no first-run column.)

### Test split, after fixes (parser 1.1.0; exposed, not a held-out estimate)

| Metric | Baseline (pdfplumber) | Baseline (pypdf, PDF only) | Improved 1.1.0 | Target | Status |
|---|---|---|---|---|---|
| CER, clean | 19.29% | 0.00% (10 PDFs) | **1.97%** | < 1% | **not met** |
| WER, clean | 18.31% | 0.00% | **1.74%** | < 2% | met (exposed) |
| Critical-field recall, clean | 95.07% | 100% | **100%** | > 98% | met |
| Reading order, clean | 91.30% | 100% | **99.46%** | > 95% | met (min 95.32%) |
| Layout F1 (all 18) | n/a | n/a | **97.06%** (33 TP, 2 FP, 0 FN) | > 90% | met |
| CER, DOCX clean (6) | 20.10% | n/a | **0.00%** | < 1% | met |
| CER, PDF clean (10) | 18.80% | 0.00% | **3.15%** | < 1% | **not met** |
| CER, all 18 | 19.68% | 3.55% (12 PDFs) | 4.13% | n/a | n/a |

### By category (test, improved 1.1.0 vs pdfplumber baseline, CER normalised)

| Category | Docs | Baseline | Improved |
|---|---|---|---|
| Single column | 6 | 5.37% | 0.56% |
| Multi-column | 8 | 23.27% | 3.45% |
| Tables (DOCX) | 2 | 44.26% | 0.00% |
| DOCX | 6 | 20.10% | 0.00% |
| Mixed scanned (no OCR) | 2 | 23.17% | 23.17% |

Validation by category: single-column, multi-column, table and DOCX documents are all at
0.00% for the improved parser (pdfplumber baseline: 3.06%, 34.54%, 4.96% and 9.31%).

## 5. Where the improved parser is worse

Recorded on every run (`Documents where the improved parser is worse` in the report).

| Doc | Template | pdfplumber baseline | pypdf baseline | Improved 1.1.0 | Cause |
|---|---|---|---|---|---|
| test-001 | pdf_modern_rows | 0.00% | 0.00% | 1.66% (order 99.72%) | Single-column page with right-aligned items is classified multi-column (layout FP), and a few segments are read out of place |
| test-002 | pdf_modern_rows | 0.00% | 0.00% | 1.69% (order 99.60%) | Same |
| test-011 | pdf_complex_order | 28.94%* | 0.00% | 16.97% (order 95.32%) | Full-width rows alternating with two-column bands. Partly fixed in 1.1.0 (CER was 17–19% in the first run); the residual mis-grouping is not fully isolated |
| test-012 | pdf_complex_order | 24.19%* | 0.00% | 10.48% (order 97.88%) | Same |

\* Better than the pdfplumber baseline on CER but worse on reading-order concordance (baseline 97.72% and 98.46%), and worse than pypdf.

**Important interpretation.** pypdf extracts in content-stream order. The generator draws
text in reading order, so on this dataset the content stream *is* the reading order and
pypdf scores 0% on every clean PDF. That says more about the dataset than about pypdf:
real CVs made with design tools often draw sidebars, headers or text boxes out of order,
and the dataset has **no PDF whose drawing order differs from its reading order**. The
improved parser does not depend on drawing order (it uses geometry), but that advantage is
**unmeasured** here. On this dataset its PDF text quality is equal to pypdf (validation)
or worse (4 test documents). Its other outputs (blocks with geometry, tables, page
classes, findings, hyperlinks, spans) have no pypdf equivalent. pypdf was not adopted as
a runtime dependency (ADR-0002); a validation template with out-of-order drawing is the
first dataset addition recommended for Phase 2.x.

## 6. Scanned and mixed documents (no OCR)

| Docs | Expected | Result |
|---|---|---|
| val-009/010 (image-only) | `insufficient_extraction`; page class `scanned` | status and page classes correct (100%); CER 100%: nothing to read without OCR |
| test-009/010 (text + scanned page) | `partial`; page 2 `scanned` | status and page classes correct; CER 22.8–23.5% (the scanned page's text) |

With OCR enabled, all four report `ocr.state = unavailable` (Tesseract missing). **OCR
CER/WER, OCR overhead and OCR timing were not measured.** The OCR orchestration (page
selection, coordinate mapping, de-duplication with native text, confidence, timeouts,
page limits) is covered by tests with a scripted OCR engine.

## 7. Robustness, determinism, security

* **Failures:** 0 of 40 documents failed. Status matched the expected status for 40/40.
  Page classes matched for every page with an expectation.
* **Repeatability:** 40/40 documents produced identical `deterministic_view()` on two runs.
* **Isolation equivalence:** 40/40 documents identical between subprocess isolation and in-process.
* **Hyperlink recall:** 100% on documents with links (validation and test).
* **Security fixtures:** 23/23 behaved as expected through the isolated service (see
  [PARSING.md §10](PARSING.md) and `tests/security_fixtures.py`). No temp files remained.

## 8. Performance (development laptop, Windows 11, Python 3.13.1)

| Measure | PDF (28) | DOCX (12) |
|---|---|---|
| File size min / median / max | 58 / 100 / 150 KiB | 36 / 36 / 38 KiB |
| In-process parse mean / median / max | 77 / 80 / 129 ms | 16 / 16 / 18 ms |
| Peak Python allocation (tracemalloc), max | 1.9 MiB | 2.2 MiB |

* Subprocess-isolated parse (all 40, including process spawn): mean 908 ms, median
  917 ms, max 991 ms. Most of this is the `spawn` start-up of a fresh interpreter, not
  parsing. An earlier run on the same machine measured a mean of 1281 ms, so expect variance.
* Multi-page PDFs (2–3 pages): 65–85 ms in-process.
* tracemalloc counts Python allocations only, not native memory (pdfium, lxml), so it is
  a lower bound on memory use. Process RSS was not measured.
* **OCR overhead: not measured** (no Tesseract).

## 9. Not measured in Phase 2

* OCR accuracy, OCR overhead and OCR memory use (Tesseract not installed).
* Real-world CVs. The dataset is synthetic, and synthetic documents are cleaner than real ones.
* PDFs whose drawing order differs from their reading order, unruled PDF tables,
  right-to-left scripts, CJK text, and very long (>3 page) documents.
* Human review of the ground truth.
* Python 3.11, Linux/macOS (POSIX resource limits are implemented but untested here) and the Docker image.
* Process-level memory (RSS) and behaviour under concurrent load.

## 10. Reproduce

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev,parsing,eval]"
.\.venv\Scripts\python.exe evaluation\tools\generate_parsing_dataset.py   # optional: regenerate (byte-identical)
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe evaluation\tools\run_parsing_benchmark.py      # ~6 minutes; add --skip-isolated to skip the subprocess timing
.\.venv\Scripts\python.exe -m pytest tests\regression                      # validation-split regression thresholds
```

The benchmark writes a timestamped JSON file to `evaluation/benchmarks/results/` and a
Markdown report to `evaluation/metrics_reports/parsing_<dataset version>.md`.

# Part B: Phase 2.1

All Phase 2.1 figures come from `evaluation/tools/run_parsing_benchmark_v2.py`
(Windows 11, Python 3.13.1; library versions in
`evaluation/benchmarks/freeze/phase2.1.json`). Every document is **synthetic**, and no
ground truth has been **reviewed by a person** (147 of 147 pass the automatic checks,
which is not a human review). OCR accuracy was **not measured**, because Tesseract is not installed.
Text-extraction accuracy is not ATS scoring accuracy. No scoring exists yet.

## 11. Labels used below

| Label | Meaning |
|---|---|
| **independent** | Measured once on data never used for development or tuning (the new held-out test split) |
| **used for development** | Data that was examined to find and fix errors; numbers are optimistic |
| **exposed** | A former held-out split that was later used for fixes (Phase 2 test = Phase 2.1 regression set) |
| **synthetic** | All of the above: generated documents, not real CVs |
| **unavailable** | Not measured (stated why) |

## 12. Datasets and protocol

| Set | Documents | Role | Label |
|---|---|---|---|
| parsing-v1 validation | 22 | Phase 2 development data | used for development |
| parsing-v1 test | 18 | Phase 2 held-out, fixed in Phase 2 → **regression set** | exposed |
| parsing-v2 development | 24 unique + 32 drawing-order variants | Diagnosis and fixes | used for development |
| parsing-v2 validation | 16 unique + 18 variants | First run kept unchanged, then used for fixes | used for development (first run: see 15) |
| parsing-v2 **test** | 22 unique + 28 variants | Generated **after** the freeze, evaluated **once** | **independent** |
| parsing-v2 ocr | 7 | OCR accuracy | unavailable (no Tesseract) |

Protocol, in order:

1. Fixes were developed on parsing-v2 development, parsing-v1 validation and the exposed
   regression set.
2. The first validation run was recorded unchanged
   (`parsing_v2_pre_freeze_20261214T122019Z.json`). Validation errors were then fixed
   (header row above a right sidebar, a false grid in a three-column block, a section heading
   after columns, Word dash glyphs). From that point validation counts as "used for development".
3. The default reading-order strategy was chosen on development and validation only (section 17).
4. Parser code, config 1.1.0, thresholds and tools were frozen:
   `evaluation/benchmarks/freeze/phase2.1.json` records the SHA-256 of 57 files and 11 library versions.
5. The test split was generated. The generator failed on one test template (a skill
   name too wide for a 3-column grid in a narrow sidebar), and its grid code was fixed to use fewer
   columns when an item does not fit. Only the generator changed:
   `phase2.1-generator-fix.json` shows every engine file and the config identical to the freeze. No parser
   had been run on any test document at that point. In test2-011/012 the sidebar
   "grid" is therefore a one-column list, although both still carry the
   `unruled_table` category.
6. The held-out run was executed once:
   `evaluation/benchmarks/results/heldout_first_run_parsing-v2.0.0.json`
   (copy of `parsing_v2_heldout_first_run_20261215T053617Z.json`). Nothing was changed after it.
   Any later fix must mark the parsing-v2 test split as exposed.

Templates never appear in two splits, and no synthetic candidate appears in two splits.
Drawing-order variants stay in their base document's split.

## 13. Systems compared

| System | What it is |
|---|---|
| `pdfplumber` | `page.extract_text()` (DOCX: python-docx paragraphs, then tables) |
| `pypdf` | `PdfReader.extract_text()`: content-stream order (PDF only) |
| `phase2` | The frozen Phase 2 parser (`evaluation/baselines/phase2`, config 1.0.0), run in a separate process |
| `geometric` | Phase 2.1 parser, config 1.1.0, geometric reading order (**the default**) |
| `content_stream` | Phase 2.1 parser, blocks ordered by the order the file draws them |
| `hybrid` | Phase 2.1 parser: the drawing order when it is geometrically plausible, else geometric |

All Phase 2.1 variants share the same extraction, normalisation, findings and evidence;
only block order differs. CER and WER are pooled, unclipped Levenshtein rates on
evaluation-normalised text (as in section 3).

## 14. Main results (clean documents, normalised text)

"Clean" means native-text PDFs and DOCX. Scanned and mixed pages are reported separately
in section 19, because without OCR they score badly for every system.

| Metric | Phase 2 (exposed test, as reported) | Phase 2.1 Validation | Phase 2.1 New Held-Out | Target | Status |
|---|---|---|---|---|---|
| CER, all clean | 1.97% | 0.00% (first run 4.00%) | **3.40%** | < 1% | **Not met** |
| CER, clean PDF | 3.15% | 0.00% (first run 4.68%) | **3.79%** | < 1% | **Not met** |
| CER, DOCX | 0.00% | 0.00% | 0.00% | < 1% | Met (2 docs) |
| WER, all clean | 1.74% | 0.00% (first run 2.96%) | **3.23%** | < 2% | **Not met** |
| Critical-field recall | 100% | 100% | **100%** | > 98% | Met |
| Reading-order accuracy | 98.18%† | 100% (first run 98.08%) | **98.85%** | > 95% | Met |
| Layout-label F1 | 97.06%† | 98.5% | **97.7%** | > 90% | Met |
| Duplicate rate (max) | 0 | 0 | **0** | 0 | Met |
| Repeated parse identical | yes | yes | **22/22** | stable | Met |
| Drawing-order variants identical to base | not measured | 18/18 | **28/28** | consistent | Met |

Labels: Phase 2 column is *exposed* (the Phase 2 test after fixes); Phase 2.1 validation
is *used for development*; Phase 2.1 held-out is ***independent***. All are *synthetic*.
† Phase 2 first held-out run. Validation "first run" = the run before validation-driven fixes (12 clean PDFs, 14 clean documents).
Phase 2's own first held-out CER was 6.02% (all documents).

The held-out result is the honest estimate for unseen layouts: **about 3.4% CER on clean
synthetic documents, with 100% of critical fields found**. Development is at 0%, while
the first validation look (4.00%) and the held-out run (3.40%) are not. The fixes are
general, but new layouts still break the geometric reading order (section 20).

## 15. Parser comparison (new held-out test, clean documents, independent)

| Parser | CER | WER | Critical-Field Recall | Reading Order | Average Duration |
|---|---|---|---|---|---|
| pdfplumber baseline | 26.97% | 27.63% | 98.1% | 92.29% | 68 ms |
| pypdf baseline (18 PDFs only) | 0.01% | 0.15% | 100% | 100% | 23 ms |
| Phase 2 parser | 10.89% | 11.33% | 100% | 96.44% | 358 ms‡ |
| Phase 2.1 geometric (default) | **3.40%** | **3.23%** | 100% | 98.85% | 137 ms |
| Phase 2.1 content-stream | 0.00% | 0.00% | 100% | 100% | 143 ms |
| Phase 2.1 hybrid | 1.11% | 1.11% | 100% | 99.76% | 142 ms |

The same test split's **drawing-order variants** (28 documents, same text, different drawing order):

| Parser | CER | WER | Critical-Field Recall | Reading Order |
|---|---|---|---|---|
| pdfplumber | 34.17% | 34.13% | 97.3% | 91.36% |
| pypdf | 46.50% | 53.11% | 97.9% | 68.92% |
| Phase 2 | 14.04% | 14.26% | 100% | 95.89% |
| Phase 2.1 geometric | **4.08%** | **3.85%** | 100% | 98.77% |
| Phase 2.1 content-stream | 45.19% | 50.86% | 98.9% | 66.74% |
| Phase 2.1 hybrid | 4.48% | 4.25% | 100% | 98.75% |

‡ Phase 2 runs in a separate worker process that also builds its own service; its time
includes per-document parsing in that process, but not process start-up.

How to read this:

* **Base documents draw their text in reading order**, so content-stream parsers (pypdf,
  content_stream) look perfect on them. On the variants, where only the drawing order
  differs, they collapse (45–47% CER). Real CVs are produced by tools whose drawing
  order is unknown, so base-document numbers alone would reward the wrong strategy.
* **The geometric parser is the only one whose output does not depend on drawing order**:
  each of the 28 test variants gives text identical to its base document.
* Phase 2.1 geometric is about 3× better than Phase 2 on both base documents and variants,
  and 2.6× faster per document (the Phase 2 number includes its worker setup).
* Only the Phase 2.1 parsers (and Phase 2) attach page and bounding-box evidence to
  every text block (traceable share 100%); pdfplumber/pypdf plain text has none.

## 16. Drawing-order bias: what changed

In parsing-v1, every PDF was drawn in reading order, so pypdf scored 0% CER and the
dataset could not distinguish "reads the layout" from "follows the file". parsing-v2 adds
pixel-identical variants (reverse, seeded random, right column first, row by row across
columns, headings last, dates last, running header/footer first or last, table cells
column-major, shuffled DOM for Chromium), plus documents from three producers
(reportlab, headless Edge, Microsoft Word). See evaluation/datasets/parsing_v2/README.md.

## 17. Reading-order strategy (hybrid) decision

The selector may only use signals observable in the file: block geometry and the
content-stream order. It never uses ground truth, and never picks the best CER per document.
`hybrid` accepts the drawing order only when it has no backward jumps (up the same column,
up-and-left, or leftwards along a row) and switches columns no more often than the
geometric order. When the drawing order is used, finding LAY-004 says so. It is a
heuristic plausibility check, not an accuracy estimate.

Decision data (development + validation, after fixes; the test split was not used):
geometric and hybrid were **identical** on every aggregate (development clean 0.00% vs
0.00%, validation clean 0.00% vs 0.00%, variants 0.00% vs 0.00%). With no measured
gain, hybrid was rejected as the default: it makes the output depend on the drawing
order, which the metamorphic tests require not to matter. **Default: geometric.**
`content_stream` and `hybrid` stay available in config for evaluation.

After the freeze, the held-out run shows hybrid at 1.11% CER on base documents and 4.48% on
variants, versus 3.40% and 4.08% for geometric. Hybrid would have been better on base documents and
slightly worse on variants. **This was not used to change the default.** Changing it now would be tuning
on the test split. A future decision needs new held-out data.

## 18. Held-out results by category (geometric, independent)

| Category | Docs | CER | WER | Reading order | Critical recall |
|---|---|---|---|---|---|
| single_column | 6 | 0.00% | 0.00% | 100% | 100% |
| table (ruled) | 2 | 0.00% | 0.00% | 100% | 100% |
| header_footer | 2 | 0.00% | 0.00% | 100% | 100% |
| producer: Word | 2 | 0.00% | 0.00% | 100% | 100% |
| DOCX | 2 | 0.00% | 0.00% | 100% | 100% |
| row_layout | 10 | 2.35% | 2.38% | 99.04% | 100% |
| multi_page | 3 | 3.09% | 3.68% | 100% | 96.7% |
| producer: reportlab | 12 | 3.81% | 3.53% | 98.93% | 100% |
| producer: Chromium | 4 | 5.63% | 5.62% | 98.07% | 100% |
| mixed_row_column | 4 | 5.72% | 6.03% | 98.69% | 100% |
| sidebar | 6 | 7.68% | 7.20% | 97.27% | 100% |
| unruled_table§ | 2 | 10.91% | 9.24% | 96.69% | 100% |
| multi_column | 16 | 11.48% | 11.57% | 98.32% | 93.1% |

§ After the generator fix these two documents contain a one-column list, not a grid
(section 12). multi_column includes the scanned and mixed documents; the multi_page
critical-field loss also comes from the mixed (partly scanned) document.

## 19. Scanned and mixed documents (no OCR; unavailable)

Without Tesseract the image-only page of a scanned document has no text: CER 100%
for every system (test2-021), and status `ocr_required`, as designed. The mixed document
(test2-022: native page 1, scanned page 2) scores 9.21% CER for every system. These are not
reading-order errors. **OCR accuracy: unavailable.** The OCR set (7 documents: clean
300 dpi, low resolution, rotated, noise/blur, technical terms, multi-column, mixed)
and its runner exist, and the held-out run recorded OCR as "skipped". See
docs/OCR_SETUP_WINDOWS.md.

## 20. Remaining errors (held-out, diagnosed after the run, not fixed)

| Document(s) | CER | Cause |
|---|---|---|
| test2-003, test2-004 (two-column band, then full-width section) | 14.96%, 8.89% | A SKILLS / CERTIFICATIONS two-column band is followed by a full-width EXPERIENCE section whose first lines are short. Geometrically they look like the continuation of the left column, so the right column is read after them. Phase 2 makes the same error. Ambiguous from geometry alone until a later line crosses the gutter |
| test2-012 (sidebar with a skills list next to a main column) | 22.71% | A full-width horizontal gap happens to fall where both columns pause. The band above includes the sidebar's inner structure, the band below the main column's entries; band merging does not rejoin them, so sidebar and main column interleave. Same as Phase 2 |
| test2-014 (Chromium sidebar, date column inside the main column) | 21.96% | Same pattern: the main column switches to an inner date column below a coincidental full-width gap, and the two parts are not merged. test2-013 (same template) is correct |
| test2-021 / test2-022 | 100% / 9.21% | Scanned content without OCR |

All cases are reading-order errors: no text is lost or duplicated, and critical-field
recall stays at 100% on clean documents. Both patterns are band-merging decisions in
the XY-cut. A general fix (for example, merging bands when the same column edges
continue on both sides of a gap) needs new development data and a new held-out split.

## 21. Regression, determinism, metamorphic tests, security

* **Regression set** (parsing-v1 test, exposed): clean CER 0.00% (Phase 2 parser:
  1.97%). The four Phase 2 failures (test-001/002 modern rows, test-011/012 complex
  order) are at 0.00%, and synthetic regression tests reproduce their patterns
  (`tests/parsing/test_layout_v11.py`).
* **Config 1.0.0 is unchanged:** `check_config_100_equivalence.py` parsed 130 documents
  with the current code and config 1.0.0, and with the frozen Phase 2 parser. All 130 were
  identical (reading-order text, normalised text, status, layout labels).
* **Metamorphic tests** (`tests/parsing/test_metamorphic.py`):
  * exact invariance for drawing order (reverse, random), margins, vertical shift,
    gutter width, the date moved within its row, decorative graphics, metadata, and
    font size with proportional spacing;
  * semantic invariance for extra spaces inside lines.
* **Security:** all 23 security fixtures pass under process isolation (including the
  parse-timeout kill).

## 22. Performance (held-out run; development laptop, Windows 11)

| Measure | Value |
|---|---|
| Parse time, Phase 2.1 geometric, in process | mean 130 ms, median 109 ms, max 390 ms (22 docs, incl. scanned/mixed) |
| Clean documents only | mean 137 ms |
| Process isolation (spawned worker per document) | mean 1234 ms, median 1194 ms, max 1975 ms |
| Worker overhead (isolated − in process) | mean 1120 ms, median 1078 ms |
| Isolated vs in-process output | identical for 22/22 |
| Peak Python allocations (tracemalloc, one parse) | ≤ 3.0 MiB |
| Hybrid / content-stream cost over geometric | ≈ +5 ms (stream index and plausibility check) |
| OCR overhead | unavailable (no Tesseract) |

The worker overhead is mostly Python process start-up and imports under Windows
`spawn`. tracemalloc counts only Python allocations, not process RSS. On Windows the
parser memory limit is **not enforced** (see ARCHITECTURE.md), and only the timeout and
process-tree kill apply. The isolation timings in the two pre-freeze runs are invalid:
a benchmark bug ran both measurements in process. The bug was fixed before the freeze.

### Reproduce (Phase 2.1)

```powershell
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe evaluation\tools\generate_parsing_dataset_v2.py --splits development validation ocr
.\.venv\Scripts\python.exe evaluation\tools\run_parsing_benchmark_v2.py --label dev
.\.venv\Scripts\python.exe evaluation\tools\check_config_100_equivalence.py
.\.venv\Scripts\python.exe evaluation\tools\freeze.py verify phase2.1-generator-fix
.\.venv\Scripts\python.exe evaluation\tools\run_parsing_benchmark_v2.py --label rerun --datasets test ocr
.\.venv\Scripts\python.exe evaluation\tools\build_review_kit.py
```

Running the test split again reproduces the held-out numbers; it does not create a new held-out estimate.
