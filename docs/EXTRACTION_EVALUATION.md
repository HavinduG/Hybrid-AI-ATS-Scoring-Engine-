# Phase 3 extraction evaluation

**Labels.** All results below are on **synthetic** data (`evaluation/datasets/extraction_v1`). None of it has been **human-reviewed**. The data is **not independent**: the same author wrote the generator and the engine, although the gold comes from the generator's spec and never from the engine. The held-out test split is now **exposed**. These numbers measure the engine against the patterns this generator produces. They are **not** real-world CV accuracy, and Mode A (oracle text) figures are not end-to-end application accuracy.

## Protocol

1. Rules were developed on **dev**. **val** was examined before the freeze; the val-informed changes are listed in `docs/NLP_EXTRACTION.md` and `docs/JD_REQUIREMENTS.md`.
2. Freeze: `evaluation/tools/freeze.py record phase3 --profile phase3` hashed 90 files: engine source, extraction and parsing configuration, curated taxonomy, dataset generator, specs, baselines, benchmark runner and the freeze tool. It also recorded 13 package versions, including spaCy and en_core_web_sm. The record is `evaluation/benchmarks/freeze/phase3.json`.
3. The **test** split was generated **after** the freeze. It was evaluated **once** with `run_extraction_benchmark.py --split test --held-out`, which refuses to run unless the freeze verifies and refuses to overwrite an existing result.
   * Result: `evaluation/benchmarks/extraction_v1/test/results.json`;
   * SHA-256 at creation: `1f90249e0e23968f8c36e1a41079750f29a386250aba547b6874b82fc7d43466`.

   This first held-out result is kept unchanged. No engine change was made after it.
4. Parsing evaluation results from Phase 2 and 2.1 are untouched. The phase2.1 freeze no longer verifies against `src/`, as expected, because Phase 3 added code. The records themselves are kept.

## Modes

* **Mode A (oracle text).** The generator's text file goes straight into `CVExtractor.extract_text`. This isolates extraction.
* **Mode B (end-to-end).** The rendered PDF or DOCX goes through the secure Phase 2 parser (geometric strategy, unchanged), then `CVExtractor.extract`. This is application behaviour.
* **Error-source attribution.** A skill missed in Mode B but found in Mode A on the same document counts as caused by parsing.

Matching is value-based (normalised field values, no offsets), so modes A and B are comparable. The fixed reference date is 2026-06-30.

## Metrics (`src/ats_engine/evaluation/extraction_metrics.py`)

* **Precision, recall and F1** are micro-averaged unless stated. Macro-by-domain is also reported. F1 is 0 when gold exists and nothing was predicted, and undefined only when there is no gold.
* **Skills:** asserted, in-taxonomy skill ids (`skills`); `skills_all` also counts out-of-taxonomy gold as misses. Further metrics:
  * status accuracy;
  * context false-positive rate (negated, learning or third-party gold predicted as asserted);
  * normalisation accuracy (surface form to canonical id);
  * skill-to-record association.
* **Employment:**
  * relaxed (title token Jaccard ≥ 0.5 plus dates);
  * exact (title, employer and dates);
  * employer, date and employment-type accuracy;
  * total-duration absolute error in months.
* **Education, certifications (relaxed name Jaccard ≥ 0.4), projects, achievements, languages:** F1. Education and certifications also have status accuracy. Contact is measured as field accuracy.
* **Sections:** multiset F1 on the types of headed sections.
* **Requirements:** P/R/F1 on explicit, non-`other` requirement keys. `requirements_all` also counts out-of-taxonomy gold. Skill requirements are measured separately. Also: priority macro-F1 and accuracy, group F1, polarity accuracy, and false positives from excluded sections (company or benefits text predicted as requirements).
* **Evidence validity:** the share of evidence spans whose snippet equals the source text at the span.
* **Repeatability:** each document is extracted twice, and the outputs must be identical apart from timings.
* **Performance:** import, configuration and taxonomy load, spaCy load, parse time, per-document extraction time (median, p95, max), cold first document, and per-component medians.

## Baselines (`evaluation/baselines/extraction_baselines.py`)

* **Baseline A:**
  * section headings from a small exact list of standard headings;
  * skills by case-insensitive regular expressions over **canonical names only** (no aliases, context or ambiguity handling);
  * basic "Mon YYYY – Mon YYYY" dates;
  * every skill in a JD and every "N years" becomes a *required* requirement.
