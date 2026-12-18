# Phase 6.1: reliability of the compatibility findings

Purpose: known analysis errors must not become unfair deductions when scores are built. **No score was implemented.**

| Decision | Result |
|---|---|
| Corrections | Done: chart pages, overlap, unsupported checks, soft-hyphen file, scoring eligibility, shared causes |
| Precision target (95) | **Met: 100** on 29 new files, only 8 findings |
| Recall target (90) and F1 target (92) | **Missed: 80.0 and 88.9** |
| Phase 7 | **Can start** with the eligibility contract below; scores must be labelled uncalibrated |

All files are synthetic, made and labelled by the author of the engine, and reviewed by no person. No commercial applicant
tracking system was tested.

## 1. Root causes

| Phase 6 error | Cause |
|---|---|
| Chart page reported as a scan | The parser calls a page "scanned" from picture area and missing text. TEXT-002 took that label as proof |
| Partly covered text missed | Only word boxes were compared, with half a word as the limit |
| Unsupported checks | Listed in the report as fixed text. A rule could pass without saying what it cannot see |
| Soft hyphens missed | The test file contains none: the change looked for "ment" and "tion", which the text does not have |

The file `design-overlap` was examined too. Its two lines nearly touch, but **no letter covers another**. The label claims more
than the page shows. File, label and miss stay as they are, and the rule was not tuned to find it.

## 2. Chart pages

Pages with fewer than 80 characters are drawn small in memory, and rows that look like lines of text are counted: many separate
marks, space above and below, changing from row to row, on an even background. Nothing is recognised, stored or logged.

| The page shows | Result |
|---|---|
| At least 8 such rows with half of all ink, or 3 rows with 70% | scan: TEXT-002 `fail` |
| Any other large picture: photo, chart, pattern, unclear scan | TEXT-002 `unknown`, no issue |
| Shapes in such rows | text as outlines: TEXT-003 `warning` |
| Any other large drawing | TEXT-003 `unknown` |

In the documents used while working, such rows held at least 78% of the ink on pages of text and at most 33% on charts. The report stays
`incomplete` if a page was not read, so `unknown` does not count as success. The parser itself is unchanged.

## 3. Overlap

The outlines of letters are compared. A warning needs 4 pairs of letters that cover each other by at least 10%, and it stays a
warning because the effect is not certain. Not counted: kerning, accents, the same letter drawn twice, raised figures, slanted
text, very large background letters and invisible text layers. The thresholds are heuristic and configurable
(`overlap_min_share`, `overlap_min_letters`).

## 4. Unsupported checks

`coverage.unsupported` gives nine checks an outcome for each file: `unknown`, `not_evaluated` or `not_applicable`. The model
rejects pass and fail. A rule that passes although one of them matters lists it in `open_checks`, for example ORD-001 with
`columns_stored_as_lines`. White or pale text on pictures, gradients or styled tables now gives `unknown` instead of a silent pass.

## 5. Scoring eligibility

| Kind of finding | Eligibility |
|---|---|
| Demonstrated failure (observed, `fail`) | `eligible`, once per root cause |
| Compatibility warning, portability risk | `needs_policy`: only with a separately configured and validated policy |
| Possible consequence of another issue on the same page | `needs_policy` |
| Practical advice, descriptive, limits of this engine, unreadable files | `excluded` |
| `unknown`, `not_applicable`, `not_evaluated` | never in an issue, and not a success |

The configuration sets the kind of each problem; which kind may count is fixed in the code and checked by the model.
`scoring_input(report)` returns `eligible`, `needs_policy`, `excluded`, `passed_with_open_checks` and the coverage. Phase 7 has to
report an incomplete assessment if pages were not read. Rules: [PHASE7_HANDOVER.md](PHASE7_HANDOVER.md).

## 6. Shared causes

Findings with one cause already formed one issue. New: if one issue can produce another and both touch the same page, the second
names the first in `possible_consequence_of` and is not eligible by default. It stays visible.

* A CV in two layers: `duplicate_text` is eligible, the detached dates that follow from it are not.
* A CV with mixed columns on page 1 and a scan on page 2: two eligible causes, because they are independent.
* No root cause was eligible twice in any file.

## 7. Results

| Measure | Original Phase 6 held-out | Same files now (exposed) | **New held-out, first run** | New files, Phase 6 engine |
|---|---|---|---|---|
| Files | 29 | 29 | **29** | 29 |
| Concrete precision | 88.9 | 100 | **100** (8 of 8) | 66.7 |
| Concrete recall | 80.0 | 80.0 | **80.0** (8 of 10) | 80.0 |
| Concrete F1 | 84.2 | 88.9 | **88.9** | 72.7 |
| Concrete recall, supported problems only | – | – | **100** (7 of 7) | – |
| All findings: precision / recall / F1 | 93.8 / 78.9 / 85.7 | 100 / 78.9 / 88.2 | **85.7 / 85.7 / 85.7** | 60.0 / 85.7 / 70.6 |
| False failures | 1 | 0 | **0** | 4 |
| False warnings | 0 | 0 | **2** | 4 |

The original results are unchanged on disk. The exposed column is a regression check: on all 70 known files there is no false
finding, and nothing is missed on development and validation. The new set is a diagnostic set with few problems: one more miss would
change recall by 10 points.

