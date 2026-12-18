# Phase 5 final report

| Decision | Result |
|---|---|
| Engineering | **Complete** |
| Experimental semantic retrieval | **Ready as an optional, advisory feature**, off by default |
| Human-reviewed accuracy | **Not available**: 0 of 232 rows reviewed |
| Production release | **Not ready** |

Phase 5 is finished as software. How accurate the engine is on real CVs is unknown: every case so far is synthetic
and was labelled by the engine's author.

## Architecture

Parsing (isolated process) → CV and job extraction → rule matching, which decides every status → optional MiniLM
retrieval, which lists passages to read → merged report with evidence. Details: [SEMANTIC_MATCHING.md](SEMANTIC_MATCHING.md),
[ADR-0015](adr/0015-semantic-evidence-is-advisory.md).

| Mode | State |
|---|---|
| `deterministic` | default |
| `semantic_advisory` | optional: `ATS_SEMANTIC_MATCHING_ENABLED=true` and `?mode=semantic_advisory` |
| `validated_hybrid` | **internal diagnostic, keep off.** No benefit in 745 reports, and one false confirmation in its first version |

## Models

| | MiniLM | MPNet | MS MARCO Cross-Encoder | DeBERTa NLI |
|---|---|---|---|---|
| Purpose | find passages | find passages | reorder passages | compare two sentences |
| Identifier | `sentence-transformers/all-MiniLM-L6-v2` | `sentence-transformers/all-mpnet-base-v2` | `cross-encoder/ms-marco-MiniLM-L6-v2` | `cross-encoder/nli-deberta-v3-small` |
| Revision | `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` | `e8c3b32edf5434bc2275fc9bab85f82640a19130` | `233902d25c440f23af6f7d6e94d2946bac0bee0a` | `fa2804872c3b4bd748f38c0185cc85775361e735` |
| Licence, as declared | Apache-2.0 | Apache-2.0 | Apache-2.0 | Apache-2.0 |
| Download | 91 MB | 438 MB | 92 MB | 579 MB |
| Peak memory | 545 MB | 903 MB | 557 MB alone, 640 MB with MiniLM | 1,295 MB |
| Medium CV | 254 ms | 1,587 ms | 1,108 ms with MiniLM top 10 | 1,593 ms for confirmed requirements |
| Main result | Recall@5 0.879, MRR 0.760 | Recall@5 1.000, MRR 0.735 | MRR 0.693 after reordering (MiniLM 0.760) | macro-F1 63.7%; stopped 2 of 10 false confirmations |
| Measured on | step 4 CVs, 29 requirements | the same | the same | 96 held-out pairs |
| Decision | **adopted, advisory** | not adopted | not adopted | not adopted |
| Why | enough evidence in the top 10, smallest and fastest | better top 5, but six times slower and more misleading first hits | order got worse, 3 to 9 times slower | below the gain fixed in advance; reads unfinished as finished |
| Limits | ranks denials high; English; 256 tokens | the same; 384 tokens | scores topic, not proof | ignores whose experience it is |

**Read each column on its own.** The models do different tasks, so recall, MRR and macro-F1 cannot be compared with each
other. The times come from separate runs on the same laptop on mains power: [step 7](MODEL_COMPARISON.md) (first two
columns), [step 8](CROSS_ENCODER_EVALUATION.md) (MiniLM alone took 194 ms there) and [step 8.1](NLI_EVALUATION.md). The rejected models
stay installable for reproduction; the application has no code that loads them.

## Configuration audit

Values are taken in this order: environment variable `ATS_*`, then `.env`, then the default in `core/config.py`.
Retrieval details come only from `config/semantic/v<version>.yaml`, chosen by `ATS_SEMANTIC_CONFIG_VERSION`; no environment
variable overrides a single value in it. The request parameter `mode` can choose a mode but never enable one.

| Check | Result |
|---|---|
| Semantic matching and `validated_hybrid` off by default | yes, tested |
| MiniLM at the pinned revision | yes; file hashes are checked before loading |
| Reranking, NLI, character TF-IDF off | yes; `true` is rejected for the first two |
| No download by the application | yes; install is a separate command |
| Model folder configurable | yes, `ATS_MODEL_CACHE_DIR` |
| Fallback and limits | yes, tested |
| Old variables (`ATS_EMBEDDING_MODEL_NAME`, `ATS_CROSS_ENCODER_MODEL_NAME`) | ignored, tested |
| `.env.example` | **wrong, corrected**: it selected matching policy 1.0.0, which lacks the positive-evidence rules of step 4.2. Anyone with a `.env` copied from it should set `ATS_MATCHING_CONFIG_VERSION=1.1.0` |

## Regression

`evaluation/benchmarks/hybrid_v1/run3`, after the privacy change below:

| Check | Result |
|---|---|
| Reports identical to the frozen step 4.2 engine | 745 of 745 |
| Rule decisions identical | 4,115 of 4,115 |
| Quotes exactly at their place in the CV | 39,266 of 39,266 |
| Complete report without a model | 225 of 225 |
| Retrieval results compared with step 9 | identical |

