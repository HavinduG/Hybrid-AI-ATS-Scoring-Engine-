# Document parsing and layout analysis (Phase 2, updated in Phase 2.1)

**Phase 2.1:** the default parsing config is now `1.1.0` (`ATS_PARSING_CONFIG_VERSION`).
Component versions: parser 1.2.0, layout analyser 1.2.0, normaliser 1.1.0. Config `1.0.0`
is unchanged and still reproduces the Phase 2 output exactly. Every Phase 2.1 behaviour is
behind a key that 1.0.0 does not set (ADR-0007). The Phase 2.1 changes are listed in
section 5a. Measured results are in [EVALUATION.md](EVALUATION.md), Part B.

This document describes how a CV becomes a `ParsedDocument`: text in reading order,
normalised text, structured blocks with source references, and layout diagnostics. **No
score is produced at this stage.** Layout findings are diagnostic only.

## 1. Supported formats

| Format | Library (licence) | Notes |
|---|---|---|
| PDF (text layer) | pdfplumber 0.11 (MIT) on pdfminer.six (MIT) | Single/multi-page, single/multi-column, tables, headers/footers, hyperlinks, images, Unicode |
| PDF (scanned / image-only) | pypdfium2 (Apache-2.0/BSD) renders pages; Tesseract via pytesseract (Apache-2.0), **opt-in** | OCR is disabled by default |
| DOCX | python-docx 1.2 (MIT) + lxml, plus direct OOXML walking | Body, tables, nested tables, headers/footers, text boxes, content controls, hyperlinks, numbering |
| Legacy `.doc`, `.docm` (macro-enabled), RTF, images | **Rejected** (`unsupported_file_type`) | Never opened |

PyMuPDF was considered and **not adopted** because of its AGPL-3.0 licence (see
[ADR-0002](adr/0002-pdf-library-selection.md)). pypdf was benchmarked as a second PDF
baseline (evaluation only; not a runtime dependency).

## 2. Pipeline

```
upload bytes
  ─► security.validate_upload            size, extension, magic bytes, DOCX ZIP structure
  ─► secure_temp_file                    random dir, fixed name, always deleted
  ─► run_isolated (spawned worker)       hard timeout; kills the worker's process tree
        DocumentParser.extract           PdfPlumberParser | PythonDocxParser  → ExtractedDocument
        PageContentDetector.classify     text / scanned / mixed / empty / insufficient_text
        [OCREngine.recognize]            only pages/regions that need it, only if enabled
        XYCutLayoutAnalyzer.analyze      reading order + findings              → LayoutAnalysis
        UnicodeLayoutNormalizer          per-block, offset-preserving
        assemble                         spans into reading_order_text / normalized_text
  ─► ParsedDocument (validated: spans must match the texts exactly)
  ─► ensure_usable                       maps unusable results to precise error codes
```

`DocumentParsingService` (in `parsing/service.py`) has no FastAPI dependency; the API
route only reads the upload, calls the service in a thread pool behind a concurrency
semaphore, and logs privacy-safe metadata.

## 3. PDF parsing

1. **Open safely.** Encrypted → `password_protected`; unparseable → `malformed_document`.
2. **Page limit before page processing.** The page count is read from the document
   catalogue (`/Pages /Count`, with a bounded fallback walk). More than `ATS_MAX_PAGES`
   → `page_limit_exceeded` before any page content is interpreted.
3. **Per page:** `max_chars_per_page` guard; raw text in content-stream order
   (`use_text_flow`) is kept as `raw_text`; characters are de-duplicated (fake-bold
   double printing) with a 1pt tolerance.
4. **Tables** (`find_tables`, ruled tables with ≥2 rows and ≥2 columns) become `Table`
   objects and one `RawBlock` per cell (`pdf_table` method). Words inside a table region
   are excluded from free text, so **table text is never extracted twice**.
5. **Words → lines → segments → blocks.** Lines are grouped by vertical centre;
   a line is split into segments at gaps wider than `segment_gap_ratio × font size`
   (column gutters, right-aligned dates). Segments merge vertically into blocks when the
   gap, horizontal overlap, font size and weight are compatible. Each bullet/numbered
   item starts a block. **Row cells** (short segments sharing a line, e.g. title | date)
   never merge vertically, and a short bold/capitalised heading does not absorb the line below it.
