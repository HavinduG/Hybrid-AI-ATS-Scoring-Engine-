"""Vocabulary and labelling tables for the synthetic matching dataset (Phase 4).

Written independently of ``ats_engine.matching``: nothing here reads the matching config,
the taxonomy or any engine output. ``RELATED`` is this module's own judgement of which
skills are related, so a disagreement with the taxonomy is a measurable error.

Wording pools are split-specific. The ``test`` wording is used only by the held-out split.
"""

from __future__ import annotations

# ------------------------------------------------------------------ labelling guide
# What the CV says about a skill -> expected status for an explicit skill requirement.
# "absent" and "third_party" become "related" when the CV evidences a RELATED skill.
TECHNICAL_LABEL = {
    "demonstrated": "confirmed",
    "listed": "confirmed",
    "learning": "partial",
    "uncertain": "partial",
    "training": "partial",
    "third_party": "not_evidenced",
    "negated": "not_evidenced",
    "conflict": "contradiction",
    "absent": "not_evidenced",
}
# The same skill named inside a job duty asks for practice, so a bare listing is partial.
DUTY_LABEL = {**TECHNICAL_LABEL, "listed": "partial"}
SOFT_LABEL = {"activity": "confirmed", "claim": "partial", "absent": "not_evidenced"}
POSITIVE = {"demonstrated", "listed", "training", "certified"}

RELATED: set[frozenset[str]] = {
    frozenset({f"skill:{a}", f"skill:{b}"})
    for a, b in [
        ("python", "django"),
        ("java", "spring_boot"),
        ("javascript", "typescript"),
        ("javascript", "react"),
        ("javascript", "nodejs"),
        ("postgresql", "mysql"),
        ("postgresql", "sql"),
        ("mysql", "sql"),
        ("docker", "kubernetes"),
        ("tensorflow", "pytorch"),
        ("tableau", "power_bi"),
        ("pandas", "numpy"),
        ("pandas", "python"),
        ("numpy", "python"),
        ("aws", "azure"),
        ("aws", "gcp"),
        ("azure", "gcp"),
        ("kubernetes", "helm"),
        ("jenkins", "github_actions"),
        ("linux", "bash"),
        ("quickbooks", "xero"),
        ("accounts_payable", "accounts_receivable"),
        ("kyc", "aml"),
        ("seo", "sem"),
        ("google_ads", "sem"),
        ("autocad", "solidworks"),
        ("lean_manufacturing", "six_sigma"),
    ]
}
# (required, what the CV has instead): clean related pairs per domain.
RELATED_CASES = {
    "software": [("mysql", "postgresql"), ("kubernetes", "docker"), ("django", "python")],
    "data": [("power_bi", "tableau"), ("pytorch", "tensorflow"), ("tableau", "power_bi")],
    "devops": [("azure", "aws"), ("github_actions", "jenkins"), ("gcp", "azure")],
    "security": [("azure", "aws"), ("aws", "azure")],
    "accounting": [("xero", "quickbooks"), ("accounts_receivable", "accounts_payable")],
    "banking": [("aml", "kyc"), ("kyc", "aml")],
    "marketing": [("sem", "seo"), ("seo", "sem")],
    "engineering": [("solidworks", "autocad"), ("six_sigma", "lean_manufacturing")],
}
# Looks similar, is not related: (required, what the CV has).
CONFUSABLE = {"software": [("java", "javascript")]}
# Skills of an unrelated profession, used as clean "absent" requirements.
FAR = {
    "tech": ["phlebotomy", "housekeeping", "taxation", "wound_care", "curriculum_development"],
    "other": ["kubernetes", "terraform", "tensorflow", "solidworks", "spring_boot"],
}
TECH_DOMAINS = {"software", "data", "devops", "security"}
# Named by job titles, certificates or degree fields of the domain: no clean label.
EXCLUDED_SKILLS = {
    "customer_service": {"skill:customer_service"},
    "hr": {"skill:recruitment"},
    "hospitality": {"skill:food_and_beverage", "skill:front_office", "skill:guest_relations"},
    "logistics": {"skill:procurement", "skill:supply_chain_management"},
    "security": {"skill:cybersecurity"},
    "data": {"skill:statistics"},
    "banking": {"skill:customer_service"},
    "marketing": {"skill:content_marketing"},
}
EXCLUDED_TITLES = {"Healthcare Assistant"}

