# Scoring API (Phase 7.4)

Three endpoints return the two numerical scores. Both scores are **experimental and uncalibrated**. A value is the arithmetic of
scoring policy 2.2.0 over rule-based findings. It is not a probability or a measured accuracy. It has not been validated against
any commercial applicant tracking system, and it is not for hiring, rejection or ranking. The two scores are never combined.

Local development only: no authentication, no rate limit (Phase 10). The server binds to `127.0.0.1` by default.

| Endpoint | Input | Output |
|---|---|---|
| `POST /api/v1/scoring/compatibility` | `file` | `CompatibilityScoringResponse`: compatibility score and its findings |
| `POST /api/v1/scoring/job-match` | `file`, `job_description` | `JobMatchScoringResponse`: job match score |
| `POST /api/v1/scoring/analyze` | `file`, optional `job_description` | `CombinedScoringResponse`: both scores, side by side |

The compatibility endpoint needs no job description and loads no language model.

## Request

Everything is `multipart/form-data`. There are no query parameters.

| Field | Endpoints | Meaning |
|---|---|---|
| `file` | all | One PDF or DOCX file, at most `ATS_MAX_UPLOAD_BYTES` |
| `job_description` | job-match (required), analyze (optional) | Plain text, 1 to `ATS_MAX_JOB_DESCRIPTION_CHARS` characters, not blank |
| `job_title` | job-match, analyze | Optional, at most 200 characters |
| `reference_date` | all | `YYYY-MM-DD`, the date for "present" and durations; default today |
| `semantic` | job-match, analyze | `off` (default) or `advisory` |
| `applicability` | job-match, analyze | Optional JSON object: requirement id to `true`/`false`, whether a condition such as "if required by the client" applies. At most 400 entries; every id must exist in the job description and, with extraction 1.1.0, belong to a requirement with a condition. Get the ids from `POST /api/v1/jobs/extract` with the same text (`applicability: unresolved`) and read them again after any change |

Any other field or any query parameter is refused with 422. Clients cannot send scores, statuses, evidence, file paths,
model names or configuration versions: the server uses its own.

## Response

Common parts of all three responses:

| Field | Meaning |
|---|---|
| `request_id` | Also in the `X-Request-ID` header |
| `experimental` | Always `true` |
| `contains_combined_score` | Always `false` |
| `document` | Whether the file was read: `readable`, `document_state`, `media_type`, `page_count` (null for DOCX), `unread_pages`, `parse_status`, `extraction_status`, `complete` |
| `configuration` | Versions used: scoring policy and algorithm, matching, compatibility, extraction, parsing, taxonomy, semantic |
| `calibration` | `status: uncalibrated`, `basis`, `human_reviewed: false`, `commercial_ats_validated: false`, intended use and limitations of the policy |
| `processing` | `parser_runs`, `cv_extractions`, `job_extractions`, `semantic_requested`, durations per stage in milliseconds |
| `warnings` | `API-001`: semantic advisory requested but not performed. `API-002`: part of the file could not be read |
| `limitations` | Fixed statements about what the numbers are not |

Each score is a complete `ScoreResult` ([SCORING_ARCHITECTURE.md](SCORING_ARCHITECTURE.md)):

* `status`: `computed` (all applicable criteria decided), `incomplete` (a value, but some criteria open), `insufficient_information`
  (too little evaluated: no value), `unavailable` (nothing to calculate with, such as an unreadable file), `not_applicable` (job match
  without a job description).
* `value`: 0 to 100, or **null** when there is no value. A missing value is never 0. `rounded_value` is for display.
* `coverage`: how much of the applicable weight was decided. It describes criteria, not the file.
* `bounds`: the lowest and highest value if every open criterion were decided, under this policy. Not a confidence interval. **Null**
  when the engine withheld them (open points without a criterion, or a missing prerequisite). The API never invents bounds.
* `contributions`: every criterion with its weight, credit, state, reason, evidence references and rule ids.
* `mandatory` (job match): each required item with `state` (confirmed, unresolved, not evidenced …), the matching status, months
  required and evidenced, and the reason. Information for a reader: no cap, no gate, no decision.
* `prerequisites`, `excluded_findings`, `recommendations`, `limitations`, `warnings`, `calibration`, `config_version`,
  `algorithm_version`.

`document.complete` and `coverage` answer different questions. A scan without OCR gives `unread_pages: [1]`, `complete: false` and
warning `API-002`. Its compatibility score has no value, because the prerequisites are missing.

Compatibility responses add `compatibility_issues`, the findings grouped by cause. Job match responses add `requirement_count` and,
with `semantic=advisory`, the `semantic` object.

## Combined endpoint

One parse (with the compatibility probe, in one worker process) and one CV extraction serve both scores. The job description is
extracted first, so a bad one costs no parse. Each score keeps its own status:

* no job description: `job_match.status = not_applicable`, `value = null`, `requirement_count = null`;
* unreadable file: both scores `unavailable`, `document.readable = false`;
* the job match score never changes the compatibility score, and the other way round.

The scores of `/analyze` are identical to those of the two separate endpoints and to calling the scorers in Python (tested).

