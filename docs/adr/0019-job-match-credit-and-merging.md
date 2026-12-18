# ADR-0019: Job match credit is binary, and one wish counts once

**Status:** accepted (Phase 7.3).

## Context

The matching engine gives eight statuses. The extraction returns several requirements for one wish: "3 years of Python" becomes years and
a skill. Precision of confirmations on harder cases is 73 to 80 %. Nothing has been calibrated.

## Decision

1. **Credit is 1, 0 or open.** A minimum that is not reached gives 0, like any other unmet requirement. The months are reported.
   `proportional` exists for comparison. This was fixed before the first diagnostic run, because it is the more careful choice: a
   proportional score can be 98.8 with an unmet mandatory minimum.
2. **The score may only be more careful than matching.** A confirmation stays open if the statement asks for something the report does
   not show: a level, current validity, a length of time, use in a job. The status of the matching engine is never changed.
3. **What the report does not show is part of the identity.** So "Advanced Python" cannot vanish in "Python".
4. **Merging happens in three steps:** what one statement yielded twice, then equal statements, then implied ones. The first step must
   come first. Otherwise the skill inside "4 years of Python preferred" turns a separate "Python is required" into a conflict.
5. **A stronger requirement absorbs a weaker one only if it is at least as important.** A mandatory requirement cannot disappear in a wish.
6. **Two priorities for one requirement give "ambiguous".** Never "required".
7. **Skill with a duration counts in experience. A group counts in the category that the job names first.** Neither depends on the CV.
8. **Visible conditions are found with patterns in the policy** and leave the requirement open.
9. `contradiction` gives 0. The matching engine uses it only for a statement and a denial in the same scope. Conflicts it cannot
   resolve are `ambiguous` and stay open.

## Rejected

* **0.5 for partial matches.** An invented number; learning is no half competence.
* **Changing matching or extraction.** Out of scope, and it would break the comparison with earlier results.
* **A cap or a rejection for unmet mandatory requirements.** It would be a decision about a person.
* **Choosing the category of "degree or experience" by what the candidate has.** The denominator would depend on the CV.
* **Treating open requirements as 0.** On the known pairs it lowers the mean by 10 points and hides why.

## Consequences

Months just below a minimum earn nothing. Two statements about Python, one of them with years, depend on the years alone. Many
real statements stay open, so coverage is often low. False confirmations still earn full credit.
