# Handover to Phase 6 (ATS compatibility)

> Written before Phase 6 and kept as a record. Phase 6 is done: [ATS_COMPATIBILITY.md](ATS_COMPATIBILITY.md).

Phase 6 asks: **can software read this document?** It needs no job description. Job matching asks: does the
content meet the requirements? Keep the two apart: no match status, similarity or requirement may enter the compatibility
analysis, and no layout finding may change a match status.

Nothing of Phase 6 is implemented. Everything below marked "available" is already in `ParsedDocument`
([domain/document.py](../src/ats_engine/domain/document.py)) or the CV extraction result.

| Information | Available now | Phase 6 has to add |
|---|---|---|
| File type | `source.media_type`, `size_bytes`; other types are rejected at upload | – |
| Text can be extracted | `status`; `pages[].native_char_count` and `classification` (PDF); `completeness.native_char_count` | a judgement: how much is enough |
| OCR needed | `pages[].needs_ocr`, `ocr.state`, `pages_requiring_ocr`. OCR is off and Tesseract is not installed | behaviour with OCR was never tested on this machine |
| Page count | PDF: `page_count`. DOCX: `None`, because only a rendered file has pages | a rule for DOCX length that does not invent pages |
| Reading order | `blocks[].reading_order`, findings LAY-002 to 004 | a measure of how far a simple parser would go wrong |
| Sections | extraction: `profile.sections` with type and heading text | which headings count as standard; order; missing sections |
| Encoding | `completeness.replacement_char_count`, category `corrupted_characters` | – |
| Completeness | `completeness` (marked as an estimate), `is_complete` of the extraction | calibration; it is not an accuracy |
| Columns | `pages[].column_count`, `layout.max_column_count`, `docx_section_column_counts` | severity |
| Tables | `tables` with cells and nesting | whether core content is inside a table |
| Text boxes, headers, footers | `layout.has_*`, `blocks[].structural_element` | whether contact details are only there |
| Images, links | `images` with class and area, `hyperlinks` | – |
| Fonts | `blocks[].font`: names, size, bold | unusual or very small fonts |
| Hidden or overlapping text | finding categories `hidden_text`, `overlapping_text` | – |
| Parser warnings | `warnings`, `limitations`, `findings` with rule id, severity, pages and blocks | texts for users |
| Unsupported content | `completeness.unsupported_elements` | severity |
| Contact details present | extraction: contact **presence** | – |
| Dates | extraction: parsed dates and uncertainty | consistency of formats |
| Length, bullets, sentences | derivable from `blocks` | the measures themselves |

## Already decided

* `config/scoring/v1.0.0.yaml` contains weights and the rules ATS-001 to ATS-041. They are **uncalibrated** placeholders.
* Interface: `ATSCompatibilityScorer.score(document, cv, config)` in `interfaces/scoring.py`.
* Findings never deduct points today. A deduction has to cite a rule and evidence.
* Parsing quality was measured only on synthetic files ([EVALUATION.md](EVALUATION.md)).

## Watch out

* DOCX has no geometry: no bounding boxes, pages or visual columns. Report "unknown" instead of "fine".
* No real ATS was ever tested. Say "easy to parse", not "passes ATS X".
* Parsing takes about 1.0 s per file, up to 1.5 s for a two-page PDF, nearly all of it for starting the isolated process. Reuse
  the one `ParsedDocument`; do not parse again.
