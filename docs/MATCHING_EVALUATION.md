# Matching evaluation (Phase 4)

**All data here is synthetic, machine-labelled and not human-reviewed. The generator and the engine have the same author, so nothing here is independent. These are not real-world accuracy figures.**

## 1. Dataset: matching_v1

| Split | Pairs | Requirement decisions | Group decisions | Use |
|---|---|---|---|---|
| dev | 60 | 940 | 90 | tuning |
| val | 45 | 703 | 67 | checked before the freeze; several fixes came from it |
| test | 120 | 1,885 | 180 | generated after the freeze, run once; now **exposed** |
| Total | 225 | 3,528 | 337 | 15 domains |

Labels come from the facts the generator collected while writing each pair (`evaluation/tools/generate_matching_dataset.py`, `matching_specs.py`), never from the engine. Regenerating a split is byte-identical; hashes are in each `manifest.json`.

**Known bias**
* The same author wrote the sentences, the occupation table and the rules. Job titles in the data largely match the engine's table.
* Each split has its own sentence templates, but only a few of each. One template can therefore decide a whole metric.
* An "absent" skill is sometimes placed in a CV that contains a related skill. The label says `not_evidenced`; the documented policy says `related`. These labels were **not** changed, so they count as errors.

## 2. Modes

* **Baseline A**: case-insensitive keyword search; no context or groups.
* **Baseline B**: canonical ids, aliases and a simple years comparison.
* **Oracle structured**: correct structured input; measures the matching rules alone.
* **Oracle text**: correct text through extraction and matching.
* **PDF and DOCX**: the real application path. PDF is reported as "end-to-end".

Oracle structured results are not application accuracy.

## 3. Official held-out result (single run after the freeze)

Frozen files: `evaluation/benchmarks/freeze/phase4.json`. Result: `evaluation/benchmarks/matching_v1/test/results.json` (SHA-256 `7ca8e2136f29…`). It is never overwritten.

| Metric | Baseline A | Baseline B | Oracle structured | Oracle text | End-to-end (PDF) | DOCX | Target | Status (PDF) |
|---|---|---|---|---|---|---|---|---|
| Confirmed precision | 41.6 | 45.7 | 100 | 89.3 | 89.3 | 90.0 | ≥ 97 | **missed** |
| Confirmed recall | 66.5 | 97.7 | 100 | 98.3 | 98.3 | 98.2 | ≥ 92 | met |
| Confirmed F1 | 51.2 | 62.3 | 100 | 93.6 | 93.6 | 93.9 | ≥ 94 | **missed** |
| Macro-F1 | 12.7 | 15.3 | 98.1 | 84.0 | 84.0 | 84.3 | ≥ 90 | **missed** |
| Exact and alias | 69.1 | 77.1 | 100 | 99.5 | 99.5 | 99.5 | ≥ 98 | met |
| Related discrimination | 71.4 | 70.0 | 96.5 | 95.8 | 95.8 | 95.7 | ≥ 95 | met |
| Negation | 1.7 | 0 | 100 | 0 | **0** | 0 | ≥ 98 | **missed** |
| General experience | 10.9 | 60.9 | 100 | 93.6 | 93.6 | 93.0 | ≥ 95 | **missed** |
| Skill-specific experience | 22.3 | 36.6 | 95.5 | 94.6 | 94.6 | 95.2 | ≥ 90 | met |
| Education | 19.2 | 40.0 | 100 | 100 | 100 | 100 | ≥ 95 | met |
| Certification | 38.3 | 38.3 | 100 | 100 | 100 | 100 | ≥ 95 | met |
| Groups | n/a | n/a | 100 | 98.9 | 98.9 | 98.8 | ≥ 95 | met |
| Evidence validity | n/a | n/a | 100 | 100 | 100 | 100 | 100 | met |
| Identical repeat output | n/a | n/a | 100 | 100 | 100 | 100 | 100 | met |

PDF accuracy over all statuses was 95.3. Bootstrap 95% intervals (PDF, resampled by pair): confirmed F1 92.0–95.0, precision 86.8–91.7, macro-F1 82.5–85.2.

**Confusion matrix, PDF (rows: expected)**

