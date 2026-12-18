# Hybrid matching integration (Phase 5.0 step 9)

MiniLM retrieval now runs inside the application as an optional, advisory step. **The rule decisions are
unchanged** (745 of 745 reports identical to the frozen step 4.2 engine), so their known mistakes are
unchanged too. Use and behaviour: [SEMANTIC_MATCHING.md](SEMANTIC_MATCHING.md). Decision: [ADR-0015](adr/0015-semantic-evidence-is-advisory.md).

> All cases are synthetic, were used in earlier steps and carry labels of the engine's author. These are regression
> and retrieval measurements, **not** accuracy on real CVs. No person has reviewed them.

## Modules (`src/ats_engine`)

| File | Task |
|---|---|
| `domain/semantic.py` | `HybridMatchReport`, `SemanticEvidenceCandidate` and the metadata models |
| `semantic/config.py`, `config/semantic/v1.0.0.yaml` | checked, versioned settings |
| `semantic/models.py` | registry, offline loading, one shared `EmbeddingModel` |
| `semantic/segments.py` | token-aware splitting (moved from `evaluation/semantic`) |
| `semantic/evidence.py` | CV units, merging, duplicates, states |
| `semantic/retrieval.py` | cosine ranking, optional character TF-IDF |
| `semantic/pipeline.py` | `HybridMatchingService`: modes, limits, fallback, experimental check |

`parsing/`, `extraction/` and `matching/` were not touched.

Tested and not adopted: MPNet (slower, stays experimental), the MS MARCO Cross-Encoder and the DeBERTa NLI model.
Their registry entries and benchmarks remain; the application cannot load them.

## Results

Run 2, `evaluation/benchmarks/hybrid_v1/run2`. Retrieval: whole pipeline, CVs with 50 passages, 16
requirements with support. Latency: medium DOCX with 50 passages and 25 requirements, warm median of 10.

| Mode | Retrieval Recall@5 | Recall@10 | Evidence Validity | Deterministic Status Agreement | Warm Latency | Peak Memory |
|---|---|---|---|---|---|---|
| A frozen step 4.2 | none | none | same as B | reference | not measured | not measured |
| B deterministic | none | none | 3,289/3,289 | 4,115/4,115 | 1,065 ms | 75 MB |
| C MiniLM advisory | 0.813 | 0.844 | 39,266/39,266 | 4,115/4,115 | 1,245 ms | 548 MB |
| D + character TF-IDF | 0.813 (TF-IDF alone 0.313) | 0.844 (alone 0.406) | 44,334/44,334 | 4,115/4,115 | 1,256 ms | 548 MB |
| E validated hybrid | 0.813 | 0.844 | 39,266/39,266 | 4,115/4,115 | 1,250 ms | 546 MB |

Evidence validity means that the quote is exactly the CV text at the given place. It does not mean relevant.

### Retrieval

| Set (requirements with support) | Quoted by the rules | MiniLM Recall@5 / @10 / @20 | Hit@5 / @10 | Characters Recall@10 | Denial Hit@5 / @10 |
|---|---|---|---|---|---|
| retrieval_v1, 13 to 16 passages (29) | 0.138 | 0.845 / 0.966 / 0.966 | 0.862 / 0.966 | 0.793 | 0.875 / 0.875 |
| 25 passages (16) | 0 | 0.813 / 0.875 / 1.000 | 0.875 / 0.938 | 0.594 | 0.929 / 1.000 |
| 50 passages (16) | 0 | 0.813 / 0.844 / 0.906 | 0.875 / 0.938 | 0.406 | 0.929 / 0.929 |
| 100 passages (16) | 0 | 0.750 / 0.844 / 0.844 | 0.813 / 0.938 | 0.281 | 0.929 / 0.929 |

The rules quote almost none of these passages because most are paraphrased duties. One of 43 requirements in
retrieval_v1 was not extracted from the job text and counts as a miss. Ten more passages from character TF-IDF
instead of ten more from MiniLM: 18 of 20 supports against 16 with 100 passages, 18 against 18 with 50, 18
against 20 with 25. That is too little for a default.

Duplicates: no text is shown twice for one requirement; 215 repeats were joined.

### Experimental status (E)