## Semantic advisory

`semantic=advisory` runs the local MiniLM model after matching, on the finished report. It adds CV passages to read and changes no
status and no score (tested with the real model). It needs `ATS_SEMANTIC_MATCHING_ENABLED=true` and the installed model; nothing is
downloaded. If it is switched off, the model is missing or it fails, `semantic.status` is `unavailable`, warning `API-001` is set
and the scores are unchanged. `validated_hybrid`, MPNet, rerankers and NLI cannot be requested.

## Errors

The existing error envelope: `{"error": {"code", "message", "request_id", "details"?}}`. No stack trace, CV text, path or setting.

| Status | When |
|---|---|
| 413 | File above `ATS_MAX_UPLOAD_BYTES`, job description above `ATS_MAX_JOB_DESCRIPTION_CHARS`, more requirements than the matching limit (400) |
| 415 | Not a PDF or DOCX (also legacy `.doc`) |
| 422 | Missing file or job description, blank job description, invalid date, `semantic` or `applicability`, unknown field or query parameter, two files |
| 500 | Unexpected error (details are logged by type only) |
| 503 | Only if the semantic configuration says `on_unavailable: error` |
| 504 | CV extraction exceeded its time limit while a job description was given |

A damaged, protected or empty file, a file whose signature does not match its name, or a parse that exceeded its time limit is not an
error: status 200, `document.readable: false`, scores `unavailable` without values.

## Limits

| Limit | Value |
|---|---|
| Upload | `ATS_MAX_UPLOAD_BYTES` (10 MiB) |
| Job description | `ATS_MAX_JOB_DESCRIPTION_CHARS` (50,000) |
| Requirements | 400 (matching policy 1.1.0); more gives 413 |
| Applicability entries | 400 |
| Evidence | at most 5 per compatibility rule; per requirement as decided by matching |
| Semantic candidates | `top_k` and 500 evidence units (semantic configuration 1.0.0) |
| Parses and extractions at once | `ATS_MAX_CONCURRENT_PARSES` (2), `ATS_MAX_CONCURRENT_EXTRACTIONS` (4) |

Responses measured on synthetic CVs: 15 to 26 KB.

## Configuration

```
ATS_SCORING_CONFIG_VERSION=2.2.0
ATS_MATCHING_CONFIG_VERSION=1.1.0
ATS_COMPATIBILITY_CONFIG_VERSION=1.1.0
```

Start-up fails, with no fallback, if the scoring policy has no rules for both scores (1.0.0, 2.0.0, 2.1.0, a missing or malformed
version) or does not cover the configured matching or compatibility version. `/health/ready` shows the versions in use, the
calibration status and which components are installed and enabled, without paths.

The placeholder `config/scoring/v1.0.0.yaml` is no longer loaded by the app. It stays unchanged, with its loader and tests, for
reports made with it.

## Privacy

* Scores contain no CV text: evidence references point to positions. `mandatory` and `contributions` quote the job description.
* The semantic object quotes CV passages. That is a known gap and a release blocker (Phase 5 report).
* Logs hold the event, a document fingerprint, statuses and durations. No CV or job description text.
* Uploads live in a temporary file inside the parse step and are removed after success, failure and time-out. Nothing is cached
  between requests, and no embedding is stored.

## Examples

Synthetic files are in [examples/scoring](../examples/scoring) (made from the test fixtures; the person does not exist).

```bash
curl -s -F file=@examples/scoring/cv.pdf http://127.0.0.1:8000/api/v1/scoring/compatibility
curl -s -F file=@examples/scoring/cv.pdf --form-string "job_description=$(cat examples/scoring/job.txt)" \
  -F reference_date=2026-06-30 http://127.0.0.1:8000/api/v1/scoring/analyze
```

Windows PowerShell 5.1 has no multipart support in `Invoke-RestMethod`; use the bundled `curl.exe`:

```powershell
curl.exe -s -F "file=@examples/scoring/cv.docx" -F "job_description=<examples/scoring/job.txt" -F "reference_date=2026-06-30" http://127.0.0.1:8000/api/v1/scoring/job-match
```

Observed on the running server (shortened, synthetic PDF and the job description above):

```json
{
  "experimental": true,
  "contains_combined_score": false,
  "document": {"readable": true, "document_state": "valid", "page_count": 1, "unread_pages": [], "complete": true},
  "compatibility": {"status": "computed", "value": 100.0, "bounds": {"lower": 100.0, "upper": 100.0}, "coverage": {"ratio": 1.0}},
  "job_match": {
    "status": "incomplete", "value": 73.33, "bounds": {"lower": 45.83, "upper": 83.33}, "coverage": {"ratio": 0.625},
    "mandatory": {"requirements": [
      {"unit_id": "req-001", "state": "unresolved", "required_months": 36,
       "reason": "Open: Python is present, but no duration is stated for it."}
    ]}
  },
  "processing": {"parser_runs": 1, "cv_extractions": 1, "job_extractions": 1}
}
```

The interactive documentation is at `/docs` (not in production) and the schema at `/openapi.json`, with field descriptions and examples.
