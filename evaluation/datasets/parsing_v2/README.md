# Parsing dataset v2 (`parsing-v2.0.0`, Phase 2.1)

Synthetic CV documents for measuring text extraction and reading order, built by
`evaluation/tools/generate_parsing_dataset_v2.py` (deterministic: the same command gives
the same files). Every candidate, organisation, address and contact detail is
fictional. Emails use `example.com/.org/.net`, phones use the reserved `555-01xx`
and `+44 20 7946 0xxx` ranges, and links point to `*.example.*`. No real CV and no
real person's data is included.

```powershell
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe evaluation\tools\generate_parsing_dataset_v2.py --splits development validation
.\.venv\Scripts\python.exe evaluation\tools\generate_parsing_dataset_v2.py --splits ocr
.\.venv\Scripts\python.exe evaluation\tools\generate_parsing_dataset_v2.py --splits test    # only after the freeze
```

Generating a split deletes and rebuilds only that split's folder; `manifest.json` keeps
the entries of the other splits.

## Splits

| Split | Unique documents | Drawing-order variants | Purpose |
|---|---|---|---|
| `development` | 24 (13 templates) | 32 | Diagnosing and fixing the parser |
| `validation` | 16 (9 templates) | 18 | Checking fixes; first run kept unchanged (see docs/EVALUATION.md) |
| `test` | 22 (11 templates) | 28 | **Held-out.** Generated only after the parser code and config 1.1.0 were frozen; evaluated once |
| `ocr` | 7 (7 templates) | 0 | OCR accuracy, evaluated only when Tesseract is installed |

Templates differ between splits (no template is shared by two splits), so the test split
measures layouts the parser was not tuned on. Persona numbering runs across splits, so
no candidate appears in two splits. A drawing-order variant always belongs to the same
split as its base document, and the same candidate is never split across splits.

## Producers (more than one generator)

| Producer | How | What it adds |
|---|---|---|
| `reportlab` | Direct PDF drawing; text operations are deferred and emitted in a chosen order | Exact geometry; drawing-order variants |
| `chromium` | HTML + CSS printed by headless Microsoft Edge (`--print-to-pdf`) | Browser text runs, CSS grid/flex layout, ligatures. Variants shuffle the DOM while CSS keeps the visual layout |
| `word` | python-docx document exported to PDF by Microsoft Word (COM, `ExportAsFixedFormat`) | Word's line breaking, font subsets, running headers/footers. Source `.docx` in `sources/` |
| `python-docx` | DOCX files (tables, section columns, text boxes) | DOCX path |
| `raster` | A reportlab page rendered by pypdfium2, rotated / noised / blurred, re-embedded as a JPEG page | Scanned and mixed pages (OCR) |

Edge and Word are only needed to **regenerate** those documents; the files are
committed. Nothing in the engine depends on them.

## Removing the drawing-order bias of v1

In parsing-v1, every reportlab document drew its text in reading order, so a parser that
simply followed the content stream (pypdf) scored 0% CER on clean PDFs. That measured the
generator, not the parser. In v2:

* **Variants with identical pixels and different drawing order.** For a base document,
  variants draw the same text operations in another order: `reverse`, seeded `random`,
  `right_first` (right column before left), `rows_across` (row by row across columns),
  `headings_last`, `dates_last`, `running_first_last` (running header/footer at a
  different stage), `table_column_major` (table cells column by column), and
  `dom_shuffled` for Chromium. Graphics are drawn identically. The automatic check
  `pixel_identical_to_base_page1` renders page 1 of base and variant and requires
  identical pixels.
* **Variants share the base document's ground truth** and are reported separately
  (`out_of_order_variants`); they are not counted as independent samples.
* **Base documents** still draw in logical order. A parser that follows the content
  stream scores well on them and badly on variants; the benchmark reports both.

## Ground truth

* Written by the generator **from the rendering specification** (the text it asked the
  renderer to draw, in the order a reader reads it), never from parser output.
* `expected_segments`: logical text segments in reading order. A paragraph that the
  renderer wraps is one segment.
* `critical_fields`: name, email, phone, job titles, organisations, date ranges,
  degrees, institutions, skills, certifications.
* `technical_terms`, `expected_hyperlinks`, `expected_layout_labels`,
  `expected_page_classes`, `ocr_required_pages`, `expected_status_without_ocr`.
* `ground_truth_origin = generated_from_spec`, `ground_truth_version = 2.0.0`.

### Review status (`review/`)

`evaluation/tools/build_review_kit.py` builds `review/review_manifest.csv` (and `.json`),
`review/expected/<doc_id>.txt` (numbered expected segments plus critical fields) and
`review/previews/<doc_id>-p<n>.png` (72 dpi page images).

| Status | Meaning |
|---|---|
| `generated` | Ground truth from the specification only, or an automatic check did not pass |
| `auto_verified` | All automatic checks passed: every expected word is in pypdf's text layer (Unicode-compatible comparison), the page count matches, variants are pixel-identical. **Not a human review** |
| `human_reviewed` | A person compared preview and expected text, and recorded their name, date and notes in the CSV |
| `rejected` | A person found an error (see notes) |

**No document has been reviewed by a person.** Only a person may set `human_reviewed` or
`rejected`; re-running the kit keeps those entries for unchanged files (same SHA-256).

## Remaining biases and limitations

* All documents are synthetic, built from 12 profession profiles and a small set of
  templates. Real CVs are more varied (design tools, icon fonts, exotic encodings).
* Base documents draw text in reading order (the variants address this, but the base
  numbers still favour content-stream parsers).
* Ground truth assumes one reading order. Some layouts (for example a sidebar next to the
  main column) have more than one defensible order; the dataset encodes "main header,
  then left-to-right columns", which matches the parser's design.
* Chromium and Word documents come from one machine's fonts (Windows fonts).
* The OCR set is small (7 documents) and its degradations are simulated.
* No DOCX drawing-order variants (DOCX has no geometry; order is document order).
* test2-011/012 (`rl_sidebar_left_grid`): after the generator fix described in
  docs/EVALUATION.md section 12, their narrow-sidebar skills "grid" is one column wide, although
  they keep the `unruled_table` category.
