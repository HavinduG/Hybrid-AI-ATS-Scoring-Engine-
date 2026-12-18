# Scoring mathematics

The arithmetic that both scores share. Code: [scoring/aggregation.py](../src/ats_engine/scoring/aggregation.py).
Nothing here says which credit a finding or a match gets. For compatibility see
[ATS_COMPATIBILITY_SCORING.md](ATS_COMPATIBILITY_SCORING.md), for the job match [JOB_MATCH_SCORING.md](JOB_MATCH_SCORING.md).

## Terms

| Symbol | Meaning |
|---|---|
| criterion *i* | one thing that counts once, in exactly one category |
| *u*ᵢ ≥ 0 | weight of the criterion relative to the others in its category (default 1) |
| *W*ₖ | configured weight of category *k*; all of them sum to 1 (tolerance 10⁻⁶) |
| *c*ᵢ ∈ [0, 1] | credit; exists only for an evaluated criterion |

A criterion is **applicable** if its state is `evaluated`, `unknown`, `not_evaluated` or `unsupported`. `not_applicable` and
`disabled` criteria are not applicable.

## Formulas

Weight of a criterion in the whole score (*A*ₖ: applicable criteria of category *k*):

    wᵢ = Wₖ × uᵢ / Σ(u of Aₖ)          wᵢ = 0 if it does not apply

Sums over the evaluated criteria *E* and all applicable criteria *A*:

    score    = 100 × Σ_E(wᵢ × cᵢ) / Σ_E(wᵢ)
    coverage = Σ_E(wᵢ) / Σ_A(wᵢ)
    lower    = 100 × [Σ_E(wᵢ × cᵢ) + Σ_open(wᵢ × min creditᵢ)] / Σ_A(wᵢ)
    upper    = 100 × [Σ_E(wᵢ × cᵢ) + Σ_open(wᵢ × max creditᵢ)] / Σ_A(wᵢ)
    points of a criterion = 100 × wᵢ × cᵢ / Σ_E(wᵢ)          they sum to the score

The possible credits are 0 and 1 unless a criterion states a smaller range.

## Example

Weight 0.7 passed, 0.1 failed, 0.2 unknown:

    score    = 100 × 0.7 / 0.8 = 87.5
    coverage = 0.8 / 1.0 = 80%
    bounds   = 70 to 90
    status   = incomplete

## Zero denominators

| Situation | Status | Value |
|---|---|---|
| No criterion applies | `not_applicable` | none |
| Something applies, but nothing has weight | `unavailable` | none |
| Nothing was evaluated, or coverage is below the minimum | `insufficient_information` | none |

There is no case in which an empty calculation gives 100 or 0. A caller can also withhold the value because a prerequisite is
missing. Then there are no bounds either, and no criterion gets points.

## What changes the denominator

* **Open criteria stay in the coverage.** The score itself is the average of what was evaluated. An open criterion therefore
  neither raises it like a success nor lowers it like a failure. The bounds show what its decision could change.
* **A criterion that does not apply leaves everything.** Its weight goes to the other criteria of its category. If the
  whole category is empty, its weight goes to the other categories in proportion to their weights.
* A consequence: if a *failed* criterion becomes not applicable, the score rises, and if a *passed* one does, it falls. So
  "does not apply" needs a reason of its own. It must never be used for "could not be checked".
* Many criteria in one category share its weight. They do not make the category heavier. Adding a passed or failed criterion
  does make the others in the same category lighter.
* An open criterion without weight (an optional requirement) does not change coverage or bounds, but the status is still
  `incomplete`.

## What the bounds are not

They are no confidence interval, no probability and no calibrated prediction. They answer one question: what would the score
be if the *known* open criteria were decided in the worst or the best way? They do not see errors of parsing, extraction or
matching. If requirements of a category may be missing altogether, or something open has no criterion (`gaps`, such as an unread
page), no bounds are given, because they would look too certain.
If a criterion has its own credit range, the score can lie outside the bounds: it is an average without the open criterion.

## Credit between two states

If a *failed* criterion becomes open, the score **rises**: the failure leaves the average. The coverage falls, the status becomes
`incomplete`, and the lower bound is the old score. This is the price of not counting the unknown as zero. The same category rules
hold for each component: it has its own coverage and bounds.

## Precision

* Sums use `math.fsum`, so the order of the criteria has no influence.
* Nothing is rounded before the end. `rounded_value` (one decimal, half up) is for display only.
* Invalid input is an error: negative, infinite or undefined weights, credits outside [0, 1], unknown categories, two criteria
  with one id or one `identity`, more than 10,000 criteria. Nothing is clamped.

## Tested properties

[tests/unit/test_scoring_math.py](../tests/unit/test_scoring_math.py), each with 200 seeded random sets of criteria: results stay
in [0, 100] and the parts add up; lower ≤ upper; order has no influence; more credit never lowers the score; an open criterion
lies between failed and passed, and the bounds meet both; what does not apply changes nothing. `hypothesis` is not a dependency of
this project, so failing cases are not shrunk automatically.
