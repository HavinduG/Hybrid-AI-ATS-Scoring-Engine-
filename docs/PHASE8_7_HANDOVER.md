# Handover to step 8.7

Step 8.7 has **not** been started. This is what it starts from. Results:
[PHASE8_6_REPORT.md](PHASE8_6_REPORT.md).

## State

| Part | Value |
|---|---|
| Active versions (`.env`) | extraction 1.2.0, matching 1.4.0, compatibility 1.1.0, scoring 2.5.0 |
| Code defaults (historical) | extraction 1.0.0, matching 1.1.0, compatibility 1.1.0, scoring 2.2.0 |
| Rollback | extraction 1.1.0, matching 1.3.0, scoring 2.4.0; matching and scoring together |
| Freezes | `phase8.6-before-test-split`, `phase8.6-final` (`freeze.py verify NAME`) |
| Data | `evaluation/datasets/experience_v1`; its test split is now **exposed** |
| Tests | run the suite twice: without `ATS_*` variables and with those of `.env` ([how](EXPERIENCE_EVALUATION.md#the-test-suite-under-two-configurations)) |

## Step 8.7A: extraction problems left from step 8.5

Deliberately not mixed into step 8.6, which only fixed the reading of dates and of an internship's
length.

| # | Problem | Known size or example |
|---|---|---|
| 1 | **Conditions are missed.** A missed one becomes an unconditional requirement, possibly a mandatory one. First in line | 4 of 10 found on the 8.5 test split |
| 2 | Preferred headings the reader does not know | "Extras", "Could-haves", "What would impress us" → `unspecified` |
| 3 | Paragraphs without headings | partly read; the rest is reported as open |
| 4 | Lists of compound skills | "Word" and other short names inside a list |
| 5 | Logical grouping of alternatives | groups 92.7% on the 8.5 test split |
| 6 | Education wording | "Working towards a Diploma"; "Civil Engineering, Bachelor of Engineering, …" |
| 7 | Certificates and registrations | credentials in a sentence without the word certificate |
| 8 | Applicability ids are positions | a stale map can hit another conditional requirement; closing it changes the API |

Item 1 needs a safe default first: wording that looks conditional but cannot be read must leave the
requirement open, never confirm it as unconditional.

## Experience problems left open

See the table "Remaining problems" in the report. The main ones: "until 2016" outside a job entry
(C044), and `AutoCAD draughtsman`-like roles that stand in a summary and never become a record.

## Later steps

| Step | Item |
|---|---|
| 8.7 | layout and parser: joined PDF skill lines |
| 8.8 | denominator: a missed or open requirement leaves it, so the value can rise when evidence is missing |
| 9.1A–9.1E | Resume Strength ([proposal](RESUME_STRENGTH_ARCHITECTURE.md)); then human validation and calibration of all three scores |
| 8.2B | human review stays postponed; the 512 rows, workbooks and pilot packages are untouched |

## Must stay true

* Do not edit released configurations, datasets, labels, freezes or result folders.
* `run_matching_benchmark.py` without `--label` **overwrites** the historical result.
* Measure new rules on a new split. Run the older benchmarks *before* freezing.
* MiniLM stays advisory. Nothing is downloaded. Reviewers are never simulated.
