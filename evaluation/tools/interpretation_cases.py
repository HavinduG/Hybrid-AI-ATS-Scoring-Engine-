"""Synthetic, author-labelled cases for Step 8.4 (evidence interpretation).

Each case is a whole CV (summary, experience, skills, education, certifications) and a job with
one *target* requirement and two filler requirements the CV clearly meets. The gold status of the
target follows docs/HUMAN_ANNOTATION_RUBRIC.md; where the rubric is silent the documented policy
of docs/EVIDENCE_INTERPRETATION.md is used and the case says so (``policy=True``).

The three splits use different sentence constructions, not the development phrases with other
skill names. Nothing here was reviewed by a person; the labels are the author's.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

SPLITS: Final = ("dev", "validation", "test")
C, P, R, NE, II, CO = (
    "confirmed",
    "partial",
    "related",
    "not_evidenced",
    "insufficient_information",
    "contradiction",
)

# occupation: (job title, four skills, degree field, certification, responsibility requirement).
# The four skills of an occupation are not related in the taxonomy, so a filler never makes the
# target `related`.
OCCUPATIONS: Final = {
    "software": (
        "Software Developer",
        ["Python", "TypeScript", "PostgreSQL", "Jira"],
        "Computer Science",
        "AWS Certified Developer",
        None,
    ),
    "devops": (
        "DevOps Engineer",
        ["Docker", "Terraform", "Jenkins", "Linux"],
        "Computer Science",
        "Certified Kubernetes Administrator",
        None,
    ),
    "qa": (
        "QA Analyst",
        ["Selenium", "Jira", "Git", "Linux"],
        "Software Engineering",
        "ISTQB Foundation Level",
        None,
    ),
    "finance": (
        "Finance Officer",
        ["Excel", "Xero", "QuickBooks", "SAP"],
        "Accounting",
        "ACCA",
        "payroll",
    ),
    "admin": (
        "Office Administrator",
        ["Microsoft Word", "Salesforce", "Zendesk", "Excel"],
        "Business Administration",
        "PRINCE2 Foundation",
        "payroll",
    ),
    "sales": (
        "Sales Executive",
        ["Salesforce", "HubSpot", "Google Analytics", "Excel"],
        "Marketing",
        "Certified Sales Professional",
        None,
    ),
    "engineering": (
        "Design Engineer",
        ["AutoCAD", "MATLAB", "SolidWorks", "Excel"],
        "Mechanical Engineering",
        "Chartered Engineer",
        None,
    ),
    "data": (
        "Data Analyst",
        ["Tableau", "SQL", "Pandas", "Git"],
        "Mathematics",
        "Microsoft Certified Power BI Data Analyst",
        None,
    ),
}
PROFILES: Final = ("graduate", "experienced", "career_changer")
REQ: Final = {
    "K": "Knowledge of {s}",
    "E": "Experience with {s}",
    "P": "Professional experience with {s}",
    "A": "Advanced {s} skills",
    "I": "Intermediate {s} skills",
    "X": "Expert-level {s}",
    "F": "Familiarity with {s}",
    "B": "Basic knowledge of {s}",
}


@dataclass(frozen=True)
class Family:
    """``where``: bullet, summary, skills, project or two (one bullet and one summary sentence)."""

    name: str
    dimension: str
    where: str
    gold: dict[str, str]
    text: dict[str, list[str]]  # split -> sentence templates ({s} skill, {a} {b} other skills)
    policy: bool = False


def fam(
    name: str,
    dim: str,
    where: str,
    gold: dict[str, str],
    dev: list[str],
    val: list[str],
    test: list[str],
    *,
    policy: bool = False,
) -> Family:
    return Family(name, dim, where, gold, {"dev": dev, "validation": val, "test": test}, policy)


SKILL_FAMILIES: Final = [
    # ---------------------------------------------------------------- ownership
    fam(
        "own_bullet",
        "ownership",
        "bullet",
        {"K": C, "E": C, "I": C},
        ["Developed internal tools using {s}.", "Maintained the {s} reporting suite for finance."],
        [
            "Built and supported customer-facing services in {s}.",
            "Configured {s} for a new regional office.",
        ],
        [
            "Rolled out a {s}-based workflow that cut manual effort by a third.",
            "Day to day, I run the {s} side of our quarterly releases.",
        ],
    ),
    fam(
        "own_summary",
        "ownership",
        "summary",
        {"E": C, "K": C},
        ["I use {s} every day to automate routine work."],
        ["I write {s} scripts for most of my weekly tasks."],
        [
            "Most of my week goes on configuring {s} for internal customers.",
            "Over the last two years I have shipped several {s} projects on my own.",
        ],
    ),
    fam(
        "team_unclear",
        "ownership",
        "bullet",
        {"E": II},
        ["Our team uses {s} for all reporting."],
        ["The department relied on {s} for its month-end work."],
        ["{s} was the standard tool across the wider engineering group."],
    ),
    fam(
        "team_own_part",
        "ownership",
        "bullet",
        {"E": C},
        ["I implemented {s} components within our team."],
        ["Within a team of five, I personally configured {s} for the new service."],
        ["As part of the squad, I owned the {s} setup end to end."],
    ),
    fam(
        "others_work",
        "ownership",
        "bullet",
        {"E": II},
        ["The infrastructure team operates {s}."],
        ["Our vendor maintained the {s} platform on our behalf."],
        ["Head office looked after {s}; my role covered other systems."],
    ),
    fam(
        "passive_received",
        "passive",
        "bullet",
        {"E": II, "K": II},
        ["Received {s} dashboards from colleagues."],
        ["Was sent weekly {s} reports by the regional office."],
        ["Got monthly {s} summaries forwarded by my line manager."],
    ),
    fam(
        "passive_event",
        "passive",
        "bullet",
        {"E": II},
        ["Attended a demonstration of {s}."],
        ["Watched a vendor webinar about {s}."],
        ["Sat in on a {s} product briefing."],
    ),
    fam(
        "passive_output",
        "passive",
        "bullet",
        {"E": II},
        ["Reviewed reports generated by {s}."],
        ["Checked figures produced in {s} by the analytics team."],
        ["Read the forecasts that the planning team built with {s}."],
    ),
    fam(
        "environment",
        "passive",
        "bullet",
        {"E": II},
        ["Worked in a {s} environment."],
        ["Employed within a {s}-based organisation."],
        ["Joined a company whose whole estate runs on {s}."],
    ),
    fam(
        "managed_others",
        "ownership",
        "bullet",
        {"E": II},
        ["Managed a team that developed {s} solutions."],
        ["Supervised three analysts who maintained the {s} estate."],
        ["Line-managed staff responsible for {s} administration."],
    ),
    fam(
        "assisted",
        "ownership",
        "bullet",
        {"E": P},
        ["Assisted with {s} configuration tasks."],
        ["Helped senior colleagues with {s} upgrades."],
        ["Contributed to the {s} migration led by the platform lead."],
        policy=True,
    ),
    # ---------------------------------------------------------------- denial
    fam(
        "direct_denial",
        "denial",
        "summary",
        {"K": NE, "E": NE},
        ["I have never used {s}."],
        ["Have not had the chance to work with {s}."],
        ["{s} is a tool I have not yet worked with."],
    ),
    fam(
        "indirect_denial",
        "denial",
        "summary",
        {"K": NE},
        ["My experience stops short of {s}.", "{s} is new territory for me."],
        ["{s} remains outside my experience so far.", "Most of my work used {a} rather than {s}."],
        [
            "Have managed to avoid {s} so far in my career.",
            "For anything in {s} I would have to ask a colleague.",
        ],
    ),
    fam(
        "contrast_denial",
        "denial",
        "summary",
        {"K": NE},
        ["{a} and {b}, but no {s}."],
        ["Strong in {a}; {s}, however, is not something I have used."],
        ["Plenty of {a} work, nothing at all in {s}."],
    ),
    fam(
        "scoped_denial",
        "denial",
        "summary",
        {"K": II, "P": NE},
        ["No professional experience with {s}."],
        ["Have no commercial {s} experience."],
        ["Never used {s} in a paid role."],
        policy=True,
    ),
    fam(
        "double_negative",
        "denial",
        "summary",
        {"K": C},
        ["Never shipped a release without {s}."],
        ["Not a single deployment went out without {s} checks."],
        ["Hardly a week passes without me opening {s}."],
    ),
    fam(
        "not_only",
        "denial",
        "summary",
        {"K": C},
        ["Not only {a} but also {s}."],
        ["Not just {a}: {s} as well."],
        ["Experienced in {s}, and not merely as an occasional user."],
    ),
    fam(
        "historical",
        "denial",
        "summary",
        {"K": C},
        ["Previously used {s} but no longer use it."],
        ["Used {s} daily until 2019."],
        ["{s} was my main tool in an earlier role."],
    ),
    # ---------------------------------------------------------------- learning
    fam(
        "learning_now",
        "learning",
        "summary",
        {"E": P, "K": P},
        ["Currently learning {s}."],
        ["Teaching myself {s} in the evenings."],
        ["Spending my weekends getting comfortable with {s}."],
    ),
    fam(
        "training_done",
        "learning",
        "summary",
        {"E": P, "K": C},
        ["Completed {s} training."],
        ["Finished an online {s} course in 2024."],
        ["Holder of a {s} fundamentals course certificate."],
    ),
    fam(
        "planned",
        "learning",
        "summary",
        {"E": NE, "K": NE},
        ["Planned to learn {s}."],
        ["Hoping to pick up {s} next year."],
        ["{s} is next on my list to learn."],
        policy=True,
    ),
    # ---------------------------------------------------------------- proficiency
    fam(
        "listed",
        "proficiency",
        "skills",
        {"K": C, "E": P, "A": P, "F": C, "B": C},
        ["{s}"],
        ["{s}"],
        ["{s}"],
    ),
    fam(
        "listed_beginner",
        "proficiency",
        "skills",
        {"A": P, "B": C, "I": P},
        ["{s} (beginner)"],
        ["{s} - basic"],
        ["{s}: elementary level"],
    ),
    fam(
        "listed_advanced",
        "proficiency",
        "skills",
        {"A": C, "X": P, "I": C},
        ["{s} (advanced)"],
        ["Advanced {s}"],
        ["{s}: highly proficient"],
    ),
    fam(
        "expert_claim",
        "proficiency",
        "summary",
        {"A": C, "K": C, "E": P},
        ["Expert in {s}."],
        ["Deep expertise in {s}."],
        ["Widely regarded as the office {s} expert."],
    ),
    fam(
        "familiar",
        "proficiency",
        "summary",
        {"F": C, "A": P},
        ["Familiar with {s}."],
        ["Some familiarity with {s}."],
        ["Basic working familiarity with {s}."],
    ),
    fam(
        "practice_no_level",
        "proficiency",
        "bullet",
        {"A": P, "I": C},
        ["Developed internal tools using {s}."],
        ["Built and supported customer-facing services in {s}."],
        ["Day to day, I run the {s} side of our quarterly releases."],
        policy=True,
    ),
    # ---------------------------------------------------------------- multiple statements
    fam(
        "training_and_practice",
        "multiple",
        "two",
        {"E": C},
        ["Completed {s} training.|Developed internal tools using {s}."],
        [
            "Finished an online {s} course in 2024.|Built and supported customer-facing services in {s}."
        ],
        [
            "Holder of a {s} fundamentals course certificate.|Rolled out a {s}-based workflow that cut manual effort by a third."
        ],
    ),
    fam(
        "passive_and_practice",
        "multiple",
        "two",
        {"E": C},
        [
            "Received {s} dashboards from colleagues.|Maintained the {s} reporting suite for finance."
        ],
        [
            "Was sent weekly {s} reports by the regional office.|Configured {s} for a new regional office."
        ],
        [
            "Got monthly {s} summaries forwarded by my line manager.|Day to day, I run the {s} side of our quarterly releases."
        ],
    ),
    fam(
        "practice_and_indirect_denial",
        "multiple",
        "two",
        {"E": CO},
        ["{s} is new territory for me.|Developed internal tools using {s}."],
        ["{s} remains outside my experience so far.|Configured {s} for a new regional office."],
        [
            "Have managed to avoid {s} so far in my career.|Rolled out a {s}-based workflow that cut manual effort by a third."
        ],
    ),
    fam(
        "duplicate_practice",
        "multiple",
        "two",
        {"E": C},
        ["Developed internal tools using {s}.|Developed internal tools using {s}."],
        ["Configured {s} for a new regional office.|Configured {s} for a new regional office."],
        [
            "Day to day, I run the {s} side of our quarterly releases.|Day to day, I run the {s} side of our quarterly releases."
        ],
    ),
    fam(
        "own_project",
        "ownership",
        "project",
        {"E": C, "P": P},
        ["Built a {s} prototype for my final-year project."],
        ["Personal project: wrote a small {s} application to track expenses."],
        ["Capstone: designed and delivered a {s} solution with two classmates, leading the build."],
    ),
]

# Education: (record lines, requirement level, gold); {f} field of the occupation.
EDUCATION: Final = {
    "dev": [
        (
            "BSc {f}, University of Examplia\n2014 - 2017",
            "Bachelor's degree in {f}",
            C,
            "completed",
        ),
        (
            "BSc {f}, University of Examplia\n2024 - Present",
            "Bachelor's degree in {f}",
            P,
            "in_progress",
        ),
        (
            "BSc {f} (expected 2027), University of Examplia",
            "Bachelor's degree in {f}",
            P,
            "expected",
        ),
        (
            "BSc {f} (not completed), University of Examplia\n2015 - 2016",
            "Bachelor's degree in {f}",
            NE,
            "incomplete",
        ),
        (
            "Diploma in {f}, Examplia College\n2014 - 2016",
            "Bachelor's degree in {f}",
            P,
            "lower_level",
        ),
        (
            "BA History, University of Examplia\n2014 - 2017",
            "Bachelor's degree in {f}",
            P,
            "other_field",
        ),
        (
            "MSc {f}, University of Examplia\n2017 - 2018",
            "Bachelor's degree in {f}",
            C,
            "higher_level",
        ),
        (
            "BSc {f}, University of Examplia\n2014 - 2017",
            "Master's degree in {f}",
            P,
            "below_master",
        ),
    ],
    "validation": [
        (
            "Bachelor of Science in {f}\nUniversity of Northvale, 2013 - 2016",
            "Bachelor's degree in {f}",
            C,
            "completed",
        ),
        (
            "Bachelor of Science in {f} (ongoing)\nUniversity of Northvale, 2023 - Present",
            "Bachelor's degree in {f}",
            P,
            "in_progress",
        ),
        (
            "Bachelor of Science in {f}, graduating 2027\nUniversity of Northvale",
            "Bachelor's degree in {f}",
            P,
            "expected",
        ),
        (
            "Bachelor of Science in {f} (incomplete)\nUniversity of Northvale, 2014 - 2015",
            "Bachelor's degree in {f}",
            NE,
            "incomplete",
        ),
        (
            "Higher National Diploma in {f}\nNorthvale College, 2013 - 2015",
            "Bachelor's degree in {f}",
            P,
            "lower_level",
        ),
        (
            "Bachelor of Arts in Philosophy\nUniversity of Northvale, 2013 - 2016",
            "Bachelor's degree in {f}",
            P,
            "other_field",
        ),
        (
            "Master of Science in {f}\nUniversity of Northvale, 2016 - 2017",
            "Bachelor's degree in {f}",
            C,
            "higher_level",
        ),
        (
            "Bachelor of Science in {f}\nUniversity of Northvale, 2013 - 2016",
            "Master's degree in {f}",
            P,
            "below_master",
        ),
    ],
    "test": [
        (
            "{f} BSc (Hons) - Southmere University, 2012 - 2015",
            "Bachelor's degree in {f}",
            C,
            "completed",
        ),
        (
            "{f} BSc (Hons) - Southmere University, currently in final year",
            "Bachelor's degree in {f}",
            P,
            "in_progress",
        ),
        (
            "{f} BSc (Hons) - Southmere University, due to graduate summer 2027",
            "Bachelor's degree in {f}",
            P,
            "expected",
        ),
        (
            "{f} BSc (Hons) - Southmere University, left after second year (2013 - 2015)",
            "Bachelor's degree in {f}",
            NE,
            "incomplete",
        ),
        (
            "Diploma of Higher Education in {f} - Southmere University, 2012 - 2014",
            "Bachelor's degree in {f}",
            P,
            "lower_level",
        ),
        (
            "BA (Hons) Music - Southmere University, 2012 - 2015",
            "Bachelor's degree in {f}",
            P,
            "other_field",
        ),
        (
            "MEng {f} - Southmere University, 2011 - 2015",
            "Bachelor's degree in {f}",
            C,
            "higher_level",
        ),
        (
            "{f} BSc (Hons) - Southmere University, 2012 - 2015",
            "Master's degree in {f}",
            P,
            "below_master",
        ),
    ],
}
# Certifications: (record, requirement, gold, kind); {c} certification name.
CERTIFICATIONS: Final = {
    "dev": [
        ("{c} (2023)", "{c} certification", C, "held"),
        ("{c} (in progress)", "{c} certification", P, "in_progress"),
        ("{c} (planned 2027)", "{c} certification", NE, "planned"),
        ("{c} (expired 2021)", "Valid {c} certification", P, "expired"),
        ("{c} (2019)", "Valid {c} certification", II, "validity_unknown"),
        ("{c}, valid until 2028", "Valid {c} certification", C, "validity_stated"),
    ],
    "validation": [
        ("{c}, awarded 2022", "{c} certification", C, "held"),
        ("{c} - currently studying for the exam", "{c} certification", P, "in_progress"),
        ("{c} - exam booked for March 2027", "{c} certification", NE, "planned"),
        ("{c} (lapsed in 2020)", "Current {c} certification", P, "expired"),
        ("{c}, 2018", "Current {c} certification", II, "validity_unknown"),
        ("{c} (renewed 2025, active)", "Current {c} certification", C, "validity_stated"),
    ],
    "test": [
        ("Passed the {c} examination in 2021", "{c} certification", C, "held"),
        ("{c}: two of three papers passed", "{c} certification", P, "in_progress"),
        ("{c}: I intend to sit the exam next year", "{c} certification", NE, "planned"),
        ("{c} - no longer valid since 2022", "Valid {c} certification", P, "expired"),
        ("{c} - obtained 2017", "Valid {c} certification", II, "validity_unknown"),
        ("{c} - in date until December 2027", "Valid {c} certification", C, "validity_stated"),
    ],
}
# Responsibilities (payroll): (bullet, gold, kind)
RESPONSIBILITIES: Final = {
    "dev": [
        ("Processed monthly payroll for 200 staff.", C, "performed"),
        ("Assisted with processing monthly payroll.", P, "assisted"),
        ("Managed a team that processed payroll.", II, "managed_others"),
        ("Received payroll reports from the bureau.", II, "received_outputs"),
        ("Payroll is handled by an external bureau.", II, "organisation"),
    ],
    "validation": [
        ("Ran the weekly payroll for three sites.", C, "performed"),
        ("Helped the payroll officer prepare monthly payslips.", P, "assisted"),
        ("Supervised two clerks who ran payroll each week.", II, "managed_others"),
        ("Was copied on the payroll summaries every month.", II, "received_outputs"),
        ("The company outsources its payroll.", II, "organisation"),
    ],
    "test": [
        ("Owned payroll end to end for a 90-person charity.", C, "performed"),
        ("Supported the finance lead with payroll during busy periods.", P, "assisted"),
        ("Oversaw the bureau that runs our payroll.", II, "managed_others"),
        ("Signed off payroll figures prepared by the bureau.", II, "received_outputs"),
        ("Payroll sits with our parent company's shared service centre.", II, "organisation"),
    ],
}


@dataclass(frozen=True)
class Case:
    case_id: str
    split: str
    occupation: str
    profile: str
    family: str
    dimension: str
    requirement: str
    gold: str
    cv: str
    job: str
    fillers: list[str] = field(default_factory=list)
    policy: bool = False
    fmt: str = "docx"


_NAMES: Final = [
    "Sam Perera",
    "Alex Morgan",
    "Priya Nair",
    "Tomasz Nowak",
    "Amara Okafor",
    "Li Wei",
    "Maria Gonzalez",
    "Jamie Fraser",
]
_SUMMARY: Final = {
    "graduate": "Recent graduate looking for a first {title} role.",
    "experienced": "{title} with eight years of experience in busy teams.",
    "career_changer": "Former retail manager moving into a {title} role after retraining.",
}


def _cv(
    occ: str,
    profile: str,
    i: int,
    *,
    summary: list[str],
    bullets: list[str],
    skills: list[str],
    projects: list[str],
    education: str,
    certs: list[str],
) -> str:
    title, sk, _, _, _ = OCCUPATIONS[occ]
    f1 = sk[(i + 1) % 4]
    job = {
        "graduate": "Graduate Intern, Examplia Ltd\nJun 2025 - Present",
        "experienced": f"Senior {title}, Examplia Ltd\nJan 2018 - Present",
        "career_changer": f"Junior {title}, Examplia Ltd\nMar 2024 - Present",
    }[profile]
    lines = [
        _NAMES[i % len(_NAMES)],
        "",
        "Summary",
        " ".join([_SUMMARY[profile].format(title=title), *summary]),
        "",
        "Experience",
        job,
        f"- Used {f1} every week to prepare the team's figures.",
    ]
    lines += [f"- {b}" for b in bullets] + ["- Kept the shared records up to date."]
    if profile == "career_changer":
        lines += [
            "",
            "Store Manager, High Street Retail\nJan 2014 - Feb 2024",
            "- Led a team of twelve.",
        ]
    if projects:
        lines += ["", "Projects", *[f"- {p}" for p in projects]]
    lines += ["", "Skills", ", ".join(skills), "", "Education", education]
    if certs:
        lines += ["", "Certifications", *certs]
    return "\n".join(lines) + "\n"


def cases_for(split: str) -> list[Case]:
    out: list[Case] = []
    for o, (occ, (title, sk, fld, cert, resp)) in enumerate(OCCUPATIONS.items()):
        degree = f"BSc {fld}, University of Examplia\n2014 - 2017"
        for fi, fam in enumerate(SKILL_FAMILIES):
            for ti, template in enumerate(fam.text[split]):
                for req_type, gold in fam.gold.items():
                    i = o * 31 + fi * 7 + ti * 3 + len(req_type)
                    s, a, b = sk[i % 4], sk[(i + 2) % 4], sk[(i + 3) % 4]
                    f1, f2 = sk[(i + 1) % 4], sk[(i + 2) % 4]
                    profile = PROFILES[i % 3]
                    sentences = [t.format(s=s, a=a, b=b) for t in template.split("|")]
                    summary, bullets, skills, projects = [], [], [f2, "Outlook"], []
                    if fam.where == "summary":
                        summary = sentences
                    elif fam.where == "bullet":
                        bullets = sentences
                    elif fam.where == "skills":
                        skills = [sentences[0], f2, "Outlook"]
                    elif fam.where == "project":
                        projects = sentences
                    else:  # two: first sentence in the summary, second in the job
                        summary, bullets = sentences[:1], sentences[1:]
                    target = REQ[req_type].format(s=s)
                    job = (
                        f"{title}\n\nRequirements\n- {target}\n- Experience with {f1}\n"
                        f"- Knowledge of {f2}\n"
                    )
                    out.append(
                        Case(
                            f"{split}-{occ}-{fam.name}-{ti}-{req_type}",
                            split,
                            occ,
                            profile,
                            fam.name,
                            fam.dimension,
                            target,
                            gold,
                            _cv(
                                occ,
                                profile,
                                i,
                                summary=summary,
                                bullets=bullets,
                                skills=skills,
                                projects=projects,
                                education=degree,
                                certs=[],
                            ),
                            job,
                            [f"Experience with {f1}", f"Knowledge of {f2}"],
                            fam.policy,
                            "pdf" if i % 2 else "docx",
                        )
                    )
        for ei, (record, req, gold, kind) in enumerate(EDUCATION[split]):
            i = o * 11 + ei
            f1, f2 = sk[0], sk[1]
            target = req.format(f=fld)
            out.append(
                Case(
                    f"{split}-{occ}-edu-{kind}",
                    split,
                    occ,
                    PROFILES[i % 3],
                    f"education_{kind}",
                    "education",
                    target,
                    gold,
                    _cv(
                        occ,
                        PROFILES[i % 3],
                        i,
                        summary=[],
                        bullets=[],
                        skills=[f2, "Outlook"],
                        projects=[],
                        education=record.format(f=fld),
                        certs=[],
                    ),
                    f"{title}\n\nRequirements\n- {target}\n- Experience with {f1}\n- Knowledge of {f2}\n",
                    [f"Experience with {f1}", f"Knowledge of {f2}"],
                    False,
                    "pdf" if i % 2 else "docx",
                )
            )
        for ci, (record, req, gold, kind) in enumerate(CERTIFICATIONS[split]):
            i = o * 13 + ci
            f1, f2 = sk[0], sk[1]
            target = req.format(c=cert)
            out.append(
                Case(
                    f"{split}-{occ}-cert-{kind}",
                    split,
                    occ,
                    PROFILES[i % 3],
                    f"certification_{kind}",
                    "certification",
                    target,
                    gold,
                    _cv(
                        occ,
                        PROFILES[i % 3],
                        i,
                        summary=[],
                        bullets=[],
                        skills=[f2, "Outlook"],
                        projects=[],
                        education=degree,
                        certs=[record.format(c=cert)],
                    ),
                    f"{title}\n\nRequirements\n- {target}\n- Experience with {f1}\n- Knowledge of {f2}\n",
                    [f"Experience with {f1}", f"Knowledge of {f2}"],
                    kind == "validity_unknown",
                    "pdf" if i % 2 else "docx",
                )
            )
        if resp:
            for ri, (bullet, gold, kind) in enumerate(RESPONSIBILITIES[split]):
                i = o * 17 + ri
                f1, f2 = sk[0], sk[1]
                target = "Experience processing payroll"
                out.append(
                    Case(
                        f"{split}-{occ}-resp-{kind}",
                        split,
                        occ,
                        PROFILES[i % 3],
                        f"responsibility_{kind}",
                        "responsibility",
                        target,
                        gold,
                        _cv(
                            occ,
                            PROFILES[i % 3],
                            i,
                            summary=[],
                            bullets=[bullet],
                            skills=[f2, "Outlook"],
                            projects=[],
                            education=degree,
                            certs=[],
                        ),
                        f"{title}\n\nRequirements\n- {target}\n- Experience with {f1}\n- Knowledge of {f2}\n",
                        [f"Experience with {f1}", f"Knowledge of {f2}"],
                        kind == "assisted",
                        "pdf" if i % 2 else "docx",
                    )
                )
    return out
