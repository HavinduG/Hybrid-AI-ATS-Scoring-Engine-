# Cross-Encoder reranking evaluation (Phase 5.0 step 8)

**Result: do not adopt. MiniLM without reranking stays the provisional choice.** Reordering MiniLM's
candidates with `ms-marco-MiniLM-L6-v2` gained nothing that counts, put misleading evidence above real
support more often (3 to 6 cases instead of 2 of 16), and made a medium CV 3 to 9 times slower.

All cases are **synthetic, written by an AI assistant, and not human-reviewed**. They do not estimate
real-world accuracy. Nothing here is used by the application; semantic matching stays disabled.

## Model

| | |
|---|---|
| Model | [cross-encoder/ms-marco-MiniLM-L6-v2](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2) |
| Revision | `233902d25c440f23af6f7d6e94d2946bac0bee0a` |
| Licence (as declared on the model page) | Apache-2.0 |
| Architecture | `BertForSequenceClassification`, 22,713,601 parameters, float32, one output |
| Trained for | ranking web passages for search queries (MS MARCO), English |
| Input limit | 512 tokens for requirement, evidence and 3 special tokens together |
| Download | 5 files, 91,584,250 bytes, 82 s; safetensors only, no ONNX, OpenVINO, Flax or PyTorch `.bin` |
| Storage | `ATS_MODEL_CACHE_DIR` (here `D:\ATS-Models\hub`), one copy, hashes checked |

```powershell
.\.venv\Scripts\python.exe scripts\embedding_model.py install --model ms-marco-MiniLM-L6-v2
```

```powershell
.\.venv\Scripts\python.exe scripts\embedding_model.py check --model ms-marco-MiniLM-L6-v2
```

```python
from evaluation.semantic.model import get_cross_encoder

model = get_cross_encoder()  # nothing is imported or loaded yet
logits = model.score([("Experience with Docker", "Packaged every service as a Docker image.")])
```

The registry has a `type` per model. Asking for a Cross-Encoder as an embedding model, or the reverse, is
an error. Loading is local only, without repository code.

## What the output means

The model's own default activation is the identity, so it returns a **raw logit**: unbounded, here from
about -11.4 to +8.4. A sigmoid is stored separately for readability. It does not change the order and is
**not a probability that a requirement is met**.

| Requirement | Evidence | Logit | Sigmoid |
|---|---|---|---|
| REST APIs | Developed RESTful backend services using FastAPI. | -3.48 | 0.030 |
| | **No experience developing REST APIs.** | **8.24** | **0.9997** |
| | Built responsive React interfaces. | -11.08 | 0.000 |
| | Designed cloud infrastructure for an e-commerce platform. | -11.34 | 0.000 |
| PostgreSQL | Administered PostgreSQL databases for five years. | 0.47 | 0.615 |
| | The same with MySQL (related technology) | -8.68 | 0.000 |
| | I have never used PostgreSQL. (direct denial) | 0.50 | 0.622 |
| | Another department looks after it; I only read its reports. (indirect denial) | -0.42 | 0.398 |
| | Currently reading a beginner's book about it. (learning) | 1.75 | 0.852 |
| | A contractor set it up for our team. (someone else) | 0.57 | 0.640 |
| | Arranged flowers for weddings. (unrelated) | -11.36 | 0.000 |
| PostgreSQL, at least three years | Used PostgreSQL for three months. | 1.78 | 0.856 |
| Completed bachelor's degree | Second-year student on a bachelor's degree. | 5.30 | 0.995 |

Repeated runs were identical; batch size 1 changed a logit by at most 3e-8. The model judges whether a
text is *about* the requirement. It does not detect contradiction or entailment.

## Pipeline

[rerank.py](../evaluation/semantic/rerank.py): MiniLM embeds all passages and picks the top k per
requirement; each (requirement, passage) pair is scored; the k candidates are sorted by logit. Equal
logits (four decimals) keep the MiniLM order. Every candidate keeps its requirement, text, offsets, page,
section, work record, cosine, retrieval rank, logit, sigmoid and final rank. The result also holds model
revisions and the time per stage. Match statuses are neither read nor changed.

