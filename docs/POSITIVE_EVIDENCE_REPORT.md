# Positive evidence report (Phase 5.0, step 4.2)

A requirement is now confirmed only when the CV text positively supports it. On 82 new cases, false
confirmations fell from 22 to 8, but confirmed precision is **79.5%**, far below the 97% target.

All data is synthetic and was written by the author of the engine. **No case has been reviewed by a
human**, so every number here is provisional.

## Root cause

When no rule recognised a sentence, the mention took the default of its section: a skill in a
summary was a claim, and in a job it was work experience. Every unknown wording therefore confirmed
the skill. Longer lists of negative phrases could not close that gap.

## Policy

| The text | Result |
|---|---|
| Skills section, table, list, stated level or years | claim: `confirmed` for knowledge (self-reported, not verified) |
| The candidate's own activity, role or ability; a completed project | `confirmed` |
| Mentioned, but not said to be the candidate's (new context `unclassified`) | `insufficient_information`, text shown as an observation |
| Other people's work | `insufficient_information` (was `not_evidenced`) |
| Learning, limited knowledge, courses | `partial` |
| "Not unfamiliar with", "no colleague wrote more X than I did" | `partial`: positive, strength not stated |
| Familiarity stated, and the job asks only for familiarity | `confirmed` |
| Listed only, and the job asks for professional use without naming years | `partial` |
| Listed only, and the job asks for years | knowledge `confirmed`, the experience requirement is judged separately |
| Denied / claimed and denied | `not_evidenced` / `contradiction`, unchanged |

The table is `config/matching/v1.1.0.yaml`, now the default. `v1.0.0` is unchanged, but the current
engine also applies the new rule under it.

**Final gate** (`matching/safeguards.py`) now also rejects unclassified and learning evidence, lowers
limited knowledge (MAT-SG-008), and reads the sentence itself when a semantic model or cross-encoder
proposes a match. Without that text it confirms nothing. It can still only lower a decision.

**Also corrected:** "not only X but also Y" in a job no longer makes X unnecessary (an error from step
4.1); "while" separates two priorities; "PMP (planned for 2027)" is not a completed certification.

## Three policies on the same exposed cases

A: frozen step 4.1 engine. B: unclassified becomes `partial`. C: this policy. These cases were used
for development, so the table shows regressions, not accuracy.

| reliability_v1 (252 decisions) | A | B | C |
|---|---|---|---|
| Confirmed precision / recall / F1 | 83.3 / 96.8 / 89.6 | 100 / 98.9 / 99.5 | 100 / 98.9 / 99.5 |
| False confirmed | 18 | 0 | 0 |
| False downgrades | 2 | 1 | 1 |
| Unsupported `partial` | 1 | 12 | 1 |
| Macro-F1 | 95.5 | 96.7 | 87.5 |
| `insufficient_information` / `partial` rate | 0.8 / 12.7 | 5.2 / 20.2 | 9.9 / 15.5 |
| Confirmation coverage | 42.9 | 36.1 | 36.1 |
| Clear positives kept | 90 of 94 | 91 of 94 | 91 of 94 |

* Older matching benchmark (3,528 decisions): all 996 confirmations are kept by all three policies,
  with no false one. Macro-F1 is 98.1 for A and 96.8 for B and C.
* Step 4 checks (39 that have a status): no false confirmation under any policy.
* Evidence spans were valid in every run (145 of 145 for C).

**C was chosen.** B and C confirm the same requirements, but B gives partial credit for 11 more skills
that the labels say are not shown, most of them indirect denials. C has the lower macro-F1 for two
reasons: the older labels call other people's work `not_evidenced`, and almost no label in that set is
`insufficient_information`, so each such answer costs a lot. The labels were not changed.

## New cases, one run

82 cases written after the engine was frozen (`freeze/step4.2.json`), labelled before any prediction,
and run once. Nothing was changed afterwards.

| | Step 4.1 engine | Step 4.2 engine | Target |
|---|---|---|---|
| Accepted decisions | 58 of 82 | 69 of 82 | |
| Confirmed precision | 60.7 | **79.5** | 97, missed |
| Confirmed recall | 97.1 | **91.2** | 92, missed |
| Confirmed F1 | 74.7 | 84.9 | |
| False confirmed | 22 | 8 | |
| of these, denied skills | 5 | 2 | 0 |
| False downgrades | 1 | 4 | |
| Macro-F1 | 75.6 | 88.3 | |
| Abstention (`insufficient_information`, `ambiguous`) | 0 | 20.7 | |
| Confirmation coverage | 70.7 | 50.0 | |
| Evidence valid | 76 of 76 | 60 of 60 | 100, met |

Direct denials: 8 of 8 correct. No direct-denial regression case is confirmed.

**Wrongly confirmed**
* Other people's work, inside a job entry: "Received weekly Tableau reports", "Shared an office with
  the Angular team", "Translated manuals for a Java vendor".
* Indirect denials: "stops short of Azure", "for Tableau I would have to ask a colleague".
* "Working through a Rust textbook"; "Python (beginner)" for "Advanced Python"; "PMP, exam booked".

**Wrongly lowered:** "administrator who keeps customer records in Salesforce", "Git every day, Jenkins
never", "Self-teaching React", and two years of Docker shown only by job dates.

**Why errors remain.** In a job or project entry, a sentence with no stated subject is taken as the
candidate's own work, and any first word ending in "-ed" counts as an activity. That keeps ordinary
bullets confirmed, but it is still a default. Requiring a known verb there is the next option. It
would lose real bullets with unusual verbs, so it needs labelled data from another author first.

## Human review

Fill in `reviewer_status` in `evaluation/datasets/confirmation_challenge_v1/human_review.csv` (the
README there explains the statuses). Labels and predictions are kept in other files. Then run
`run_confirmation_challenge.py --reviewed`.

## Other limits

* Job wording still misread: "we are not looking for X", "no problem if you have never used X", and
  "Min. 1 year, max. 3 years".
* Indirect denials such as "devoid of" or "new territory" give `insufficient_information`: safe, but
  not recognised as denials.
* A stated level ("beginner") is not compared with the level the job asks for.
* PDF text (probably its line breaks): 46 skill differences between PDF and plain text in the extraction benchmark,
  up from 27. Its scores did not change, and no confirmation in the matching benchmark was lost.
* `freeze.py` lists the matching file v1.0.0 only. The SHA-256 of v1.1.0 is stored in the challenge result.
* English only.

## Readiness for MPNet

* **Ready:** an experimental comparison of MPNet with MiniLM on the fixed step 4 cases. It measures
  retrieval and does not depend on confirmation.
* **Not ready:** letting a semantic result confirm a requirement. The gate uses the same sentence reader,
  which still confirmed 8 of 82 new cases wrongly. Semantic matching stays off.

## Reproduce

```
.\.venv\Scripts\python.exe evaluation\tools\compare_confirmation_policies.py
.\.venv\Scripts\python.exe evaluation\tools\run_confirmation_challenge.py
.\.venv\Scripts\python.exe evaluation\tools\freeze.py verify step4.2
```
