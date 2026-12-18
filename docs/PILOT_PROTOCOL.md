# Matching pilot protocol (Step 8.2A)

A 30-case pilot to find out whether two independent reviewers can understand and consistently apply
[HUMAN_ANNOTATION_RUBRIC.md](HUMAN_ANNOTATION_RUBRIC.md).

* **What it is:** a test of the rubric's usability, plus material for error analysis.
* **What it is not:** an accuracy test. The cases are synthetic, were written by the AI assistant that wrote the engine, and
  are **exposed**: the engine has been run and analysed on them since Step 4.2.
* **Keep away from reviewers.** This document, `evaluation/review_kits/pilot_8_2a/manifest.json` and everything outside the
  reviewer ZIP: they map pilot ids to case ids.

## 1. Case selection

Source: the 82 cases of `evaluation/datasets/confirmation_challenge_v1` (all reviewer answers blank). The steps are
implemented in `evaluation/tools/pilot.py` and can be repeated exactly: `select()` returns the same 30 every time.

1. **Exclusion.** Three cases are left out because their evidence is worded almost like an example in the rubric that
   reviewers read:
   * C023, "Terraform: never used";
   * C028, a skills entry plus "I have never used Docker";
   * C050, "Received weekly Tableau reports …".
   They were found by comparing the word overlap of every case with every quoted example in the rubric and the instructions,
   then checking by hand.
2. **Quotas.** Each of the dataset's 12 author categories gets a quota that sums to 30. The categories are used only to
   spread the selection and are never shown to reviewers.
3. **Forced cases.** Within a category, cases that are the only or best example of a required topic are taken first:
   * C017: a skills-list mention against "commercial experience";
   * C020: beginner against advanced;
   * C051 and C067: passive exposure;
   * C070: years asked, no dates;
   * C078: "not required";
   * C081: an exam booked, not passed.
4. **Fill.** The rest of each quota is filled in the order of sha256(`phase8.2a:` + case id).
5. **Order and ids.** The 30 cases are shuffled by sha256(`phase8.2a-order:` + case id) and numbered P01–P30, so that
   neighbouring rows do not share a category.

| Author category | Quota | Pilot cases |
|---|---|---|
| clear_positive | 4 | C007, C009, C010, C011 |
| skills_list | 3 | C013, C017, C020 |
| explicit_denial | 4 | C021, C022, C026, C027 |
| indirect_denial | 3 | C030, C033, C035 |
| third_party | 3 | C047, C051, C052 |
| learning | 3 | C037, C038, C040 |
| historical | 1 | C044 |
| mixed | 1 | C061 |
| ambiguous | 2 | C062, C067 |
| numeric | 3 | C070, C071, C074 |
| optional | 2 | C076, C078 |
| qualification | 1 | C081 |

**Required topics:**

| Topic | Cases |
|---|---|
| genuine skill evidence | C007, C009, C010, C011, C013 |
| direct denials | C021, C022, C026, C027 |
| indirect denials | C030, C033, C035 |
| third-party experience | C047, C052 |
| passive exposure | C051, C061, C067 |
| learning against professional experience | C037, C038, C040, C081 |
| proficiency | C020 |
| mention against experience | C017 |
| duration | C044, C070, C071, C074 |
| optional and not-needed requirements | C076, C078 |
| ambiguous evidence | C062, C067 |
| **conditional requirements** | **none: no case among the 82 has one** |

The conditional topic is covered by a practice example in the guide only, and is not measured.

**Difficulty.** 9 cases are straightforward (clear positives, bare-skill lists, explicit denials) and 21 are challenging.
The pilot leans on the difficult cases on purpose, because that is where a rubric fails.

## 2. Files

