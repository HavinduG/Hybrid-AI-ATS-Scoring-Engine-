# Handover to Phase 8

Phase 7 is finished ([final report](PHASE7_FINAL_REPORT.md)). Phase 8 has **not** started. This page says what Phase 8 can rely
on, what it must not assume, and where to begin.

## What is fixed and verified

| Part | Version | State |
|---|---|---|
| Matching policy | 1.1.0 | unchanged since Phase 4 corrections |
| Compatibility policy | 1.1.0 | unchanged since Phase 6.1 |
| Scoring policy | 2.2.0 | uncalibrated, experimental, `human_reviewed: false` |
| Taxonomy | 1.1.0 | unchanged |
| Semantic advisory | MiniLM-L6-v2, revision `1110a243…`, `never_change_status` | off by default; isolation verified |
| API | `/api/v1/scoring/compatibility`, `/job-match`, `/analyze` | [SCORING_API.md](SCORING_API.md) |
| Freeze record | `evaluation/benchmarks/freeze/phase7.5-final-verification.json` | profile `phase7_5` |

Verified in 7.5 ([SCORING_VALIDATION.md](SCORING_VALIDATION.md)): arithmetic (212 scores recomputed, 0 problems), availability
states, one parse per request, API = Python, PDF = DOCX for the same content, JD-independence of the compatibility score,
repeatability, semantic isolation with the real model, no personal detail changes a score (30 variants), no private text in
logs, no temporary files left.

## What Phase 8 must not assume

* **No accuracy is known.** All labels are the author's; the 512 human-review rows are blank
  ([protocol](PHASE8_EVALUATION_PROTOCOL.md)).
* **Scores can be gamed**: a keyword list, hidden text, a pasted job description or a bare claim each earn full skill credit
  (+19 points in the test case).
* **False confirmations pass into the score** (19.5 % and 25.9 % of confirmations on the two hardest author sets).
* Mandatory gaps never cap a score (by policy); a CV without the required skill and degree can reach 89.
* Location, work permits, clearances and other conditions are never evaluated; they stay open.
* No authentication, rate limiting or per-user isolation; local use on 127.0.0.1 only.

## Where to start

1. Independent labels, following [PHASE8_EVALUATION_PROTOCOL.md](PHASE8_EVALUATION_PROTOCOL.md): rubric, reviewers, the 172
   rows that need no new data, then consented or anonymised real CVs.
2. Then the components in the order of [SCORING_ERROR_ANALYSIS.md](SCORING_ERROR_ANALYSIS.md): evidence interpretation, evidence
   source rules, experience durations, JD priority and condition cues.
3. Every change gets a new policy or rule version; 1.1.0 / 2.2.0 stay as they are for the reports made with them.

## How to check that nothing moved

```powershell
.\.venv\Scripts\python.exe evaluation\tools\freeze.py verify phase7.5-final-verification
```

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.run_scoring_verification run2
```

The second command writes a new result folder; compare it with `scoring_verification_v1/run1` (timings excluded).