# JD phrase for work in the domain, one per split (dev, val, test).
ROLE_PHRASES = {
    "software": ("software development", "web development", "software engineering"),
    "data": ("data analysis", "data analytics", "business intelligence"),
    "devops": ("cloud engineering", "DevOps", "cloud infrastructure"),
    "security": ("information security", "cyber security", "security operations"),
    "accounting": ("accounting", "finance and accounting", "financial accounting"),
    "banking": ("banking", "retail banking", "banking operations"),
    "marketing": ("marketing", "digital marketing", "marketing roles"),
    "hr": ("human resources", "recruitment", "HR"),
    "healthcare": ("nursing", "clinical nursing", "a nursing role"),
    "education": ("teaching", "classroom teaching", "a teaching role"),
    "logistics": ("logistics", "supply chain", "logistics and warehousing"),
    "administration": ("office administration", "administration", "administrative support"),
    "customer_service": ("customer service", "customer support", "a customer support role"),
    "hospitality": ("hospitality", "hotel operations", "the hospitality industry"),
    "engineering": ("mechanical engineering", "maintenance engineering", "electrical engineering"),
}
# An occupation clearly different from the domain (for irrelevant earlier jobs).
OTHER_DOMAIN = {d: ("hospitality" if d != "hospitality" else "accounting") for d in ROLE_PHRASES}
UNRELATED_FIELD = {d: "Nursing" if d != "healthcare" else "Accounting" for d in ROLE_PHRASES}
# Two fields a recruiter would accept for "or a related field".
SIMILAR_FIELDS = {
    "software": ("Computer Science", "Software Engineering"),
    "devops": ("Computer Science", "Information Technology"),
    "security": ("Computer Science", "Information Systems"),
    "data": ("Statistics", "Mathematics"),
    "accounting": ("Accounting", "Finance"),
    "banking": ("Finance", "Economics"),
    "engineering": ("Mechanical Engineering", "Mechatronics"),
    "hospitality": ("Hospitality Management", "Tourism Management"),
}

# ------------------------------------------------------------------ CV wording
WORK = {
    "dev": ["Used {a} every day to support project delivery.", "Delivered client work with {a}."],
    "val": ["Applied {a} on several assignments.", "Responsible for {a} within the unit."],
    "test": [
        "Relied on {a} to complete monthly targets.",
        "Carried out {a} tasks for key clients.",
    ],
}
FILLER = [
    "Prepared weekly status updates for the department.",
    "Attended planning sessions with colleagues.",
    "Kept accurate records of completed work.",
]
LEARNING = {
    "dev": "Currently learning {a}.",
    "val": "Interested in learning {a}.",
    "test": "Started learning {a} this year.",
}
UNCERTAIN = {
    "dev": "Some exposure to {a}.",
    "val": "Basic understanding of {a}.",
    "test": "Limited experience with {a}.",
}
NEGATED = {
    "dev": "No experience with {a}.",
    "val": "I have not used {a}.",
    "test": "No practical knowledge of {a} yet.",
}
THIRD = {
    "dev": "Worked alongside a team using {a}.",
    "val": "Supported a team that used {a}.",
    "test": "Coordinated with colleagues who used {a}.",
}
SUMMARY = {
    "dev": "{title} with {soft} skills.",
    "val": "Motivated {title} known for {soft}.",
    "test": "Dependable {title} offering strong {soft}.",
}
SKILL_YEARS = {
    "dev": "{a} ({n} years)",
    "val": "{n} years of experience with {a}.",
    "test": "{n} years of {a} experience.",
}
LEAD = {
    "dev": "Led a team of {n} people.",
    "val": "Supervised {n} team members.",
    "test": "Managed a team of {n} staff.",
}
COURSE = {
    "dev": "Introduction to {a} (online course) | Example Learning | 2023",
    "val": "{a} Fundamentals (online course) | Example Learning | 2022",
    "test": "{a} Essentials (short course) | Example Learning | 2024",
}
CV_HEADINGS = {
    "summary": ("Summary", "Profile", "Professional Summary"),
    "skills": ("Skills", "Key Skills", "Core Skills"),
    "experience": ("Experience", "Work Experience", "Employment History"),
    "education": ("Education", "Academic Background", "Education"),
    "certifications": ("Certifications", "Certificates", "Courses & Certifications"),
    "languages": ("Languages", "Languages", "Language Skills"),
}