| | conf. | partial | related | not ev. | contra. | insuff. | ambig. | n/a |
|---|---|---|---|---|---|---|---|---|
| confirmed | 519 | 7 | | 2 | | | | |
| partial | 2 | 650 | | | | | | |
| related | | | 48 | | | | | |
| not_evidenced | 31 | 2 | 14 | 385 | | | | |
| contradiction | 29 | | | | 0 | | | |
| insufficient_information | | | 2 | | | 170 | | |
| ambiguous | | | | | | | 14 | |
| not_applicable | | | | | | | | 10 |

**By category, PDF** (accuracy / confirmed F1): technical skills 91.0 / 90.8; experience 94.4 / 95.7; language 99.2 / 99.0; soft skills, education and certifications 100 / 100; duties 100 (no confirmed examples). Confirmed false-positive rate 4.6%, false-negative rate 1.7%. Errors: 74 from extraction, 15 from matching.

### What failed

1. **Denials (62 of 89 errors).** The test template "No practical knowledge of X yet" was not in the engine's list of denial phrases. Every such denial was read as a listed skill and confirmed (31 denied, 29 contradictory), and 2 more decisions were wrong as a consequence. The cause was a design weakness: an enumerated phrase list.
2. **Experience (7).** "Experience in a customer support role" was treated as a skill, because of the words "a … role".
3. **Label and policy conflict (14).** Expected `not_evidenced`, engine answered `related` (see bias above).
4. **Single cases (6).** "Relied on Workday" and "Relied on Snowflake" missed (2); "The Linux Foundation", an issuer, read as Linux (1); "degree in English Language" read as a language requirement (1); Microsoft Office read as being learned (2).

## 4. After the fixes: exposed regression run

The causes were fixed in general form: denials are now recognised by structure (negator, modifiers, then a knowledge noun or a verb of use), with unit tests that use other wordings. The same 120 pairs were then rerun (`test_exposed_regression/`). **This run is not a held-out measurement. The split had been read before the fixes.**

| Metric (PDF) | Held-out (official) | Exposed rerun | Target |
|---|---|---|---|
| Confirmed precision / recall / F1 | 89.3 / 98.3 / 93.6 | 100 / 100 / 100 | 97 / 92 / 94 |
| Macro-F1 | 84.0 | 98.0 | 90 |
| Negation | 0 | 100 | 98 |
| General experience | 93.6 | 100 | 95 |
| Related discrimination | 95.8 | 96.1 | 95 |
| Skill-specific experience | 94.6 | 95.5 | 90 |

The 16 errors that remain are all the label and policy conflict above. The exposed figures show that the known defects are gone. They do not show how the engine handles the next unseen phrasing. Development and validation (same engine): PDF confirmed F1 100 and 100, macro-F1 98.2 and 98.2. Validation negation is 95.5, below target: one CV denies HubSpot and also lists a HubSpot certificate in progress.

## 5. Phase 3 regression

After all Phase 4 changes, on the Phase 3 datasets (oracle text; test is **exposed**):

| Split | Sections | Skills F1 | Requirements F1 | Groups | Evidence |
|---|---|---|---|---|---|
| dev | 100 | 99.2 | 100 | 100 | 100 |
| val | 100 | 99.2 | 100 | 99.2 | 100 |
| test (exposed) | 100 | 99.4 | 100 | 100 | 100 |

The official Phase 3 held-out file is unchanged (SHA-256 `1f90249e…`).

## 6. Human review

`evaluation/datasets/matching_v1/HUMAN_REVIEW_MANIFEST.json` lists all 225 pairs as `not_reviewed`. Human-reviewed, independent and real-CV results are **unavailable**.

## 7. Commands

```powershell
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe evaluation\tools\generate_matching_dataset.py --split dev
.\.venv\Scripts\python.exe evaluation\tools\run_matching_benchmark.py --split dev --errors 20
.\.venv\Scripts\python.exe evaluation\tools\run_matching_benchmark.py --split test --label exposed_regression
.\.venv\Scripts\python.exe evaluation\tools\measure_matching_performance.py
```

`freeze.py verify phase4` now fails, as expected: the engine changed after the held-out run. `freeze.py verify phase4-corrected` covers the current code.
