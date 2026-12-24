# Extraction evaluation v2 (step 8.5)

Data: [evaluation/datasets/extraction_v2](../evaluation/datasets/extraction_v2/README.md).
**Synthetic, written and labelled by the author of the rules, not independently reviewed.** The
figures compare two rule sets on identical cases. They are not real-world or commercial accuracy.

Tools: `run_extraction_v2.py`, `run_extraction_end_to_end.py`, `run_extraction_fairness.py`,
`measure_extraction_performance.py`.
Results: `evaluation/benchmarks/extraction_v2/`. Wilson 95% intervals for shares; for F1,
percentile intervals over resampled documents.

## Protocol

1. Rules were tuned on dev and val (10 + 10 job descriptions, 4 + 4 CVs). Both are exposed.
2. Freeze `phase8.5-before-test-split`: code, configurations, labels, metrics, tools.
3. The test split (20 job descriptions, 10 CVs) was run **once** with both versions: `step85/test`.
   These are the results below. No rule was changed because of them.
4. Afterwards the older benchmarks showed two regressions on `reliability_v1` (already exposed):
   "We cannot consider applicants without Python." was dropped, and "Bonus points for Terraform."
   was read as required. Both were fixed, and the test split was run a second time
   (`step85_final/test`). **Every figure was identical.** The second run is not a held-out result.
   Running the older benchmarks before the freeze would have avoided this.

## Test split, first run

| Measure | 1.0.0 | 1.1.0 | 95% interval (1.1.0) | Target | Met |
|---|---|---|---|---|---|
| Requirement precision | 97/118 = 82.2% | 141/147 = **95.9%** | 91.4–98.1 | 95% | yes |
| Requirement recall | 97/148 = 65.5% | 141/148 = **95.3%** | 90.6–97.7 | 95% | yes |
| Requirement F1 | 72.9% | **95.6%** | 91.9–98.6 | 95% | yes |
| Requirement complete in every labelled field | 67/148 = 45.3% | 124/148 = 83.8% | 77.0–88.9 | – | – |
| Priority, correct | 79/97 = 81.4% | 129/141 = 91.5% | 85.7–95.1 | – | – |
| Priority macro-F1 | 77.2% | 88.3% | 79.8–92.9 | 95% | **no** |
| Conditions, precision | none found | 4/4 = 100% | 51.0–100 | 95% | yes, on 4 cases |
| Conditions, recall | 0/10 | 4/10 = 40.0% | 16.8–68.7 | 95% | **no** |
| Groups, exact (F1) | 58.8% | 92.7% (19 right, 1 extra, 2 missed) | 83.3–100 | 95% | **no** |
| Lengths of experience found | 7/7 | 22/22 = 100% | 85.1–100 | 98% | yes |
| Skill normalisation | 59/59 | 80/80 = 100% | 95.4–100 | 98% | yes |
| CV skill levels | 7/27 = 25.9% | 26/27 = 96.3% | 81.7–99.3 | 95% | yes |
| CV education F1 | 53.3% | 86.7% (13/2/2) | 71.4–100 | 95% | **no** |
| CV certification F1 | 47.6% | 87.0% (10/0/3) | 54.5–100 | 95% | **no** |
| Section F1 | 75.8% (P 100 / R 61.0) | 82.9% (P 82.9 / R 82.9) | 73.0–93.7 | 95% | **no** |
| Missed requirements reported as open | 0/51 | 7/7 | 64.6–100 | – | – |
| Evidence spans valid | 224/224 | 288/288 | – | 100% | yes |
| Repeatability | 30/30 | 30/30 | – | 100% | yes |

Lengths, normalisation and qualifiers are counted over the requirements that were found; that is
why 1.0.0 shows 7/7 with most lengths missed. "Met" refers to the point value. The lower end of
the interval is under the target in every row with an interval and a target.

Dev and val are at 100% on every measure with 1.1.0 (1.0.0: requirement F1 83.3% and 90.9%). The
distance between 100% and the test results shows how far the rules fit the wording they were
built on. Expect lower figures on real job descriptions.

### Requirement F1 by occupation (test, two job descriptions each)

| Occupation | 1.0.0 | 1.1.0 |
|---|---|---|
| Software engineering | 0.0 | 93.8 |
| Full-stack | 76.9 | 85.7 |
| DevOps/cloud | 69.2 | 100 |
| Data analytics | 69.2 | 90.3 |
| Quality assurance | 78.6 | 100 |
| Accounting | 80.0 | 96.6 |
| Administration | 69.2 | 88.0 |
| Sales | 75.0 | 100 |
| Civil engineering | 83.3 | 100 |
| Healthcare | 93.8 | 100 |

Every occupation improved. Technical and other occupations are not ordered in either direction.
With two documents each, single differences mean little.

## What is still wrong (test split, 1.1.0)

