# Scoring error analysis (Phase 7.5)

Which component causes how much of the score error, ranked by effect. Sources: the Phase 7.5 verification
([SCORING_VALIDATION.md](SCORING_VALIDATION.md), `scoring_verification_v1/run1`) and the saved stage comparisons of step 7.3
(`job_match_score_v1/run1`, read only). All cases are synthetic and labelled by the engine's author, so the ranking says where
the engine departs from its own author's intent. Real CVs could rank the components differently.

## Ranking

| Rank | Component | Evidence | Effect on the score | Direction |
|---|---|---|---|---|
| 1 | **Evidence interpretation in matching** (ownership, denials, passive contact) | step 4.2 challenge: 8 of 41 confirmations wrong, 7 keep credit; NLI pairs: 22 of 85, 21 keep credit; FC-03 confirmed "next to the team who ran Kubernetes"; FC-02 indirect denial left open | MAE 5.5 (challenge) and 10.2 (NLI) on random 10-statement jobs, largest 32–55; one false confirmation = 20 points of its category among five skills | mostly too high |
| 2 | **Evidence source filtering** (hidden text, keyword lists, pasted job text, bare claims) | manipulation cases | +19 points for any of: keyword list, pasted JD, "expert in", white or invisible text | too high, can be gamed |
| 3 | **Experience calculation** | FC-08 (2.5 of 5 years left open instead of 0); occupation years open for QA, sales and civil engineer titles although the CV has ten years under the same title | +43 in FC-08 (inside the bounds); coverage of strong CVs falls to 0.56–0.67 | too high (open instead of 0) or less coverage |
| 4 | **JD extraction: priority classification** | 7.3: 193 priorities differ in matching_v1, 174 are "Minimum …" / "At least two of …" under *Nice to have*; 19 "No prior experience required"; FC-14 | MAE from extraction alone 1.31, largest 7.2 (with all decisions corrected); wrong mandatory summaries | both |
| 5 | **Condition detection** (matching cues) | FC-15 "where required by the project" read as an unconditional requirement; "if required" only open because nothing was recognised | −20 in FC-15; a JD of conditional items gave 0.0 instead of no score | too low |
| 6 | **JD extraction: extra requirements** | 7.3: 47 extra requirements such as "customer support" inside a sentence | part of the 1.31 above | both |
| 7 | **"Not enough information" for unlabelled skills of others** | 7.3: 75 decisions open or related where the label says not evidenced | the whole structured difference: MAE 0.89, all 30 overestimates | too high |
| 8 | Skill normalisation | taxonomy misses tested names (Postman, Revit, Cypress, "scheduling") | the requirement becomes unsupported: lower coverage, no wrong credit | coverage only |
| 9 | Parsing and layout | PDF and DOCX give the same result in 53 of 53 scenarios; in 7.3 the PDF and DOCX stages have the same differences as plain text (MAE 1.84 each) | 0 on clean synthetic files; scans without OCR give no score | none measured on real files |
| 10 | CV extraction (sections, dates) | no difference between structured and text input beyond rank 4/6 in 7.3 | not separable here | – |
| 11 | Eligibility and aggregation | 212 scores recomputed, 0 problems; 206 order checks pass; edge cases as specified | 0 | – |
| 12 | API | 53 of 53 equal to Python; one parse and one extraction per request | 0 | – |

The compatibility score has a small error against its labels (MAE 0.51, largest 15 on one document of 99). Its known gaps are
checks that do not exist (columns stored line by line, words in pictures), not wrong arithmetic.

## What to improve first in Phase 8

1. **Collect independent labels first.** Every number above depends on one author's data. Without reviewed data no
   improvement can be shown.
2. **Evidence interpretation in matching**: ownership ("the team ran"), indirect denials, received reports. It causes the
   largest errors and they all raise the score.
3. **Evidence source rules**: no credit from text a reader cannot see, and less trust in bare keyword lists and pasted job
   text. This is a policy decision first (what counts as evidence), then code.
4. **Experience**: measure skill durations from dates ("since Jan 2024") and accept the same occupation title.
5. **Priority and condition cues in JD extraction**: "Minimum … under Nice to have", "where required".

Nothing here was fixed in Phase 7.5; the matching engine, extraction rules and scoring policy are unchanged.