* **Baseline B:** spaCy `en_core_web_sm`:
  * a `PhraseMatcher` over every taxonomy alias (LOWER attribute);
  * NER ORG entities as employers, plus the same date patterns;
  * a sentence-level "preferred" cue for JD priority.

Both baselines use the same taxonomy as the engine, so the comparison measures extraction logic, not vocabulary.
* Neither baseline produces groups or evidence, so those are reported as 0 or n/a. Neither handles context, so negated and learning skills count as asserted (context false-positive rate 100%).

## Results

### Held-out test (30 CVs, 18 JDs): the result of record

| Component | Baseline A (Mode A) | Baseline B (Mode A) | Oracle-text F1 (Mode A) | End-to-end F1 (PDF / DOCX) | Held-out result | Target | Status |
|---|---|---|---|---|---|---|---|
| Section detection F1 | 12.9 | 12.9 | 93.8 | 93.8 / 93.8 | 93.8 | ≥ 95 | **not met** |
| Skills precision | 94.5 | 92.2 | 98.7 | 98.7 / 98.7 | 98.7 | ≥ 95 | met |
| Skills recall | 81.5 | 94.3 | 100.0 | 97.1 / 100.0 | 100.0 | ≥ 90 | met |
| Skills F1 | 87.5 | 93.2 | 99.4 | 97.9 / 99.4 | 99.4 | ≥ 92 | met |
| Skill normalisation accuracy | – | – | 100.0 | – | 100.0 | ≥ 98 | met |
| Employment F1 (relaxed / exact) | 65.9 / 38.8 | 65.9 / 32.9 | 100.0 / 100.0 | 100.0 / 100.0 | 100.0 | ≥ 90 | met |
| Date accuracy | 96.4 | 96.4 | 100.0 | 100.0 / 100.0 | 100.0 | ≥ 95 | met |
| Education F1 | 0.0 | 0.0 | 100.0 | 100.0 / 100.0 | 100.0 | ≥ 90 | met |
| Certification F1 | 0.0 | 0.0 | 100.0 | 98.8 / 98.8 | 100.0 | ≥ 90 | met |
| Requirements precision | 71.5 | 71.3 | 99.6 | 99.6 / 99.6 | 99.6 | – | – |
| Requirements recall | 60.0 | 69.3 | 99.6 | 99.6 / 99.6 | 99.6 | – | – |
| Requirements F1 | 65.2 | 70.3 | 99.6 | 99.6 / 99.6 | 99.6 | ≥ 90 | met |
| Priority macro-F1 | 26.1 | 41.6 | 100.0 | 100.0 / 100.0 | 100.0 | ≥ 90 | met |
| Requirement grouping F1 | 0 (not attempted) | 0 (not attempted) | 90.8 | 90.8 / 90.8 | 90.8 | ≥ 90 | met (narrowly) |
| Evidence validity | n/a | n/a | 100.0 | 100.0 / 100.0 | 100.0 | 100 | met |

Mode B runs the JD as text in both B columns: JDs are text input to `/jobs/extract`, so the B columns repeat Mode A for requirements. On the test split the headings were split-specific, which explains the baselines' collapse in section detection (12.9) and education (0.0): they only know exact headings.

Further held-out measurements (improved engine, Mode A):

* `skills_all` F1 97.8 (P 98.7, R 96.9): out-of-taxonomy gold counts as missed;
* skill status accuracy 96.3%; context false-positive rate 0/8; association 100%;
* projects, achievements and languages F1 100; contact field accuracy 100%; certification status accuracy 97.6%;
* duration error 0.0 months (n = 25);
* requirement polarity 100%; excluded-section false positives 0/36; JD section F1 100;
* repeatability 48/48 identical; extraction failures: none.

Error-source attribution on the test split: B_pdf has 9 skill misses caused by parsing and 0 false positives; B_docx has 0 and 0.

Macro-F1 by domain: skills 99.4, employment 100, sections 94.2, requirements 99.8. The lowest domains are software skills 97.4 and JD software requirements 96.8. By difficult case, the lowest are `third_party_skill` skills F1 93.8, `headless` 96.8, `negated_skill` 97.0, and JD `min_count_group` groups F1 88.5.

#### Held-out failure analysis (read-only; nothing was changed)