# ------------------------------------------------------------------ JD wording
JD_HEADINGS = {
    "dev": ("Responsibilities", "Requirements", "Nice to have"),
    "val": ("Key Responsibilities", "Required Qualifications", "Preferred Qualifications"),
    "test": ("What You Will Do", "Minimum Requirements", "Desirable"),
}
JD_SKILL = {
    "dev": ["Experience with {a}.", "Knowledge of {a}."],
    "val": ["Proficiency in {a}.", "Good understanding of {a}."],
    "test": ["Working knowledge of {a}.", "Practical experience using {a}."],
}
JD_DUTY = {
    "dev": "Use {a} to support daily operations.",
    "val": "Take ownership of {a} activities.",
    "test": "Contribute to {a} work across the team.",
}
JD_PLAIN_DUTY = {
    "dev": "Attend weekly planning sessions with the team.",
    "val": "Prepare summaries for senior staff.",
    "test": "Keep stakeholders informed about progress.",
}
JD_YEARS = {
    "dev": "At least {n} years of experience in {r}.",
    "val": "{n}+ years of experience in {r}.",
    "test": "Minimum of {n} years' experience in {r}.",
}
JD_RANGE = {
    "dev": "{n}-{m} years of experience in {r}.",
    "val": "{n} to {m} years of experience in {r}.",
    "test": "{n} – {m} years' experience in {r}.",
}
JD_SKILL_YEARS = {
    "dev": "{n}+ years of experience with {a}.",
    "val": "At least {n} years of hands-on experience with {a}.",
    "test": "Minimum {n} years of professional experience using {a}.",
}
JD_SOFT = {
    "dev": "Strong {a} skills.",
    "val": "Excellent {a} abilities.",
    "test": "Proven {a} skills.",
}
JD_SOFT_AND = {
    "dev": "Strong {a} and {b} skills.",
    "val": "Excellent {a} and {b} skills.",
    "test": "Good {a} and {b} skills.",
}
JD_OR = {
    "dev": "Experience with {a} or {b}.",
    "val": "Knowledge of either {a} or {b}.",
    "test": "Familiarity with {a} or {b}.",
}
JD_AND = {
    "dev": "Experience with {a} and {b}.",
    "val": "Knowledge of {a} and {b}.",
    "test": "Working knowledge of {a} and {b}.",
}
JD_MIN2 = {
    "dev": "At least two of the following: {a}, {b}, {c}.",
    "val": "Experience with at least two of {a}, {b} or {c}.",
    "test": "Must know at least two of: {a}, {b}, {c}.",
}
JD_CERT = {
    "dev": "{a} certification.",
    "val": "Must hold {a} certification.",
    "test": "{a} certification is expected.",
}
JD_LANGUAGE = {
    "dev": "{l} {a}.",
    "val": "{l} in {a}.",
    "test": "{l} {a} is needed.",
}
LANGUAGE_LEVEL = {"dev": "Fluent", "val": "Fluent", "test": "Fluent"}
JD_NO_EXPERIENCE = {
    "dev": "No prior experience required.",
    "val": "No previous experience needed.",
    "test": "No experience necessary.",
}
DEGREE = {
    "bachelor": ("Bachelor's degree in {f}", "BSc in {f}", "Bachelor's degree in {f}"),
    "master": ("Master's degree in {f}", "MSc in {f}", "Master's degree in {f}"),
}
