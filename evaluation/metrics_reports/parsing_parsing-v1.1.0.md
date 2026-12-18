# Parsing evaluation - parsing-v1.1.0

Run: 2026-12-14T11:00:29+00:00 | engine 0.1.0 | Python 3.13.1 | Windows-11-10.0.26300-SP0

Ground truth is generated from the rendering specification and has **not been reviewed by a human**.
Sample sizes are small (see `documents`); differences of a few tenths of a percent are within noise.

## validation split

| Group | Docs | System | CER raw | CER norm | WER norm | Char acc | Critical recall | Completeness | Dup rate | Reading order | Layout F1 | Failures |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 22 | baseline | 16.26% | 16.26% | 16.77% | 86.30% | 86.91% | 87.61% | 0.00% | 95.01% | n/a | 0 |
| all | 16 | baseline_pypdf | 10.32% | 10.32% | 9.83% | 89.68% | 87.50% | 87.50% | 0.00% | 100.00% | n/a | 0 |
| all | 22 | improved | 7.41% | 7.41% | 7.09% | 92.59% | 90.91% | 90.91% | 0.00% | 100.00% | 100.00% | 0 |
| clean | 20 | baseline | 9.56% | 9.56% | 10.42% | 93.20% | 95.60% | 96.37% | 0.00% | 95.01% | n/a | 0 |
| clean | 14 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| clean | 20 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| pdf | 16 | baseline | 18.99% | 18.99% | 18.66% | 84.57% | 87.50% | 87.50% | 0.00% | 94.91% | n/a | 0 |
| pdf | 16 | baseline_pypdf | 10.32% | 10.32% | 9.83% | 89.68% | 87.50% | 87.50% | 0.00% | 100.00% | n/a | 0 |
| pdf | 16 | improved | 10.32% | 10.32% | 9.83% | 89.68% | 87.50% | 87.50% | 0.00% | 100.00% | 100.00% | 0 |
| docx | 6 | baseline | 9.31% | 9.31% | 11.87% | 90.69% | 85.34% | 87.89% | 0.00% | 95.68% | n/a | 0 |
| docx | 6 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| pdf_clean | 14 | baseline | 9.67% | 9.67% | 9.79% | 94.30% | 100.00% | 100.00% | 0.00% | 94.91% | n/a | 0 |
| pdf_clean | 14 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| pdf_clean | 14 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| docx_clean | 6 | baseline | 9.31% | 9.31% | 11.87% | 90.69% | 85.34% | 87.89% | 0.00% | 95.68% | n/a | 0 |
| docx_clean | 6 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| single_column | 12 | baseline | 3.06% | 3.06% | 3.93% | 96.94% | 94.43% | 96.05% | 0.00% | 99.38% | n/a | 0 |
| single_column | 8 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| single_column | 12 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| multi_column | 4 | baseline | 34.54% | 34.54% | 33.94% | 79.65% | 100.00% | 100.00% | 0.00% | 85.82% | n/a | 0 |
| multi_column | 4 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| multi_column | 4 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| table | 4 | baseline | 4.96% | 4.96% | 6.28% | 95.04% | 94.72% | 93.68% | 0.00% | 98.70% | n/a | 0 |
| table | 2 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| table | 4 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| scanned | 2 | baseline | 100.00% | 100.00% | 100.00% | 0.00% | 0.00% | 0.00% | 0.00% | n/a | n/a | 0 |
| scanned | 2 | baseline_pypdf | 100.00% | 100.00% | 100.00% | 0.00% | 0.00% | 0.00% | 0.00% | n/a | n/a | 0 |
| scanned | 2 | improved | 100.00% | 100.00% | 100.00% | 0.00% | 0.00% | 0.00% | 0.00% | n/a | 100.00% | 0 |

## test split

