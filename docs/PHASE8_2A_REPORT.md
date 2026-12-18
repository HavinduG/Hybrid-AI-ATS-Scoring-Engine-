# Step 8.2A report: human review pilot preparation

Step 8.2A prepared a 30-case pilot to test whether two independent reviewers can apply the matching rubric.

* No reviewer answer exists.
* No agreement or accuracy figure was computed.
* No engine code, policy, weight, threshold, model, dataset, label or earlier result changed.

The pilot cases are synthetic, author-written and exposed. They are **not** held-out data.

## 1. Pilot case selection

* **Source:** 30 of the 82 `confirmation_challenge_v1` cases, chosen by a repeatable method
  ([PILOT_PROTOCOL.md](PILOT_PROTOCOL.md) §1, `evaluation/tools/pilot.py`).
* **Exclusions:** 3 cases whose wording copies a rubric example (C023, C028, C050).
* **Quotas:** a quota for each of the 12 author categories.
* **Forced cases:** 7 cases taken first for topics with few examples.
* **Fill and order:** the rest filled in sha256 order; the 30 are then shuffled and renamed P01–P30.
* **Coverage:** every required topic is covered except **conditional requirements**: none of the 82 has one. That topic
  appears only as a practice example in the guide.
* **Difficulty:** 9 straightforward, 21 challenging.

## 2. Reviewer workbook locations

* `evaluation/review_kits/pilot_8_2a/ATS_Matching_Pilot_Reviewer_A.xlsx`
* `evaluation/review_kits/pilot_8_2a/ATS_Matching_Pilot_Reviewer_B.xlsx`

The two workbooks are identical and blank. Each has three sheets:

* **Instructions:** steps, status definitions, confidence.
* **Review:** 30 rows with the pilot id, requirement and CV evidence (the whole evidence of the case, so the full context).
  The yellow answer cells are reviewer id; status (drop-down with the 8 statuses); confidence (drop-down: low, medium,
  high); optional explanation; and "more context needed" (yes or no). The case text is locked.
* **Feedback.**

**How they were made:**
* `openpyxl` is not installed, so the workbooks are written with the Python standard library; no dependency was added.
* I opened a copy in the installed Excel, invisibly, through automation. It opened without repair, and the drop-downs and the
  sheet protection were in place.
* I saved that copy with test values from Excel into the scratch folder and imported it with `pilot import`: the import read
  it correctly.
* That Excel instance was closed afterwards.

**Not included:** engine output, author labels, categories, case ids and expected results.

## 3. Reviewer ZIP archive locations

* `evaluation/review_kits/pilot_8_2a/packages/ATS_Matching_Pilot_Reviewer_A.zip`
* `evaluation/review_kits/pilot_8_2a/packages/ATS_Matching_Pilot_Reviewer_B.zip`

**Each holds only:**
* the reviewer's own workbook;
* `PILOT_REVIEWER_GUIDE.md`;
* `HUMAN_ANNOTATION_RUBRIC.md`;
* `README.txt`.

**Leak check** (when built and in the tests), no findings in either archive:
* no other files;
* no case ids;
* no author category names or label keys;
* no pilot evidence quoted in a document;
* no workbook metadata.

The id map (`manifest.json`) stays outside the archives.

## 4. Reviewer instructions

[PILOT_REVIEWER_GUIDE.md](PILOT_REVIEWER_GUIDE.md) covers, in plain words:
* what the engine does and what to assess;
* a nine-question order for choosing a status;
* when to use `insufficient_information` and `ambiguous`;
* a mention against demonstrated experience;
* unclear durations;
* other people's work;
* how to hand in.

It has 12 practice examples, written new for the guide and not among the pilot cases. One of them is a conditional
requirement.

## 5. Submission commands

[PILOT_PROTOCOL.md](PILOT_PROTOCOL.md) §3 gives the exact commands and paths for each step:

| Step | Command | Writes to |
|---|---|---|
| Import A, import B | `pilot import A …`, `pilot import B …` | `evaluation/benchmarks/human_review_v2/pilot_8_2a/submissions/` |
| Validate | `review_kit check … --kit evaluation\review_kits\pilot_8_2a` | |
| Agreement, disagreements, adjudication export | `review_kit compare … --out pilot_8_2a-round1 --kit …` | `evaluation/benchmarks/human_review_v2/matching/pilot_8_2a-round1/` |
| Adjudication | done by a third person in a copy, `pilot_8_2a/adjudicated.csv` | |
| Compare with the frozen engine | `review_kit evaluate … --out pilot_8_2a-round1-eval --kit …` | |

**The frozen engine** is the `step42_first_run` predictions. They were made with matching config 1.1.0, whose sha256 is
unchanged. The current engine reproduced all 82 predictions exactly when re-run into a scratch folder.