| What | Path |
|---|---|
| Blank workbook, reviewer A | `evaluation/review_kits/pilot_8_2a/ATS_Matching_Pilot_Reviewer_A.xlsx` |
| Blank workbook, reviewer B | `evaluation/review_kits/pilot_8_2a/ATS_Matching_Pilot_Reviewer_B.xlsx` |
| Package to send to A | `evaluation/review_kits/pilot_8_2a/packages/ATS_Matching_Pilot_Reviewer_A.zip` |
| Package to send to B | `evaluation/review_kits/pilot_8_2a/packages/ATS_Matching_Pilot_Reviewer_B.zip` |
| Selection, id map, hashes (internal) | `evaluation/review_kits/pilot_8_2a/manifest.json` |

**Workbook sheets:**
* `Instructions`
* `Review`: 30 rows. Columns `pilot_id`, `requirement`, `cv_evidence`, then the yellow answer cells `reviewer_id`,
  `reviewer_status` (drop-down with the 8 statuses), `reviewer_confidence` (drop-down: low, medium or high),
  `reviewer_explanation` and `more_context_needed` (drop-down: yes or no). The case text is locked (sheet protection, no
  password).
* `Feedback`

**Each ZIP holds only:**
* the reviewer's workbook;
* `PILOT_REVIEWER_GUIDE.md`;
* `HUMAN_ANNOTATION_RUBRIC.md`;
* a short `README.txt`.

The evidence text is in the workbook; there are no other source files.

**Leak check.** `pilot.leaks()` runs when the packages are built and again in the tests. It rejects:
* any file outside that list;
* a case id;
* the author's category names or label keys;
* a pilot case's evidence quoted in a document;
* workbook metadata.

Both packages passed.

## 3. Submission workflow

Run in PowerShell from the project folder. Keep returned files outside the kit folder.

**1. Store what comes back:**
* `evaluation\benchmarks\human_review_v2\pilot_8_2a\returned\ATS_Matching_Pilot_Reviewer_A.xlsx`
* `...\returned\ATS_Matching_Pilot_Reviewer_B.xlsx`

**2. Import reviewer A.** This writes `evaluation\benchmarks\human_review_v2\pilot_8_2a\submissions\reviewer_A.csv` (plus
`feedback_A.csv`) and checks it.

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.pilot import A evaluation\benchmarks\human_review_v2\pilot_8_2a\returned\ATS_Matching_Pilot_Reviewer_A.xlsx
```

**3. Import reviewer B:**

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.pilot import B evaluation\benchmarks\human_review_v2\pilot_8_2a\returned\ATS_Matching_Pilot_Reviewer_B.xlsx
```

**4. Validate both** (again, at any time). The exit code is 0 only if both are `complete`.

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.review_kit check matching evaluation\benchmarks\human_review_v2\pilot_8_2a\submissions\reviewer_A.csv evaluation\benchmarks\human_review_v2\pilot_8_2a\submissions\reviewer_B.csv --kit evaluation\review_kits\pilot_8_2a
```

**What a check rejects.** Invalid or incomplete files are listed and not processed further:
* duplicate, missing or unknown ids;
* edited case text;
* values outside the lists;
* two reviewer ids in one file;
* empty answers.

The reviewer fixes the listed rows; nothing is filled in. A second import of the same reviewer is refused. To re-import,
move the earlier CSV to an `archive` folder first.

**5. Agreement, disagreements and the adjudication export.** This needs two complete files with different reviewer ids.

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.review_kit compare matching evaluation\benchmarks\human_review_v2\pilot_8_2a\submissions\reviewer_A.csv evaluation\benchmarks\human_review_v2\pilot_8_2a\submissions\reviewer_B.csv --out pilot_8_2a-round1 --kit evaluation\review_kits\pilot_8_2a
```