| Target | Goal | New held-out | Status |
|---|---|---|---|
| Concrete precision | ≥ 95 | 100 | met |
| Concrete recall | ≥ 90 | 80.0 | **missed** |
| Concrete F1 | ≥ 92 | 88.9 | **missed** |
| Evidence validity | 100 | 100 (30 of 30) | met |
| Repeatability | 100 | 100 (29 of 29) | met |
| No false failure on the known chart page | 0 | 0 | met |
| No eligibility for unknown or unsupported checks | 0 | 0 | met |
| One root cause eligible at most once | yes | yes | met |

Honest `unknown` and other expected answers: 60 of 62. Eligible root causes as labelled: 29 of 29 files. Two of those files have an
unsupported problem, so nothing is eligible there although a person would see a defect.

### Every error in the new held-out run

| File | What happened | Why it matters |
|---|---|---|
| `fin-stored-line-by-line` | Mixed columns missed | Unsupported: no deduction although there is a problem. Listed in `open_checks` |
| `fin-lost-letters` | Lost letters missed | Unsupported, same effect |
| `design-slanted-stamp` | Two false warnings (mixed columns, pale text) from a large slanted stamp behind the text | Neither is eligible. The pale-text warning is practical advice |
| `fin-skills-as-picture` | GRA-001 passed and the page counted as plain text, instead of `unknown` | The picture covers 24.3% of the page; the limit is 25%. `coverage.unsupported` does name the picture |

The label of `support-scan-few-lines` allowed `unknown`, because scans with few lines are a stated limit. It was found.
Nothing was changed after this run, so these errors are in the delivered code.

### Soft hyphens

| | Original file | Corrected file |
|---|---|---|
| U+00AD in the document | 0 | 7 |
| Result | miss, still counted | found (TYP-005, warning, `needs_policy`) |

Sensitivity analysis, **not a result**: the Phase 6 engine also finds the corrected file. With it, "all findings" of the original
run would be 94.1 / 84.2 / 88.9 instead of 93.8 / 78.9 / 85.7. Concrete numbers would not change. The file is not held-out evidence.

## 8. Fairness

Other names, employers, institutions, seniority, skills, colours, photos, photo pages and chart pages give no additional issue
and no failure. Both held-out pairs (other name, other employer) had equal outcomes and eligibility. Missing contact details are
practical advice and excluded; length alone gives no failure. This covers the tested variations only.

## 9. Supported and unsupported

Supported: see [ATS_COMPATIBILITY.md](ATS_COMPATIBILITY.md#what-can-and-cannot-be-checked). Not supported: words in pictures, OCR
quality, columns stored line by line, letters lost without a trace, DOCX page edges, colour on complex backgrounds, text under later
shapes, drawn skill levels, commercial systems.

## 10. Tests and preservation

| Check | Result |
|---|---|
| Full test suite | 1,253 passed, 2 skipped, 1 expected failure (Phase 6: 1,125 passed, 2 skipped, 1 expected failure) |
| Ruff check and format, mypy (strict, 123 files), pip check | clean |
| Parsing, extraction and matching code, policy 1.1.0, `.env` | unchanged |
| Phase 6 data, labels, results and configuration 1.0.0 | unchanged (compared by checksum) |
| Human review rows | 512, all still blank |

The first two full runs, on battery, each had one failure: an extraction time-limit test took a little more than its 3 s. The
code it tests is unchanged. On mains power it takes 1 s, and the full suite passes. The limit was not changed.

Two older test fixtures were corrected, because they did not contain what they claimed: the "scanned page" was a blank grey
picture, and the "outlines" were identical triangles. The first is now a picture of text, and the blank picture is a new case that
must be `unknown`. Two expectations changed from `pass` to `unknown` on purpose: white text on a gradient and in a styled table.

### Speed

Medians of 10 runs on mains power. Phase 6 was measured on battery, so the two must not be compared.

| Document | Parsing | Analysis | Total | Parser process |
|---|---|---|---|---|
| PDF, small (1 page) | 981 ms | 107 ms | 1,089 ms | 63 MB |
| PDF, large (15 pages) | 1,490 ms | 240 ms | 1,740 ms | 66 MB |
| PDF, text as outlines | 995 ms | 197 ms | 1,192 ms | 70 MB |
| PDF, scan without OCR | 920 ms | 191 ms | 1,113 ms | 68 MB |
| DOCX, large | 944 ms | 158 ms | 1,104 ms | 62 MB |

## 11. Remaining limitations

1. Columns stored line by line and letters lost without a trace are not found.
2. A scan is recognised by its look. Handwriting, sideways scans and large headlines can stay `unknown`; a picture page that
   consists of words, such as a certificate, counts as a scan even if it does not matter for the CV.
3. A large slanted background text can cause a false warning.
4. Pictures just below a quarter of the page do not make GRA-001 `unknown`.
5. Thresholds, severities and kinds are the author's choice and not calibrated.
6. Both held-out sets are exposed. The next correction needs new files, best made by someone else.
7. No human review (512 blank rows), no real CV, no OCR measurement, no memory limit for the worker on Windows.

## 12. Readiness for Phase 7

**Ready to start, under three conditions:** only `eligible` causes may cost anything; an incomplete assessment is shown as
incomplete; the score is labelled uncalibrated. Not ready for production.

## Reproduce

```powershell
.\.venv\Scripts\python.exe evaluation\tools\freeze.py verify phase6_1
```

Results: `evaluation/benchmarks/compatibility_v2/`. Data: [compatibility_v2.md](../evaluation/datasets/compatibility_v2.md).
