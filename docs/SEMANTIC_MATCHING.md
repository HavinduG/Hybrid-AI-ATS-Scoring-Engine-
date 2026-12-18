# Semantic evidence retrieval (Phase 5.0 step 9, experimental)

The rules decide every requirement. Optionally, a local MiniLM model then looks for CV passages that are
similar in meaning, and the report lists them as **candidates to read**. A candidate is not proof and never
changes a status. The feature is **off by default**.

Results and the open problems: [HYBRID_INTEGRATION_REPORT.md](HYBRID_INTEGRATION_REPORT.md).

## Switch it on

Install the `ml` extra and the model once ([MODELS.md](MODELS.md)), then set:

| Setting | Default | Effect |
|---|---|---|
| `ATS_SEMANTIC_MATCHING_ENABLED` | `false` | allows the semantic modes |
| `ATS_SEMANTIC_HYBRID_ENABLED` | `false` | also allows `validated_hybrid` |
| `ATS_SEMANTIC_CONFIG_VERSION` | `1.0.0` | file in `config/semantic/` |
| `ATS_MODEL_CACHE_DIR` | Hugging Face folder | where the model is |

## Modes

| `mode` | Report |
|---|---|
| `deterministic` (default) | The report as before step 9, without a `semantic` object. No ML library is imported. |
| `semantic_advisory` | The same report plus `semantic`: up to 10 retrieved passages per requirement. |
| `validated_hybrid` | Also an `experimental` status per requirement and group, apart from the real one. **Internal diagnostic: not validated, keep it off, never score it.** |

`validated_hybrid` can only turn `not_evidenced` or `insufficient_information` into an experimental
`confirmed`, and only if all of this holds: the requirement names one skill of the taxonomy that is not also an
ordinary word; no level, duration, kind of practice or condition is asked for; the CV was read completely; the
rules have read no statement about it; a retrieved passage without cautions contains the exact name; and the
confirmation guard accepts that passage as the candidate's own claim. Similarity plays no part. In the
benchmark nothing passes all checks, so today this mode gives the same statuses as the rules.

## Python and HTTP

```python
service = HybridMatchingService(settings, MatchingService(settings, ExtractionService(settings)))
report = service.analyze(
    cv_text_or_parsed_document, JobDescriptionInput(text=job), None, MatchingMode.SEMANTIC_ADVISORY
)
```

```powershell
curl.exe -F "file=@C:\path\to\cv.docx" -F "job_description=<C:\path\to\job.txt" "http://127.0.0.1:8000/api/v1/matching/analyze?mode=semantic_advisory"
```

One requirement of a real answer, shortened:

```json
{"requirement_id": "req-001", "requirement_text": "Experience with Kubernetes.",
 "deterministic_status": "not_evidenced", "contradictory_evidence_ids": ["cv-0001"],
 "candidates": [{"evidence_id": "cv-0001", "snippet": "I have no experience with Kubernetes.",
   "span": {"start": 9, "end": 46}, "section": "summary", "block_id": "d-b0001",
   "state": "deterministic_contradiction", "sources": ["deterministic", "semantic"],
   "similarity": 0.7467, "semantic_rank": 1, "cautions": ["the text contains a negation"]}]}
```

The denial is the most similar passage. That is why similarity has no threshold here and is shown as a raw
cosine, never as a percentage.

## How it works

1. The unchanged engine makes the complete report.
2. `evidence.py` cuts the CV into units: one line, bullet or paragraph, with wrapped lines joined. A unit never
   crosses a block, so never two jobs. Each keeps its exact text, offsets, page, section, record and block.
   Headings, contact details, recognisable personal data ([gaps](PHASE5_FINAL_REPORT.md#privacy)), interests and references are left out. Text over 254
   tokens is split at sentences or words with 32 tokens of overlap, never cut off. A part of a longer sentence,
   or text with or after a negation, carries a caution.
3. `retrieval.py` encodes every distinct text once (batch 16) and ranks by cosine. Vectors are not stored.
4. `evidence.merge` joins what the rules quoted with what was retrieved. Identical text is one candidate
   (`repeated_at` lists the other places). Everything the rules quoted stays, whatever its rank.

| `state` | Meaning |
|---|---|
| `deterministic_contradiction` | the rules read a denial |
| `deterministic_support` | the rules use it as evidence |
| `related` | a related skill, not the same one |
| `insufficient_information` | learning, uncertain, or other people's work |
| `unclassified` | named, but the rules could not read the statement |
| `semantic_candidate`, `lexical_candidate` | only retrieved |

Character TF-IDF is available (`retrieval.lexical`) and off: it found 2 of 20 passages that MiniLM's top 20 missed
in the CVs with 100 passages, one with 50 and none with 25.

## When it cannot run

`semantic.status` is `unavailable` with a `reason`, no candidates and no similarity; the rest of the report is
complete. With `on_unavailable: error` the request gets HTTP 503 instead. Causes: switched off, model or
`ml` extra missing, damaged file, time limit, too many requests, or an unexpected error (only its type is
logged). `partial` means a size limit was reached: SEM-002 passages, SEM-003 requirements. SEM-004: the CV itself
was not read completely.

## Limits

200 requirements, 500 units, 200,000 characters, 30 s, 2 requests at a time, 60 s of waiting. All in
`config/semantic/v1.0.0.yaml`.

* The time limit is checked between groups of 64 texts. Python cannot stop a thread that is inside native code,
  so a running group, or the loading of the model, always finishes. A hard stop would need a separate process.
* The model serves one request at a time; its tokenizer cannot be shared by running calls. Up to four
  analyses run together in the API (`ATS_MAX_CONCURRENT_EXTRACTIONS`), and a waiting semantic request holds
  one of those places, so it can delay rule-only requests ([measured](PHASE5_FINAL_REPORT.md#parallel-requests)).
* The first semantic request loads the model: 9 to 14 s measured, and 61 s once on a cold disk. PyTorch's thread
  count applies to the whole process.

## Privacy

Everything runs locally and offline. Nothing is downloaded during analysis; files are compared with their
published hashes before loading, as safetensors and without repository code. CV text and vectors are neither
stored nor logged. Error messages name no local folder.
