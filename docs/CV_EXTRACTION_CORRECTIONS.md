# CV extraction corrections (extraction configuration 1.1.0, step 8.5)

`corrections.cv_records: true` in [config/extraction/v1.1.0.yaml](../config/extraction/v1.1.0.yaml)
selects them. The code is in [cv_corrections.py](../src/ats_engine/extraction/cv_corrections.py).
Only gaps found in step 8.4 were changed. Section rules and the exclusions of step 8.3 are the same.

## Skill levels

| Written | Skill | Level | Status |
|---|---|---|---|
| Python: Advanced · React – Intermediate · Python \| Advanced | yes | as written | listed |
| "Python", next line "Advanced" | Python | Advanced | listed |
| Advanced: Python, SQL | both | Advanced | listed |
| AWS (familiar) | AWS | familiar | uncertain |
| Azure (learning) · Learning: Go, Rust | yes | as written | learning_only |
| Excel: none | Excel | – | negated_only |
| Python - advanced data pipelines · Docker: used daily | yes | none | listed |
| Databases: MySQL, PostgreSQL | MySQL, PostgreSQL | none | listed |

The wording is kept verbatim in `proficiency_text`, with `proficiency_span`. It is never turned
into a number, and a listed skill stays *listed*: it is no evidence of use at work. A length such
as "Python (5 years)" is read as before and has no span of its own.

## Education

| Written | 1.0.0 | 1.1.0 |
|---|---|---|
| Computer Science BSc (Hons) - Southmere University | no field | Computer Science |
| Bachelor of Science in Information Technology | field "Science" | Information Technology |
| Civil Engineering, HND, City College | – | higher diploma, Civil Engineering, City College |

"Left after second year", "dropped out" and "did not finish" make a degree `incomplete`, even with
two years beside it.

Still wrong on the test split: "Working towards a Diploma in Office Administration" (status
unknown instead of ongoing) and "Civil Engineering, Bachelor of Engineering, Southmere University"
(field "Engineering", and the subject read as the institution). "GCE A/L Combined Mathematics, Physics, Chemistry" also reads "Physics" as the
institution.

## Certificates

| Written | Status | exam_result |
|---|---|---|
| Two of three certification papers passed · ACCA (part-qualified) | in_progress | partial |
| Passed the PMP exam · CIMA: all four papers passed | unknown | passed |
| Failed the CPA exam | unknown | failed |
| Studying for the CISSP | in_progress | – |
| valid until March 2024 · no longer valid | expired | – |
| … training course completed | training_course | – |
| "I am a Certified Public Accountant" · "Completed the … certificate in 2021" | completed | – |

Passing an exam is not the certificate, so matching 1.3.0 now answers `ambiguous` where it answered
`confirmed` ("Passed the AWS Certified Developer exam, 2024"). Denials, audits, licence renewals for
clients and "prepared clients for ISO 9001" are no certificates.

Not found on the test split: "Salesforce Certified Administrator" in a sentence, "NMC registration"
and an expired "Basic Life Support" certificate. Missing a certificate lowers the result; none was
invented.
