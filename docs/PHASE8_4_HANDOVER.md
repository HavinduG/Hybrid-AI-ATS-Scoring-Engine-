# Handover to Step 8.4

Step 8.3 added evidence eligibility (matching policy 1.2.0, scoring policy 2.3.0) and measured it
on synthetic, author-labelled data ([PHASE8_3_REPORT.md](PHASE8_3_REPORT.md)). Step 8.2B (human
review) is postponed: no reviewer has answered, and no figure in this repository is a
human-reviewed or independent accuracy. Step 8.4 has not been started.

## State

| What | Value |
|---|---|
| Active policies (`.env`, `.env.example`) | matching 1.2.0, compatibility 1.1.0, scoring 2.3.0 |
| Code defaults (no `.env`) | matching 1.1.0, compatibility 1.1.0, scoring 2.2.0 (unchanged) |
| Rollback | set `ATS_MATCHING_CONFIG_VERSION=1.1.0` and `ATS_SCORING_CONFIG_VERSION=2.2.0` together |
| Weights, thresholds, credits, formulas | those of scoring 2.2.0 (2.3.0 changes only `matching_versions`) |
| MiniLM | advisory only, sees the document with excluded regions blanked; hybrid disabled |
| Freeze records | `phase8.3-before-test-split` (before the test run), `phase8.3-final` (after) |
| Phase 7.5 verification under 1.1.0 | re-run identical (`scoring_verification_v1/run2-step8.3-policy1.1.0`) |
| Datasets | `evaluation/tools/manipulation_cases.py` (generated, dev / validation / test); results in `evaluation/benchmarks/manipulation_v1/` |

## Open points 8.4 can start from

1. **Evaluated-only inflation** (calibration): an open criterion leaves the denominator, so a
   partial skill or text of unknown visibility can raise the value while the lower bound stays.
   Measured on the synthetic sets and in the Phase 7.5 "Expert in" case (+8.59 value, +0 lower
   bound). A fix changes the scoring formula and needs a new scoring version and its own review.
2. **Uncertain visibility lowers coverage** by design (more `incomplete` and
   `insufficient_information` results for pale, tiny or picture-covered text). Whether that is
   the right trade-off needs reviewers.
3. **Known gaps**: paraphrased job-description copies; keyword blocks inside a skills section;
   unknown backgrounds counted visible; requirement phrasings the extractor reads as `other`
   ("Knowledge of React", "Practical React experience": the alias "react" is ambiguous).
4. **Recall misses that are not eligibility**: a soft skill ("Negotiation") listed in a skills
   section gives `partial`, and some own-words claims ("I keep the team's records in Xero") are
   not read as having the skill; same before and after step 8.3.
5. **Human review (8.2B)**: the pilot workbooks and the 512-row kit are untouched and blank.
   When reviewers answer, compare 1.1.0 and 1.2.0 on the same rows; until then the synthetic
   results are regression evidence only.

## Must stay true

* Excluded text earns nothing in any component; uncertain text stays open, never zero, never
  called fraudulent.
* Skills sections, long relevant lists, tailoring, projects, white-on-dark and coloured
  designs, headers, footers and OCR text layers are never excluded.
* A released policy file is never edited; 1.0.0, 1.1.0, 2.0.0–2.2.0 stay as they are.
* No combined score, no automated decision, no model in scoring, no network during analysis.
* The test split of `manipulation_v1` has been used once; tuning on it would make it a
  development split.
