# Natural Language Inference evaluation (Phase 5.0 step 8.1)

**Result: do not adopt.** On 96 new cases, letting `nli-deberta-v3-small` stop confirmations removed 2 of
10 false ones and lost no right one. That is below the gain fixed in advance. On older cases it stopped 1
of the 8 known false confirmations and lost 4 right ones. It must not confirm anything: it reads
"currently pursuing a bachelor's degree" as a completed degree.

All cases are **synthetic, written by an AI assistant, and not human-reviewed**. They do not estimate
real-world accuracy. The application does not use this model, and no match report is changed.

## Model

| | |
|---|---|
| Model | [cross-encoder/nli-deberta-v3-small](https://huggingface.co/cross-encoder/nli-deberta-v3-small) |
| Revision | `fa2804872c3b4bd748f38c0185cc85775361e735` |
| Licence (as declared on the model page) | Apache-2.0 |
| Architecture | `DebertaV2ForSequenceClassification`, 141,897,219 parameters, float32 |
| Trained on | SNLI and MultiNLI (general English), not CVs |
| Output columns | 0 contradiction, 1 entailment, 2 neutral (read from the model's configuration and checked) |
| Input limit | 512 tokens for both texts and 3 special tokens |
| Download | 7 files, 578,729,785 bytes, 265 s; safetensors only |
| Storage | `ATS_MODEL_CACHE_DIR` (here `D:\ATS-Models\hub`), one copy, hashes checked |
| New packages | none. SentencePiece is not needed: the fast tokenizer gives the same tokens as the published `tokenizer.json` on all 216 pairs |

```powershell
.\.venv\Scripts\python.exe scripts\embedding_model.py install --model nli-deberta-v3-small
```

```powershell
.\.venv\Scripts\python.exe scripts\embedding_model.py check --model nli-deberta-v3-small
```

`check` found no network attempt and no changed file. It blocks network access in Python only; this is
not operating-system isolation ([method](MODELS.md)).

## What the model is asked

**Premise = the original CV line. Hypothesis = one requirement as a sentence about the candidate.** The
order matters. The output is three raw logits and their softmax. The softmax is not a calibrated
probability, does not verify that the CV is true, and is not an ATS score.

`build_hypothesis` (`evaluation/semantic/nli.py`) uses fixed templates on the extracted requirement:

| Requirement | Hypothesis |
|---|---|
| Professional AWS experience | The candidate has professional experience using AWS. |
| Advanced Excel skills | The candidate has advanced proficiency in Excel. |
| Three years of professional Python experience | The candidate has at least three years of professional Python experience. |
| Forklift licence | The candidate holds a forklift licence. |
| Production experience with Docker in regulated environments | refused: "regulated environments" fits no template |
| Master's degree or 5 years of experience | refused: alternatives |
| Docker is not required | not applicable |

A word that no template can carry makes the hypothesis "unsupported"; it is never dropped. Soft skills and
free-text duties have no template. For all 54 requirements of the new dataset the result equals the
sentence written by hand. Wrong requirement extraction is not corrected here.

## Policies

| Policy | What the model may do |
|---|---|
| Advisory (A) | report relations; no status changes |
| B-contradiction | stop a confirmation when its line contradicts the hypothesis |
| B-neutral | also when every supporting sentence is neutral; never for lists such as "Java, Git" |
| C | as B-neutral, and propose a confirmation that must pass the engine's own unchanged guard |

Common rules: the engine abstains (`insufficient_information`) instead of denying. Conflicting lines give
`ambiguous`, and both stay visible. Passages are judged one by one, without averaging. Only a line that
names the requirement can contradict it. Durations are never touched, in either direction.
Professional use, levels, learning, denials and other people's work found by the rules can never be
overruled by an entailment.

## Method

1. 216 pairs in 54 groups, the labels and the adoption rule were written before the download
   ([dataset](../evaluation/datasets/nli_v1/README.md)).
2. Thresholds were chosen on dev (72 pairs) and the policy on val (48): fewest false plus lost
   confirmations, then fewest lost, then the highest thresholds.
3. `policy.json` was frozen: **B-contradiction, score at least 0.8, margin at least 0.5**.
4. The test split (96 pairs) was run once. It is exposed now.

While the code was being debugged it ran on dev and val only. The same author wrote the engine's rules,
the cases and the labels.

## NLI classes: new held-out pairs

| NLI Class | Precision | Recall | F1 | Sample Count |
|---|---|---|---|---|
| Contradiction | 80.0% | 69.0% | 74.1% | 29 |
| Entailment | 66.7% | 62.5% | 64.5% | 32 |
| Neutral | 48.8% | 57.1% | 52.6% | 35 |
| **Macro** | 65.1% | 62.9% | **63.7%** | 96 |

Accuracy is 62.5% (dev 63.9%, val 64.6%). Targets missed: macro-F1 85%, contradiction recall 95%.
15.6% of the pairs that are not entailment were called entailment. This is the quality of reading
sentence pairs, not the accuracy of the ATS.

| Label \ Prediction | Contradiction | Entailment | Neutral |
|---|---|---|---|
| Contradiction | 20 | 0 | 9 |
| Entailment | 0 | 20 | 12 |
| Neutral | 5 | 10 | 20 |

| Category | Right | Category | Right |
|---|---|---|---|
| Stated years | 8 of 8 | Passive involvement | 4 of 5 |
| Qualification | 7 of 9 | Comparison | 3 of 5 |
| Double negation | 3 of 3 | Level | 5 of 8 |
| Historical use | 3 of 3 | **Clear evidence of use** | **6 of 15** |
| Learning | 4 of 5 | **Someone else's work** | **5 of 13** |
| Explicit denial | 4 of 6 | **Indirect denial** | **2 of 6** |
| Clear contradiction | 2 of 2 | Academic or private use | 1 of 3 |
| General statements | 3 of 3 | Related technology | 0 of 2 |

Four patterns explain the result:

* **Described work is not recognised as experience.** "Tracked visitor numbers in Google Analytics" is
  neutral towards "has experience using Google Analytics". Stopping neutral confirmations therefore
  removes real evidence.
* **The subject is ignored.** "My parents are fluent in Spanish" (0.81) and "Filed the registered nurse
  licence of every new colleague" (0.96) entail that the candidate has it.
* **Unfinished counts as finished.** "Applied for a registered nurse licence" entails holding it (0.97).
* **Anything different is a contradiction.** "Managed a bakery" contradicts Python experience with 0.997.
  About half of all unrelated CV lines were read as contradictions.

### Is a high score more reliable?

Only partly. Contradictions with a score of 0.8 or more were right in 78% (dev and val) and 86% (test).
Entailments of 0.95 or more were right 9 of 9 times on dev and val but only 8 of 12 on test. An entailment
threshold chosen on this little data would not have held.

### Smoke test

5 of 10 relations as expected; of the six given in the specification, 4.

| Premise | Hypothesis | Expected | Predicted |
|---|---|---|---|
| Developed production applications using Python. | production Python experience | entailment | **neutral** 0.90 |
| I have never used AWS professionally. | professional AWS experience | contradiction | contradiction 1.00 |
| My colleagues manage Kubernetes deployments. | hands-on Kubernetes deployment | neutral | neutral 0.89 |
| Currently learning Docker. | production Docker experience | neutral | **contradiction** 0.99 |
| Familiar with AWS but no production experience. | familiar with AWS | entailment | entailment 0.76 |
| the same | production AWS experience | contradiction | contradiction 0.99 |
| Developed Python applications for three months. | experience using Python | entailment | **neutral** 0.93 |
| Currently pursuing a bachelor's degree. | completed a bachelor's degree | neutral | **entailment** 0.90 |
| The candidate has experience using Python. | the three-months sentence (order reversed) | neutral | neutral 1.00 |
| Managed a bakery. | experience using Python | neutral | **contradiction** 1.00 |

## Requirement matching: new held-out cases

The 96 lines in CV form, judged against the author's statuses. False downgrades are right confirmations
that the policy removed. "Long CV" adds 44 unrelated lines.

| Strategy | Confirmed Precision | Confirmed Recall | F1 | False Confirmations | False Downgrades | Abstention |
|---|---|---|---|---|---|---|
| A. Engine (step 4.2) | 73.0% | 84.4% | 78.3% | 10 | – | 22.9% |
| B. NLI only (diagnosis) | 66.7% | 62.5% | 64.5% | 10 | 12 | 42.7% |
| C. Engine + NLI, advisory | 73.0% | 84.4% | 78.3% | 10 | 0 | 22.9% |
| **C. Engine + NLI, B-contradiction (frozen)** | **77.1%** | **84.4%** | **80.6%** | **8** | **0** | **25.0%** |
| C. Engine + NLI, B-neutral | 77.4% | 75.0% | 76.2% | 7 | 4 | 30.2% |
| C. Engine + NLI, policy C | 77.4% | 75.0% | 76.2% | 7 | 4 | 30.2% |
| D. MiniLM top 5, 10 or 20 + NLI, long CV | 77.1% | 84.4% | 80.6% | 8 | 0 | 25.0% |

Confirmation coverage falls from 39.6% to 37.5%, status macro-F1 from 81.7% to 81.4%. Denial precision
(55.6%) and recall (51.7%) do not change. Evidence was valid in 581 of 581 spans.

The engine's 73.0% here is lower than its 79.5% in step 4.2 because these cases are harder by design. Do
not read it as a change of the engine.

* **Stopped:** "Excel (elementary)" for advanced Excel, and Docker in a student project for professional
  Docker.
* **Not stopped:** 7 of the 8 that remain describe passive contact or someone else's work, such as "Other
  teachers did the lesson planning" (read as entailment). The last is "We chose RabbitMQ over Kafka, so I
  never got to use it" (read as neutral).
* **Policy C never added a confirmation.** Where the engine abstains, its guard refuses the proposal too.
* **MiniLM added nothing.** All three pool sizes contained the labelled line every time (the filler is
  easy), but a line that does not name the requirement may not decide it. So the extra pairs change
  nothing.

| Retrieved per requirement | Labelled line retrieved | Pairs read | NLI time, 96 cases | False confirmations |
|---|---|---|---|---|
| none (engine's lines and lines naming the requirement) | – | 90 | 4.5 s | 8 |
| 5 | 100% | 193 | 9.5 s | 8 |
| 10 | 100% | 315 | 15.1 s | 8 |
| 20 | 100% | 563 | 26.9 s | 8 |

### Numerical safeguards

No confirmation broke a stated minimum, and none was added. The model read all 8 test pairs with years
correctly, but its answer is not used: tests check that 2 years stay `partial` for a 5-year requirement
even when the model says entailment, and that 7 years stay `confirmed` when it says contradiction.

## Exposed regression cases

These cases were known before this step. They check for damage and are no independent measurement.

| Cases | Confirmed precision | Confirmed recall | F1 | False confirmations | Right ones lost |
|---|---|---|---|---|---|
| 82 of step 4.2, engine | 79.5% | 91.2% | 84.9% | 8 | – |
| 82 of step 4.2, with NLI | 81.1% | 88.2% | 84.5% | 7 | 1 |
| 222 decisions of step 4.1, engine | 100% | 98.8% | 99.4% | 0 | – |
| 222 decisions of step 4.1, with NLI | 100% | 95.3% | 97.6% | 0 | 3 |

The eight false confirmations of step 4.2:

| CV text | Requirement | Reading | Stopped |
|---|---|---|---|
| Python (beginner) | Advanced Python | contradiction 1.00 | **yes** |
| My cloud experience stops short of Azure. | Azure | **entailment 0.97** | no |
| Good with Excel; for Tableau I would have to ask a colleague. | Tableau | neutral 0.99 | no |
| Working through a Rust textbook in the evenings. | Rust | neutral 0.98 | no |
| Received weekly Tableau reports from head office. | Tableau | neutral 0.97 | no |
| Shared an office with the Angular team. | hands-on Angular | neutral 0.99 | no |
| Translated manuals for a Java vendor. | Java | neutral 0.98 | no |
| PMP, exam booked for March 2027 | PMP certification | neutral 0.68 | no |

Neutral is the right reading for most of them, but it cannot be used: real evidence is neutral as often.

Lost: "Have not used MySQL since 2020", "I have not touched Java for several years", "It has been eight
years since I last used SAP" (past use read as denial) and "Produced Power BI reports for managers with no
technical background".

Matched pairs of steps 4 and 7: the satisfying text entailed the requirement in 41 of 82 pairs, the failing
one in 8. Those 8 are someone else's work (3), unfinished qualifications (2), too little experience (2) and limited
knowledge (1).

## Speed and memory

i5-1135G7, 4 threads, two processes of each kind. **The laptop was on battery (70% to 49%)**, with 5% to
21% other CPU load. Step 6 saw MiniLM run about twice as slowly on battery, so times on mains power are
probably shorter. They were not measured.

| | |
|---|---|
| Importing the libraries | 13.6 s |
| Loading, file cache dropped / again in the same process | 14.0 s / 2.2 s |
| First pair / next ones, median | 151 ms / 135 ms |
| Cold start of engine, MiniLM and NLI to the first small result | 36.7 s |
| Peak memory: NLI alone / engine, MiniLM and NLI together | 1,295 MB / 1,295 MB |

The peak is the same because it comes from loading the NLI weights and the largest batches.

Median milliseconds by batch size (pairs of 13 to 29 tokens):

| Pairs | 4 | 8 | 16 | 32 |
|---|---|---|---|---|
| 10 | 567 | 483 | 368 | 365 |
| 25 | 1,366 | 1,067 | 857 | 869 |
| 50 | 2,562 | 2,009 | 1,799 | 1,768 |
| 100 | 7,183 | 5,420 | 4,830 | 4,846 |
| 250 | 18,031 | 9,790 | 8,323 | 8,704 |
| 500 | 26,481 | 19,724 | 17,112 | 17,287 |

Batch size 16 is enough: about 34 pairs per second. The 100-pair row is slower than its neighbours; the
laptop probably slowed down during those runs.

Complete request, engine included (20, 50 or 100 CV lines; 10, 25 or 50 job lines). Both models stay
loaded in every row, so the memory is that of the whole process.

| Strategy | Pair Count (S / M / L) | Small CV | Medium CV | Large CV | Peak Memory |
|---|---|---|---|---|---|
| Engine only | 0 | 39 ms | 110 ms | 183 ms | 1,290 MB |
| + NLI for confirmed requirements | 7 / 30 / 47 | 490 ms | 1,593 ms | 1,957 ms | 1,290 MB |
| + NLI for every requirement | 10 / 34 / 131 | 612 ms | 1,928 ms | 5,181 ms | 1,290 MB |
| + MiniLM top 5 + NLI | 55 / 138 / 278 | 3.0 s | 7.3 s | 11.1 s | 1,291 MB |
| + MiniLM top 10 + NLI | 110 / 273 / 528 | 5.7 s | 13.9 s | 20.0 s | 1,292 MB |
| + MiniLM top 20 + NLI | 220 / 541 / 1,046 | 11.0 s | 19.3 s | 38.7 s | 1,293 MB |

### Selective verification (96 test cases)

| Verified | Pairs | NLI time | False confirmations | Right ones lost |
|---|---|---|---|---|
| everything | 90 | 4.6 s | 8 | 0 |
| confirmed requirements only | 38 | 2.0 s | 8 | 0 |
| unresolved requirements only | 43 | 2.2 s | 10 | 0 |

If such a check is ever used, it should read only confirmed requirements: the same effect for 58% fewer
pairs. Reading unresolved ones achieved nothing.

## Decision

| Check (fixed before the download) | Frozen policy | Passed |
|---|---|---|
| Precision gain of at least 5 points | +4.2 | no |
| At least 30% fewer false confirmations | 20% | no |
| 95% interval of the gain excludes 0 (resampling groups) | 0.0 to 11.2 | no |
| Recall loss of at most 2 points | 0 | yes |
| No numerical violation, no confirmation by the model alone, all evidence valid | 0, 0, 581 of 581 | yes |
| At most 1 right confirmation lost on the 82 cases | 1 | yes |
| Medium request within 5 s, memory within 2,500 MB | 1.9 s, 1,295 MB | yes |

With MiniLM retrieval the time check fails as well (7.3 s or more; on battery).

**Recommendation: do not adopt the model, not even provisionally. Keep the engine as it is.** The small
gain is concentrated in stated levels and private or student use, and the three further losses on the
step 4.1 cases are not even part of the rule. This result does not show that NLI in general cannot help,
only that this model does not read CV lines well enough.

## Limits

* 96 held-out cases with 10 false confirmations: one case more or less moves the result by 10%.
* One author wrote the rules, the cases and the labels. 60 cases wait for a person in
  [human_review.csv](../evaluation/datasets/nli_v1/human_review.csv); until then nothing here is validated.
* One model, one set of templates, English only. Other hypothesis wordings were not tried.
* The CVs hold one relevant line, and the long ones add easy filler. Retrieval is harder in real CVs.
* Times were measured on battery only.
* The final target of 97% confirmed precision is far away and needs human-reviewed data.

## Reproduce

The results are in `evaluation/benchmarks/nli_v1/run1` (`tables.md` lists every held-out pair). With a new
name, in this order; `speed` takes about 35 minutes on battery:

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.compare_nli calibrate --out run2
```

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.compare_nli test --out run2
```

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.compare_nli speed --out run2
```

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.compare_nli report --out run2
```