6. **Glyphs without a Unicode mapping** (`(cid:N)`) become U+FFFD and are counted; they
   are never guessed.
7. **Running headers/footers:** text repeated at the same vertical position on ≥2 pages
   (digits normalised) inside the top/bottom band, or page-number patterns, is labelled
   `header`/`footer`. The text is kept once per page (genuine repetition is not removed).
8. **Hyperlinks** (URI annotations) with anchor text and the block they overlap most.
9. **Images:** bbox, page-area ratio, classification (decorative / content / full page).
10. **Diagnostics:** hidden text (white or < 4pt: LAY-070), overlapping words (LAY-060),
    letter-spaced text (LAY-050), page failures (LAY-090).

Block ids are deterministic: `p{page}-b{nnnn}`, `p{page}-t{t}-r{r}-c{c}` (table cells),
`p{page}-ocr{region}-{nnn}` (OCR).

## 4. DOCX parsing

* **Safety scan first:** any `<!DOCTYPE` / `<!ENTITY` in an XML part → rejected (no
  entity expansion, no XXE); XML parts over `ATS_MAX_DOCX_XML_PART_BYTES` → rejected;
  macro-enabled main part → rejected. VBA projects, embedded objects and ActiveX parts are
  reported as unsupported and **never executed or opened**. External relationships
  (linked images, remote templates) are **never fetched**.
