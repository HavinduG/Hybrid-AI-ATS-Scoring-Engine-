# MiniLM, MPNet and TF-IDF compared (Phase 5.0 step 7)

**Provisional choice: all-MiniLM-L6-v2, batch size 16, 10 to 20 passages per requirement for a later
reranker.** MPNet finds more evidence in the top 5, but ranks the first hit no better, puts misleading
evidence above real support more often, and takes about six times as long.

All cases are **synthetic, written by an AI assistant that knows the engine, and not human-reviewed**.
They can show differences between models on these cases. They do not estimate real-world accuracy.
Similarity is raw cosine, never a match score. Semantic matching stays disabled.

## Rerun

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.compare --out run2
```

About 20 minutes; leave the computer alone meanwhile. An existing folder is never overwritten. Results:
`evaluation/benchmarks/model_comparison_v1/run1/` (`summary.json`, `quality.json` with every pair and
ranking, `performance.json` with every timed process, `tables.md` with all metrics). A first attempt
crashed on MPNet before saving anything; its numbers are lost and none is used here.

## Conditions

| | |
|---|---|
| Computer | Intel i5-1135G7 (8 logical CPUs), 16,163 MB RAM, 5.8 to 6.2 GB free, Windows 11 |
| Software | Python 3.13.1, torch 2.15.0+cpu, sentence-transformers 5.7.0, transformers 5.24.1, scikit-learn 1.9.1 |
| Settings | CPU, 4 threads, network blocked, models on D: at their pinned revisions, hashes checked |
| Power | mains, read from Windows at the start of each of the 8 timed processes; plan "Acer"; saver off |
| Other load | 1 to 16% CPU before each process, except 40% before the first MiniLM process |
| Order | four rounds, the model that goes first alternates, one process per model and round |

The step 6 timings were taken on battery. Do not compare them with these.

## Method

* **Same input for every strategy.** One passage per CV line without headings, with the same id, text
  and offsets. The longest has 19 tokens, so nothing is cut by either model.
* **Two retrieval sets.** The five CVs and 43 requirements of step 4, and stress CVs for three
  professions with 25, 50 and 100 lines. The three sizes share the same 30 requirements and labelled
  lines; only the number of distracting lines grows. They are not three independent samples.
* **Labels and the selection rule were written before any of these scores existed**
  (`evaluation/datasets/model_comparison_v1/`).
* **TF-IDF** (scikit-learn, cosine): words, words plus pairs, and 3 to 5 characters. Vocabulary and IDF
  come only from the CV being searched. A passage sharing no term counts as not retrieved.
* **Metrics** are averaged over requirements that have relevant evidence. Equal scores (six decimals)
  keep the CV order. A retrieved denial is useful evidence, not a met requirement.
* Seven of the 43 requirements have no evidence in the CV and are left out of the metrics. Their best
  passage still reached 0.65 (MiniLM) and 0.59 (MPNet): a high score does not mean evidence exists.
* MiniLM reproduced all 43 rankings of step 4.

## Evidence retrieval

Supporting evidence only, step 4 CVs (29 requirements):

| Strategy | Recall@1 | Recall@3 | Recall@5 | Recall@10 | MRR | nDCG@5 |
|---|---|---|---|---|---|---|
| TF-IDF words | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 |
| TF-IDF words and pairs | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 |
| TF-IDF characters | 0.397 | 0.534 | 0.638 | 0.793 | 0.520 | 0.526 |
| MiniLM | **0.638** | 0.810 | 0.879 | 1.000 | **0.760** | 0.770 |
| MPNet | 0.552 | **0.879** | **1.000** | 1.000 | 0.735 | **0.803** |

Supporting or contradictory evidence, step 4 CVs (36 requirements):

| Strategy | Recall@1 | Recall@3 | Recall@5 | Recall@10 | MRR | nDCG@5 |
|---|---|---|---|---|---|---|
| TF-IDF words | 0.222 | 0.278 | 0.278 | 0.278 | 0.250 | 0.257 |
| TF-IDF words and pairs | 0.222 | 0.278 | 0.278 | 0.278 | 0.250 | 0.257 |
| TF-IDF characters | 0.431 | 0.611 | 0.722 | 0.847 | 0.574 | 0.590 |
| MiniLM | **0.639** | 0.819 | 0.903 | 1.000 | **0.768** | 0.785 |
| MPNet | 0.569 | **0.875** | **1.000** | 1.000 | 0.746 | **0.808** |

These CVs have only 13 to 16 passages, so Recall@10 says little here. The stress CVs show more.

## Stress test

| CV lines | Strategy | Supports: Recall@1 | @3 | @5 | @10 | MRR | nDCG@5 | Supports or denies: Recall@5 | @10 | MRR |
|---|---|---|---|---|---|---|---|---|---|---|
| 25 | TF-IDF characters | 0.094 | 0.281 | 0.312 | 0.594 | 0.285 | 0.226 | 0.600 | 0.750 | 0.547 |
| 25 | MiniLM | 0.531 | 0.750 | 0.812 | 0.875 | 0.736 | 0.714 | 0.867 | 0.933 | 0.780 |
| 25 | MPNet | 0.531 | 0.844 | 0.844 | 0.875 | 0.744 | 0.729 | 0.917 | 0.933 | 0.797 |
| 50 | TF-IDF characters | 0.031 | 0.219 | 0.312 | 0.406 | 0.208 | 0.183 | 0.600 | 0.650 | 0.505 |
| 50 | MiniLM | 0.531 | 0.750 | 0.812 | 0.844 | 0.710 | 0.695 | 0.867 | 0.883 | 0.765 |
| 50 | MPNet | 0.531 | 0.719 | 0.844 | 0.844 | 0.722 | 0.712 | 0.917 | 0.917 | 0.779 |
| 100 | TF-IDF characters | 0.031 | 0.031 | 0.219 | 0.281 | 0.145 | 0.119 | 0.550 | 0.583 | 0.468 |
| 100 | MiniLM | 0.469 | 0.625 | 0.750 | 0.844 | 0.657 | 0.633 | 0.833 | 0.883 | 0.736 |
| 100 | MPNet | 0.469 | 0.625 | 0.844 | 0.844 | 0.662 | 0.668 | 0.917 | 0.917 | 0.745 |

16 requirements have support and 14 only a denial. Word TF-IDF found 3 to 16% of the support.

* Word overlap is not enough: TF-IDF mostly finds denials, because they repeat the requirement.
* MPNet's clear advantage is the top 5. At 10 both models find the same support on average.
* Both miss the same hard paraphrase: for "Application security", "Closed eleven holes found by the
  penetration testers" is 56th of 100 with MiniLM and 33rd with MPNet.

## Hard negatives

Passages that look right but do not count (Angular for React, Azure for AWS, a manager's team for
leadership):

| Set | Strategy | in top 1 | top 3 | top 5 | above the best support | above the denial |
|---|---|---|---|---|---|---|
| Step 4 CVs | TF-IDF characters | 40% | 70% | 70% | 3 of 7 | 2 of 6 |
| Step 4 CVs | MiniLM | 35% | 80% | 95% | 1 of 7 | 2 of 6 |
| Step 4 CVs | MPNet | 45% | 90% | 95% | 2 of 7 | 2 of 6 |
| 100 lines | TF-IDF characters | 9% | 30% | 35% | 6 of 9 | 2 of 14 |
| 100 lines | MiniLM | 22% | 52% | 61% | 1 of 9 | 4 of 14 |
| 100 lines | MPNet | 22% | 61% | 70% | 3 of 9 | 3 of 14 |

* Above support, MiniLM: credit control, mentoring. MPNet: the same two, plus health and safety,
  budgeting and patient care.
* Above a denial (both sets): external audit, pay-per-click and midwife with both models; payroll, Dutch
  (German ranked first) and life support with MiniLM; Spanish (Portuguese ranked first) and ACCA with MPNet.
* TF-IDF's low top-k rates are not a strength: it retrieves little of anything.

## Similarity

The 94 unchanged pairs of step 4:

| Evidence | Pairs | MiniLM min / median / max | MPNet min / median / max |
|---|---|---|---|
| Supports | 28 | 0.136 / 0.414 / 0.625 | 0.238 / 0.467 / 0.703 |
| Related, not the same | 20 | 0.152 / 0.388 / 0.802 | 0.138 / 0.441 / 0.781 |
| Explicit denial | 15 | 0.359 / **0.708** / 0.889 | 0.254 / **0.685** / 0.818 |
| Indirect contradiction | 4 | 0.357 / 0.687 / 0.770 | 0.384 / 0.548 / 0.705 |
| Learning only | 1 | 0.829 | 0.682 |
| Number falls short | 9 | 0.647 / **0.841** / 0.953 | 0.713 / **0.843** / 0.894 |
| Qualification not complete | 3 | 0.641 / 0.698 / 0.778 | 0.533 / 0.722 / 0.835 |
| Unrelated | 14 | -0.073 / 0.162 / 0.454 | -0.070 / 0.186 / 0.342 |

Mean, standard deviation and distribution are in `summary.json`, every pair in `tables.md`. A random
supporting pair beats an unrelated one 87% (MiniLM) and 97% (MPNet) of the time, a related one 55% and
56%, and a denial only 10% and 19%. Part of that last gap is wording: denials repeat the requirement.

**Closely worded pairs** remove that effect. Each requirement has a satisfying and a misleading sentence.
A difference up to 0.01 is a tie.

| Misleading evidence | Pairs | MiniLM higher / lower / tie | mean margin | MPNet higher / lower / tie | mean margin |
|---|---|---|---|---|---|
| Explicit denial | 8 | 7 / 0 / 1 | 0.113 | 8 / 0 / 0 | 0.101 |
| Limited experience | 8 | 4 / **4** / 0 | 0.019 | 4 / **4** / 0 | 0.015 |
| Someone else's experience | 8 | 7 / 1 / 0 | 0.081 | 8 / 0 / 0 | 0.093 |
| Related technology | 10 | 10 / 0 / 0 | 0.301 | 10 / 0 / 0 | 0.204 |
| Not enough time | 8 | 5 / 0 / 3 | 0.028 | 5 / 2 / 1 | 0.012 |
| Unfinished qualification | 8 | 8 / 0 / 0 | 0.112 | 5 / 2 / 1 | 0.086 |
| **All new pairs** | 50 | **41 / 5 / 4** | 0.117 | **40 / 8 / 2** | 0.090 |
| Step 4: denials | 20 | 14 / 5 / 1 | 0.058 | 16 / 2 / 2 | 0.078 |
| Step 4: numbers and status | 12 | 10 / 1 / 1 | 0.067 | 9 / 1 / 2 | 0.052 |

Both models can prefer the wrong sentence: MiniLM scores "Started a beginner's course on React" 0.23
above "Built three commercial sites with React"; MPNet scores "Beginner Excel user" 0.11 above "Advanced
Excel user" for advanced Excel. Margins between models are on different scales; the counts are comparable.

## Longer text (separate experiment)

The 100-line CVs as one running paragraph, cut into the largest chunks allowed. Was the best chunk one
that holds relevant evidence?

| Model and chunk limit (without special tokens) | Chunks | Right chunk first | By chance | MRR |
|---|---|---|---|---|
| MiniLM, 254 | 4 | 67% | 26% | 0.789 |
| MPNet, 254 | 4 | 43% | 26% | 0.675 |
| MPNet, 382 | 3 | 53% | 33% | 0.739 |

MPNet's longer limit barely helps once chance is considered, and MiniLM did better here. In the step 4
long texts (276 to 280 tokens), cutting the text to the model's limit lost the evidence in 4 of 12 cases
with MiniLM and none with MPNet. Split into sentences, both found the evidence in 12 of 12. CV lines are
short, so the limit does not matter when the text is segmented by line.

## Speed and memory

Medians of four processes per model.

| Model | Cold load | Warm inference | 100-sentence batch (size 16) | Small CV | Medium CV | Large CV | Peak memory |
|---|---|---|---|---|---|---|---|
| MiniLM | 1.9 s (1.6 to 2.3) | 11.7 ms | 341 ms | 124 ms | 254 ms | 472 ms | 545 MB |
| MPNet | 8.5 s (8.3 to 9.0) | 73.2 ms | 2,105 ms | 627 ms | 1,587 ms | 2,873 ms | 903 MB |

Small, medium and large are 20, 50 and 100 passages with 10, 25 and 50 requirements: splitting, encoding,
cosine matrix and top 10. This is retrieval only, not a complete ATS analysis. CV embeddings are computed
once and reused for all requirements.

| | MiniLM | MPNet |
|---|---|---|
| Importing the libraries | 10.7 s | 10.7 s |
| Loading again, files cached | 0.47 s | 1.01 s |
| First sentence | 25.5 ms | 91.3 ms |
| Cold start to the first small result | 12.7 s | 20.0 s |
| Medium CV: split / CV / requirements / matrix / top 10 | 7 / 190 / 50 / 0.1 / 2 ms | 7 / 1,241 / 300 / 0.3 / 2 ms |
| Medium CV, range over processes | 241 to 316 ms | 1,392 to 1,821 ms |
| Memory: start / imports / loaded / first request / end | 53 / 395 / 504 / 521 / 544 MB | 53 / 396 / 835 / 861 / 898 MB |
| Files on disk | 91 MB | 438 MB |

Batches, median (slowest run) in ms; sentences have 5 to 19 tokens, median 9, 95th percentile 13:

| Sentences | Model | size 4 | size 8 | size 16 | size 32 |
|---|---|---|---|---|---|
| 1 | MiniLM | 13 (19) | 12 (12) | 12 (13) | 12 (13) |
| 10 | MiniLM | 53 (112) | 44 (84) | 36 (49) | 35 (68) |
| 25 | MiniLM | 141 (205) | 145 (176) | 99 (136) | 112 (152) |
| 50 | MiniLM | 283 (402) | 215 (320) | 182 (262) | 187 (238) |
| 100 | MiniLM | 570 (667) | 414 (502) | **341** (414) | 361 (437) |
| 1 | MPNet | 72 (87) | 72 (89) | 76 (82) | 76 (93) |
| 10 | MPNet | 292 (377) | 256 (344) | 221 (261) | 209 (246) |
| 25 | MPNet | 781 (887) | 622 (707) | 530 (667) | 648 (779) |
| 50 | MPNet | 1,381 (1,570) | 1,047 (1,166) | 1,054 (1,185) | 1,267 (1,379) |
| 100 | MPNet | 2,792 (3,108) | 2,265 (2,500) | **2,105** (2,299) | 2,306 (2,469) |

At size 16, 100 sentences take 3.4 ms each with MiniLM (293 per second) and 21 ms with MPNet (48 per
second). Size 16 is the fastest or close to it everywhere, and memory hardly changes with the batch size.

## Selection

The rule in `criteria.yaml`, on the mean of the step 4 CVs and the 100-line CVs:

| Metric | MiniLM | MPNet | Gain | Needed |
|---|---|---|---|---|
| Recall@5, supports | 0.815 | 0.922 | +0.107 | +0.05 |
| Recall@5, supports or denies | 0.868 | 0.958 | +0.090 | +0.05 |
| MRR, supports | 0.709 | 0.699 | -0.010 | +0.05 |
| nDCG@5, supports | 0.702 | 0.736 | +0.034 | +0.05 |

| Check for MPNet | Result |
|---|---|
| At least three metrics gain 0.05 | **failed** (two) |
| No metric loses more than 0.02 | passed |
| 95% interval of the nDCG@5 gain excludes 0 | **failed** (-0.053 to 0.122, 45 requirements) |
| No more hard negatives above support | **failed** (5 against 2 of 16) |
| Medium CV within 2 s | passed (1.6 s) |
| Peak memory within 2,000 MB | passed (903 MB) |

| Criterion | MiniLM | MPNet | Preferred | Reason |
|---|---|---|---|---|
| Support in the top 5 | 0.815 | 0.922 | MPNet | real gain on these cases |
| Support in the top 10, 100 lines | 0.844 | 0.844 | none | equal |
| First relevant rank (MRR) | 0.709 | 0.699 | none | difference too small |
| Contradictions in the top 5, 100 lines | 0.929 | 1.000 | MPNet | one of 14 requirements |
| Misleading evidence above support | 2 of 16 | 5 of 16 | MiniLM | fewer failures |
| Closely worded pairs | 41 of 50 | 40 of 50 | none | equal |
| Medium CV | 0.25 s | 1.59 s | MiniLM | 6 times faster |
| Peak memory | 545 MB | 903 MB | MiniLM | both fit in 16 GB |
| Disk | 91 MB | 438 MB | MiniLM | 4.8 times smaller |

MPNet would be affordable. It is not chosen because it failed three quality checks.

**The argument for MPNet.** Its Recall@5 gain is probably real on these cases: a check made *after*
seeing the results gives a 95% interval of +0.03 to +0.20 for support. If only five passages per
requirement can be passed on, MPNet deserves another look. With ten, the gain for support is 0.

**Passages for a later reranker: 10, at most 20.** (Step 8 tried one; it was
[not adopted](CROSS_ENCODER_EVALUATION.md).) On the 100-line CVs, MiniLM finds 83% of supporting
or contradictory evidence in the top 5, 88% in the top 10 and 92% in the top 20 (MPNet: 92, 92, 93%).

## Limits

* Small, synthetic and written by one AI author; 45 requirements with support decide the retrieval
  result, 16 the hard-negative check. One changed case moves a figure by 2 to 6 points.
* The step 4 CVs had been seen with MiniLM, not MPNet, before the rule was written.
* The stress CVs have one short fact per line. Real CVs are messier, and their lines are longer.
* English only. One laptop, everyday background load, no temperature control.
* Neither model understands denial, learning, amounts or status. Similarity must never confirm a
  requirement, override a contradiction, or treat a related skill as the same one.
* Better retrieval does not repair the deterministic engine. Its confirmed-match precision of 79.5%
  (synthetic, not reviewed) is an open limitation.
