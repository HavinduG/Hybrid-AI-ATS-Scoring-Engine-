# Experience evaluation (step 8.6)

What was measured, on which data, and what it does not show. Data:
[experience_v1](../evaluation/datasets/experience_v1/README.md). Results:
`evaluation/benchmarks/experience_v1/`.

**All labels were written by the AI assistant that also wrote the engine. Nobody reviewed them. The
figures are agreement with written conventions on synthetic texts, not human or commercial accuracy.**

## Procedure

1. `test.yaml` was written before the engine was first run on it.
2. The engine was tuned on `dev`; errors on `val` were read as well.
3. The older benchmarks were run, then the state was frozen (`phase8.6-before-test-split`, verified).
4. The test split was run once in four setups. Those results are kept unchanged (folders `step86`,
   `A_…`, `B_…`, `C_…`).
5. The errors were read. From that moment the split is **exposed**. Six faults were fixed and all
   splits rerun (folders `final_…`). Those later figures are regression results, not a new test.

Expected months are counted by the tool as sets of calendar months, not with the engine's code.

## Frozen test: 30 date texts, 30 CVs, 99 requirements

| Measure | Target | Step 8.5 versions | **Frozen test** | 95% interval | Met |
|---|---|---|---|---|---|
| Date texts read exactly | 98 | 66.7 | **96.7** (29/30) | 83.3–99.4 | **no** |
| Interval calculation (all durations) | 99 | 40.4 | **93.9** (93/99) | 87.4–97.2 | **no** |
| Overlaps on the reference cases | 100 | – | **100** (5/5, unit tests) | – | yes |
| Duration of an exact role | 98 | 42.1 | **92.1** (35/38) | 79.2–97.3 | **no** |
| Duration of a skill | 95 | 42.9 | **94.3** (33/35) | 81.4–98.4 | **no** |
| Type of experience of a record | 95 | 95.6 | **97.8** (44/45) | 88.4–99.6 | yes |
| Minimum and maximum read | 98 | 99.0 | **100** (99/99) | 96.3–100 | yes |
| Confirmations without a sufficient duration | 0 | 2 | **0** | – | yes |
| Evidence spans that match the CV | 100 | 100 | **100** (278/278) | – | yes |
| Periods with evidence | 100 | – | **100** (96/96) | – | yes |

| Decision `confirmed` | Precision | Recall | F1 | False confirmations | False downgrades | Open |
|---|---|---|---|---|---|---|
| Step 8.5 versions | 90.0 | 36.0 | 51.4 | 2 | 32 | 36 |
| **Frozen test** | **100** | **94.0** | **96.9** | **0** | **3** | 13 |
| After the fixes (exposed) | 100 | 98.0 | 99.0 | 0 | 1 | 13 |

By requirement (confirmed correctly / confirmed / expected), frozen test: role 20/20/21, skill 10/10/12,
domain 5/5/5, type 5/5/5, general 7/7/7. The samples are small; the intervals show how little one
case more or less means.

## Extraction errors against calculation errors

Mean absolute error in months, over the 66 requirements whose expected length is exact.

| Setup | Durations right | MAE | Too long | Too short | Confirmed P / R | With a score | Mean coverage |
|---|---|---|---|---|---|---|---|
| A: extraction 1.1.0, matching 1.3.0 | 40.4 | 28.7 | 0 | 45 | 90.0 / 36.0 | 10 of 30 | 0.32 |
| B: extraction 1.1.0, matching 1.4.0 | 83.8 | 6.7 | 1 | 14 | 100 / 82.0 | 19 | 0.53 |
| **New: extraction 1.2.0, matching 1.4.0** | **93.9** | **3.1** | 1 | 4 | 100 / 94.0 | 20 | 0.58 |
| C: matching 1.4.0 on reference records | 93.9 | 3.1 | 1 | 4 | 100 / 94.0 | 19 | 0.56 |

A to B is the effect of the calculation, B to New that of reading dates and types. **C could not repair
the one lost job**: the labels give the type and period of a record but not its title, so C is a
reference for periods and limits only, not for titles.

## The errors of the frozen test

| Case | What happened | Kind | Now |
|---|---|---|---|
| "1st June 2023 to date" | read as one date | extraction | fixed |
| T14 volunteering | paid teaching jobs counted as volunteering (141 months for 36). It would have been an unsupported confirmation for a person without any volunteering | calculation | fixed |
| T18 three jobs without duties | the second job was lost and the next title got its dates. An old extraction fault | extraction | fixed |
| T26 "Python Developer" | the title rule did not apply to a one-line header | calculation | fixed |
| T15 "Docker (since May 2021), Java (2016 - 2019)" | a month name in a skills line leaves the following skills unclassified | extraction | **open** |
| T16 "Received weekly reports from Tableau" | `partial` for `insufficient_information`; no credit either way | interpretation | **open** |
| T24 a very short DOCX | treated as possibly not fully read, so a certain shortfall is reported as open | safeguard | kept on purpose |

A related fault of the same rule as T14 ("including freelance work" counted only freelance work) was
fixed at the same time.

## Older benchmarks with the new versions

| Set | Result against step 8.5 |
|---|---|
| confirmation_challenge_v1, reliability_v1 | every decision the same |
| interpretation_v1, manipulation_v1 | every decision the same; manipulated text earns nothing |
| extraction_v2 | the same |
| Scoring verification (step 7.5 cases) | FC-08 is fixed: the inflated value falls from 100 to 57.1 |
| matching_v1 | **lower agreement**, see below |

On `matching_v1` (texts), recall of `confirmed` falls from 92.9 to 89.9 (dev), 96.5 to 92.0 (val) and
97.4 to 96.4 (exposed test). There is no new false confirmation. Both causes are deliberate:

- **Contradicting CVs.** The generated CVs state "5 years of SolidWorks" beside dated jobs of 8
  months. The old labels trust the statement. The policy of this step reports `ambiguous`.
- **Neighbouring fields.** "9 years in DevOps" for a Cloud Engineer, "web development" for a Software
  Developer. The old labels accept the whole occupation family. A related title is no longer treated
  as the same, so these stay open (`partial`).

## The test suite under two configurations

A test that describes one version selects it (`tests/versions.py`). All others follow the environment,
so the suite runs twice.

```powershell
# historical: the code defaults
.\.venv\Scripts\python.exe -m pytest -q
```

```powershell
# active: the versions of .env, only for this window
Get-Content .env | Where-Object { $_ -match '^ATS_\w+=' } | ForEach-Object { $k, $v = $_ -split '=', 2; Set-Item "env:$k" $v }; .\.venv\Scripts\python.exe -m pytest -q
```

## Commands

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.run_experience_evaluation val my-label --extraction 1.2.0 --matching 1.4.0 --errors
```

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.run_experience_checks fairness my-label
```

## Limits

- 30 test CVs, one author, English only, invented people. Real CVs are messier.
- The author knew the policy while writing the test cases, so wording the author did not think of is
  missing.
- PDF and DOCX files are simple one-column files; layout errors belong to step 8.7.