| Group | Docs | System | CER raw | CER norm | WER norm | Char acc | Critical recall | Completeness | Dup rate | Reading order | Layout F1 | Failures |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 18 | baseline | 19.68% | 19.68% | 18.51% | 85.98% | 91.48% | 93.40% | 0.00% | 91.67% | n/a | 0 |
| all | 12 | baseline_pypdf | 3.55% | 3.55% | 3.16% | 96.45% | 93.79% | 96.62% | 0.00% | 100.00% | n/a | 0 |
| all | 18 | improved | 4.13% | 4.13% | 3.66% | 96.51% | 95.86% | 97.75% | 0.00% | 99.48% | 97.06% | 0 |
| clean | 16 | baseline | 19.29% | 19.29% | 18.31% | 87.02% | 95.07% | 95.10% | 0.00% | 91.30% | n/a | 0 |
| clean | 10 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| clean | 16 | improved | 1.97% | 1.97% | 1.74% | 98.74% | 100.00% | 100.00% | 0.00% | 99.46% | 96.43% | 0 |
| pdf | 12 | baseline | 19.47% | 19.47% | 17.36% | 86.32% | 92.86% | 96.62% | 0.00% | 92.27% | n/a | 0 |
| pdf | 12 | baseline_pypdf | 3.55% | 3.55% | 3.16% | 96.45% | 93.79% | 96.62% | 0.00% | 100.00% | n/a | 0 |
| pdf | 12 | improved | 6.22% | 6.22% | 5.49% | 94.74% | 93.79% | 96.62% | 0.00% | 99.28% | 94.74% | 0 |
| docx | 6 | baseline | 20.10% | 20.10% | 20.82% | 85.33% | 88.71% | 86.94% | 0.00% | 87.64% | n/a | 0 |
| docx | 6 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| pdf_clean | 10 | baseline | 18.80% | 18.80% | 16.83% | 88.03% | 98.89% | 100.00% | 0.00% | 91.87% | n/a | 0 |
| pdf_clean | 10 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| pdf_clean | 10 | improved | 3.15% | 3.15% | 2.77% | 97.98% | 100.00% | 100.00% | 0.00% | 99.24% | 92.31% | 0 |
| docx_clean | 6 | baseline | 20.10% | 20.10% | 20.82% | 85.33% | 88.71% | 86.94% | 0.00% | 87.64% | n/a | 0 |
| docx_clean | 6 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| single_column | 6 | baseline | 5.37% | 5.37% | 6.28% | 94.63% | 94.28% | 93.05% | 0.00% | 99.82% | n/a | 0 |
| single_column | 4 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| single_column | 6 | improved | 0.56% | 0.56% | 0.47% | 99.72% | 100.00% | 100.00% | 0.00% | 99.90% | 88.89% | 0 |
| multi_column | 8 | baseline | 23.27% | 23.27% | 21.82% | 85.08% | 98.61% | 99.14% | 0.00% | 86.96% | n/a | 0 |
| multi_column | 6 | baseline_pypdf | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | n/a | 0 |
| multi_column | 8 | improved | 3.45% | 3.45% | 3.09% | 97.73% | 100.00% | 100.00% | 0.00% | 99.00% | 100.00% | 0 |
| table | 2 | baseline | 44.26% | 44.26% | 41.09% | 72.37% | 83.28% | 85.09% | 0.00% | 70.32% | n/a | 0 |
| table | 2 | improved | 0.00% | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 100.00% | 100.00% | 0 |
| mixed_scanned | 2 | baseline | 23.17% | 23.17% | 20.22% | 76.83% | 62.75% | 79.74% | 0.00% | 100.00% | n/a | 0 |
| mixed_scanned | 2 | baseline_pypdf | 23.17% | 23.17% | 20.22% | 76.83% | 62.75% | 79.74% | 0.00% | 100.00% | n/a | 0 |
| mixed_scanned | 2 | improved | 23.17% | 23.17% | 20.22% | 76.83% | 62.75% | 79.74% | 0.00% | 100.00% | 100.00% | 0 |

## Documents where the improved parser is worse than the baseline (normalized CER)

- test-001 (pdf_modern_rows): baseline 0.00% vs improved 1.66%
- test-002 (pdf_modern_rows): baseline 0.00% vs improved 1.69%

## Security fixtures

| Fixture | Expected | Got | Passed |
|---|---|---|---|
| empty_file | empty_document | empty_document | yes |
| oversized | file_too_large | file_too_large | yes |
| unsupported_extension | unsupported_file_type | unsupported_file_type | yes |
| legacy_doc_ole | unsupported_file_type | unsupported_file_type | yes |
| pdf_signature_mismatch | file_content_mismatch | file_content_mismatch | yes |
| docx_signature_mismatch | file_content_mismatch | file_content_mismatch | yes |
| corrupted_pdf | malformed_document | malformed_document | yes |
| truncated_pdf | malformed_document | malformed_document | yes |
| password_protected_pdf | password_protected | password_protected | yes |
| page_limit | page_limit_exceeded | page_limit_exceeded | yes |
| blank_pdf | empty_document | empty_document | yes |
| docx_zip_bomb | resource_limit_exceeded | resource_limit_exceeded | yes |
| docx_too_many_entries | resource_limit_exceeded | resource_limit_exceeded | yes |
| docx_path_traversal | malformed_document | malformed_document | yes |
| docx_missing_document | file_content_mismatch | file_content_mismatch | yes |
| docx_billion_laughs | malformed_document | malformed_document | yes |
| docx_xxe | malformed_document | malformed_document | yes |
| docx_macro_enabled | unsupported_file_type | unsupported_file_type | yes |
| docx_nesting_limit | resource_limit_exceeded | resource_limit_exceeded | yes |
| docx_empty_body | empty_document | empty_document | yes |
| docx_external_image_link | None | None | yes |
| docx_embedded_ole | None | None | yes |
| parse_timeout | parsing_timeout | parsing_timeout | yes |

## Isolation

Subprocess-isolated parse (spawn + parse + teardown): mean 908 ms, median 917 ms, max 991 ms over 40 documents; identical output to in-process for 40/40.

## OCR

OCR enabled on documents that need it:

- val-009: ocr_state=unavailable, status=insufficient_extraction
- val-010: ocr_state=unavailable, status=insufficient_extraction
- test-009: ocr_state=unavailable, status=partial
- test-010: ocr_state=unavailable, status=partial
