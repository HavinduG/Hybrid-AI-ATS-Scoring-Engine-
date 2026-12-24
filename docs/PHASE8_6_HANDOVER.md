# Handover to Step 8.6

Step 8.5 changed how job descriptions and a few kinds of CV wording are read
([PHASE8_5_REPORT.md](PHASE8_5_REPORT.md)). Step 8.6 has not been started. No figure in this
repository is human-reviewed or independent accuracy.

## State

| What | Value |
|---|---|
| Active (`.env`, `.env.example`) | extraction 1.1.0, matching 1.3.0, compatibility 1.1.0, scoring 2.4.0 |
| Code defaults (no `.env`) | extraction 1.0.0, matching 1.1.0, compatibility 1.1.0, scoring 2.2.0 |
| Rollback of 8.5 | `ATS_EXTRACTION_CONFIG_VERSION=1.0.0`; nothing else has to change |
| Weights, credits, formulas | unchanged since 2.2.0 |
| MiniLM | advisory only |
| Freezes | `phase8.5-before-test-split`, `phase8.5-after-regression-fix`, `phase8.5-final` (profile `phase8_5`) |
| Data | `evaluation/datasets/extraction_v2`; its test split is now **exposed** |

## Open after 8.5

1. **Conditions:** 4 of 10 found on the test split. A missed one makes a conditional requirement
   unconditional. Wordings: [JD_EXTRACTION_ACCURACY.md](JD_EXTRACTION_ACCURACY.md), "Not supported".
2. **Unknown preferred headings** ("Extras", "Could-haves", "What would impress us") give
   `unspecified`.
3. **Paragraphs without headings:** partly read; what is missed is reported as open.
4. **Education and certificates:** "Working towards a Diploma"; "Civil Engineering, Bachelor of
   Engineering, …"; credentials in sentences without the word certificate; registrations.
5. **Applicability ids are positions.** A stale map can hit another conditional requirement. A
   fingerprint of the text in the request would close this; it would change the API.
6. `qualifiers` are reported, but matching does not use them.

## For later steps

| Step | Item |
|---|---|
| 8.6 | durations: years per skill, overlapping jobs, "until 2016" (C044), "at least 2 years" from dates (C073) |
| 8.7 | layout and parser: joined PDF skill lines |
| 8.8 | denominator: a missed or open requirement leaves it, so the evaluated-only value can rise |
| 8.2B | human review: postponed; the 512 rows, workbooks and pilot packages are untouched |

## Must stay true

* Do not edit released configurations, datasets, labels, freezes or result folders.
* `run_matching_benchmark.py` without `--label` **overwrites** the historical result. Always pass one.
* Measure new extraction rules on a new split. Run the older benchmarks *before* freezing.
* MiniLM stays advisory. Nothing is downloaded. Reviewers are never simulated.
