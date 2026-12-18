# ADR-0002: pdfplumber as the PDF library; PyMuPDF not adopted

**Status:** accepted (Phase 2)

## Options
| Library | Licence | Word geometry | Tables | Notes |
|---|---|---|---|---|
| pdfplumber (+ pdfminer.six) | MIT | yes (chars/words with bbox, font, colour) | yes (ruling-line tables) | Pure Python; slower |
| pypdf | BSD-3 | limited | no | Benchmarked as a second baseline only |
| PyMuPDF (fitz) | **AGPL-3.0** (or commercial) | yes | yes | Fast, but AGPL obligations are incompatible with a proprietary, network-served engine without a commercial licence |
| pypdfium2 | Apache-2.0 / BSD | partial | no | Already a pdfplumber dependency; used to render pages for OCR |

## Decision
pdfplumber for extraction and layout geometry; pypdfium2 (transitively) for page
rendering; no PyMuPDF. pypdf was measured as an alternative baseline before considering
any further dependency (results in `docs/EVALUATION.md`) and is not used at runtime.

## Consequences
All runtime dependencies are permissively licensed. Speed is adequate for 1–3 page CVs
(tens to hundreds of ms per document in-process, measured).