* **Sections (10 FN + 10 FP).** The heading "Courses & Certifications", which is new in this split, maps to *training*, not *certifications*. The same cause gives credential-linked skills `education_or_training` instead of `certified` (5 CVs), and one "training_course" certification status.
* **Groups (11 FN).** The `all_of` pair in "Excellent communication and teamwork skills" is not grouped.
* **Skills.** Three negation phrasings were read as *uncertain*. A vendor name in a credential ("HubSpot … Certification") is read as a certified skill. Job-title-only skills and a soft skill shown by an activity differ from the gold's conventions.
* **Requirements.** "5+ years … in Node.js" was read once as general experience. Out-of-taxonomy tools are not extracted (by design).

Fixing these now and re-running would make the test split a development split. Any fix belongs to a later version with a newly generated held-out split.

### Validation (30 CVs, 18 JDs): last run before the freeze

| System | Mode | Sections F1 | Skills P/R/F1 | Employment F1 | Dates | Education | Certifications | Requirements P/R/F1 | Priority | Groups |
|---|---|---|---|---|---|---|---|---|---|---|
| improved | A | 100.0 | 98.4/100.0/99.2 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0/100.0/100.0 | 100.0 | 93.0 |
| improved | B_pdf | 100.0 | 98.4/99.1/98.7 | 100.0 | 100.0 | 100.0 | 98.8 | 100.0/100.0/100.0 | 100.0 | 93.0 |
| improved | B_docx | 100.0 | 98.4/100.0/99.2 | 100.0 | 100.0 | 100.0 | 98.8 | 100.0/100.0/100.0 | 100.0 | 93.0 |
| baseline A | A | 37.6 | 93.7/83.9/88.5 | 58.0 | 100.0 | 48.1 | 0.0 | 69.1/54.8/61.1 | 24.9 | 0 |
| baseline B | A | 37.6 | 91.4/94.3/92.9 | 58.0 | 100.0 | 48.1 | 0.0 | 71.2/64.6/67.7 | 51.8 | 0 |

The first val run, before the val-informed changes, gave sections 95.8, employment 94.7 and education 76.6. The bare "Qualifications" heading was missing, and brackets were left in employer names.

### Development (40 CVs, 24 JDs): tuning split, optimistic by construction

| System | Mode | Sections F1 | Skills P/R/F1 | Employment F1 | Dates | Education | Certifications | Requirements P/R/F1 | Priority | Groups |
|---|---|---|---|---|---|---|---|---|---|---|
| improved | A | 100.0 | 99.1/99.5/99.3 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0/100.0/100.0 | 100.0 | 94.7 |
| improved | B_pdf | 100.0 | 99.0/96.5/97.7 | 100.0 | 100.0 | 100.0 | 99.1 | 100.0/100.0/100.0 | 100.0 | 94.7 |
| improved | B_docx | 100.0 | 99.1/99.5/99.3 | 100.0 | 100.0 | 100.0 | 98.2 | 100.0/100.0/100.0 | 100.0 | 94.7 |
| baseline A | A | 88.1 | 95.0/84.4/89.4 | 78.6 | 93.7 | 79.7 | 40.0 | 71.2/60.7/65.5 | 23.1 | 0 |
| baseline B | A | 88.1 | 92.1/94.1/93.1 | 78.6 | 93.7 | 79.7 | 40.0 | 71.4/68.9/70.1 | 50.2 | 0 |

Earlier dev measurements during development are recorded in the Phase 3 report for transparency. One example: employment F1 was 80.9 before the body-line fix.

### Performance (held-out run, Windows 11, Python 3.13.1, in-process parser)

| Measure | Value |
|---|---|
| Package import | 0.70 s |
| Configuration + taxonomy load | 0.017 s |
| spaCy model load (Baseline B only) | 0.38 s |
| Parse, median (PDF + DOCX) | 85.3 ms |
| CV extraction, median / p95 / max (Mode A) | 5.9 / 7.0 / 42.3 ms (max = cold first document) |
| JD extraction, median / p95 | 2.0 / 2.4 ms |
| Cold first document / warm median | 42.3 / 5.9 ms |
| Component medians (ms) | skills 2.85, achievements 0.80, employment 0.69, contact 0.33, education 0.29, sections 0.24, certifications 0.17, linking/evidence 0.12, languages 0.09 |
| Baseline B CV extraction, median | 36.3 ms |

## Reproduce

```powershell
.\.venv\Scripts\python.exe evaluation\tools\generate_extraction_dataset.py --split dev
```

```powershell
.\.venv\Scripts\python.exe evaluation\tools\run_extraction_benchmark.py --split dev
```

```powershell
.\.venv\Scripts\python.exe evaluation\tools\freeze.py verify phase3
```

The held-out command (`--split test --held-out`) refuses to overwrite the recorded result.