This shows that nothing changed. It does **not** show that the decisions are right.

## Retrieval

Supporting evidence, MiniLM. Synthetic CVs, author labels.

| Set | Requirements | Recall@1 | @3 | @5 | @10 | @20 | MRR | nDCG@5 |
|---|---|---|---|---|---|---|---|---|
| Step 4 CVs, 13 to 16 passages | 29 | 0.638 | 0.810 | 0.879 | 1.000 | – | 0.760 | 0.770 |
| Stress, 25 passages | 16 | 0.531 | 0.750 | 0.812 | 0.875 | 1.000 | 0.736 | 0.714 |
| Stress, 50 passages | 16 | 0.531 | 0.750 | 0.812 | 0.844 | 0.906 | 0.710 | 0.695 |
| Stress, 100 passages | 16 | 0.469 | 0.625 | 0.750 | 0.844 | 0.844 | 0.657 | 0.633 |

Supporting or contradictory evidence:

| Set | Requirements | Recall@5 | @10 | MRR |
|---|---|---|---|---|
| Step 4 CVs | 36 | 0.903 | 1.000 | 0.768 |
| Stress, 25 / 50 / 100 passages | 30 | 0.867 / 0.867 / 0.833 | 0.933 / 0.883 / 0.883 | 0.780 / 0.765 / 0.736 |

* Recall@20 is from the integrated pipeline (step 9), the rest from step 7. Through the pipeline the step 4 CVs reach 0.845 at
  5 and 0.966 at 10, because one requirement was not extracted from the job text.
* The three stress sizes share the same 30 requirements. They are not three samples, so the sets are not averaged.
* Misleading evidence above all support: 1 of 7 (step 4 CVs) and 1 of 9 (100 passages). Above the denial: 2 of 6 and 4 of 14.

## Speed and memory

`evaluation/benchmarks/phase5_final/run1`. i5-1135G7, 4 threads, mains power, 2 to 8% other load, isolated parser. The same
text as PDF and DOCX; "existing" is `pair-test-033` of matching_v1. Larger existing CVs do not exist: the
project's own have one page and at most 25 passages. Warm medians of 10, in ms.

| Document (passages, requirements) | Parsing | CV extraction | Job extraction | Rules | Embedding | Retrieval | **Total, rules only** | **Total, advisory** |
|---|---|---|---|---|---|---|---|---|
| PDF existing (14, 16) | 1,120 | 7.0 | 1.8 | 2.0 | 73 | 0.5 | **1,116** | **1,216** |
| PDF small (20, 10) | 1,111 | 5.1 | 1.0 | 0.7 | 68 | 0.4 | **1,095** | **1,190** |
| PDF medium (50, 25) | 1,279 | 11.9 | 2.3 | 1.3 | 156 | 1.9 | **1,291** | **1,469** |
| PDF large (100, 50), 2 pages | 1,550 | 22 | 4.5 | 2.6 | 310 | 4.8 | **1,568** | **1,916** |
| DOCX existing | 1,044 | 6.3 | 1.8 | 1.9 | 76 | 0.5 | **1,042** | **1,136** |
| DOCX small | 1,038 | 5.0 | 1.0 | 0.8 | 60 | 0.4 | **1,055** | **1,110** |
| DOCX medium | 1,049 | 12.0 | 2.3 | 1.3 | 163 | 1.5 | **1,063** | **1,239** |
| DOCX large | 1,052 | 22 | 4.7 | 2.5 | 302 | 5.1 | **1,058** | **1,411** |

The stage columns are from the advisory runs. Segmentation and merging take 4 to 24 ms more. The step 9 figures for a
medium DOCX (1,065 and 1,245 ms) are confirmed.

| | Rules only | Advisory |
|---|---|---|
| First request, small PDF / DOCX | 1.2 / 1.1 s | 12.2 / 11.3 s, of which the model 11.0 / 10.2 s |
| Peak memory of the server process, PDF / DOCX | 68 / 76 MB | 547 / 546 MB |

The short-lived parser process comes on top and was not measured. On a cold disk, loading once took 61 s.

## Parallel requests

A real server on 127.0.0.1 with the large DOCX; 8 rounds, 4 for the last three rows.

| Requests at once | Rules only, median | Advisory, median |
|---|---|---|
| one | 1,085 ms | 1,427 ms |
| two of a kind | 1,224 ms | 1,797 ms |
| one of each | 1,241 ms | 1,604 ms |
| one rules request just before seven advisory | 1,257 ms | 4,928 ms |
| **seven advisory, then one rules request** | **5,998 ms** | 3,925 ms |
| for comparison: eight rules requests, one of them late | 3,139 ms; slowest 5,072 ms | – |

* **Yes, advisory requests delay rule-only ones, mainly by queueing.** The late request waited mostly for one of the two parser
  places, as it does behind rule-only requests. Inference itself costs a running rule analysis about 5 ms (37 to 42 ms).
