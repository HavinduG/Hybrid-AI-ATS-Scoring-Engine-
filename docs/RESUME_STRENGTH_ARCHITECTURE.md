# Resume Strength engine: architecture proposal

**Proposal only. Nothing here is implemented, measured or calibrated.** Planned as Phase 9.1.

## Three separate scores

| Score | Question | State |
|---|---|---|
| ATS Compatibility | Can software read this file correctly? | exists |
| Job Match | How much of this job's stated needs does the CV give evidence for? | exists |
| Resume Strength | How clearly does the CV present the person's own work? | proposed |

They are never merged into one number, and none of them ranks or rejects people.

## What was looked at

Three public pages of Resume Worded were read on 24 December 2026, only for the kind of function
offered: [score](https://resumeworded.com/score),
[targeted resume](https://resumeworded.com/targeted-resume) and
[score help](https://help.resumeworded.com/article/33-how-is-my-score-calculated) (dated 2020, no
weights published). In general terms they describe a review of the CV without a job description
(impact, wording, structure, readability), a comparison with one job description, and a weighted
total. This project uses none of their wording, checks, bands, thresholds, interface or methods. The
categories, weights and rules below are this project's own.

## Categories and provisional weights

The weights are design assumptions. They are not taken from any product or study, and need
calibration (9.1D, 9.1E) before anyone relies on them.

| Category | Weight | Looks at | Reuses |
|---|---|---|---|
| Achievements and impact | 30% | own contributions, results, qualitative achievements, figures where they exist | ownership and interpretation (8.4) |
| ATS compatibility | 25% | the existing compatibility result, not recalculated | scoring engine |
| Language and clarity | 20% | action-oriented descriptions, vague or repeated wording, grammar, spelling, length | parser text; local rules |
| Content completeness | 15% | sections and dates that suit the career stage | extraction |
| Professional evidence | 10% | whether listed skills appear in described work | eligibility (8.3), experience (8.6) |

## Flow

```
parsed CV ─► extraction ─► eligibility + interpretation ─► statement analysis ─► category results
                                                                                      │
compatibility result ─────────────────────────────────────────────────────► Resume Strength
                                                                                      │
                                                                           findings and suggestions
```

One parse and one extraction serve all three scores. The engine takes no job description. Every
finding names the text it is about, the rule, and why it matters.

## Rules it must follow

1. **No invented content.** A suggestion may ask "Do you know how many users this served?" It never
   supplies a figure, an achievement or a qualification.
2. **Figures are optional.** "Introduced the first automated tests in the team" is a full achievement.
   A missing number is never a fault by itself.
3. **No penalty for having no employment.** For graduates and career changers, projects, study,
   volunteering and internships fill the same categories. A category that cannot apply is left out
   and the rest is rescaled, with the reason shown.
4. **Length depends on career stage**, and is advice, not a hard limit.
5. **No judgement** of name, age, gender, nationality, gaps, employer or university.
6. **Unsure means open.** Grammar and vagueness checks that are not certain are shown as hints and do
   not lower the score. Below a coverage threshold no score is given.
7. **Protected against manipulation.** Hidden, copied and repeated text earns nothing.
8. Local, free, CPU only, deterministic, versioned policy files. No text generation.

## Open questions

- Grammar and spelling: an offline checker is a new dependency (licence, size, languages). Not chosen.
- Career stage: derived only from documented dates (8.6) and shown to the user, who can correct it.
- Compatibility counts inside Resume Strength and has its own score. Both must say so, so that nobody
  adds them up.

## Phases

| Step | Content | Done when |
|---|---|---|
| 9.1A | Definitions, rubric, category policy, labelled examples | rubric reviewed; no code |
| 9.1B | Statement analysis: contribution, result, vague and repeated wording | frozen synthetic test, evidence for each finding |
| 9.1C | Language, clarity, completeness by career stage | fairness pairs show no penalty for graduates |
| 9.1D | Scoring policy, explanations, suggestions, API | versioned policy, no invented content in any suggestion |
| 9.1E | Evaluation, fairness and robustness of all three scores; preparation for calibration | results published, misses included |

Human validation and calibration of all three engines follow 9.1E.
