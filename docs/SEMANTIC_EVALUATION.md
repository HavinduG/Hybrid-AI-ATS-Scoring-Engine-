# Semantic model evaluation: all-MiniLM-L6-v2 (Phase 5.0 step 4)

Experiment only. Nothing here is used by the application; semantic matching stays disabled.
The cases are **synthetic, written by an AI assistant that knows the engine's rules, and not
human-reviewed**. They show what can go wrong. They do not estimate real-world accuracy.

Labels were written before any similarity was computed. Never edit them after seeing a score:
make a `semantic_v2`. Similarity is raw cosine in [-1, 1]. It is not a score, and no threshold
is derived from it.

Final summary of all retrieval results: [PHASE5_FINAL_REPORT.md](PHASE5_FINAL_REPORT.md#retrieval).

## Rerun

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.run quality
```

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.run performance
```

Cases: `evaluation/datasets/semantic_v1/`. Output: `evaluation/benchmarks/semantic_v1/<model>/`
(`results.json`, `tables.md` with every pair and every top-five list, `performance.json`).
`results.json` holds the dataset hashes and no timings; three runs on this machine were
byte-identical. Another model is evaluated on the same cases with `--model <name>`, once it has a
lock file in `config/models/` and is installed ([MODELS.md](MODELS.md); MPNet: [MODEL_COMPARISON.md](MODEL_COMPARISON.md)).

## Similarity does not show that a requirement is met

| Evidence | Pairs | Lowest | Median | Highest |
|---|---|---|---|---|
| Supports the requirement | 28 | 0.136 | 0.414 | 0.625 |
| Related, not the same | 20 | 0.152 | 0.388 | 0.802 |
| Denies or weakens it | 20 | 0.357 | **0.713** | 0.888 |
| Amount or status falls short | 12 | 0.641 | **0.824** | 0.953 |
| Unrelated | 14 | -0.073 | 0.162 | 0.454 |

* A random supporting pair ranks above a random unrelated one 87% of the time, above a related
  one 55%, above a denial 10%, and above a numerical shortfall 0%. Part of this gap is wording:
  denials repeat the requirement's words, while the supporting cases are mostly paraphrases.
* The fairer test keeps the wording: the affirmative sentence beat its own denial in 14 of 20
  cases (median gap 0.07) and beat the numerical shortfall in 11 of 12 (median gap 0.07).
  "I do not hold a forklift licence" (0.888) scored higher than "I hold a forklift licence"
  (0.869).
* Correct paraphrases can score very low: site safety 0.136, new business development 0.156.

## Evidence retrieval

Five synthetic CVs, 43 requirements, one unit per CV line without section headings (13 to 16
units per CV).

| Relevant means | Requirements | Recall@1 | Recall@3 | Recall@5 | MRR |
|---|---|---|---|---|---|
| Supports | 29 | 0.638 | 0.810 | 0.879 | 0.760 |
| Supports or denies | 36 | 0.639 | 0.819 | 0.903 | 0.768 |
| Denies | 8 | 0.625 | 0.875 | 1.000 | 0.760 |

* At least one supporting line was in the top 1 / 3 / 5 for 65.5% / 82.8% / 89.7%.
* A hard negative was in the top 1 / 3 / 5 for 35% / 80% / 95% of the 20 requirements that have
  one. Where support existed too, it outranked the support in 1 of 7.
* With no evidence at all in the CV, the best line still reached 0.645 ("Fluent in German" found
  "English (fluent), Polish (native)"). Some line always comes first.
* Misses outside the top five: inventory control (rank 8), email marketing (7), credit control (6).

With this few short CVs, top five is about a third of the document, so these figures flatter the
model.

## Long text

The limit is 256 tokens, 254 without the two special ones. `encode` refuses longer text;
`src/ats_engine/semantic/segments.py` splits it.

* 254 tokens stay one segment and 255 become two. No visible character was lost, and every segment
  is an exact slice of the source.
* Cutting loses evidence: with the key sentence at the end of a 280-token text, similarity fell
  from 0.458 to 0.100 (Kubernetes) and from 0.623 to 0.076 (Terraform).
* Short units work better than full ones: the Kubernetes sentence alone scored 0.715, the best
  full segment 0.326 to 0.507. The sentence ranked first among single sentences in all 12 texts;
  the best large segment missed it in 2 of 12. Use one line or sentence per unit and split only
  what is too long.
* A denial cut into pieces keeps a `negated_by` marker. It is a hint from a word list, not proof.
* Limitation: the tokenizer turns a word of more than 100 characters into one "unknown" token, so
  its content is lost to the model even though no text is cut.

## Performance

i5-1135G7, 4 threads (default, `OMP_NUM_THREADS` unset), 10 counted runs per row after one warm-up.
Sentences have 9 tokens at the median and 14 at most. Memory is the working set of the process.

Import 7.5 s; load 0.41 s including the hash check, with the file already in Windows' cache (from
disk: [MODELS.md](MODELS.md)); first inference 16 ms, warm 10.4 ms median, 13.0 ms maximum. A
full-length segment takes 46 ms. Memory: 51 MB at start, 396 after import, 504 loaded, 538 at most.

