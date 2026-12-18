# Matching reliability report (Phase 5.0, step 4.1)

Corrections of denial, context, job priority and experience handling in the rule-based engine.
**All cases are synthetic, written by the AI assistant that wrote the rules, and not reviewed by a
person.** They show which sentence patterns are covered, not accuracy on real CVs.

**Outcome: large improvement, targets partly missed.** On sentences written after the rules were
frozen, denial recall rose from 13% to 74% and false confirmations fell from 49 to 18. The
confirmed-match precision target (97%) is far from met (67%).

> These are the original results of step 4.1. Step 4.2 changed the free-text default that caused most of
> the false confirmations: [POSITIVE_EVIDENCE_REPORT.md](POSITIVE_EVIDENCE_REPORT.md).

## Results

| Metric | Before correction | Exposed regression after correction | New held-out result | Target | Status |
|---|---|---|---|---|---|
| Denial precision | 82.6% (19/23) | 100% (59/59) | 100% (29/29) | ≥ 98% | met |
| Denial recall | 32.2% (19/59) | 100% (59/59) | **74.4% (29/39)** | ≥ 98% | **missed** |
| Denial F1 | 46.3% | 100% | 85.3% | – | – |
| Scope, sentences with several skills | 11/22 | 22/22 | 10/12 | – | – |
| Confirmed-match precision | 46.2% (48/104) | 100% (54/54) | **66.7% (36/54)** | ≥ 97% | **missed** |
| False confirmed | 56 | 0 | 18 | – | – |
| Denied skills reported as confirmed | 40 | 0 | 9 | 0 on existing cases | met on existing cases only |
| Job priority | 13/22 | 22/22 | **68.8% (11/16)** | ≥ 95% | **missed** |
| Experience limits (minimum, maximum) | 10/17 | 17/17 | **90% (9/10)** | ≥ 95% | **missed** (one case) |
| Numeric and other matching | 6/16 | 16/16 | 13/14 | – | – |
| Positive statements still confirmed | 42/44 | 44/44 | 28/29 | no regression | **missed** (one case) |
| Status macro-F1 | 0.52 dev, 0.60 val | 1.00 | 0.87 | – | – |
| Evidence text found at its position | 124/124 | 85/85 | 70/70 | 100% | met |
| The 43 checks of step 4 | 25/43 | 43/43 | – | no false confirmations on denials | met |

How to read the columns:

* **Before** and **Exposed** use the same cases: `dev.yaml` and `val.yaml` (158 cases). They were
  looked at while the rules were written, so 100% only says that the known cases are covered.
* **Held-out** is `test.yaml` (112 cases), written after the freeze `step4.1` and run once. The old
  engine scores 12.8% denial recall (5/39), 41.7% confirmed precision (35/84), 49 false
  confirmations, 7/16 priorities and 4/10 limits on the same file. It did confirm all 29 positives.
* The held-out set has the same author as the rules, so it is not an independent test. A few cases
  decide each percentage; one case of 10 is 10 points.

Held-out by kind: conflict 5/5, contrast 10/10, history 4/4, positive 6/6, several skills 12/14,
not a denial 10/12, scoped denial 4/5, direct denial 8/11, **third party 3/6, indirect denial 4/10,
learning 2/6**. Confusion tables and every case are in
`evaluation/benchmarks/reliability_v1/test_first_run/results.json`.

### Older benchmarks (exposed reruns, official files unchanged)

* Matching (225 pairs): identical accuracy and macro-F1 in every mode and split.
* Extraction: skills, records and polarity are identical. Priority accuracy falls from 100% to 98.2%
  on the test split, only because unneeded requirements now have the new priority `not_required`,
  while the frozen labels say `required` or `unspecified`.
* Of the 20 denial sentence pairs of step 4, 6 were confirmed before and none now.
* Median matching time for a pair went from 1.8 to 2.3 ms (95%: 2.8 to 5.3 ms; single runs).

## Root causes

| Stage | Problem | Example |
|---|---|---|
| Context classification | **A mention with no recognised cue counts as a positive claim.** Every gap in the rules becomes a confirmed skill | all below |
| Negation detection | Closed phrase lists, next to the name, only before it | "never deployed applications using AWS", "Unfamiliar with" |
| Negation scope | A bare "no" or "without", and lists after it, were not followed | "Python and SQL but no Docker" |
| Sentence segmentation | Only one physical line was read | "working / with Terraform" |
| Activity patterns | "Managed a team" was found inside "Never managed a team" | Leadership confirmed |
| Context classification | Past use was read as a denial; courses in a summary were ignored | "not used MySQL since 2020" |
| Requirement extraction | "React is not mandatory" was dropped: the name is ambiguous | nothing extracted |
| Priority classification | "Not needed" was a phrase list, and the priority stayed `required` | "You do not need to know Docker" |
| Experience ranges | A maximum suppressed the minimum; months were not read | "at least 2 and up to 5 years" |
| Experience ranges | "3 years of experience." was read as a job called "of" | no match with dated jobs |
| Match evaluation | A maximum alone failed a CV without experience | "no more than 3 years" |
| Languages | Denials were not checked | "I do not speak German" |

