# Evaluation of the compatibility analysis

**Limits of every number here:** the files are synthetic, the author of the engine also made the files and labels, and no
person has reviewed them. Nothing here says how a commercial applicant tracking system behaves.

The sections up to "Reproduce" are the unchanged Phase 6 results of engine 1.0.0. [Phase 6.1](#phase-61-diagnostic-set) follows.

## Data

`evaluation/datasets/compatibility_v1`: 70 files (49 PDF, 21 DOCX) of 12 fictional candidates, made by
`evaluation/tools/generate_compatibility_dataset.py`.

| Split | Files | Without a problem | Used for |
|---|---|---|---|
| development | 23 | 8 | building and tuning |
| validation | 18 | 8 | checking and tuning |
| test (held out) | 29 | 10 | one run after the freeze |

* All versions of one candidate's CV are in the same split. The held-out files use other fonts, layouts and date styles.
* Producers: ReportLab, Edge (browser PDF) and python-docx. 19 of the 26 files without a problem have
  something that must not be reported, such as columns, tables, photos or colours.
* A label says what was put into the file. No label was made with the engine.
* Each label is `concrete` (text is lost, changed, mixed or unreadable) or a risk (other software may have trouble).
  Subjective design advice has no label and no rule.
* Known hard cases were included on purpose: columns stored line by line, and letters lost without a trace.

## Protocol

1. Rules and thresholds were tuned on development and validation only.
2. The state was recorded in `evaluation/benchmarks/freeze/phase6.json`: 201 files (code, configuration, data, tools)
   and 13 packages.
3. The held-out files were looked at as pictures and opened with a plain reader before the freeze, to repair defects of the
   generator. The engine did not see them.
4. The held-out run was done **once**: `evaluation/benchmarks/compatibility_v1/heldout_run1`. Nothing was changed
   afterwards, so the numbers describe the delivered code.

The misses have now been examined. **The held-out split is therefore exposed** and cannot serve as independent evidence again.

## Results

Counted per cause and document. "Concrete" counts only `fail` outcomes against concrete problems.

| | Development | Validation | **Held-out, first run** |
|---|---|---|---|
| Concrete: precision / recall / F1 | 100 / 100 / 100 (8) | 100 / 100 / 100 (4) | **88.9 / 80.0 / 84.2** (10) |
| All findings: precision / recall / F1 | 100 / 100 / 100 (15) | 100 / 100 / 100 (10) | **93.8 / 78.9 / 85.7** (19) |
| Critical problems found | 2 of 2 | 1 of 1 | **2 of 2** |
| Problem-free files with a finding | 0 of 8 | 0 of 8 | **1 of 10** |
| Evidence without an error | 28 of 28 | 19 of 19 | **33 of 33** |
| Same result when repeated | 23 of 23 | 18 of 18 | **29 of 29** |
| Sections recognised (complete analyses) | 118 of 118 | 88 of 94 | **146 of 148** |
| Reading order, neighbouring passages | 99.2% | 99.8% | **99.7%** |
| Rules that applied and gave a result | 770 of 1,104 | 599 of 864 | **983 of 1,392** |
| `unknown` outcomes | 63 | 0 | **34** |

In brackets: the number of labelled problems. **They are small.** One more miss changes held-out concrete recall by 10 points.

### Held-out by category

| Category | Found | False | Missed | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| File | 1 | 0 | 0 | 100 | 100 | 100 |
| Text and scans | 2 | 1 | 0 | 67 | 100 | 80 |
| Layout | 0 | 0 | 1 | – | 0 | 0 |
| Reading order | 1 | 0 | 1 | 100 | 50 | 67 |
| Headers and footers | 1 | 0 | 0 | 100 | 100 | 100 |
| Graphics | 1 | 0 | 0 | 100 | 100 | 100 |
| Typography and encoding | 2 | 0 | 2 | 100 | 50 | 67 |
| Hidden and pale text | 3 | 0 | 0 | 100 | 100 | 100 |
| Integrity | 1 | 0 | 0 | 100 | 100 | 100 |
| Sections | 1 | 0 | 0 | 100 | 100 | 100 |
| Contact | 1 | 0 | 0 | 100 | 100 | 100 |
| Dates | 1 | 0 | 0 | 100 | 100 | 100 |
| OCR, tables | no labelled problem in the held-out split | | | – | – | – |

### Every error in the held-out run

| File | What happened | Cause |
|---|---|---|
| `research-chart-picture` | **False failure:** a page with only a chart was reported as a scanned page | The size of the picture and the missing text decide. Without OCR the two cannot be told apart |
| `research-stored-line-by-line` | Mixed columns missed | Listed as unsupported before the run: the file stores both columns in one sequence |
| `design-lost-ligatures` | Lost letters missed | Listed as unsupported before the run: the remaining text is valid |
| `design-overlap` | Partly covered heading missed | Words must cover each other by half; here it was less |
| `support-soft-hyphens` | Soft hyphens missed | **Error in the data:** the file has none, because the change matched no text. It still counts as a miss above |

Two smaller points: the label of `arch-running-header` forgot its page number in the footer, which the engine reported
correctly; and `sec-doubled-text` gave one extra finding that follows from the doubled text, counted apart as a side effect.

### Targets

| Metric | Target | Held-out | Status |
|---|---|---|---|
| Valid evidence | 100% | 100% (33 of 33) | met |
| Repeatability | 100% | 100% (29 of 29) | met |
| Critical recall | ≥ 95% | 100% (2 of 2) | met, very few cases |
| Concrete precision | ≥ 95% | 88.9% (8 of 9) | **missed** |
| Concrete recall | ≥ 90% | 80.0% (8 of 10) | **missed** |
| Concrete F1 | ≥ 92% | 84.2% | **missed** |
| No failure only because of columns, tables, photos or colours | 0 | 1: the chart page | **missed** |
| No deduction for qualifications | 0 | 0 | met |
| No claim about files that cannot be opened | 0 | 0 | met |
| No machine-learning model loaded | none | none | met |

## Fairness

Changing only the name, employer, institution, contact details, seniority, years, colours or a photo gives the same outcome
for all 48 rules (`tests/compatibility/test_analyzer.py`, plus one pair each in validation and held-out). A graduate CV
without employment has no finding. This covers the tested variations, not every name or script.

## Speed and memory

Medians of 10 runs after one warm-up; Intel i5-1135G7, 16 GB, Windows 11, Python 3.13.1. **The laptop ran on battery**, and
parsing took more than twice the 1.0 s measured earlier on mains power. A cold start after a reboot was not measured.

| Document | Parsing | Analysis | Total | Highest total | Parser process |
|---|---|---|---|---|---|
| PDF, 1 page | 2,574 ms | 218 ms | 2,800 ms | 2,917 ms | 63 MB |
| PDF, 3 pages | 2,640 ms | 261 ms | 2,894 ms | 3,545 ms | 64 MB |
| PDF, 15 pages | 4,163 ms | 470 ms | 4,615 ms | 4,843 ms | 65 MB |
| PDF, two columns | 2,585 ms | 222 ms | 2,808 ms | 3,173 ms | 63 MB |
| PDF, text as outlines | 2,539 ms | 204 ms | 2,744 ms | 2,833 ms | 62 MB |
| PDF, scan without OCR | 2,305 ms | 198 ms | 2,489 ms | 2,740 ms | 61 MB |
| DOCX, small | 2,349 ms | 48 ms | 2,396 ms | 2,431 ms | 60 MB |
| DOCX, medium | 2,353 ms | 99 ms | 2,451 ms | 2,649 ms | 60 MB |
| DOCX, large | 2,354 ms | 504 ms | 2,866 ms | 2,998 ms | 62 MB |
| DOCX, tables and text boxes | 2,375 ms | 189 ms | 2,560 ms | 2,739 ms | 62 MB |

"Analysis" is probe, CV extraction and all rules; the rules alone take 2 to 64 ms. Most of "parsing" is the start of
the isolated process. The main process peaked at 98 MB. Memory of the parser process was sampled every 20 ms. Reports were
20 to 24 KB. Times per stage: `performance_run1.json`.

## Human review

`evaluation/datasets/compatibility_review_v1/human_review.csv` has 280 blank rows: four questions for each of the 70 files,
under neutral names. **Nobody has filled it in.** `key.json` connects the names with the labels; reviewers should not open it
first. The 232 rows of Phase 5 are unchanged and also blank. A person's judgement would confirm what is visible in a file. It
would still not show how a commercial system reads it.

## Reproduce

```powershell
.\.venv\Scripts\python.exe evaluation\tools\freeze.py verify phase6
```

Since Phase 6.1 this reports changed files. The Phase 6 engine is kept in `evaluation/baselines/phase6`.

```powershell
.\.venv\Scripts\python.exe evaluation\tools\run_compatibility_benchmark.py validation
```

## Phase 6.1 diagnostic set

`evaluation/datasets/compatibility_v2`: 36 files with pictures, scans, overlaps and unsupported layouts. Described in
[compatibility_v2.md](../evaluation/datasets/compatibility_v2.md). The held-out part (29 files, 4 new candidates, other fonts and
pictures) was run **once**, after the freeze `phase6_1` (171 files, 13 packages). Nothing was changed afterwards. It is now exposed.

| Measure | Phase 6 held-out, first run (engine 1.0.0) | Same files, exposed (1.1.0) | **New held-out, first run (1.1.0)** | New files, Phase 6 engine |
|---|---|---|---|---|
| Concrete: precision / recall / F1 | 88.9 / 80.0 / 84.2 | 100 / 80.0 / 88.9 | **100 / 80.0 / 88.9** (8 of 10) | 66.7 / 80.0 / 72.7 |
| All findings: precision / recall / F1 | 93.8 / 78.9 / 85.7 | 100 / 78.9 / 88.2 | **85.7 / 85.7 / 85.7** (12 of 14) | 60.0 / 85.7 / 70.6 |
| False failures | 1 | 0 | **0** | 4 |
| False warnings | 0 | 0 | **2** | 4 |

The second column is a regression check on known files, not accuracy. The numbers of the two held-out sets cannot be compared
with each other, because the files differ. The last column can be compared with the one before it.

Every error, the remaining measures and the soft-hyphen correction:
[PHASE6_1_RELIABILITY_REPORT.md](PHASE6_1_RELIABILITY_REPORT.md).

```powershell
.\.venv\Scripts\python.exe evaluation\tools\run_compatibility_diagnostic.py development
```