All 20 batch combinations are in `performance.json`. Batch size 32 was the fastest or close to it;
16 was nearly equal.

## Offline check

The runner blocks and records connections made through Python sockets, points proxy settings at a
closed local port, and sets the Hugging Face and Transformers offline switches. Attempts recorded:
0. A test then tries a real request to prove that the block works. The model folder was unchanged and
holds no Python files. With an empty model folder, loading raises an error and creates no file.

Limitation: compiled code could bypass the Python block, and the network adapter was not
switched off.

## Deterministic engine: problems found

> These are the original results of step 4. Step 4.1 corrected all 43 checks, but unseen wording still
> fails in part: [MATCHING_RELIABILITY_REPORT.md](MATCHING_RELIABILITY_REPORT.md).

Fresh wording, 43 checks: 25 as expected, 18 wrong. Of the 10 examples in the specification, 6 were
handled correctly. **In 10 of 17 checks of a denied skill, the engine reported it as confirmed.**
The engine was not changed in this step.

| Wording | Engine said | Should be |
|---|---|---|
| I have never deployed applications using AWS. | confirmed | not evidenced |
| Developed Python applications without using Django. | Django confirmed | not evidenced |
| Python and SQL but no Docker. | Docker confirmed | not evidenced |
| I have no practical experience of working / with Terraform. (two lines) | confirmed | not evidenced |
| Kafka is something I have not touched. | confirmed | not evidenced |
| Unfamiliar with Salesforce. | confirmed | not evidenced |
| I can't use AutoCAD. | confirmed | not evidenced |
| Neither SAP nor QuickBooks was part of my job. | both confirmed | not evidenced |
| My experience does not include Redis. | confirmed | not evidenced |
| The data team maintained the MongoDB cluster; I was not involved. | confirmed | not evidenced |
| Enrolled on a beginner's course in Rust. | confirmed | partial |
| Learning Angular but haven't used it commercially. | not evidenced | partial |
| Have not used MySQL since 2020. | not evidenced | confirmed or partial |
| Job: Knowledge of React is not mandatory. | required | not required |
| Job: You do not need to know Docker. | required | not required |
| Job: At least 2 and up to 5 years of experience. | minimum lost | 2 to 5 years |
| Job: No more than 3 years of experience. (CV without any) | not evidenced | met or not applicable |

The pairs show more: "Never managed a team" and "Payroll was outsourced, so I was never involved" are
confirmed; so are coffee from Java and a zoo python as programming skills, and internal audits as
external audit. Of the 28 supporting pairs the engine confirms 1, which is the gap a semantic step
could help with.

Similarity cannot repair the denials: those denied statements scored 0.547 to 0.785. The rules must
decide denial, and a semantic candidate must never override them.

## Reranking with a Cross-Encoder

Done in step 8 on the same cases: [CROSS_ENCODER_EVALUATION.md](CROSS_ENCODER_EVALUATION.md). Not adopted.
MRR for support fell from 0.760 to 0.693 with the top 10, and misleading evidence outranked support more
often.

## Checking evidence with an NLI model

Done in step 8.1: [NLI_EVALUATION.md](NLI_EVALUATION.md). Not adopted. It stopped 2 of 10 false
confirmations on new cases and 1 of the 8 known ones.

## Comparing with MPNet

Done in step 7, on these same cases and on new ones: [MODEL_COMPARISON.md](MODEL_COMPARISON.md). MiniLM
stays the provisional choice. MPNet found more support in the top 5 (1.000 against 0.879 here), ranked
the first hit no better (MRR 0.735 against 0.760) and took about six times as long. Denials, learning and
amounts mislead both. The step 7 count for numbers here is 10 of 12 plus one tie, not 11 of 12, because
it treats differences up to 0.01 as ties. Still missing: cases written or labelled by someone else.
