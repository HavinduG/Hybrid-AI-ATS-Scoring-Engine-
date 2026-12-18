# ADR-0005: OCR is optional, explicit and never silent

**Status:** accepted (Phase 2)

## Decision
Tesseract (Apache-2.0) via pytesseract, disabled by default, never installed or
downloaded automatically. Only pages classified `scanned` (full page) or the large image
regions of `mixed` pages are recognised, within page and time budgets. OCR text is
tagged with its source and confidence, and words overlapping native text are dropped.
If OCR is needed but disabled or unavailable, the result says so explicitly
(`ocr_required` / `ocr_unavailable`) instead of returning an empty success.

## Consequences
No surprise heavy dependencies. OCR accuracy is reported separately and was **not
measured** in Phase 2 because Tesseract is not installed in the development environment.