| Limit | Default | When it is reached |
|---|---|---|
| Candidates per requirement | 10 (maximum 20) | the rest is not reranked |
| Pairs per request | 1,000 | later requirements keep the MiniLM order |
| Tokens per pair | 512 | that requirement keeps the MiniLM order; nothing is cut |
| Time | 30 s, checked every 4 batches | unfinished requirements keep the MiniLM order |
| Requests in the model at once | 1 | waits until the time limit |
| Batch size | 16 | |

Whatever is not reranked is listed with its reason, also when the model is missing. A passage and a
requirement that each fit MiniLM (254 tokens) always fit together here (511).

## Method

Passages, labels, CVs and metrics are those of [step 7](MODEL_COMPARISON.md). TF-IDF and MPNet rankings
are read from the stored step 7 run; MiniLM was run again and gave identical ranks. The rule for adopting
the model was written **before the model was downloaded** (`evaluation/datasets/reranking_v1/criteria.yaml`).

* Metrics are averaged over requirements with relevant evidence. The 7 of 43 without any are left out.
* A passage outside the top k counts as not found. A retrieved denial is useful, not a met requirement.
* Intervals resample whole CVs (8), not requirements, because those of one CV are not independent. The
  three stress sizes share their requirements, so only the 100-line CVs enter the decision.

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.compare_rerank --out run2
```

About 15 minutes. Results: `evaluation/benchmarks/reranking_v1/run1/` (`quality.json` has every ranking).

## Retrieval

Hard-negative failures: misleading evidence above all support, of 7 (step 4 CVs) and 9 (100 lines).

### Step 4 CVs: supporting evidence (29 requirements)

| Strategy | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 | Hard-negative failures |
|---|---|---|---|---|---|---|
| TF-IDF words | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 1 |
| TF-IDF characters | 0.397 | 0.534 | 0.638 | 0.520 | 0.526 | 3 |
| **MiniLM** | **0.638** | 0.810 | 0.879 | **0.760** | 0.770 | **1** |
| MiniLM top 5 + Cross-Encoder | 0.534 | 0.845 | 0.879 | 0.702 | 0.739 | 2 |
| MiniLM top 10 + Cross-Encoder | 0.500 | 0.845 | 0.879 | 0.693 | 0.723 | 2 |
| MiniLM top 20 + Cross-Encoder | 0.500 | 0.845 | 0.879 | 0.691 | 0.723 | 2 |
| MPNet | 0.552 | **0.879** | **1.000** | 0.735 | **0.803** | 2 |
| MPNet top 10 + Cross-Encoder | 0.500 | 0.845 | 0.879 | 0.692 | 0.723 | 2 |

### Step 4 CVs: supporting or contradictory evidence (36 requirements)

| Strategy | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 |
|---|---|---|---|---|---|
| TF-IDF words | 0.222 | 0.278 | 0.278 | 0.250 | 0.257 |
| TF-IDF characters | 0.431 | 0.611 | 0.722 | 0.574 | 0.590 |
| **MiniLM** | **0.639** | 0.819 | 0.903 | **0.768** | 0.785 |
| MiniLM top 5 + Cross-Encoder | 0.528 | 0.875 | 0.903 | 0.719 | 0.756 |
| MiniLM top 10 + Cross-Encoder | 0.500 | 0.861 | 0.903 | 0.711 | 0.743 |
| MiniLM top 20 + Cross-Encoder | 0.500 | 0.861 | 0.903 | 0.709 | 0.742 |
| MPNet | 0.569 | 0.875 | **1.000** | 0.746 | **0.808** |
| MPNet top 10 + Cross-Encoder | 0.500 | 0.861 | 0.903 | 0.710 | 0.743 |

### 100-line stress CVs

| Strategy | Supports (16): Recall@1 | @3 | @5 | MRR | nDCG@5 | Failures | Supports or denies (30): Recall@5 | MRR | nDCG@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF characters | 0.031 | 0.031 | 0.219 | 0.145 | 0.119 | 6 | 0.550 | 0.468 | 0.464 |
| **MiniLM** | 0.469 | 0.625 | 0.750 | 0.657 | 0.633 | **1** | 0.833 | 0.736 | 0.734 |
| MiniLM top 5 + Cross-Encoder | 0.500 | 0.562 | 0.750 | 0.634 | 0.633 | 1 | 0.833 | 0.730 | 0.740 |
| MiniLM top 10 + Cross-Encoder | 0.500 | 0.594 | 0.719 | 0.662 | 0.631 | 3 | 0.817 | 0.745 | 0.739 |
| MiniLM top 20 + Cross-Encoder | 0.438 | 0.594 | 0.625 | 0.619 | 0.565 | 4 | 0.800 | 0.738 | 0.724 |
| MPNet | 0.469 | 0.625 | **0.844** | 0.662 | **0.668** | 3 | **0.917** | 0.745 | 0.767 |
| MPNet top 10 + Cross-Encoder | 0.531 | 0.625 | 0.719 | **0.705** | 0.654 | 4 | 0.850 | **0.801** | **0.784** |

The 25- and 50-line CVs show the same pattern (`tables.md`).

### What the candidate pool allows

A reranker cannot find what retrieval left out: pool recall is the most it can reach. Supporting evidence;
latency is the whole medium request.

| CVs | Top k | Pool recall | Reranked Recall@5 | MRR | nDCG@5 | Total latency |
|---|---|---|---|---|---|---|
| Step 4 | 5 | 0.879 | 0.879 | 0.702 | 0.739 | 658 ms |
| Step 4 | 10 | 1.000 | 0.879 | 0.693 | 0.723 | 1,108 ms |
| Step 4 | 20 | 1.000 | 0.879 | 0.691 | 0.723 | 1,728 ms |
| 100 lines | 5 | 0.750 | 0.750 | 0.634 | 0.633 | 658 ms |
| 100 lines | 10 | 0.844 | 0.719 | 0.662 | 0.631 | 1,108 ms |
| 100 lines | 20 | 0.844 | 0.625 | 0.619 | 0.565 | 1,728 ms |

| CVs | Top k | Supporting passages | Left out of the pool | Moved up | Moved down | Into the top 5 | Out of the top 5 |
|---|---|---|---|---|---|---|---|
| Step 4 | 5 / 10 / 20 | 30 | 4 / 0 / 0 | 2 / 4 / 4 | 3 / 7 / 7 | 0 / 1 / 1 | 0 / 1 / 1 |
| 100 lines | 5 / 10 / 20 | 20 | 6 / 4 / 4 | 1 / 3 / 3 | 4 / 5 / 5 | 0 / 2 / 2 | 0 / 2 / 4 |

With every supporting passage in the pool (step 4 CVs, top 10), the order still got worse. The pool is
not the cause.

### Why it fails here

**The model barely recognises paraphrased evidence.** In the top 10 pools, 33 of 46 supporting passages
scored below -8, close to the -11 of unrelated text. Their order there is close to noise. For "Automated
testing", "Wrote pytest suites that run before each merge" got -11.4 and fell from 5th to 10th. Denials
repeat the requirement's words, so only 4 of 21 scored that low.

Some cases did improve: for "Infection prevention", "Kept the ward free of MRSA for three years" rose from
5th to 1st, although at -10.7. Denials on the 100-line CVs moved up slightly (MRR 0.826 to 0.839).

## Misleading evidence

Closely worded pairs from step 7: did the satisfying sentence score higher? Differences up to 0.1 logit
are ties. MiniLM used a cosine tolerance of 0.01, so compare the two only roughly.

| Misleading evidence | Pairs | Cross-Encoder higher / lower / tie | Mean margin (logits) | MiniLM higher / lower / tie |
|---|---|---|---|---|
| Explicit denial | 8 | 8 / 0 / 0 | 1.28 | 7 / 0 / 1 |
| Limited experience | 8 | 5 / **3** / 0 | 2.84 | 4 / 4 / 0 |
| Someone else's work | 8 | 6 / **2** / 0 | 0.51 | 7 / 1 / 0 |
| Related technology | 10 | 10 / 0 / 0 | 8.90 | 10 / 0 / 0 |
| Not enough time | 8 | 7 / 0 / 1 | 1.63 | 5 / 0 / 3 |
| Unfinished or expired qualification | 8 | 8 / 0 / 0 | 2.48 | 8 / 0 / 0 |
| **All** | 50 | **44 / 5 / 1** | 3.18 | **41 / 5 / 4** |
| Step 4: explicit denials | 15 | 14 / 0 / 1 | 0.98 | |
| Step 4: indirect denials | 4 | 3 / 1 / 0 | 0.60 | |
| Step 4: learning only | 1 | 0 / 1 / 0 | -1.33 | |
| Step 4: numbers too low | 9 | 7 / 2 / 0 | 1.56 | |
| Step 4: qualification not complete | 3 | 2 / 1 / 0 | -1.02 | |

By theme, all right: Java/JavaScript, React/Angular, AWS/Azure, Docker/Kubernetes, PostgreSQL/MySQL,
Git/GitHub, Spanish/Portuguese, proficiency (3), academic/professional (2), months/years (3),
completed/ongoing or expired (8). **Wrong in all 3: learning against using.** "Hope to learn about machine
learning models" beats "Put machine learning models into production".

These pairs share their wording. In real ranking the support is usually a paraphrase and the denial is
not. On the 94 older pairs the median logit is -10.5 for support and -0.1 for explicit denials.

## Long text

| Case | Result |
|---|---|
| Four texts of 550 to 558 tokens, evidence at the end | all refused by the loader |
| The same, cut by the library instead | score identical to the text without the evidence: lost completely |
| Split into two segments | best segment held the evidence in 2 of 4 |
| Requirement of 600 words | 606 tokens, refused |

In the two misses the evidence was a paraphrase (payroll, patient care) and scored like the filler around
it. Longer text also dilutes: a Terraform denial scored 7.5 alone and 0.7 inside 287 tokens. Keep one CV
line per passage.

## Speed and memory

i5-1135G7, 4 threads, 16,163 MB RAM (6.3 to 6.6 GB free), CPU load 1 to 7% before each process, **mains
power** as reported by Windows for all six processes, plan "Acer". Medians of three processes per kind.

| Strategy | Pairs (small / medium / large) | Small CV | Medium CV | Large CV | Peak memory |
|---|---|---|---|---|---|
| MiniLM only | 0 | 90 ms | 194 ms | 331 ms | 520 MB |
| + Cross-Encoder, top 5 | 50 / 125 / 250 | 294 ms | 658 ms | 1,151 ms | 640 MB |
| + Cross-Encoder, top 10 | 100 / 250 / 500 | 515 ms | 1,108 ms | 2,043 ms | 640 MB |
| + Cross-Encoder, top 20 | 200 / 500 / 1,000 | 674 ms | 1,728 ms | 3,431 ms | 640 MB |

Small, medium and large: 20, 50 and 100 passages with 10, 25 and 50 requirements. The 640 MB is the peak of
the process with both models after all workloads; 520 MB is the same process before the second model was
loaded, after a small request. The Cross-Encoder alone peaked at 557 MB: the sum would overstate the total,
because both share the libraries. Retrieval only, not a complete ATS analysis.

| Stage, medium CV | MiniLM only | Top 5 | Top 10 | Top 20 |
|---|---|---|---|---|
| Embed evidence | 145 | 156 | 153 | 149 |
| Embed requirements | 47 | 48 | 50 | 45 |
| Retrieve | 2 | 2 | 2 | 2 |
| Prepare pairs | 0 | 8 | 12 | 17 |
| Cross-Encoder | 0 | 451 | 878 | 1,498 |
| Final order | 0 | 1 | 2 | 4 |

Milliseconds. Cross-Encoder alone: importing 6.6 s, cold load 1.4 s (1.1 to 1.8), warm load 0.16 s, first
pair 15 ms, then 9.5 ms. Cold start of both models to the first small result: 13.1 s.

| Pairs | Batch 4 | Batch 8 | Batch 16 | Batch 32 | Pairs per second at 32 |
|---|---|---|---|---|---|
| 10 | 46 | 42 | 37 | **35** | 285 |
| 20 | 85 | 76 | 76 | **63** | 318 |
| 50 | 204 | 179 | 161 | **159** | 315 |
| 100 | 402 | 340 | 309 | **292** | 342 |
| 250 | 1,034 | 868 | 768 | **690** | 362 |
| 500 | 2,074 | 1,825 | 2,077 | **1,616** | 309 |
| 1,000 | 4,191 | 4,548 | 3,126 | **2,646** | 378 |

Milliseconds, median of five runs per process; pairs have 9 to 30 tokens, median 15. Memory stayed within
35 MB over all sizes.

## Reranking only some requirements

Top 10, both decision sets (73 requirements). "Unresolved" reads the unchanged deterministic engine and
skips confirmed, contradicted and not applicable requirements. "Ambiguous" means that the first two
passages differ by less than 0.09 in cosine, the median gap on the step 4 CVs, found without labels.
Skipped requirements keep the full MiniLM order, so no denial is lost.

| Rerank | Requirements | Pairs | Cross-Encoder time | MRR (supports) | nDCG@5 (supports) | Hard-negative failures |
|---|---|---|---|---|---|---|
| nothing | 0 | 0 | 0 | **0.709** | **0.702** | **2** |
| every requirement | 73 | 730 | 3.05 s | 0.677 | 0.677 | 5 |
| unresolved only | 69 | 690 | 2.71 s | 0.677 | 0.677 | 5 |
| ambiguous only | 41 | 410 | 1.68 s | 0.682 | 0.680 | 5 |

"Unresolved" saves little, because the engine resolves few of these requirements. "Ambiguous" saves 44% of
the pairs. Neither repairs the order. The 0.09 is an experiment, not a production threshold.

## Decision

Mean of the step 4 CVs and the 100-line CVs, supporting evidence:

| | MiniLM | Top 5 | Top 10 | Top 20 | Needed |
|---|---|---|---|---|---|
| MRR | 0.709 | 0.668 | 0.677 | 0.655 | two of four gain 0.05, |
| nDCG@5 | 0.702 | 0.686 | 0.677 | 0.644 | none loses more than 0.02 |
| Recall@3 | 0.718 | 0.704 | 0.719 | 0.719 | |
| Recall@5 | 0.815 | 0.815 | 0.799 | 0.752 | |
| 95% interval of the nDCG@5 change | | -0.068 to 0.030 | -0.101 to 0.049 | -0.127 to 0.022 | above 0 |
| Recall@5 of denials | 0.964 | 0.964 | 0.964 | 1.000 | at most 0.05 lower |
| Hard-negative failures (of 16) | 2 | 3 | 5 | 6 | at most 2 |
| Medium CV | 194 ms | 658 ms | 1,108 ms | 1,728 ms | at most 2,000 ms |
| Peak memory | 520 MB | 640 MB | 640 MB | 640 MB | at most 2,000 MB |
| **Passes** | | **no** | **no** | **no** | |

Every top k fails the same four checks: too few gains, a metric that drops too far, an interval that
includes 0, and more hard-negative failures. Cost and the visibility of denials were fine. The intervals
also include 0 on the negative side: the data does not prove that reranking hurts, only that there is no
sign of a useful gain.

* **Provisional configuration:** MiniLM, batch size 16, 10 to 20 passages per requirement, no reranking.
* **If the model is tried again:** batch size 32, top 10 at most. Top 20 was slower and worse.
* MPNet with the Cross-Encoder had the best MRR on the 100-line CVs (0.705) but was worse than MPNet alone on
  the step 4 CVs (0.692 against 0.735). It is a diagnostic, not a candidate.

## Privacy and offline use

The network was blocked in every worker: Python's sockets refuse and record each call, proxies point to a
closed port, and the Hugging Face offline variables are set. No attempt was recorded and the model files
did not change. Compiled code could bypass this, and the network adapter stayed on, so it is not
operating-system isolation. Candidates exist only in the returned object; nothing is stored or logged. The
result files contain synthetic text only.

## Limits

* Small synthetic sets by one AI author: 45 requirements with support, 8 CVs, 16 hard-negative cases.
  Another requirement style could give another result. Requirements here are short noun phrases, the model
  was trained on web questions, and rephrasing them was not tried.
* One Cross-Encoder, English only, one laptop.
* The model does not understand denial, learning, amounts or status. Its score must never confirm a
  requirement, turn a related skill into the same one, or become an ATS score.
* The deterministic engine's confirmed precision of 79.5% (synthetic, not reviewed) is unchanged and
  still open.