Evidence positions and evidence aggregation were not at fault.

## What changed

* `extraction/statements.py` (new) reads the sentence around a name: which clause it is in, what a
  negator governs, and whether the statement is a denial, a limited denial, past use, a plan, a
  course or about other people. It uses word classes (verbs of use, nouns of knowledge, mishaps),
  not stored sentences. A negated verb it does not know gives *uncertain*, never a claim.
* Each mention keeps a `qualifier`: denied, professional / production / advanced / credential denied,
  not current, historical, planned, personal.
* `extraction/jd_extractor.py`: "not needed" by structure, priority `not_required`, separate
  priorities within a sentence, separate minimum and maximum, months and number words.
* `matching/experience.py`: strict maximum ("less than"), maximum with missing dates, and a maximum
  without any experience (`not_applicable`).
* `matching/safeguards.py` (new): the last check before `confirmed`, rules MAT-SG-001 to 007. It can
  only lower a decision. A later semantic step must pass through it too.

Component versions: skill extractor and job extractor 1.2.0, languages 1.1.0, skill and experience
matchers 1.1.0. Configuration files are unchanged. No dependency was added, and there is no model.

**spaCy was checked and not used.** Its small English model parsed most of 8 probe sentences
correctly, but the application core does not depend on it, it is slower, and a parse still needs the
same word classes to tell "never missed" from "never used".

## Method

1. Step 4 failures traced to their stage; 93 development and 65 validation cases written; the
   unchanged engine measured (`before_dev`, `before_val`).
2. Rules written. About 130 extra probe sentences and all 4,679 skill mentions in the older
   datasets were then used to find more gaps and side effects. These probes count as development.
3. Engine frozen (`freeze/step4.1.json`, 107 files). Only then were the 112 held-out cases written,
   with other sentence patterns, and run once. Nothing was changed afterwards.
4. The same file was run on the old engine, from a temporary copy whose 86 source files match the
   `phase4-corrected` freeze.

## Remaining gaps

Not fixed, because tuning on held-out failures would make the result meaningless:

* **Indirect denials:** "new territory for me", "devoid of", "the absence of", "has passed me by",
  "would need training", "nothing in X", "X no", "no formal or informal experience", "any cause to".
* **Learning:** "working towards", "would love to learn", "introductory workshop", "starting a course".
* **Other people:** "the marketing department relied on X", "sat next to the Java team".
* **Wrongly denied or lowered:** "not unfamiliar with X", "no colleague wrote more Python than I
  did", and a sentence that names a skill for colleagues and then for the candidate.
* **Jobs:** "we are not looking for X", "no problem if you have never used X", two priorities joined by
  "while", and "not only X but also Y" (read as *not required*, the most harmful one).
* **Ranges:** "Min. 1 year, max. 3 years" (the period splits the sentence).
* "PMP (planned for 2027)" is confirmed as a certification.
* **Three of these are new errors:** the old engine handled "not only X but also Y" in a job, "no
  colleague wrote more Python than I did" and "not unfamiliar with X" correctly. The corrections broke them.
* Found later by a unit test: "X is one of the tools I have never used" (kept as an expected failure).
* Words with two meanings (Java coffee, zoo python) and internal audit taken as external audit.

**Likely next correction:** stop treating an unrecognised sentence as a claim. In free text, a
skill would be confirmed only when the sentence contains positive wording, and otherwise be
`partial`. This would turn most of the 18 false confirmations into partial matches, at the price of
fewer confirmed ones. It changes matching policy, so it needs a decision and a new held-out set,
preferably written by someone else.

## Human review and readiness for MPNet

* Reviewed cases: **0 of 270** (`evaluation/datasets/reliability_v1/HUMAN_REVIEW_MANIFEST.json`).
  There are no human-written examples.
* Comparing MPNet with MiniLM on the fixed step 4 cases can go ahead: it is an experiment, and it
  does not depend on these rules.
* Letting any semantic result reach `confirmed` is **not** ready. The safeguards rely on the sentence
  reader, which missed 10 of 39 unseen denials. Semantic matching stays off.

## Reproduce

```
.\.venv\Scripts\python.exe evaluation\tools\run_reliability_benchmark.py dev --show
.\.venv\Scripts\python.exe evaluation\tools\run_reliability_benchmark.py exposed
.\.venv\Scripts\python.exe evaluation\tools\freeze.py verify step4.1
```
