# Parsing benchmark (Phase 2.1) - heldout_first_run

Run 2026-12-15T05:35:34+00:00 | engine 0.1.0 | parsing config 1.1.0 (production strategy: geometric) | Python 3.13.1 | Windows-11-10.0.26300-SP0

All documents are synthetic; ground truth is generated from the rendering specification and has **not been reviewed by a person**. `phase2` is the frozen Phase 2 parser. Drawing-order variants are reported separately and are not independent samples.

## test - unique

| Group | Docs | System | CER | WER | Critical recall | Reading order | Layout F1 | Dup max | Failures | Mean ms |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 22 | pdfplumber | 31.33% | 31.79% | 92.85% | 92.26% | n/a | 0.00% | 0 | 65 |
| all | 20 | pypdf | 5.67% | 5.91% | 94.50% | 100.00% | n/a | 0.00% | 0 | 21 |
| all | 22 | phase2 | 14.99% | 15.53% | 95.00% | 96.55% | 97.09% | 1.28% | 0 | 341 |
| all | 22 | geometric | 8.22% | 8.18% | 95.00% | 98.88% | 97.09% | 0.00% | 0 | 130 |
| all | 22 | content_stream | 5.14% | 5.24% | 95.00% | 100.00% | 97.09% | 0.00% | 0 | 135 |
| all | 22 | hybrid | 6.14% | 6.25% | 95.00% | 99.77% | 97.09% | 0.00% | 0 | 134 |
| clean | 20 | pdfplumber | 26.97% | 27.63% | 98.13% | 92.29% | n/a | 0.00% | 0 | 68 |
| clean | 18 | pypdf | 0.01% | 0.15% | 100.00% | 100.00% | n/a | 0.00% | 0 | 23 |
| clean | 20 | phase2 | 10.89% | 11.33% | 100.00% | 96.44% | 97.67% | 1.28% | 0 | 358 |
| clean | 20 | geometric | 3.40% | 3.23% | 100.00% | 98.85% | 97.67% | 0.00% | 0 | 137 |
| clean | 20 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 97.67% | 0.00% | 0 | 143 |
| clean | 20 | hybrid | 1.11% | 1.11% | 100.00% | 99.76% | 97.67% | 0.00% | 0 | 142 |
| pdf_clean | 18 | pdfplumber | 29.85% | 30.19% | 97.92% | 92.00% | n/a | 0.00% | 0 | 67 |
| pdf_clean | 18 | pypdf | 0.01% | 0.15% | 100.00% | 100.00% | n/a | 0.00% | 0 | 23 |
| pdf_clean | 18 | phase2 | 12.12% | 12.62% | 100.00% | 96.18% | 97.44% | 1.28% | 0 | 372 |
| pdf_clean | 18 | geometric | 3.79% | 3.60% | 100.00% | 98.76% | 97.44% | 0.00% | 0 | 151 |
| pdf_clean | 18 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 97.44% | 0.00% | 0 | 157 |
| pdf_clean | 18 | hybrid | 1.23% | 1.24% | 100.00% | 99.75% | 97.44% | 0.00% | 0 | 156 |
| docx | 2 | pdfplumber | 1.43% | 5.11% | 100.00% | 100.00% | n/a | 0.00% | 0 | 77 |
| docx | 2 | phase2 | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 232 |
| docx | 2 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 17 |
| docx | 2 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 17 |
| docx | 2 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 17 |
| single_column | 6 | pdfplumber | 1.68% | 1.82% | 100.00% | 100.00% | n/a | 0.00% | 0 | 58 |
| single_column | 6 | pypdf | 0.03% | 0.40% | 100.00% | 100.00% | n/a | 0.00% | 0 | 23 |
| single_column | 6 | phase2 | 0.12% | 1.21% | 100.00% | 100.00% | 90.91% | 1.28% | 0 | 415 |
| single_column | 6 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 90.91% | 0.00% | 0 | 121 |
| single_column | 6 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 90.91% | 0.00% | 0 | 126 |
| single_column | 6 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 90.91% | 0.00% | 0 | 127 |
| multi_column | 16 | pdfplumber | 43.10% | 44.22% | 90.16% | 87.27% | n/a | 0.00% | 0 | 67 |
| multi_column | 14 | pypdf | 8.23% | 8.54% | 92.14% | 100.00% | n/a | 0.00% | 0 | 21 |
| multi_column | 16 | phase2 | 20.89% | 21.46% | 93.12% | 94.88% | 98.77% | 0.00% | 0 | 313 |
| multi_column | 16 | geometric | 11.48% | 11.57% | 93.12% | 98.32% | 98.77% | 0.00% | 0 | 133 |
| multi_column | 16 | content_stream | 7.18% | 7.42% | 93.12% | 100.00% | 98.77% | 0.00% | 0 | 138 |
| multi_column | 16 | hybrid | 8.58% | 8.84% | 93.12% | 99.66% | 98.77% | 0.00% | 0 | 136 |
| row_layout | 10 | pdfplumber | 38.23% | 38.78% | 97.63% | 90.14% | n/a | 0.00% | 0 | 71 |
| row_layout | 10 | pypdf | 0.00% | 0.00% | 100.00% | 100.00% | n/a | 0.00% | 0 | 24 |
| row_layout | 10 | phase2 | 17.43% | 18.00% | 100.00% | 94.65% | 96.00% | 0.00% | 0 | 363 |
| row_layout | 10 | geometric | 2.35% | 2.38% | 100.00% | 99.04% | 96.00% | 0.00% | 0 | 148 |
| row_layout | 10 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 96.00% | 0.00% | 0 | 161 |
| row_layout | 10 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 96.00% | 0.00% | 0 | 159 |
| mixed_row_column | 4 | pdfplumber | 18.51% | 17.73% | 96.58% | 98.93% | n/a | 0.00% | 0 | 64 |
| mixed_row_column | 4 | pypdf | 0.00% | 0.00% | 100.00% | 100.00% | n/a | 0.00% | 0 | 20 |
| mixed_row_column | 4 | phase2 | 10.88% | 10.64% | 100.00% | 97.20% | 100.00% | 0.00% | 0 | 290 |
| mixed_row_column | 4 | geometric | 5.72% | 6.03% | 100.00% | 98.69% | 100.00% | 0.00% | 0 | 173 |
| mixed_row_column | 4 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 172 |
| mixed_row_column | 4 | hybrid | 5.72% | 6.03% | 100.00% | 98.69% | 100.00% | 0.00% | 0 | 166 |
| sidebar | 6 | pdfplumber | 57.99% | 61.79% | 97.72% | 80.37% | n/a | 0.00% | 0 | 86 |
| sidebar | 6 | pypdf | 0.00% | 0.00% | 100.00% | 100.00% | n/a | 0.00% | 0 | 29 |
| sidebar | 6 | phase2 | 11.41% | 10.96% | 100.00% | 95.73% | 100.00% | 0.00% | 0 | 407 |
| sidebar | 6 | geometric | 7.68% | 7.20% | 100.00% | 97.27% | 100.00% | 0.00% | 0 | 183 |
| sidebar | 6 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 197 |
| sidebar | 6 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 194 |
| table | 2 | pdfplumber | 4.90% | 4.18% | 100.00% | 100.00% | n/a | 0.00% | 0 | 51 |
| table | 2 | pypdf | 0.00% | 0.00% | 100.00% | 100.00% | n/a | 0.00% | 0 | 16 |
| table | 2 | phase2 | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 302 |
| table | 2 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 97 |
| table | 2 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 99 |
| table | 2 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 94 |
| unruled_table | 2 | pdfplumber | 56.46% | 57.96% | 95.65% | 80.77% | n/a | 0.00% | 0 | 43 |
| unruled_table | 2 | pypdf | 0.00% | 0.00% | 100.00% | 100.00% | n/a | 0.00% | 0 | 12 |
| unruled_table | 2 | phase2 | 10.91% | 9.24% | 100.00% | 96.69% | 100.00% | 0.00% | 0 | 300 |
| unruled_table | 2 | geometric | 10.91% | 9.24% | 100.00% | 96.69% | 100.00% | 0.00% | 0 | 106 |
| unruled_table | 2 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 109 |
| unruled_table | 2 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 108 |
| multi_page | 3 | pdfplumber | 18.78% | 16.77% | 93.33% | 98.89% | n/a | 0.00% | 0 | 54 |
| multi_page | 3 | pypdf | 3.09% | 3.68% | 96.67% | 100.00% | n/a | 0.00% | 0 | 15 |
| multi_page | 3 | phase2 | 3.09% | 3.68% | 96.67% | 100.00% | 92.31% | 0.00% | 0 | 311 |
| multi_page | 3 | geometric | 3.09% | 3.68% | 96.67% | 100.00% | 92.31% | 0.00% | 0 | 100 |
| multi_page | 3 | content_stream | 3.09% | 3.68% | 96.67% | 100.00% | 92.31% | 0.00% | 0 | 103 |
| multi_page | 3 | hybrid | 3.09% | 3.68% | 96.67% | 100.00% | 92.31% | 0.00% | 0 | 96 |
| header_footer | 2 | pdfplumber | 4.90% | 4.18% | 100.00% | 100.00% | n/a | 0.00% | 0 | 51 |
| header_footer | 2 | pypdf | 0.00% | 0.00% | 100.00% | 100.00% | n/a | 0.00% | 0 | 16 |
| header_footer | 2 | phase2 | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 302 |
| header_footer | 2 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 97 |
| header_footer | 2 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 99 |
| header_footer | 2 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 94 |
| producer_reportlab | 12 | pdfplumber | 34.76% | 34.19% | 96.88% | 91.40% | n/a | 0.00% | 0 | 67 |
| producer_reportlab | 12 | pypdf | 0.00% | 0.00% | 100.00% | 100.00% | n/a | 0.00% | 0 | 19 |
| producer_reportlab | 12 | phase2 | 14.56% | 14.85% | 100.00% | 95.84% | 96.77% | 0.00% | 0 | 309 |
| producer_reportlab | 12 | geometric | 3.81% | 3.53% | 100.00% | 98.93% | 96.77% | 0.00% | 0 | 157 |
| producer_reportlab | 12 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 96.77% | 0.00% | 0 | 164 |
| producer_reportlab | 12 | hybrid | 1.88% | 1.91% | 100.00% | 99.61% | 96.77% | 0.00% | 0 | 161 |
| producer_chromium | 4 | pdfplumber | 30.78% | 33.75% | 100.00% | 91.20% | n/a | 0.00% | 0 | 66 |
| producer_chromium | 4 | pypdf | 0.00% | 0.00% | 100.00% | 100.00% | n/a | 0.00% | 0 | 30 |
| producer_chromium | 4 | phase2 | 11.04% | 10.94% | 100.00% | 96.14% | 100.00% | 0.00% | 0 | 511 |
| producer_chromium | 4 | geometric | 5.63% | 5.62% | 100.00% | 98.07% | 100.00% | 0.00% | 0 | 132 |
| producer_chromium | 4 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 149 |
| producer_chromium | 4 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 152 |
| producer_word | 2 | pdfplumber | 0.09% | 1.23% | 100.00% | 100.00% | n/a | 0.00% | 0 | 68 |
| producer_word | 2 | pypdf | 0.09% | 1.23% | 100.00% | 100.00% | n/a | 0.00% | 0 | 31 |
| producer_word | 2 | phase2 | 0.35% | 3.69% | 100.00% | 100.00% | 100.00% | 1.28% | 0 | 467 |
| producer_word | 2 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 146 |
| producer_word | 2 | content_stream | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 127 |
| producer_word | 2 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 100.00% | 0.00% | 0 | 131 |
| scanned | 1 | pdfplumber | 100.00% | 100.00% | 0.00% | n/a | n/a | 0.00% | 0 | 2 |
| scanned | 1 | pypdf | 100.00% | 100.00% | 0.00% | n/a | n/a | 0.00% | 0 | 1 |
| scanned | 1 | phase2 | 100.00% | 100.00% | 0.00% | n/a | 80.00% | 0.00% | 0 | 13 |
| scanned | 1 | geometric | 100.00% | 100.00% | 0.00% | n/a | 80.00% | 0.00% | 0 | 3 |
| scanned | 1 | content_stream | 100.00% | 100.00% | 0.00% | n/a | 80.00% | 0.00% | 0 | 2 |
| scanned | 1 | hybrid | 100.00% | 100.00% | 0.00% | n/a | 80.00% | 0.00% | 0 | 3 |
| mixed_scanned | 1 | pdfplumber | 46.29% | 44.16% | 80.00% | 91.05% | n/a | 0.00% | 0 | 61 |
| mixed_scanned | 1 | pypdf | 9.21% | 11.69% | 90.00% | 100.00% | n/a | 0.00% | 0 | 13 |
| mixed_scanned | 1 | phase2 | 9.21% | 11.69% | 90.00% | 100.00% | 100.00% | 0.00% | 0 | 327 |
| mixed_scanned | 1 | geometric | 9.21% | 11.69% | 90.00% | 100.00% | 100.00% | 0.00% | 0 | 107 |
| mixed_scanned | 1 | content_stream | 9.21% | 11.69% | 90.00% | 100.00% | 100.00% | 0.00% | 0 | 110 |
| mixed_scanned | 1 | hybrid | 9.21% | 11.69% | 90.00% | 100.00% | 100.00% | 0.00% | 0 | 98 |