**Tool changes:**
* `review_kit.py` gained a `--kit` option; nothing else in it changed.
* New `evaluation/tools/pilot.py` (`prepare`, `import`) reuses the kit's checks, agreement and evaluation.

## 6. Pilot acceptance criteria

Proposed in [PILOT_PROTOCOL.md](PILOT_PROTOCOL.md) §4:

* both reviewers complete all 30;
* 0 invalid answers;
* 0 duplicate or missing ids;
* raw agreement ≥ 0.80;
* kappa ≥ 0.70 (0.60–0.70: revise the rubric; below 0.60: revise and repeat on new cases);
* no frequently used status with specific agreement < 0.50;
* per reviewer, `ambiguous` ≤ 3 and low confidence ≤ 6;
* every feedback item answered;
* ≤ 3 cases needing more context, each examined;
* every disagreement adjudicated.

**Agreement alone is not treated as correctness:**
* The adjudicator also checks agreed rows against the written rules.
* Differences from the author labels are only a list of cases to look at.
* With 30 cases, kappa has an interval of about ±0.2.

## 7. Data collection plan

[PILOT_DATA_COLLECTION_PLAN.md](PILOT_DATA_COLLECTION_PLAN.md):

* **Size:** 15 job descriptions and 50 CVs, giving 100 pairs. The roles are Software Engineer, Full-Stack Developer, DevOps
  Engineer, QA Engineer and Data Analyst.
* **Coverage:** junior, mid-level, senior and career changers; strong, moderate and weak pairs; PDF from four kinds of
  program, and DOCX.
* **Split:** by person and by advert: 10 / 10 / 30 CVs.
* **Sources:** consented volunteers, CVs written to a brief, and public adverts copied by hand.
* **Templates:** a consent template and an anonymisation checklist.

Nothing was collected or downloaded.

## 8. Test results

* **Full suite, first run:** 2,833 passed (2,828 earlier + 5 new pilot tests), 2 skipped (a test covered elsewhere;
  Tesseract not installed), 1 xfailed (known Terraform denial gap).
* **New tests:** 1 failure while writing them, in my own test helper (adjudication filled by text replacement in a
  multi-line CSV). I fixed it in the test.
* **Static checks:** ruff and formatting clean (354 files), strict mypy clean (133 files), pip check clean.

Verified unchanged:
* **Policies:** matching 1.1.0, compatibility 1.1.0, scoring 2.2.0; semantic and hybrid off.
* **Frozen state:** the freeze record `phase7.5-final-verification` verifies (951 files: source, configs, datasets, tools).
* **Files:** of 3,046 files hashed at the start, only the 5 intended files changed: `review_kit.py` (`--kit`), PROJECT_PLAN,
  README, evaluation/README and the 8.2 handover.
* **Review sheets:** the original 512 review rows are blank and unchanged, and the 8.1 kit is still blank.
* **Model:** the MiniLM check is `ok`, with no network attempt.
* **No download and no new dependency.**

## 9. Known limitations

* The cases are synthetic, were written by the engine's author, and are exposed. The pilot tests the rubric, not the
  engine's accuracy.
* No conditional requirement is among the 82 cases.
* Each case is a short snippet. Reviewers may find too little context, which `more_context_needed` records.
* 30 cases give wide agreement intervals.
* The author's categories were used to spread the selection. A reviewer who knew the dataset could guess some answers; the
  categories are not in the package.
* The workbook writer is minimal. It was checked against the installed Excel only, not LibreOffice or Google Sheets. A CSV
  import also works (`pilot import A file.csv` with the same columns).
* The rubric's examples teach the same patterns as some cases (third party, denials). Only near-verbatim copies were excluded.

## 10. Exact actions required from the project owner

1. Choose reviewer A, reviewer B and an adjudicator. None of them may have seen engine output or the dataset files. Give each
   an alias (for example `RA-01`).
2. Send A only `ATS_Matching_Pilot_Reviewer_A.zip` and B only `ATS_Matching_Pilot_Reviewer_B.zip`, from
   `evaluation/review_kits/pilot_8_2a/packages/`. Ask them to work alone, use no AI tools, and return the workbook.
3. Save the returned workbooks in `evaluation/benchmarks/human_review_v2/pilot_8_2a/returned/`, then run the import, check
   and compare commands of [PILOT_PROTOCOL.md](PILOT_PROTOCOL.md) §3.
4. Have the adjudicator fill `adjudicated.csv`, then run `evaluate`.
5. Judge the result against the acceptance criteria, and decide whether to revise the rubric or go on to the full kit.
6. Approve the sources, consent text and anonymisation owner of the data collection plan.
7. Accuracy correction is not started; it waits for your separate instruction.