* The model was loaded once, also when two requests started together. A rules request meanwhile took 1.2 s here and 2.5 s in a
  trial run.
* Over the limit: the report stays complete and says "Too many semantic requests are running." (12 of 16, at a limit of one).
  A job text that is too long gets HTTP 413. Without a model: complete reports, no file created.
* All rule decisions were the same under load. None of 510 log records contained the test name or a CV line.
* Windows cannot stop a model load or a batch that is running. A hard limit needs a separate process: Phase 10.

## Privacy

Personal lines are neither embedded nor shown as candidates if a rule recognises them. The test found that labelled
lines were left out, but most **unlabelled** ones were not. Now also excluded: e-mail addresses, phone and identity numbers,
passport numbers, street addresses, birth statements, and lines that hold only a date of birth, age, marital status, gender, citizenship
or religion.

| Synthetic test | Result |
|---|---|
| 26 personal lines, labelled and not | none embedded or shown |
| 10 professional lines that look similar ("Cared for patients over 80 years old.") | all kept |
| Effect of all personal lines on the decisions | none, in advisory and hybrid mode |
| 7,900 lines of the project's CVs | the new rules match 225, all contact lines |

**This is not personal-data detection.** Known gaps: a name in a sentence ("Amelia is a careful officer."),
political membership ("Active member of the Labour Party."), and family, health or belief in free text. The forms are English, with a few
identity number formats. Such lines can appear as candidates in the answer to the uploader; they change no status and stay on the computer.
**Release blocker** until it is tested on real, consented CVs.

## Known accuracy limits

Exposed synthetic cases, author labels:

| Cases | Confirmed precision | Recall | F1 |
|---|---|---|---|
| 82 of step 4.2 | 79.5% | 91.2% | 84.9% |
| 216 NLI pairs, as requirements | 73.2% | 85.7% | 79.0% |

The target of 97% precision was missed. Main causes: other people's work read as the candidate's, passive contact
with a tool read as experience, indirect denials, skill levels, and optional requirements.

## Human review

| Sheet | Rows | Reviewed |
|---|---|---|
| Requirement matching | 82 | 0 |
| Retrieval | 90 | 0 |
| NLI, optional | 60 | 0 |
| **Total** | **232** | **0** |

The [guide](HUMAN_REVIEW_GUIDE.md) explains the labels. `evaluation/tools/human_review.py` checks completed sheets against stored
hashes and reports precision, recall, F1, macro-F1, per-class values, the confusion matrix, false confirmations and downgrades,
abstention, coverage and agreement between reviewers. Without labels it says `unreviewed` and gives no numbers. Older, larger queues
also exist and are equally unreviewed (parsing, extraction, matching_v1, reliability_v1).

## Contract for scoring (Phase 7)

`JobMatchScorer` gets its matches from `scoring_report(report)` in `domain/semantic.py`. It returns the rule report without the `semantic`
part, whatever the mode was; a test checks this.

| A score may use | A score must never use |
|---|---|
| `requirement_matches[].status`, `priority`, `priority_basis` | `similarity`, `lexical_score`, ranks |
| `group_matches`: relation, count, status | Cross-Encoder logits, NLI probabilities |
| `cv_evidence` with `valid: true` | `semantic.requirements[].candidates`, also when many |
| `uncertainty`, `contradictions`, `warnings` | `experimental`, `experimental_groups` (marked `for_scoring: false`) |
| `is_complete` of the extractions | the number of mentions as extra credit |
| stated years, levels and completion in the match details | personal characteristics, school or employer names |

An advisory passage cannot raise a score by itself. `insufficient_information` and `ambiguous` are neither met nor missed; with an
incomplete CV the score has to say so. No score is implemented.

## Tests

919 passed, 1 skipped (Tesseract is not installed), 1 expected failure (a known denial gap). 34 of them use the real models. Ruff,
formatting, strict mypy and `pip check` are clean. All earlier datasets, review sheets and results have unchanged hashes;
`parsing/`, `extraction/` and `matching/` are identical to step 4.2.

## What is missing for production

1. **Accuracy:** a human review, independent cases and real consented CVs; confirmed precision near the target.
2. **Privacy:** the gaps above, tested on real CVs; rules for keeping and deleting data.
3. **Security:** no authentication or rate limits, so local use only. The parser's memory limit does not work on Windows. "Offline" was tested by blocking
   Python's network calls, not by the operating system.
4. **Operation:** inference that can be stopped, and a separate queue for advisory requests (Phase 10).
5. **Reach:** English only; skills outside the taxonomy are not recognised; OCR was never run here.

## Phase 6

Ready to start: it depends on parsing and extraction, not on semantic matching or the human review. See
[PHASE6_HANDOVER.md](PHASE6_HANDOVER.md). It has not been started.

## Rerun

```powershell
.\.venv\Scripts\python.exe -m evaluation.semantic.phase5 --out run2
```
