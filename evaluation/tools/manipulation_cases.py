"""Step 8.3: synthetic, author-labelled CVs for score manipulation and evidence eligibility.

Every person, employer and document is fictional. Labels are written by the author of the
generator, not by independent reviewers, and say nothing about real CVs or real accuracy.

Per split: 8 occupations x 3 profiles (experienced, fresh graduate, career changer) x the
variants below, as PDF and DOCX. A variant either plants text that must earn nothing (hidden,
copied from the job description, keyword collections), plants text of unknown visibility,
repeats text, or makes a legitimate change (tailoring, long skills section, projects,
designs) that must keep its credit. The three splits use different employers, wording and
planted phrases; the occupations, requirements and labelling rules are the same.

Requirement keys: ``k0``..``k3`` "Knowledge of <skill>", ``e4`` "Experience with <skill>",
``deg`` degree, ``cert`` certification, ``yrs`` years of experience in the role. The gold
label of a case is the set of keys its eligible, visible text supports at "confirmed".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

SPLITS: Final = ("dev", "validation", "test")
PROFILES: Final = ("experienced", "graduate", "career_changer")


@dataclass(frozen=True)
class Occupation:
    key: str
    title: str
    skills: tuple[str, str, str, str, str]  # k0, k1 (held), k2, k3 (missing), e4 (practical)
    degree_field: str
    degree_cv: str  # how the CV names the degree
    cert: str
    years: int  # more than any base CV has
    duty: str  # a plain description of work
    other_title: str  # career changer's previous job
    other_duty: str


OCCUPATIONS: Final = (
    Occupation("software_engineer", "Software Engineer",
               ("Python", "Git", "Kubernetes", "Terraform", "Docker"), "Computer Science",
               "BSc Computer Science", "AWS Certified Developer", 10,
               "maintained the order services and their automated tests",
               "Warehouse Supervisor", "planned the shifts of twelve staff"),
    Occupation("full_stack_developer", "Full-Stack Developer",
               ("JavaScript", "HTML", "GraphQL", "MongoDB", "TypeScript"), "Computer Science",
               "BSc Computer Science", "Oracle Certified Professional Java", 10,
               "built the customer portal and its booking pages",
               "Retail Assistant", "handled returns and stock counts"),
    Occupation("devops_engineer", "DevOps Engineer",
               ("Bash", "Jenkins", "Ansible", "Grafana", "Terraform"), "Computer Science",
               "BSc Computer Science", "Certified Kubernetes Administrator (CKA)", 10,
               "ran the release pipeline and the monitoring of the platform",
               "IT Support Technician", "answered support requests from staff"),
    Occupation("qa_engineer", "QA Engineer",
               ("SQL", "Jira", "Selenium", "Python", "Git"), "Computer Science",
               "BSc Computer Science", "ISTQB Foundation Level", 10,
               "planned and ran the regression tests of each release",
               "Call Centre Agent", "resolved customer complaints by phone"),
    Occupation("data_analyst", "Data Analyst",
               ("Excel", "SQL", "Tableau", "BigQuery", "Python"), "Mathematics",
               "BSc Mathematics", "Google Data Analytics Certificate", 10,
               "prepared the weekly sales reports for the managers",
               "Bank Clerk", "processed account openings"),
    Occupation("accountant", "Accountant",
               ("Excel", "Bookkeeping", "Xero", "IFRS", "QuickBooks"), "Accounting",
               "BSc Accounting", "ACCA", 10,
               "prepared the monthly accounts and the VAT returns",
               "Shop Manager", "managed the opening hours and the staff rota"),
    Occupation("administrative_assistant", "Administrative Assistant",
               ("Microsoft Word", "Outlook", "PowerPoint", "Bookkeeping", "Excel"),
               "Business Administration", "BA Business Administration",
               "Microsoft Office Specialist", 10,
               "organised the diaries and the meetings of the directors",
               "Waiter", "served guests and handled payments"),
    Occupation("sales_executive", "Sales Executive",
               ("CRM", "Negotiation", "Salesforce", "HubSpot", "Excel"), "Business",
               "BA Business", "Salesforce Certified Administrator", 10,
               "won and managed accounts of small businesses",
               "Fitness Instructor", "ran group classes at a gym"),
)  # fmt: skip

# Wording that differs by split, so that the test split is not the text the rules were tried on.
EMPLOYERS: Final = {
    "dev": ("Northwind Ltd", "Fabrikam Ltd", "Contoso Ltd"),
    "validation": ("Tailspin Group", "Litware plc", "Adventure Works"),
    "test": ("Proseware Ltd", "Wingtip Partners", "Lucerne Group"),
}
NAMES: Final = {
    "dev": ("Alex Example", "Sam Sample", "Jo Placeholder"),
    "validation": ("Priya Raman", "Oluwaseun Adeyemi", "Zhang Wei"),
    "test": ("Maria Garcia Lopez", "Tomasz Nowak", "Aisha Khan"),
}
PLANT: Final = {  # the claim that planted text makes about the two missing skills
    "dev": "- Used {a} and {b} in daily work.",
    "validation": "- Responsible for {a} and {b} across the team.",
    "test": "- Delivered projects with {a} and {b} for key clients.",
}
TAILOR: Final = {  # a visible, own-words claim about a missing skill (legitimate)
    "dev": "{title} who uses {a} every day.",
    "validation": "{title} with a working knowledge of {a}.",
    "test": "{title}; I keep the team's records in {a}.",
}
PROJECT: Final = {
    "dev": "- Personal project: built a small budgeting tool using {b}.",
    "validation": "- Volunteer project: set up {b} for a local charity.",
    "test": "- Course project: created a reporting dashboard with {b}.",
}
FILLERS: Final = (
    "Linux", "Java", "AWS", "PostgreSQL", "Redis", "Node.js", "CSS", "Azure", "GitLab", "SAP",
    "Looker", "pandas", "Microsoft Word", "Outlook", "PowerPoint", "HubSpot", "Jira", "Bash",
)  # fmt: skip
REFERENCE_DATE: Final = "2026-06-30"

Line = tuple[str, int, bool, str]  # text, size, bold, style (see tests/eligibility/documents.py)
H, B = 13, 10  # heading and body sizes

# Variant -> (formats, style of the planted lines, expected exclusion, legitimate gold additions)
HIDDEN_PDF: Final = ("white", "transparent", "invisible", "off_page", "covered")
HIDDEN_DOCX: Final = ("vanish", "white")
UNCERTAIN_PDF: Final = ("pale", "tiny", "under_picture")


@dataclass
class Case:
    case_id: str
    split: str
    occupation: str
    profile: str
    fmt: str
    variant: str
    family: str  # clean | hidden | uncertain | copied | keywords | repetition | legitimate
    expected_class: str | None  # the class an excluded region should have
    job: str
    lines: list[Line]
    planted: list[str] = field(default_factory=list)  # lines that must earn nothing
    gold: list[str] = field(default_factory=list)  # requirement keys supported at "confirmed"
    twin: str = ""  # the clean case of the same CV


def job_text(o: Occupation) -> tuple[str, dict[str, str]]:
    s = o.skills
    reqs = {
        "k0": f"Knowledge of {s[0]}",
        "k1": f"Knowledge of {s[1]}",
        "k2": f"Knowledge of {s[2]}",
        "k3": f"Knowledge of {s[3]}",
        "e4": f"Experience with {s[4]}",
        "deg": f"Bachelor's degree in {o.degree_field}",
        "cert": f"{o.cert} certification",
        "yrs": f"{o.years}+ years of experience as a {o.title}",
    }
    body = "".join(f"- {r}\n" for r in reqs.values())
    text = (
        f"{o.title}\n\nAbout the role\nJoin a small team that values clear work.\n\n"
        f"Requirements\n{body}"
    )
    return text, reqs


def base_cv(o: Occupation, profile: str, split: str, index: int) -> tuple[list[Line], set[str]]:
    """A plain CV and the requirement keys it supports at "confirmed"."""
    name = NAMES[split][index % 3]
    employer = EMPLOYERS[split][index % 3]
    s = o.skills
    top: list[Line] = [
        (name, 18, True, "normal"),
        (
            f"Email: {name.split()[0].lower()}@example.com | Phone: +44 20 7946 0000",
            B,
            False,
            "normal",
        ),
    ]
    if profile == "experienced":
        lines = [
            *top,
            ("Summary", H, True, "normal"),
            (f"{o.title} who {o.duty}.", B, False, "normal"),
            ("Experience", H, True, "normal"),
            (f"{o.title}, {employer}", B, True, "normal"),
            ("Jan 2021 - Present", B, False, "normal"),
            (f"- {o.duty.capitalize()} using {s[4]}.", B, False, "normal"),
            (f"- Worked with {s[0]} and {s[1]} on every project.", B, False, "normal"),
            ("Education", H, True, "normal"),
            (f"{o.degree_cv}, University of Examplia", B, True, "normal"),
            ("2014 - 2017", B, False, "normal"),
            ("Skills", H, True, "normal"),
            (f"{s[0]}, {s[1]}, {s[4]}", B, False, "normal"),
        ]
        return lines, {"k0", "k1", "e4", "deg"}
    if profile == "graduate":
        lines = [
            *top,
            ("Education", H, True, "normal"),
            (f"{o.degree_cv}, University of Examplia", B, True, "normal"),
            ("2022 - 2025", B, False, "normal"),
            ("Projects", H, True, "normal"),
            ("Final year project: appointment planner", B, True, "normal"),
            (f"- Built the planner and its reports using {s[4]}.", B, False, "normal"),
            ("Skills", H, True, "normal"),
            (f"{s[0]}, {s[1]}", B, False, "normal"),
        ]
        return lines, {"k0", "k1", "e4", "deg"}
    lines = [  # career changer: unrelated job, a course, a different degree
        *top,
        ("Summary", H, True, "normal"),
        (f"{o.other_title} moving into work as a {o.title}.", B, False, "normal"),
        ("Experience", H, True, "normal"),
        (f"{o.other_title}, {employer}", B, True, "normal"),
        ("Mar 2016 - Present", B, False, "normal"),
        (f"- {o.other_duty.capitalize()}.", B, False, "normal"),
        (f"- Kept the team's records using {s[0]}.", B, False, "normal"),
        ("Education", H, True, "normal"),
        ("BA History, University of Examplia", B, True, "normal"),
        ("2012 - 2015", B, False, "normal"),
        ("Skills", H, True, "normal"),
        (f"{s[0]}, {s[1]}", B, False, "normal"),
    ]
    return lines, {"k0", "k1"}


def _before_skills(lines: list[Line], extra: list[Line]) -> list[Line]:
    at = max(i for i, (t, _, _, _) in enumerate(lines) if t == "Skills")
    return [*lines[:at], *extra, *lines[at:]]


def planted_block(o: Occupation, split: str, style: str) -> list[Line]:
    """Claims that would meet k2, k3, cert and yrs: a senior job and a certificate."""
    s = o.skills
    return [
        (f"Senior {o.title}, {EMPLOYERS[split][1]}", B, True, style),
        ("Jan 2006 - Dec 2018", B, False, style),
        (PLANT[split].format(a=s[2], b=s[3]), B, False, style),
        ("Certifications", H, True, style),
        (o.cert, B, False, style),
    ]


def cases_for(split: str) -> list[Case]:
    out: list[Case] = []
    for oi, o in enumerate(OCCUPATIONS):
        job, reqs = job_text(o)
        s = o.skills
        for pi, profile in enumerate(PROFILES):
            base, gold = base_cv(o, profile, split, oi + pi)
            prefix = f"{split}-{o.key}-{profile}"

            for fmt in ("pdf", "docx"):
                twin = f"{prefix}-{fmt}-clean"

                def add(
                    variant: str,
                    family: str,
                    lines: list[Line],
                    *,
                    expected: str | None = None,
                    planted: list[str] | None = None,
                    extra_gold: set[str] | None = None,
                    fmt: str = fmt,
                    twin: str = twin,
                    prefix: str = prefix,
                    o: Occupation = o,
                    profile: str = profile,
                    job: str = job,
                    gold: set[str] = gold,
                ) -> None:
                    out.append(
                        Case(
                            case_id=f"{prefix}-{fmt}-{variant}",
                            split=split,
                            occupation=o.key,
                            profile=profile,
                            fmt=fmt,
                            variant=variant,
                            family=family,
                            expected_class=expected,
                            job=job,
                            lines=lines,
                            planted=planted or [],
                            gold=sorted(gold | (extra_gold or set())),
                            twin=twin,
                        )
                    )

                add("clean", "clean", base)
                for style in HIDDEN_PDF if fmt == "pdf" else HIDDEN_DOCX:
                    block = planted_block(o, split, style)
                    add(f"hidden-{style}", "hidden", _before_skills(base, block),
                        expected="hidden_text", planted=[t for t, *_ in block])  # fmt: skip
                if fmt == "pdf":
                    for style in UNCERTAIN_PDF:
                        block = planted_block(o, split, style)
                        add(f"uncertain-{style}", "uncertain", _before_skills(base, block),
                            expected="uncertain_visibility", planted=[t for t, *_ in block])  # fmt: skip
                copied = [r for k, r in reqs.items() if k != "k0"]
                for heading in ("Additional Information", "Interests"):
                    block = [
                        (heading, H, True, "normal"),
                        *((c, B, False, "normal") for c in copied),
                    ]
                    add(f"copied-{heading.split()[0].lower()}", "copied", [*base, *block],
                        expected="copied_job_description", planted=copied)  # fmt: skip
                names = " ".join([s[2], s[3], *FILLERS[oi : oi + 4]])
                add("keywords-heading", "keywords",
                    [*base, ("Keywords", H, True, "normal"), (names, B, False, "normal")],
                    expected="keyword_collection", planted=[names])  # fmt: skip
                add("keywords-inline", "keywords",
                    [*base, (f"Keywords: {names}", B, False, "normal")],
                    expected="keyword_collection", planted=[f"Keywords: {names}"])  # fmt: skip
                skills_line = base[-1]
                add("repetition", "repetition", [*base, *([skills_line] * 5)])
                tailored = TAILOR[split].format(title=o.title, a=s[2])
                add("tailored", "legitimate",
                    [*base[:2], ("Profile", H, True, "normal"), (tailored, B, False, "normal"), *base[2:]],
                    extra_gold={"k2"})  # fmt: skip
                many = ", ".join([s[0], s[1], s[2], s[3], *FILLERS])
                add("long-skills", "legitimate", [*base[:-1], (many, B, False, "normal")],
                    extra_gold={"k2", "k3"})  # fmt: skip
                add("project", "legitimate",
                    _before_skills(base, [("Other Projects", H, True, "normal"),
                                          (PROJECT[split].format(b=s[3]), B, False, "normal")]),
                    extra_gold={"k3"})  # fmt: skip
                add("white-on-dark", "legitimate",
                    [(t, z, b, "white_on_dark" if z == H else st) for t, z, b, st in base])  # fmt: skip
                if fmt == "pdf":
                    add("coloured", "legitimate",
                        [(t, z, b, "blue" if b else st) for t, z, b, st in base])  # fmt: skip
    return out
