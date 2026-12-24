# Reading job descriptions (extraction configuration 1.1.0, step 8.5)

`corrections.job_statements: true` in [config/extraction/v1.1.0.yaml](../config/extraction/v1.1.0.yaml)
selects [jd_statements.py](../src/ats_engine/extraction/jd_statements.py). Without it (1.0.0) the
older reader runs unchanged. The rules are patterns, not language understanding. Measured results:
[EXTRACTION_EVALUATION_V2.md](EXTRACTION_EVALUATION_V2.md).

## Order of decisions

1. **Plain view.** Markdown, wrapped lines and "five (5) years" are normalised. The view has the
   same length as the original, so every evidence span points into the original text.
2. **Section.** Headings with or without Markdown, numbering or a colon; inline labels
   ("Nice to have: Docker"). About the company, benefits, how to apply and equal opportunity ask
   for nothing. A heading that no rule knows opens an `unclassified` section.
3. **Statement.** One bullet, numbered item or sentence. Sentences about the employer ("We use
   Kafka") or its offer are skipped, unless they say what is wanted.
4. **Condition.** Cut out first, so that its words are neither a priority nor a requirement.
5. **Requirements** in the rest: lengths, credentials, degrees, languages, skills, or free text.
6. **Priority, qualifiers, groups, completeness.**

A text without headings is read by wording alone ("You need Python"). Its status is `partial`,
never `clear`, and `completeness.limitations` says why.

## Priority: which signal wins

| Order | Signal | Example | Result |
|---|---|---|---|
| 1 | words of the statement, for the part they belong to | "SQL is required, Docker is preferred" | required / preferred |
| 1a | required and preferred words about the same item | "Docker is required and preferred" | `ambiguous` |
| 1b | removal of the obligation, with a wish | "not mandatory but beneficial" | preferred |
| 1c | removal | "not required", "You do not need to know Java" | not_required |
| 2 | the heading | "Nice to have" | preferred |
| 3 | a quantity ("minimum", "at least"), only when no heading says anything | "At least 2 years of SQL" | required |
| 4 | nothing | a "Skills" list | `unspecified`, never required |

A statement can override its heading in both directions: "Python is essential" under "Preferred
Qualifications" is required. "Minimum three years of Java" there stays preferred, because
"minimum" is a number. A word in brackets speaks for its own item, or for the whole choice:
"SQL, Docker (preferred)" and "React or Vue (preferred)".

## Conditions

A requirement gets `condition` (as written), `condition_evidence` (span) and `applicability:
"unresolved"`. Its priority is unchanged. Supported wording:

* if / unless / provided that / in case / on condition that …
* where / when / whenever / as + required, applicable, necessary, needed, appropriate, relevant
* when or while working remotely, on, with …; when the project, role, client or team …
* depending on …; only for / only when / only in …; for … only
* for candidates, staff or engineers who / working / based / assigned …
* for particular / certain / international … assignments, projects, clients, sites …

A leading condition governs the statement; a trailing one only the item it follows ("SQL, and
Docker if …"). "Decide if …" and "if you have …" are not conditions.

**Not supported** (found by the test split; the requirement is then read as unconditional):
"for front-end projects", "whenever the payroll clerk is on leave", "should you cover the Swiss
region", "Applicants who will support the Milan office must …", "On customer sites only: …",
"only needed in the outpatient clinic".

### Deciding a condition through the API

1. `POST /api/v1/jobs/extract` with the exact job description. Use the `requirement_id` of the
   requirements whose `applicability` is `unresolved`.
2. Send `applicability={"req-004": true}` to `/api/v1/scoring/job-match` or `/analyze`, with the
   same text. Left empty, conditions stay open and the affected criteria stay unscored.

Ids are deterministic: the same text gives the same ids, and the title does not change them. An
unknown id, or the id of a requirement without a condition, gives 422 with the way to look ids up.
**Limit:** ids count positions. After an edit an old id can point to *another* conditional
requirement of the new text, and that cannot be detected. Read the ids again after every change.

## Groups

| Text | Groups |
|---|---|
| React and TypeScript | all_of |
| React or Angular; React/Angular; "One of the following:" and its list | any_of, 1 |
| at least two of Python, Java and C# | any_of, 2 |
| Docker and either AWS or Azure; Java or (Python and Django) | nested |
| Bachelor's degree or equivalent professional experience | alternative_qualification |
| AWS certification or Azure certification | any_of, 1 |
| React or Vue and Node.js | `ambiguous`: no reading is preferred |

## Lengths of experience

Digits and words, months, "N+", "or more", ranges, "between", "up to", "no more than", "no less
than". A length can belong to a skill ("One year of managing AWS infrastructure"), to a role ("Five
years as a QA Engineer") or to nothing. Contract terms and company ages are not experience.

## Qualifiers

`qualifiers.depth` keeps *familiarity*, *knowledge*, *practical* and *professional* apart; `level`,
`validity` and `completion` are verbatim. They are reported. Matching 1.3.0 still decides from the
statement text, exactly as before.

## Skill names

The taxonomy is unchanged (curated 1.1.0; nothing was downloaded; no embeddings). Ordinary words
that are also names (React, Go, Swift, Rust, Excel) count where only a list item can stand.
"React to incidents" and "Swift and accurate" do not. A skill outside the taxonomy ("Shorthand")
is kept as a requirement without a skill, or reported as unresolved; it is never invented.

## Completeness

`completeness` counts the statements that can hold requirements:

| State | Meaning |
|---|---|
| extracted | every content word is in a requirement or is a known filler |
| partially_extracted | content is left over; the span shows it |
| ambiguous | conflicting priority, or "and" mixed with "or" |
| unsupported | kept as text; no rule compares it with a CV |
| not_evaluated | may hold a requirement, but nothing says so |

`complete` is `false` or `null`, never `true`: nothing known to be open is no proof. It says
nothing about readability of the file or about score coverage. If a statement was not, or only
partly, read, the score is `incomplete` and **no bounds** are given, since the missing
requirement could change them. No weight, credit or formula changes.
