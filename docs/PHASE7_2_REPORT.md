# Phase 7.2: ATS compatibility score

The score works on real compatibility reports. Description: [ATS_COMPATIBILITY_SCORING.md](ATS_COMPATIBILITY_SCORING.md).

**Nothing here is an accuracy.** Documents, labels and engine have the same author, all documents were known before, and no person has
judged a score. Weights were not changed after looking at these numbers. Raw results:
[compatibility_score_v1/run1](../evaluation/benchmarks/compatibility_score_v1/run1/results.json), made with
`evaluation/tools/run_compatibility_scoring.py`.

## Reference cases

Expected numbers were calculated by hand from the weights ([tests](../tests/compatibility/test_compatibility_score.py)).

| Reference test | Expected result | Actual result | Status |
|---|---|---|---|
| A all criteria met | 100, coverage 100 %, computed | same | passed |
| B one failure (contact details) | 100 × (1 − 0.10/3) = 96.667 | 96.667 | passed |
| C one cause, two rules, 80 places | 100 × (1 − 0.25/3) = 91.667, like one finding | 91.667 | passed |
| D two causes | 100 × (1 − 0.20/7 − 0.10/3) = 93.810 | 93.810 | passed |
| E one open, one failure | 96.364; coverage 91.667 %; bounds 88.333 to 96.667 | same | passed |
| F everything open | no value, coverage 0, bounds 0 to 100 | same | passed |
| G scan without OCR | no value, no bounds, failure and OCR named | same | passed |
| H chart, dots, photo, drawing page | 100, coverage 85 %, bounds 85 to 100 | same | passed |
| I no work experience | 100, computed | same | passed |
| J columns and tables read correctly | 100, no deduction | same | passed |

## Changes that must not matter

| Document variant | Score | Coverage | Relevant findings |
|---|---|---|---|
| PDF, one column | 100.0 | 100 % | none |
| Other name, employer, school, e-mail, phone, title, years, skills, degree; extra certificate; coloured bar; photo | 100.0 | 100 % | none |
| PDF, two columns read correctly | 100.0 | 100 % | none |
| DOCX, one column (same candidate changes: no difference) | 100.0 | 75 % | none |
| DOCX, table read correctly | 100.0 | 83.3 % | none |
| PDF, chart page or photo page | 100.0 | 85 % | none, one criterion open |
| PDF, columns mixed | 90.2 | 85 % | `column_order` |
| PDF, spaces missing | 97.1 | 100 % | `missing_spaces` |
| DOCX, letters lost | 94.7 | 75 % | `unmapped_text` |

## Known documents (106)

70 files of Phase 6 and 36 of Phase 6.1 (6 development, 29 held-out, 1 corrected).

| | |
|---|---|
| computed / incomplete / insufficient information / unavailable | 48 / 51 / 5 / 2 |
| Score of the 99 with a number | 76.7 to 100, median 100, mean 98.0; 78 have 100 |
| No failure / one / two | 100 / 84.5 to 97.1 (median 91.7) / 76.7 |
| Coverage PDF (76) / DOCX (23) | median 100 % / 75 % |
| Most frequent failures | scanned pages 7, column order 3, text in graphics 2, doubled text 2 |
| Most frequent open criteria | overlapping text 29, page edge 24, scanned pages 9 |
| Findings of rules / root causes | 68 / 60 |

The score hardly separates the documents: most have 100, and a serious problem costs 3 to 15 points. That follows from the formula, and
most test files were built with one problem or none.

## Comparison with findings written by hand

The same calculation, once with the findings of the engine and once with the labels: a concrete problem breaks its criterion, a
risk leaves it open, the rest is met. 99 documents have a number in both, the other 7 in neither.

* Same score: 86 of 99. Absolute difference: mean 0.51, largest 15.0.
* **Five concrete problems are missed, and all five make the score too high:**

| Document | Missed | Score too high by |
|---|---|---|
| `fin-skills-as-picture` (v2) | skills exist only in a picture | 15.0 |
| `research-stored-line-by-line` (v1), `fin-stored-line-by-line` (v2) | columns mixed in the file itself | 8.3 each |
| `design-lost-ligatures` (v1), `fin-lost-letters` (v2) | letters without a trace | 2.9 each |

