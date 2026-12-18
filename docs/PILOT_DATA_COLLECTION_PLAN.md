# First independent data collection (proposal, Step 8.2A)

A small, practical first collection of real or independently written CV and job description pairs for five technical
roles. It narrows [DATASET_ACQUISITION_PLAN.md](DATASET_ACQUISITION_PLAN.md) to a first round.

**Nothing has been collected or downloaded.** Every source needs the project owner's approval.

## 1. Scope

| Role | Job descriptions | CVs |
|---|---|---|
| Software Engineer | 3 | 10 |
| Full-Stack Developer | 3 | 10 |
| DevOps Engineer | 3 | 10 |
| QA Engineer | 3 | 10 |
| Data Analyst | 3 | 10 |
| **Total** | **15** | **50** |

**Job descriptions.** For each role, one junior, one mid-level and one senior advert. Take them by hand from public job
adverts and remove the company name, contact details and links. Or ask someone outside the project to write them.

**CVs.** For each role:
* 2 graduates or juniors;
* 3 mid-level;
* 3 senior;
* 2 career changers (for example, a support agent moving to QA, or an accountant moving to data analysis).

**Pairs.** Each CV is paired with two adverts of its role, giving **100 pairs**. A person with field knowledge (not the
engine) predicts before labelling whether each pair is a strong, moderate or weak match. The target is about a third each;
regroup the pairs until the shares are close.

**Formats.** At least:
* 20 PDFs from Word;
* 10 PDFs from Google Docs or LibreOffice;
* 10 DOCX;
* 10 PDFs from a CV builder or a LaTeX template.

At least 10 of these 50 should have two columns.

**Split** (by person, CV family and advert, never by pair):
* development: 10 CVs and 3 adverts;
* validation: 10 CVs and 3 adverts;
* held-out test: 30 CVs and 9 adverts.

The held-out files are frozen (freeze record with sha256) before anyone looks at engine output for them.

This size is a first round: about 60 held-out pairs. The precision targets of
[INDEPENDENT_EVALUATION_PROTOCOL.md](INDEPENDENT_EVALUATION_PROTOCOL.md) need the larger set described there.

## 2. Sources, in order of preference

1. Volunteers' own CVs, with the consent form below: colleagues, students, community groups.
2. CVs written to a brief (role, level, format) by people who have never seen the engine or its cases. The persons in them
   are invented. Each writer gets 3–5 different briefs and does not reuse one template for all of them.
3. Public job adverts, copied by hand.

**Never:**
* scraping job boards or social networks;
* buying CV databases;
* CVs of people who have not agreed;
* using AI tools to write or label the data;
* downloading a dataset or accepting its licence without the owner's approval.

## 3. Consent template

> **Use of my CV for testing a CV-analysis program**
>
> I agree that my CV, after the removal of my personal details, may be used to test a CV-analysis program developed by
> [project owner]. It will be stored at [location], seen only by [names or roles], and not published, sold or used to train
> AI models. It will not be used to make any decision about me. I can withdraw at any time by writing to [contact]. My CV
> will then be deleted within 14 days. All copies will be deleted on [date, at most 2 years ahead].
>
> I confirm that the CV is mine and that any people named in it (referees) have been removed.
>
> Name: ____________ Date: ____________ Signature: ____________
>
> Reference number (filled in by the collector): ____________

Keep signed forms apart from the CVs. Link the two only through the reference number.

## 4. Anonymisation checklist

The collector does this for each CV before it enters the project folder, and ticks every line:

- [ ] Name replaced by a neutral stand-in ("Candidate 017").
- [ ] E-mail, phone, street address, postcode, social and portfolio links removed, or replaced by obvious stand-ins
      (`candidate017@example.com`).
- [ ] Photo, date of birth, age, gender, nationality, marital status, religion and ID numbers removed.
- [ ] Referees' names and contact details removed.
- [ ] Employer and school names kept only where the case needs them. Otherwise replaced by a neutral description ("a
      regional bank").
- [ ] Dates, job titles, skills, durations and wording left unchanged. These are what is being tested.
- [ ] The file re-saved from the edited text so that it holds no old metadata. Check File → Properties: the author field is
      empty or "Candidate 017".
- [ ] Original file kept only by the collector, outside the project folder, and deleted on the date in the consent form.
- [ ] Entry in the collection manifest:
      * reference number, role, level, format and producing program;
      * source type: volunteer, written to brief or public advert;
      * template and family ids;
      * split, sha256;
      * no personal data.
- [ ] A second person checks 1 in 5 anonymised files against this list.

## 5. After collection

Label with the pilot-tested rubric (two reviewers and an adjudicator, as in [PILOT_PROTOCOL.md](PILOT_PROTOCOL.md)). Then
run the engine on the development and validation pairs first. The held-out pairs are run once, after the rules are frozen.
