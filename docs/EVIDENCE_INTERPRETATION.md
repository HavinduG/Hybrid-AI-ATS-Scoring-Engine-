# Evidence interpretation (matching policy 1.3.0)

Step 8.4. Extraction finds *where* a CV names a skill, a qualification or a duty. Interpretation
decides *what the sentence says about the candidate*: did they do it, assist, watch, receive the
output, plan it, deny it, or state a level. Everything here is rule-based, deterministic and
offline. MiniLM stays advisory and never changes a status. No model, NLI or Cross-Encoder is used.

Code: `src/ats_engine/matching/interpretation.py` (the reader) and the confirmation guard in
`src/ats_engine/matching/safeguards.py` (the one gate). Configuration: the `interpretation`
section of `config/matching/v1.3.0.yaml`. Without that section (1.0.0, 1.1.0 and 1.2.0) none of
this runs, and those policies give exactly the decisions they gave before.

## 1. Readings

Every evidence span of a decision gets a `reading` and a `reading_cue` (the words that decided it).
Both are new optional fields of `MatchEvidence`; older policies leave them empty.

| Reading | Meaning | Example |
|---|---|---|
| `own_practice` | the candidate did something with it | "Developed dashboards using Tableau" |
| `own_statement` | the candidate says so, without describing work | "Expert in Docker", summary claims |
| `listed` | a skills-section entry | "Skills: Python, SQL" |
| `assisted` | helped someone else do it | "Assisted with payroll processing" |
| `learning` | learning now, or a course where experience is asked | "Currently learning Go" |
| `training` | a completed course or training | "Completed Tableau training" |
| `planned` | intends to | "Planning to learn Rust", "(planned 2027)" |
| `passive_exposure` | received, watched, attended, was sent | "Received Tableau dashboards" |
| `environment` | the employer or setting used it | "Worked in an AWS environment" |
| `others_work` | somebody else did it | "the infrastructure team operates Kubernetes", "Managed a team that built..." |
| `denied` | the candidate says they do not have it | "Docker is new territory for me" |

Readings are decided per sentence and per clause, so "Python and SQL, but no Docker" denies only
Docker. A skills-list entry takes only the note attached to it ("Go (learning)"), never a note of
a neighbouring entry that the PDF parser joined onto the same line.

## 2. Rules (MAT-IN)

All rules can only lower a confirmed decision or correct a decision that interpretation shows to
be wrong. No rule turns a missing match into a confirmed one. A missing rule never confirms.

| Rule | Decision |
|---|---|
| MAT-IN-001 | only passive, environment or other people's evidence → `insufficient_information` |
| MAT-IN-002 | assisted, learning or training where experience is asked (learning: wherever more than familiarity is asked) → `partial` |
| MAT-IN-003 | only planned or denied evidence → `not_evidenced` |
| MAT-IN-004 | a stated level below the requested one, or advanced/expert asked and no level stated → `partial` |
| MAT-IN-005 | own evidence plus an indirect denial of the same thing → `contradiction` |
| MAT-IN-006 | a certification that is only planned or booked → `not_evidenced` |
| MAT-IN-007 | a valid/current certification asked and no validity stated → `insufficient_information` |
| MAT-IN-008 | a scoped denial (professional, production, advanced) the requirement does not ask for → `insufficient_information` |
| MAT-IN-009 | own practice: MAT-SG-009 (summary claim stands in for experience) does not apply |
| MAT-IN-010 | the CV says the certification lapsed or is no longer valid → `partial` (as for expired) |

Education under 1.3.0 also reads the field from "Bachelor of Science **in** Accounting" when the
degree name itself is generic (`credentials.py`, `_FIELD_IN_RE`); 1.2.0 still reports that
record as `ambiguous`.

## 3. Policy choices (documented, not learned)

* **Ownership.** Collective words are not excluded: "Within a team of five, I personally
  configured Docker" is own practice. "Our team uses React" is not, because it says nothing of
  the candidate's part. "Collaborated with developers to deploy ... Kubernetes" stays
  `insufficient_information`: the candidate's own share is not stated.
* **Managing is not doing.** "Managed a team that developed X" and "Supervised clerks who ran
  payroll" give `insufficient_information` for X or payroll. The management itself is evidence
  for a management requirement only.
* **Strength.** A skills list confirms a bare skill or a basic level, never experience, a
  professional level, advanced/expert or years. An unsupported expertise claim confirms only
  a bare skill. Long employment is not expertise; intermediate may be shown by described practice,
  advanced and expert need a stated level.
* **Learning never completes anything.** A course or current study is `partial` at most where
  experience is asked; practice elsewhere in the CV still confirms (strong evidence is not
  discarded by weak evidence).
* **Denial.** Direct, indirect ("stops short of", "new territory", "would have to ask"),
  contrast ("rather than", "however, is not something I have used") and lists ("but no Docker")
  give `not_evidenced`. Past use ("previously used Java") is not denial. A comparison ("no colleague
  wrote more Python than I did") is not denial. "Not unfamiliar with" is a weak positive (`partial`).
  A denial of a level ("no professional experience") denies that level only.
* **Credentials.** No external verification, no assumed validity, no equivalence between
  diploma and degree or between fields, no prestige. In progress and expected → `partial`;
  incomplete → `not_evidenced`; planned/booked → `not_evidenced`; expired or lapsed → `partial`.

## 4. Known gaps (measured on the frozen test split)

The reader recognises phrasings, not meaning. The frozen test split used deliberately new
wording and showed that this does not generalise: "Have managed to avoid TypeScript",
"nothing at all in Python", "next on my list to learn", "Widely regarded as the office expert",
"Hardly a week passes without me opening PostgreSQL", "two of three papers passed",
"Jira: elementary level" and "Computer Science BSc (Hons) - Southmere University" were all
misread ([MATCHING_ACCURACY_EVALUATION.md](MATCHING_ACCURACY_EVALUATION.md)). Each would need
another pattern; adding them after seeing the test would be tuning on the test, so they are not
added in step 8.4.