* No failure was invented. The other eight differences (0.4 to 3.3 points too low) come from criteria that the engine leaves open.
* The documents with a missed problem get 100 with full coverage. `limitations` names the gap, the number does not.
* The label of `fin-skills-as-picture` calls the problem undecided for the engine. Here it was entered by hand as broken.
* The small mean says little: most of the documents have no problem.

## Sensitivity

| Change | Documents with a number (of 106; default 99) | Largest change of a score | Pairs in reversed order |
|---|---|---|---|
| One category weight ± 20 % | 99 | 3.1 | 0 to 10 |
| Equal category weights | 99 | 6.7 | 4 |
| Category weight by number of criteria | 99 | 5.8 | 11 |
| Minimum coverage 30 % / 60 % | 99 | 0 | 0 |
| Minimum coverage 70 % / 80 % / 90 % / 100 % | 97 / 79 / 63 / 54 | 0 | 0 |
| Unread pages at most 25 % / 40 % / 75 % | 92 / 93 / 99 | 0 | 0 |
| Minimum words 30 / 120 / 200 | 99 / 85 / 7 | 0 | 0 |

* The order of documents with different problems depends on the weights. Do not rank documents by this score.
* A minimum coverage above 75 % would take the number from every DOCX without a table.
* The synthetic CVs are short. A minimum of 120 words already excludes 14 of them, so nothing here supports 60 as the right value.
* With eight random open criteria the bounds are about 50 points wide, and half of the cases have no number.

## Time

200 runs per document, scoring only.

| Benchmark | Median scoring time | Maximum scoring time |
|---|---|---|
| PDF, 1 page | 0.39 ms | 0.78 ms |
| PDF, 3 pages | 0.44 ms | 0.69 ms |
| PDF, 15 pages | 0.55 ms | 0.77 ms |
| PDF, two columns | 0.51 ms | 1.19 ms |
| PDF, scan | 0.39 ms | 0.73 ms |
| DOCX, small | 0.39 ms | 0.56 ms |
| DOCX, large | 0.52 ms | 1.09 ms |
| DOCX, tables and text boxes | 0.46 ms | 0.76 ms |

Always 19 criteria, 0 to 2 findings,
0 to 2 causes, below 0.1 MB of memory. The analysis before it takes 50 to 800 ms. No model, parser or new dependency is loaded.

## The privacy test that failed once

`test_no_contact_details_or_name_in_reports` failed once in Phase 7.1. Its output was not kept.

* The test looks for `7946`, part of the fictional phone number, in the whole report.
* `document_id` is the start of a hash of the file. Word files of the tests get a new hash in each run because they contain a time.
* Reproduced: a test file whose hash contains the digits gives `doc-7946023dd9900a6c`, and the old test fails. That ID was the only place
  with a match. In all 75 regular cases there was none.
* Expected frequency: 29 Word files × 13 positions / 65,536, about 0.6 % of the runs.

So the test could fail by chance in this way. **That the one failure had this reason is likely but cannot be proven.** The test now
checks that the ID is exactly the hash of the file and then searches the rest of the report. The list of private texts is unchanged.

## Tests

Full suite on the frozen state: 2,606 passed, 2 skipped (one covered by another test, one needs Tesseract), 1 expected failure (a known
gap of the matching). 181 tests are new. Ruff, mypy (strict) and `pip check` report nothing.

## Frozen state

`freeze/phase7.2-compatibility-score.json` (profile `phase7_2`) holds the engine, all scoring and compatibility policies, both datasets
and the tools. No older record was changed. Older records no longer verify, because scoring files were added and changed on purpose.

## Limits

1. Uncalibrated, no human review, no real CV, no commercial ATS.
2. Missed problems give a score that is too high, and no bound shows it.
3. The price of a failure depends on the number of neighbours in its category.
4. The extent of a problem has no influence.
5. Word files never get more than 75 % to 83 % coverage.
6. Coverage counts criteria, not pages. With unread pages it can be 100 %; the status, the missing bounds and the message show it.
7. OCR is not installed here, so scans that were read with OCR have not been scored.
