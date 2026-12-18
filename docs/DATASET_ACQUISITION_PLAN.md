# Dataset acquisition plan (Step 8.1, proposal)

The data that Step 8.2 needs for an independent evaluation, and how to get it lawfully. **Nothing has been collected,
downloaded or licensed.** No dataset licence may be accepted and no download made without the project owner's explicit
approval of that specific source.

## 1. Sources, in order of preference

| Source | What | Conditions |
|---|---|---|
| Volunteers' own CVs | real CVs given for this purpose | written consent naming the purpose, storage and deletion date; withdrawal possible; anonymised before anyone but the collector sees them |
| CVs written to order by people outside the project | realistic CVs from a brief (field, seniority, format), invented persons | writers see the brief only, never the engine, its rules or existing cases; paid or volunteer, with a written statement that the CV is invented |
| Public job advertisements | real job descriptions | copied by hand from public postings; company names and contact details removed; no scraping of sites whose terms forbid it |
| Job descriptions written to order | as above | same separation as for CVs |
| Public CV datasets | only after the owner reviews the licence, the consent basis and the source | not downloaded in Step 8.1 |

Never: scraping CVs from job boards or social networks, buying CV databases, CVs of identifiable people without consent,
using a paid AI service to generate or label data.

## 2. Anonymisation and minimisation

Before a CV enters the project:

* names, e-mail, phone, address, photos, dates of birth, ID numbers and social links are removed or replaced with neutral
  stand-ins;
* employer and school names stay only if needed for the case;
* the original stays with the collector, outside the repository.

Keep only what the evaluation needs. The anonymised file is rendered again (PDF and DOCX) so that metadata does not carry
the original author. Fairness variants are made from anonymised CVs by changing one detail at a time; they are marked
synthetic.

## 3. Coverage

Ten fields, each with roughly equal shares:

| Field | Example roles |
|---|---|
| Software engineering | backend, frontend, full-stack, mobile |
| DevOps and cloud | DevOps, SRE, cloud engineer |
| Data science and analytics | data analyst, data scientist, BI developer |
| Quality assurance | manual tester, automation engineer |
| Finance and accounting | accountant, payroll officer, auditor |
| Administration | administrative assistant, office manager |
| Sales and marketing | sales executive, account manager, marketing coordinator |
| Customer service | contact-centre agent, customer success |
| Civil and mechanical engineering | civil, structural, mechanical engineer |
| Healthcare | nurse, healthcare assistant, pharmacy technician |

Within each field:

* **Seniority**: fresh graduates, junior, mid-level and senior, about a quarter each; plus career changers (at least 10 % of
  all CVs).
* **Match level**: each job is paired with CVs that a field expert expects to be strong, moderate and weak matches (about a
  third each). Some pairs should have ambiguous evidence: no dates, team work, learning, conditions.
* **Formats**: PDF from at least three programs (Word, Google Docs, LaTeX or a CV builder) and DOCX. One and two columns,
  tables, text boxes, headers and footers. Scans only once OCR is in scope.
* **Writing**: native and non-native English, short and long CVs, short and long job descriptions.

Size: about 300 CVs, 100 job descriptions and 400 pairs, split 100 / 100 / 200 (development / validation / held-out test) by
candidate, CV family, job family and template ([INDEPENDENT_EVALUATION_PROTOCOL.md](INDEPENDENT_EVALUATION_PROTOCOL.md) §2–3).
Also about 200 purpose-written denial statements and about 150 fairness variant pairs.

## 4. Records kept for every item

Source type, consent reference (not the consent form), anonymisation date and person, field, seniority, format and producing
program, template id, family ids (candidate, CV, job), split, sha256. Kept in a manifest; no personal data in the manifest.

## 5. Owner decisions needed

1. Which sources are allowed (volunteers, written to order, public postings).
2. Who collects and anonymises, and where the originals are stored.
3. Consent text and retention period.
4. Budget, if writers or reviewers are paid.
5. Approval of any third-party dataset licence, case by case.