## test - out_of_order_variants

| Group | Docs | System | CER | WER | Critical recall | Reading order | Layout F1 | Dup max | Failures | Mean ms |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 28 | pdfplumber | 34.17% | 34.13% | 97.33% | 91.36% | n/a | 0.00% | 0 | 84 |
| all | 28 | pypdf | 46.50% | 53.11% | 97.89% | 68.92% | n/a | 0.00% | 0 | 38 |
| all | 28 | phase2 | 14.04% | 14.26% | 100.00% | 95.89% | 97.06% | 0.00% | 0 | 349 |
| all | 28 | geometric | 4.08% | 3.85% | 100.00% | 98.77% | 97.06% | 0.00% | 0 | 165 |
| all | 28 | content_stream | 45.19% | 50.86% | 98.89% | 66.74% | 97.06% | 0.00% | 0 | 150 |
| all | 28 | hybrid | 4.48% | 4.25% | 100.00% | 98.75% | 97.06% | 0.00% | 0 | 155 |
| clean | 28 | pdfplumber | 34.17% | 34.13% | 97.33% | 91.36% | n/a | 0.00% | 0 | 84 |
| clean | 28 | pypdf | 46.50% | 53.11% | 97.89% | 68.92% | n/a | 0.00% | 0 | 38 |
| clean | 28 | phase2 | 14.04% | 14.26% | 100.00% | 95.89% | 97.06% | 0.00% | 0 | 349 |
| clean | 28 | geometric | 4.08% | 3.85% | 100.00% | 98.77% | 97.06% | 0.00% | 0 | 165 |
| clean | 28 | content_stream | 45.19% | 50.86% | 98.89% | 66.74% | 97.06% | 0.00% | 0 | 150 |
| clean | 28 | hybrid | 4.48% | 4.25% | 100.00% | 98.75% | 97.06% | 0.00% | 0 | 155 |
| pdf_clean | 28 | pdfplumber | 34.17% | 34.13% | 97.33% | 91.36% | n/a | 0.00% | 0 | 84 |
| pdf_clean | 28 | pypdf | 46.50% | 53.11% | 97.89% | 68.92% | n/a | 0.00% | 0 | 38 |
| pdf_clean | 28 | phase2 | 14.04% | 14.26% | 100.00% | 95.89% | 97.06% | 0.00% | 0 | 349 |
| pdf_clean | 28 | geometric | 4.08% | 3.85% | 100.00% | 98.77% | 97.06% | 0.00% | 0 | 165 |
| pdf_clean | 28 | content_stream | 45.19% | 50.86% | 98.89% | 66.74% | 97.06% | 0.00% | 0 | 150 |
| pdf_clean | 28 | hybrid | 4.48% | 4.25% | 100.00% | 98.75% | 97.06% | 0.00% | 0 | 155 |
| single_column | 6 | pdfplumber | 3.28% | 2.80% | 100.00% | 100.00% | n/a | 0.00% | 0 | 51 |
| single_column | 6 | pypdf | 7.38% | 8.21% | 100.00% | 95.39% | n/a | 0.00% | 0 | 17 |
| single_column | 6 | phase2 | 0.00% | 0.00% | 100.00% | 100.00% | 87.50% | 0.00% | 0 | 342 |
| single_column | 6 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 87.50% | 0.00% | 0 | 107 |
| single_column | 6 | content_stream | 4.60% | 4.20% | 100.00% | 97.60% | 87.50% | 0.00% | 0 | 106 |
| single_column | 6 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 87.50% | 0.00% | 0 | 107 |
| multi_column | 22 | pdfplumber | 43.31% | 43.88% | 96.60% | 86.99% | n/a | 0.00% | 0 | 93 |
| multi_column | 22 | pypdf | 58.07% | 67.09% | 97.31% | 54.52% | n/a | 0.00% | 0 | 44 |
| multi_column | 22 | phase2 | 18.19% | 18.70% | 100.00% | 94.21% | 100.00% | 0.00% | 0 | 352 |
| multi_column | 22 | geometric | 5.29% | 5.05% | 100.00% | 98.27% | 100.00% | 0.00% | 0 | 181 |
| multi_column | 22 | content_stream | 57.19% | 65.38% | 98.59% | 52.86% | 100.00% | 0.00% | 0 | 162 |
| multi_column | 22 | hybrid | 5.80% | 5.58% | 100.00% | 98.23% | 100.00% | 0.00% | 0 | 168 |
| row_layout | 18 | pdfplumber | 35.45% | 35.26% | 97.37% | 91.41% | n/a | 0.00% | 0 | 87 |
| row_layout | 18 | pypdf | 44.22% | 50.09% | 97.96% | 76.97% | n/a | 0.00% | 0 | 47 |
| row_layout | 18 | phase2 | 16.86% | 17.48% | 100.00% | 94.94% | 95.65% | 0.00% | 0 | 350 |
| row_layout | 18 | geometric | 1.31% | 1.33% | 100.00% | 99.45% | 95.65% | 0.00% | 0 | 151 |
| row_layout | 18 | content_stream | 42.67% | 46.88% | 98.76% | 76.35% | 95.65% | 0.00% | 0 | 150 |
| row_layout | 18 | hybrid | 1.93% | 1.95% | 100.00% | 99.41% | 95.65% | 0.00% | 0 | 154 |
| mixed_row_column | 8 | pdfplumber | 18.51% | 17.73% | 96.58% | 98.93% | n/a | 0.00% | 0 | 88 |
| mixed_row_column | 8 | pypdf | 46.72% | 53.19% | 96.66% | 63.61% | n/a | 0.00% | 0 | 26 |
| mixed_row_column | 8 | phase2 | 10.88% | 10.64% | 100.00% | 97.20% | 100.00% | 0.00% | 0 | 319 |
| mixed_row_column | 8 | geometric | 5.72% | 6.03% | 100.00% | 98.69% | 100.00% | 0.00% | 0 | 209 |
| mixed_row_column | 8 | content_stream | 46.28% | 52.84% | 97.83% | 59.54% | 100.00% | 0.00% | 0 | 160 |
| mixed_row_column | 8 | hybrid | 7.14% | 7.54% | 100.00% | 98.59% | 100.00% | 0.00% | 0 | 160 |
| sidebar | 10 | pdfplumber | 57.04% | 60.20% | 97.26% | 80.32% | n/a | 0.00% | 0 | 116 |
| sidebar | 10 | pypdf | 73.44% | 85.22% | 97.76% | 42.17% | n/a | 0.00% | 0 | 71 |
| sidebar | 10 | phase2 | 9.16% | 8.56% | 100.00% | 96.54% | 100.00% | 0.00% | 0 | 395 |
| sidebar | 10 | geometric | 6.91% | 6.29% | 100.00% | 97.51% | 100.00% | 0.00% | 0 | 192 |
| sidebar | 10 | content_stream | 71.83% | 81.61% | 98.63% | 42.19% | 100.00% | 0.00% | 0 | 189 |
| sidebar | 10 | hybrid | 6.91% | 6.29% | 100.00% | 97.51% | 100.00% | 0.00% | 0 | 203 |
| table | 4 | pdfplumber | 4.90% | 4.18% | 100.00% | 100.00% | n/a | 0.00% | 0 | 49 |
| table | 4 | pypdf | 11.03% | 12.24% | 100.00% | 93.45% | n/a | 0.00% | 0 | 17 |
| table | 4 | phase2 | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 272 |
| table | 4 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 100 |
| table | 4 | content_stream | 6.88% | 6.27% | 100.00% | 96.59% | 85.71% | 0.00% | 0 | 97 |
| table | 4 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 96 |
| unruled_table | 4 | pdfplumber | 56.46% | 57.96% | 95.65% | 80.77% | n/a | 0.00% | 0 | 45 |
| unruled_table | 4 | pypdf | 78.82% | 94.90% | 95.65% | 22.08% | n/a | 0.00% | 0 | 12 |
| unruled_table | 4 | phase2 | 10.91% | 9.24% | 100.00% | 96.69% | 100.00% | 0.00% | 0 | 312 |
| unruled_table | 4 | geometric | 10.91% | 9.24% | 100.00% | 96.69% | 100.00% | 0.00% | 0 | 113 |
| unruled_table | 4 | content_stream | 77.23% | 92.99% | 97.83% | 26.58% | 100.00% | 0.00% | 0 | 111 |
| unruled_table | 4 | hybrid | 10.91% | 9.24% | 100.00% | 96.69% | 100.00% | 0.00% | 0 | 114 |
| multi_page | 4 | pdfplumber | 4.90% | 4.18% | 100.00% | 100.00% | n/a | 0.00% | 0 | 49 |
| multi_page | 4 | pypdf | 11.03% | 12.24% | 100.00% | 93.45% | n/a | 0.00% | 0 | 17 |
| multi_page | 4 | phase2 | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 272 |
| multi_page | 4 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 100 |
| multi_page | 4 | content_stream | 6.88% | 6.27% | 100.00% | 96.59% | 85.71% | 0.00% | 0 | 97 |
| multi_page | 4 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 96 |
| header_footer | 4 | pdfplumber | 4.90% | 4.18% | 100.00% | 100.00% | n/a | 0.00% | 0 | 49 |
| header_footer | 4 | pypdf | 11.03% | 12.24% | 100.00% | 93.45% | n/a | 0.00% | 0 | 17 |
| header_footer | 4 | phase2 | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 272 |
| header_footer | 4 | geometric | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 100 |
| header_footer | 4 | content_stream | 6.88% | 6.27% | 100.00% | 96.59% | 85.71% | 0.00% | 0 | 97 |
| header_footer | 4 | hybrid | 0.00% | 0.00% | 100.00% | 100.00% | 85.71% | 0.00% | 0 | 96 |
| producer_reportlab | 24 | pdfplumber | 34.76% | 34.19% | 96.88% | 91.40% | n/a | 0.00% | 0 | 86 |
| producer_reportlab | 24 | pypdf | 48.48% | 55.47% | 97.54% | 66.17% | n/a | 0.00% | 0 | 40 |
| producer_reportlab | 24 | phase2 | 14.56% | 14.85% | 100.00% | 95.84% | 96.77% | 0.00% | 0 | 327 |
| producer_reportlab | 24 | geometric | 3.81% | 3.53% | 100.00% | 98.93% | 96.77% | 0.00% | 0 | 171 |
| producer_reportlab | 24 | content_stream | 47.13% | 53.17% | 98.70% | 63.78% | 96.77% | 0.00% | 0 | 153 |
| producer_reportlab | 24 | hybrid | 4.28% | 4.01% | 100.00% | 98.90% | 96.77% | 0.00% | 0 | 158 |
| producer_chromium | 4 | pdfplumber | 30.78% | 33.75% | 100.00% | 91.20% | n/a | 0.00% | 0 | 70 |
| producer_chromium | 4 | pypdf | 35.17% | 40.00% | 100.00% | 78.63% | n/a | 0.00% | 0 | 30 |
| producer_chromium | 4 | phase2 | 11.04% | 10.94% | 100.00% | 96.14% | 100.00% | 0.00% | 0 | 483 |
| producer_chromium | 4 | geometric | 5.63% | 5.62% | 100.00% | 98.07% | 100.00% | 0.00% | 0 | 133 |
| producer_chromium | 4 | content_stream | 34.05% | 37.97% | 100.00% | 78.96% | 100.00% | 0.00% | 0 | 133 |
| producer_chromium | 4 | hybrid | 5.63% | 5.62% | 100.00% | 98.07% | 100.00% | 0.00% | 0 | 138 |

Drawing-order consistency (test, production strategy): 28/28 variants identical to their base document; max CER between variant and base 0.00%.

## Documents where `geometric` is worse than another system (normalised CER)

| Doc | Template | pdfplumber | pypdf | phase2 | production |
|---|---|---|---|---|---|
| test2-003 | rl_split_banded_stacked | 25.12% | 0.00% | 14.96% | 14.96% |
| test2-004 | rl_split_banded_stacked | 19.29% | 0.00% | 8.89% | 8.89% |
| test2-012 | rl_sidebar_left_grid | 55.04% | 0.00% | 22.71% | 22.71% |
| test2-014 | html_sidebar_left_datecol | 61.33% | 0.00% | 21.96% | 21.96% |

Security fixtures: 23/23 passed.

Isolation (22 docs): isolated mean 1234 ms, in-process mean 114 ms, worker overhead mean 1120 ms (median 1078); identical 22/22.

OCR evaluation skipped: Tesseract is not installed or not found (set ATS_TESSERACT_CMD); no OCR accuracy was measured.