* **Document order is preserved:** the body is walked element by element, so
  paragraphs and tables appear in their real sequence (not "all paragraphs, then all
  tables"). Headers come first and footers last (deduplicated across sections).
* **Structure:** headings (style `Heading N`, `Title`/`Subtitle`, or outline level),
  list markers computed from the numbering definitions (bullets → `•`, decimal, letters,
  roman, with counters), tables with `gridSpan`/`vMerge`, nested tables (limit
  `ATS_MAX_DOCX_TABLE_NESTING`), content controls (`w:sdt`), inserted revisions
  (deleted text is excluded), field-code hyperlinks (`HYPERLINK` instructions are not
  emitted as text), symbols, tabs and breaks.
* **Text boxes** (`w:txbxContent`) become `text_box` blocks placed right after their
  anchor paragraph. With `mc:AlternateContent`, only one branch is read (Choice, else
  Fallback), so **text boxes are never duplicated**.
* **No fabricated geometry:** DOCX has no reliable pagination, so `page_count`,
  `page_number` and `bbox` are `null`. Section column counts (`w:cols`) are reported as
  metadata (LAY-001) without inventing positions.

## 5. Layout analysis and reading order

`XYCutLayoutAnalyzer` is independent of the parsers and works on `RawBlock` geometry.

* **Recursive XY-cut.** A region is split vertically when a gutter ≥ `min_column_gap`
  runs through the whole region (columns, read left to right); otherwise it is split
  into horizontal bands, and adjacent bands are merged when they share the same interior
  gutters (so columns interrupted by spacing stay together).
* **Full-width content above/below columns** ends up in its own band and is read in
  vertical order, before or after the columns.
* **Band merging is conservative:** a band joins a column group only if every gutter of
  the group survives in it and the band has no column structure of its own; a trailing
  single-line band set apart from the columns above (a section heading) is moved to the
  content that follows.
* **Row layouts:** when one side of a split consists of short single-line items aligned
  with lines on the other side and is right-aligned or date-like (title | date,
  organisation | location), the region is read **row by row** (LAY-003), not as columns.
* **Tables** are ordered as one unit (cells row-major). Running headers come first and
  footers last on each page.
* **Ambiguity:** multi-line blocks side by side without a gutter → LAY-002 (warning).

### 5a. Phase 2.1 additions (config 1.1.0)

Each item addresses a root cause found in the Phase 2 held-out run or in the parsing-v2
development and validation data. None uses document identifiers, template names, expected
text or fixed coordinates. They use only geometry (edges, gaps, alignment, vertical
overlap), block types (headings) and font size or weight.

| Change | Root cause it addresses | Config key |
|---|---|---|
| **Row pairing:** a short single-line item at the region's right edge (or a date at its left edge) is joined with the item beside it, when ≥ 2 such rows exist, one has a date, and nothing else sits in that strip | test-011/012: a right-aligned date became a third "column" when the row joined a two-column band | `layout.row_pair_alignment_tolerance`, `row_pair_min_rows` |
| **Gutter evidence:** merged bands form columns only if one band has content on both sides of the gutter, or each side holds ≥ 2 blocks | test-001/002: a centred contact line and a left heading "shared" a gutter, so a single-column page was split into two columns | `layout.column_min_support` |
| **Header row above columns:** a top band whose content beside the first column does not start at the column's left edge (far right, or right-aligned) is read before the columns | Name / contact header above a sidebar was split into the sidebar's columns | (gutter evidence) |
| **Sub-columns inside a column:** a band may add a gutter inside one column when it continues both sides of the kept gutter | A date column inside the main column broke a sidebar layout into bands | (gutter evidence) |
| **Section heading after columns:** a heading set apart from the columns by more than their usual spacing, followed by content crossing the gutter, starts the next section | A heading under a three-column block was read as the end of column 1 | (gutter evidence) |
| **Unruled grids:** runs of ≥ 2 rows of short single-line items at the same x positions are read row by row, unless each column has its own (larger or bolder) heading, or a column continues directly above or below | Skill grids read column by column, and side-by-side lists read row by row | `layout.grid_detection` |
| **Font-split words:** words pdfplumber split only because the font changed inside them (gap < `word_x_tolerance`) are joined | Word embeds "–" in another font subset: "2017 – 2020" | `pdf.rejoin_font_splits` |
| **Dash line breaks:** a line ending in a dash attached to a word or number is joined without a space | Word wraps after "2014–": "2014– 2017" | `normalization.join_dash_line_breaks` |
| **Reading-order strategy:** `geometric` (default), `content_stream` or `hybrid` | Measured comparison, ADR-0007 | `layout.reading_order_strategy` |

PDF blocks also record `content_order`, the position of their first glyph in the page's
content stream (the drawing order). It is evidence only, and is used for ordering only by the
non-default strategies. LAY-004 (info) reports when `hybrid`/`content_stream` followed the
drawing order.

**Invariance** (tests/parsing/test_metamorphic.py): with the geometric strategy, output
is byte-identical regardless of drawing order, margins, vertical position, gutter width,
date position within its row, decorative graphics, metadata, and proportional font
scaling. Extra spaces inside lines change only the raw text (semantic invariance).

### Findings

Every finding has a unique `rule_id`, a category, severity, explanation, evidence
(snippets with page/block references), page and block references, a confidence and
limitations. Findings **never deduct points**; a multi-column CV that is extracted
correctly is not "incompatible".

| Rule | Meaning |
|---|---|
| LAY-001 | Multi-column layout (PDF geometry or DOCX section columns) |
| LAY-002 | Uncertain reading order (side-by-side blocks without a gutter) |
| LAY-003 | Row layout read row by row (including paired rows and unruled grids) |
| LAY-004 | Reading order follows the file's drawing order (non-default strategies only) |
| LAY-010 / LAY-011 | Content images / decorative images |
| LAY-020 / LAY-021 | Tables / nested tables |
| LAY-030 | Text boxes |
| LAY-040 | Header/footer text (warning when it contains contact details) |
| LAY-050 | Letter-spaced text |
| LAY-060 | Overlapping text |
| LAY-070 | Hidden (white / tiny) text |
| LAY-080 / LAY-081 | Scanned pages / mixed pages |
| LAY-085 / LAY-087 | Empty pages / pages with very little text |
| LAY-086 | Corrupted or unmapped characters |
| LAY-088 | Low OCR confidence |
| LAY-090 | A page failed to parse |
| LAY-095 | No headings detected in a long document |
| LAY-099 | Unsupported elements (embedded objects, linked images, charts, …) |

## 6. Scanned-page detection

Per page, from `PageMetrics` (native characters, image coverage, largest image ratio):

| Class | Rule (config `scanned_detection`) | Needs OCR |
|---|---|---|
| `text` | ≥ `min_text_chars` native characters, no large image | no |
| `mixed` | ≥ `min_text_chars` and an image ≥ `mixed_min_image_ratio` of the page | yes (image regions only) |
| `scanned` | < `min_text_chars` and image coverage ≥ `scanned_min_image_coverage` | yes (full page) |
| `empty` | no characters, no images | no |
| `insufficient_text` | few characters, no large image | no: **low text is not automatically "scanned"** |

Images below `decorative_max_image_ratio` (logos, icons) never make a page mixed.

## 7. OCR (optional)

* Disabled by default (`ATS_OCR_ENABLED=false`). When disabled and pages need OCR, the
  result says so (`ocr.state = disabled`, LAY-080/081) and an image-only CV returns
  `ocr_required` instead of an empty "success".
* Requires a **separately installed Tesseract binary**; nothing is downloaded
  automatically. Windows: install the UB Mannheim build and set
  `ATS_TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe`. Missing binary →
  `ocr.state = unavailable` and HTTP 503 `ocr_unavailable` for image-only CVs.
* Only scanned pages (full page) and the large image regions of mixed pages are
  rendered (pypdfium2, `ocr.dpi`, default 300) and recognised, up to `ATS_OCR_MAX_PAGES`
  within `ATS_OCR_TIMEOUT_SECONDS` (and the overall parse deadline).
* OCR words are mapped back to PDF coordinates; words overlapping native text lines
  (≥ `dedupe_overlap_ratio`) are dropped, so **OCR never duplicates embedded text**.
* OCR blocks carry `source = ocr`, `extraction_method = ocr` and a confidence; page and
  document mean confidence are reported. States: `disabled`, `not_required`, `applied`,
  `partial`, `unavailable`, `failed`, `timeout`, `not_supported` (DOCX images).
* **OCR accuracy has not been measured** (Tesseract is not installed in the development
  environment). The orchestration is tested with a scripted engine. A synthetic OCR
  evaluation set and runner exist. Setup and measurement steps for Windows:
  [OCR_SETUP_WINDOWS.md](OCR_SETUP_WINDOWS.md).

## 8. Normalisation (non-destructive)

`UnicodeLayoutNormalizer` (`parsing/normalization.py`) keeps the original text and a
per-character offset map back into it (`NormalizedText.source_span`). It applies NFC
composition per grapheme cluster, expands ligatures, maps exotic spaces/tabs to a space,
removes zero-width and control characters, canonicalises bullets to `•`, quotes and
hyphen variants, removes soft hyphens (joining across a line end), keeps hard hyphens,
joins wrapped lines (but never before a list item), and collapses runs of spaces. With
config 1.1.0 (normaliser 1.1.0), a line ending in a hyphen, en dash or em dash attached to
a letter or digit is joined without a space ("2014–" + "2017" → "2014–2017"). A dash after
a space stays a separator.

It does **not** lower-case, stem, lemmatise, strip punctuation or remove stop words.
`C++`, `C#`, `.NET`, `ASP.NET`, `Node.js`, `Next.js`, `React.js`, `CI/CD`, `REST API`,
`TCP/IP`, `Python 3.11`, `ISO 27001`, `AWS` and `PostgreSQL` are preserved exactly
(unit-tested).

## 9. Output and evidence traceability

`ParsedDocument` contains: `document_id` (`doc-` + first 16 hex chars of SHA-256),
source metadata, `status` (`success | partial | failed | unsupported |
insufficient_extraction`), `page_count` (PDF only), `raw_text` (extraction order),
`reading_order_text`, `normalized_text`, `blocks`, `tables`, `hyperlinks`, `images`,
`pages` (classification, OCR per page, column count), `layout` summary, `findings`,
`ocr` status, `completeness` indicators, `warnings`, `limitations` and `processing`
(parser/normaliser/analyser/config versions, isolation mode, duration).

Each `TextBlock` records document id, block id, page, structural element (`body`,
`header`, `footer`, `table_cell`, `text_box`), block type, original and normalised text,
bbox (PDF only), font, reading-order index, column index, character spans into
`reading_order_text` and `normalized_text`, extraction method, source (native/OCR), OCR
confidence and parser version. The schema **rejects** a document whose spans do not
reproduce the block texts exactly. `completeness` values are heuristics flagged
`is_estimate: true`; they are **not** measured accuracy. `deterministic_view()` excludes
timing so repeated parses compare identical.

## 10. Security and resource limits

| Limit | Setting (default) | Enforced where |
|---|---|---|
| Upload size | `ATS_MAX_UPLOAD_BYTES` (10 MiB) | Streaming read in the route, then `validate_upload` |
| Extension + signature | allow-list `.pdf`/`.docx`; `%PDF-` / `PK\x03\x04` must match | `validate_upload` |
| PDF pages | `ATS_MAX_PAGES` (30) | Before page processing |
| Characters per PDF page | `pdf.max_chars_per_page` (100,000) | Per page |
| DOCX entries / uncompressed size / ratio | 2,000 / 50 MiB / 100:1 | ZIP metadata, before extraction |
| DOCX XML part size, DTD/entities | 25 MiB, forbidden | Before python-docx opens the file |
| DOCX blocks / table nesting | 20,000 / 5 | During the walk |
| Parse time | `ATS_PARSE_TIMEOUT_SECONDS` (30) | Parent waits on a pipe, then kills the worker **process tree** |
| Memory | `ATS_PARSER_MEMORY_LIMIT_MB` (1024) | `RLIMIT_AS` on Linux/macOS only |
| CPU | timeout + 1 s | `RLIMIT_CPU` on Linux/macOS only |
| Concurrency | `ATS_MAX_CONCURRENT_PARSES` (2) | asyncio semaphore in the route |

* **Isolation:** each parse runs in a fresh `spawn`ed process. On timeout the parent
  kills the worker and all its descendants (`taskkill /T /F` on Windows; process group
  `SIGKILL` on POSIX, after `setsid`). This is tested, including a grandchild process.
  Unexpected worker exceptions are reduced to a generic `parsing_failed`; no message,
  path or stack trace crosses the boundary.
* **Windows limits:** there is no per-process memory cap on Windows (a Job Object would
  be needed; not implemented). The hard timeout still bounds CPU time and the 10 MiB /
  30-page / DOCX limits bound input size. Documented as a known limitation.
* **No network:** parsing never opens sockets (tested with sockets patched to fail).
* **Logs:** only fingerprints, sizes, media type, page count and durations are logged.
  Document libraries (pdfminer, pdfplumber, pypdfium2, python-docx, PIL, pytesseract)
  are capped at WARNING/ERROR because pdfminer echoes raw PDF tokens at DEBUG.
* **Temp files** are always removed (tested after success, errors and timeouts).
* `ATS_PARSER_ISOLATION=in_process` exists for evaluation/debugging only; it has no
  hard timeout and must not be used for untrusted uploads in production.

## 11. API

`POST /api/v1/documents/parse` (multipart field `file`) → `ParsedDocument` (200).

> **The response contains the full CV text (personal data). There is no authentication
> yet: this endpoint is for local development only.**

| HTTP | `error.code` | When |
|---|---|---|
| 413 | `file_too_large`, `page_limit_exceeded`, `resource_limit_exceeded` | Size/page/structure limits |
| 415 | `unsupported_file_type`, `file_content_mismatch` | Not PDF/DOCX, or signature ≠ extension |
| 422 | `empty_document` | Zero bytes, blank pages, or no text |
| 422 | `malformed_document` | Corrupted/truncated PDF, unsafe DOCX XML, bad ZIP structure |
| 422 | `password_protected` | Encrypted PDF |
| 422 | `ocr_required` | Image-only CV and OCR disabled |
| 422 | `insufficient_extraction` | Some text, but too little to analyse |
| 422 | `invalid_input` | Missing `file` field |
| 500 | `internal_error` | Unexpected error (no details returned) |
| 503 | `ocr_unavailable` | OCR enabled but Tesseract missing |
| 504 | `parsing_timeout` | Worker exceeded the time limit and was killed |

```powershell
curl.exe -F "file=@C:\path\to\cv.pdf" http://127.0.0.1:8000/api/v1/documents/parse
```

## 12. Known limitations

* Reading order is heuristic. On the Phase 2.1 held-out split, clean synthetic documents
  scored 3.40% CER. The remaining errors are band-merging decisions: a full-width gap that
  happens to fall where both columns pause, or a full-width section whose first lines are
  short enough to look like a column continuation ([EVALUATION.md](EVALUATION.md) section 20).
* Unruled (whitespace-aligned) tables are read row by row (config 1.1.0), but are not
  reported as tables.
* Text inside vector graphics, charts and SmartArt is not extracted.
* PDF fonts without a Unicode map yield U+FFFD (reported, never guessed).
* DOCX: no pagination or geometry; floating text boxes are placed after their anchor
  paragraph, which may differ from their visual position; charts, SmartArt, embedded
  objects and linked images are reported as unsupported.
* OCR quality is unmeasured; OCR of images inside DOCX is not supported.
* No memory cap on Windows. Python 3.11 compatibility and the Docker image have not been
  verified in this phase (development used Python 3.13.1 on Windows, without Docker).