| Exposed set | Precision | Recall | F1 | Macro-F1 | False confirmations | False downgrades | Abstention | Confirmed |
|---|---|---|---|---|---|---|---|---|
| NLI pairs (216) | 73.17 | 85.71 | 78.95 | 82.34 | 22 | 11 | 20.83% | 39.35% |
| Challenge (82) | 79.49 | 91.18 | 84.93 | 88.30 | 8 | 4 | 20.73% | 50.00% |
| Reliability (222) | 100 | 98.82 | 99.41 | 97.68 | 0 | 1 | 10.36% | 37.84% |
| matching_v1 (3,239) | 100 | 100 | 100 | 96.36 | 0 | 0 | 8.68% | 28.81% |

Identical to the rules in every row. matching_v1 was written together with the rules, so its 100% says little.

**Run 1 was worse and is kept.** It confirmed React from "React is something I have managed to avoid entirely."
(precision on the NLI pairs 72.29, 23 false confirmations). "React" is also an ordinary word; extraction had refused
the mention, and my check overruled it. Names that are ordinary words can no longer be confirmed this way. The fix
was made after seeing the case, so run 2 is not independent evidence that the mode is safe. It shows no
benefit either: 0 useful changes in 745 reports.

### Without a model

With an empty model folder, 225 of 225 reports kept all rule results, said `unavailable` with a reason and contained no
similarity. No file was created.

### Time

i5-1135G7, 4 threads, mains power, 2 to 5% other load, Python 3.13.1, DOCX, isolated parser process. Warm medians of
10 in ms, mode E, except the total of B.

| Processing Stage | Small CV (20 units, 10 requirements) | Medium CV (50, 25) | Large CV (100, 50) |
|---|---|---|---|
| Parsing | 1,068 | 1,070 | 1,067 |
| CV extraction | 5.5 | 11.6 | 22 |
| Job extraction | 1.1 | 2.3 | 4.2 |
| Rule matching | 0.7 | 1.2 | 2.5 |
| Model, already loaded | 0.0 | 0.0 | 0.0 |
| Segmentation | 3.0 | 6.8 | 13.1 |
| Embedding the CV | 48 | 117 | 223 |
| Embedding the requirements | 17.9 | 39 | 73 |
| Retrieval | 0.5 | 1.6 | 6.0 |
| Merging | 1.5 | 4.8 | 9.4 |
| Experimental check | 0.2 | 0.5 | 1.1 |
| **Total, mode E** | 1,148 | 1,250 | 1,418 |
| **Total, mode B** | 1,053 | 1,065 | 1,080 |

In the small job 9 of the 10 requirements were extracted.

| First request, small CV | B | C | D | E |
|---|---|---|---|---|
| Model loading, ms | none | 10,310 | 8,680 | 8,724 |
| Total, ms | 1,111 | 11,484 | 9,906 | 9,896 |
| Peak memory, MB | 75 | 548 | 548 | 546 |

Loading includes importing PyTorch, hashing all model files and reading the weights, with the weights dropped
from the Windows file cache. The very first try on this day took 61 s, so a cold disk can be much slower. Run 1,
minutes earlier on the same machine, was 30 to 45% slower on warm requests; compare modes only within one run.
Step 7 measured retrieval alone, without parsing and extraction.

## Tests

`tests/semantic/test_pipeline.py`: 77 tests, 17 of them with the real model (`TestRealModel`), the others with a fake
model or none. They cover default compatibility, the unsafe wordings of the specification with perfect
similarity, groups, duplicates, splitting, limits, fallback, configuration, the API, a blocked network, unchanged
model files, and that a rule-only request imports no ML library.

## Remaining limits

* On the two harder exposed sets, 21% and 27% of the confirmations are still wrong. Step 9 does not change that.
* A denial that extraction does not record ("Never used Angular.") appears as a semantic candidate with a
  negation caution, not as a contradiction, and beside another claim the requirement stays confirmed. A denial
  without a negation word ("managed to avoid") gets no caution.
* Labelled personal data, contact details and headings are recognised by patterns. An unlabelled personal line can become a
  candidate; it still cannot change a status.
* Wrapped lines that start with a capital letter stay separate units.
* Time limits cannot stop native code; waiting requests hold an API place ([details](SEMANTIC_MATCHING.md#limits)).
* English only. No authentication: local use only.
* Nothing here was reviewed by a person. `evaluation/benchmarks/hybrid_v1/run2/retrieval_human_review.csv` holds 90
  requirement and passage pairs with empty fields for relevance, sufficiency and comments.

## Rerun

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.integration --out run3
```