| Kind | Examples |
|---|---|
| Conditions not recognised (6) | "for front-end projects", "whenever …", "should you cover …", "Applicants who will support …", "On customer sites only:", "only needed in …". **Risk: a conditional requirement is treated as unconditional** |
| Headings not known (7) | "What would impress us", "Advantages", "Extras", "Could-haves", "Would be nice". Their items become `unspecified` instead of preferred |
| Paragraphs without headings | JD-T03: Node.js or Python, GraphQL and a role length were missed. All were reported as open |
| Extra requirements (6) | "a bachelor's degree" and "two years of experience" from one alternative read twice; "Our promise"; "Assembly language is of no importance to us" |
| Priority (12) | mostly preferred → unspecified under those headings; one not_required → required ("Market Research") |
| Names outside the rules | "Word" in "Basic Excel, Word and Outlook"; "Some exposure to Rust"; "Shorthand" |

None of these was fixed: the split is now exposed. Fixes belong in a later version, measured on a
new split.

## Historical data (exposed regression)

| Benchmark | 1.0.0 against step 8.4 | 1.1.0 against 1.0.0 |
|---|---|---|
| extraction_v1, all splits | – | all metrics equal |
| matching_v1, dev/val/test | every value equal | all metrics equal |
| confirmation_challenge_v1 | every value equal | every value equal |
| reliability_v1 dev, val | – | every value equal |
| reliability_v1 test, exposed | – | priority 14/16 → 15/16; five pairs `insufficient_information` → `not_evidenced`, because the requirement is now read |
| manipulation_v1, dev/test (744 cases each) | every value equal | score inflation, exclusions and confirmations equal; about 4% fewer evidence spans are listed, none invalid. In a sample of 30 cases the only cause was the job title "DevOps Engineer", which 1.0.0 also read as a required skill |
| interpretation_v1 dev | every value equal | accuracy 99.8% → 100% |
| interpretation_v1 validation | every value equal | equal |
| interpretation_v1 test | every value equal | accuracy 64.8% → 79.6%; confirmed precision 80.5% → 84.3%, recall 75.9% → 85.0%; false confirmations 49 → 42 |

The last row is **not** a held-out result. Step 8.5 was built to close the extraction gaps that this
very split had shown. Eight cases changed for the worse against their labels: "Passed the … examination
in 2021" is labelled as holding the certificate, and is now `ambiguous` on purpose.

The same benchmark showed a third fault: with the subject now read, "Computer Science BSc … left after
second year (2013 - 2015)" was confirmed as a degree. Such wording is now `incomplete`. The new test
split was run again (`step85_final2`); every metric was the same as in the first run.

Semantic isolation was not sampled in these re-runs. It is covered by the MiniLM tests of the suite
and by the live check in the [report](PHASE8_5_REPORT.md).

## Fairness probe

`run_extraction_fairness.py`, results in `fairness/run1`: one set of facts, 15 ways to write it
(experienced or graduate with an academic or personal project; fluent, non-native or note style;
four degree formats; two section orders; three kinds of skill list), against a short and a long job
description. With 1.1.0 all 15 get the same score (100 and 86.7). With 1.0.0 one differed:
"Computer Science BSc (Hons) - …" got 83.3 instead of 86.7, for its format alone. The texts are easy
and few. They can show a difference; they cannot prove fairness.

## End to end: what extraction errors do to the score

Same CV, same matcher (1.3.0), same scoring policy (2.4.0), three sources of requirements: **A**
extraction 1.0.0, **B** extraction 1.1.0, **C** the labels. Two rule-made CVs per job description.
C is a yardstick for the job side, not a measurement of the matcher.

| Test split, 40 pairs | A | B | C |
|---|---|---|---|
| Labelled requirements missing | 102/296 | 14/296 | – |
| Same match status as C | 186/296 = 62.8% | 280/296 = 94.6% | – |
| Confirmed, precision / recall against C | 86.7% / 67.5% | 93.5% / 93.5% | – |
| Confirmed where C says otherwise | 5 | 1 | – |
| Confirmed requirements that no label asks for | 3 | 4 | – |
| Not confirmed where C confirms (requirement found) | 0 | 0 | – |
| Same mandatory summary as C | 8/40 | 22/40 | – |
| Score available exactly when C has one | 33/40 | 36/40 | – |
| Mean score difference from C (points) | 18.3 | 6.2 | – |
| Largest score difference | 48.4 | **57.1** | – |
| Score within 1 point of C | 9/32 | 19/35 | – |
| Score higher / lower than C | 14 / 9 | 8 / 8 | – |
| Mean score coverage | 0.82 | 0.78 | 0.72 |
| Bounds given | 12 | 16 | 28 |

* B has no systematic direction. Its largest error (JD-T14) comes from one missed "Word" in "Basic
  Excel, Word and Outlook": Excel and Outlook are then credited one by one, while the labelled
  group of three fails as a whole.
* Coverage falls as extraction improves, since requirements that nobody can check are now listed
  instead of missing. **High coverage under 1.0.0 was partly unread text.**
* B gives fewer bounds than C on purpose: bounds are withheld while a statement is unread.
* On dev and val, B equals C in 20/20 mandatory summaries each. One val job description differs by
  up to 20 points because the label lists a duty that B reads as a duty and a named skill.

No weight, credit or formula was changed. For step 8.8: an unresolved criterion leaves the
denominator, so a missed or open requirement can raise the evaluated-only value.