It writes `evaluation\benchmarks\human_review_v2\matching\pilot_8_2a-round1\`:

* `agreement.json`, for `reviewer_status` and `reviewer_confidence`:
  * raw agreement;
  * Cohen's kappa;
  * per-status counts of each reviewer and specific agreement;
  * disagreement rate;
  * the list of disagreeing cases;
  * linear weighted kappa for confidence.
* `adjudication.csv`: one row per case with A's and B's answers and explanations. `final_reviewer_status` is already
  filled where A and B agree (`final_source = agreement`) and empty where they differ.

**6. Adjudication.**
1. Copy `adjudication.csv` to `evaluation\benchmarks\human_review_v2\pilot_8_2a\adjudicated.csv`. The generated file
   stays as it is.
2. A third person who has seen neither the engine output nor the author labels fills:
   * `final_reviewer_status` for every `adjudication` row;
   * `adjudicator_id`;
   * `adjudication_note`.
3. They also note every rubric problem that caused a disagreement.

**7. Import the adjudicated labels and compare them with the frozen engine:**

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.review_kit evaluate matching evaluation\benchmarks\human_review_v2\pilot_8_2a\adjudicated.csv --out pilot_8_2a-round1-eval --kit evaluation\review_kits\pilot_8_2a
```

It refuses:
* any missing final status;
* a status outside the list;
* an adjudicated row without `adjudicator_id`;
* a changed reference file.

It writes `evaluation\benchmarks\human_review_v2\matching\pilot_8_2a-round1-eval\evaluation.json`.

**The frozen engine** is the run `evaluation/benchmarks/confirmation_challenge_v1/step42_first_run/results.json`:
* It was made with matching policy 1.1.0 (config sha256 `57c20ea3…`, the current file).
* In Step 8.2A the current engine was run again on all 82 cases into a scratch folder: 0 differences.

**What the evaluation reports:**
* for the 30 cases: per-status precision, recall and F1; macro-F1; confirmed precision and recall; false confirmations and
  downgrades; the abstention rate; the confusion matrix;
* the author's labels judged by the same human labels.

With 30 exposed cases, these figures describe this pilot only. They are not an accuracy estimate.

Results are never overwritten; a second round uses `--out pilot_8_2a-round2`.

## 4. Pilot acceptance criteria (proposed)

The rubric counts as **usable** when all of the following hold. Nothing has been measured; there are no submissions.

| # | Criterion | Threshold | Source |
|---|---|---|---|
| 1 | Both reviewers completed all 30 cases independently | 30/30 each, `complete` | `pilot import`, `review_kit check` |
| 2 | No invalid answers | 0 problems | `check` |
| 3 | No duplicate or missing case ids | 0 | `check` |
| 4 | Raw agreement on status | ≥ 0.80 (24 of 30) | `agreement.json` |
| 5 | Cohen's kappa on status | ≥ 0.70; 0.60–0.70: revise the rubric, then go on; < 0.60: revise and repeat the pilot with new cases | `agreement.json` |
| 6 | Per-status disagreements | no status used ≥ 3 times by either reviewer with specific agreement < 0.50 | `agreement.json` → `per_class` |
| 7 | Uncertain answers | per reviewer: `ambiguous` ≤ 3 cases, `low` confidence ≤ 6 cases | `pilot import` output |
| 8 | Reviewer feedback | every `Feedback` entry about an unclear definition gets a written answer or a rubric change before Step 8.2 labelling | `feedback_A.csv`, `feedback_B.csv` |
| 9 | Cases needing more context | ≤ 3 cases marked `more_context_needed` by either reviewer. Each one is examined: if the shown text is too short, the case is removed from later scoring, not relabelled | `pilot import` output |
| 10 | Adjudication | every disagreement adjudicated with an id and a note | `evaluate` refuses otherwise |

**Agreement is not correctness.** Two reviewers can agree and both be wrong. So, in addition:

* The adjudicator also reads all agreed rows that contradict a written rubric rule. A rule that both reviewers read the same
  wrong way is a rubric defect, even at full agreement.
* Disagreements with the author's labels (`differs_from_author` in `evaluation.json`) are a list of cases to look at. They
  are not errors of the reviewers: the author's labels are not a reference.
* With 30 cases, kappa has a 95% interval of roughly ±0.2. A pass means "good enough to start labelling", not a measured
  reliability.

**If the pilot fails.** Revise the rubric (as version 1.1), record what changed and why, and repeat on 30 **other** cases.
Never re-label the same cases after seeing the disagreements and then report the new agreement.
