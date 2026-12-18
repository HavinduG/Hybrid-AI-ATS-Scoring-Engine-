"""Deterministic fictional candidates for the parsing-v2 dataset.

Every person, organisation and contact detail is invented:

* names are combined from generic first/last-name pools (no real individual is meant);
* e-mail addresses use the reserved example.com/.org/.net domains (RFC 2606);
* phone numbers use ranges reserved for fiction: +1 555-01xx and +44 20 7946 0xxx;
* organisations and institutions are invented names.

``make_persona(profile_key, index)`` always returns the same candidate for the same
arguments, so the dataset can be regenerated exactly. Each document in parsing-v2 gets
its own candidate, which keeps candidates from crossing dataset splits.
"""

from __future__ import annotations

import random
import unicodedata
from dataclasses import dataclass

from personas import Education, Job, Persona


@dataclass(frozen=True)
class Profile:
    key: str
    domain: str
    titles: tuple[str, ...]
    orgs: tuple[str, ...]
    cities: tuple[str, ...]
    bullets: tuple[str, ...]
    degrees: tuple[tuple[str, str], ...]  # (degree, institution)
    skills: tuple[str, ...]
    certifications: tuple[str, ...]
    summary: str
    technical_terms: tuple[str, ...]


FIRST = (
    "Aisha",
    "Bruno",
    "Chiara",
    "Dmitri",
    "Elif",
    "Farid",
    "Greta",
    "Hiroshi",
    "Ingrid",
    "Jonas",
    "Kavya",
    "Lucía",
    "Mateo",
    "Nadia",
    "Oskar",
    "Priya",
    "Quentin",
    "Rosa",
    "Samir",
    "Tamsin",
    "Umar",
    "Valentina",
    "Wiktor",
    "Ximena",
    "Yusuf",
    "Zoë",
    "Søren",
    "Ana",
    "Thiago",
    "Mei",
    "Kofi",
    "Hana",
    "Émile",
    "Leilani",
    "Rafael",
    "Sanna",
)
LAST = (
    "Abernathy",
    "Bergström",
    "Castellano",
    "Delacroix",
    "Eriksen",
    "Fairweather",
    "Gonçalves",
    "Hollister",
    "Ivanova",
    "Jaramillo",
    "Kowalczyk",
    "Lindqvist",
    "Montague",
    "Nakamura",
    "Okonkwo",
    "Pemberton",
    "Quintero",
    "Rasmussen",
    "Szabó",
    "Thorne",
    "Underwood",
    "Vasquez",
    "Whitlock",
    "Yilmaz",
    "Zielinski",
    "Achterberg",
    "Brennan",
    "Ashworth-Hale",
    "O'Rourke",
    "Haddad",
)
DOMAINS = ("example.com", "example.org", "example.net")
LANGUAGES = (
    "English (native)",
    "English (fluent)",
    "Spanish (B2)",
    "French (C1)",
    "German (B1)",
    "Portuguese (native)",
    "Polish (native)",
    "Arabic (conversational)",
    "Japanese (N3)",
    "Swedish (native)",
    "Turkish (native)",
    "Italian (B2)",
)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

PROFILES: tuple[Profile, ...] = (
    Profile(
        "pharm",
        "pharmacy",
        ("Clinical Pharmacist", "Community Pharmacist", "Pharmacy Technician Lead"),
        (
            "Larkspur Community Pharmacy",
            "St. Aldric Hospital Trust",
            "Meridian Health Dispensary",
            "Halberd Medical Centre",
        ),
        ("Bristol, UK", "Leeds, UK", "Cork, IE", "Norwich, UK"),
        (
            "Verified 300+ prescriptions per day with a dispensing error rate below 0.05%.",
            "Led anticoagulation clinics for 120 patients on warfarin and DOACs.",
            "Introduced a medicines-reconciliation checklist adopted across 4 wards.",
            "Trained 6 pre-registration pharmacists in clinical screening.",
            "Managed controlled-drug audits in line with CQC requirements.",
            "Reduced stock wastage by 18% through expiry-date tracking.",
        ),
        (
            ("MPharm Pharmacy", "University of Westmoor"),
            ("PgDip Clinical Pharmacy", "Thornbury College of Health"),
        ),
        (
            "Medicines reconciliation",
            "Anticoagulation",
            "Antimicrobial stewardship",
            "EPMA systems",
            "Patient counselling",
            "CQC compliance",
            "Aseptic technique",
            "Pharmacovigilance",
        ),
        (
            "GPhC Registered Pharmacist",
            "Independent Prescriber (IP)",
            "Immunisation Training Certificate",
        ),
        "Registered pharmacist with a focus on safe prescribing, anticoagulation and medicines optimisation in hospital and community settings.",
        ("DOACs", "EPMA", "CQC", "GPhC"),
    ),
    Profile(
        "elec",
        "skilled_trades",
        ("Electrician", "Senior Electrical Technician", "Electrical Site Supervisor"),
        (
            "Brightline Electrical Ltd",
            "Corran & Webb Contractors",
            "Voltwise Building Services",
            "Northgate Facilities",
        ),
        ("Glasgow, UK", "Denver, CO", "Calgary, AB", "Manchester, UK"),
        (
            "Installed and tested 400 A three-phase distribution boards for commercial sites.",
            "Completed EICR inspections on 250+ domestic properties.",
            "Supervised a crew of 5 on a 12-storey residential fit-out.",
            "Commissioned EV charging points (7 kW and 22 kW) to IET Wiring Regulations.",
            "Cut call-out response time by 30% with a planned-maintenance schedule.",
            "Diagnosed PLC and motor-control faults on packaging lines.",
        ),
        (
            ("Level 3 Diploma in Electrical Installation", "Kingsmere Technical College"),
            ("HNC Electrical Engineering", "Ashford Institute of Technology"),
        ),
        (
            "Three-phase systems",
            "Fault finding",
            "EICR testing",
            "PLC basics",
            "EV charging",
            "Fire alarm systems",
            "Risk assessment",
            "AutoCAD Electrical",
        ),
        ("18th Edition BS 7671", "ECS Gold Card", "IPAF 3a/3b"),
        "Qualified electrician with 9 years in commercial and residential installation, testing and maintenance.",
        ("BS 7671", "EICR", "PLC", "IET"),
    ),
    Profile(
        "chef",
        "hospitality",
        ("Sous Chef", "Head Chef", "Chef de Partie"),
        (
            "Maison Verbena",
            "The Copper Kettle Bistro",
            "Harbourside Kitchen & Bar",
            "Osteria del Ponte",
        ),
        ("Lyon, FR", "Edinburgh, UK", "Melbourne, VIC", "Toronto, ON"),
        (
            "Ran a 14-cover chef's table and a 120-cover dining room on weekends.",
            "Cut food costs from 34% to 28% through menu engineering and supplier reviews.",
            "Designed a seasonal tasting menu featuring crème brûlée and jus de veau.",
            "Trained 8 commis chefs in knife skills, HACCP and allergen control.",
            "Achieved a 5-star food hygiene rating in two consecutive inspections.",
            "Introduced sous-vide and fermentation programmes for the brunch menu.",
        ),
        (
            ("Diplôme de Cuisine", "École Hôtelière de Valcourt"),
            ("NVQ Level 3 Professional Cookery", "Westbridge Catering College"),
        ),
        (
            "Menu costing",
            "HACCP",
            "Allergen management",
            "Pastry",
            "Sous-vide",
            "Team leadership",
            "Stock control",
            "Butchery",
        ),
        ("Level 3 Food Safety", "Allergen Awareness Certificate", "First Aid at Work"),
        "Classically trained chef focused on seasonal menus, kitchen efficiency and food safety.",
        ("HACCP", "sous-vide", "crème brûlée"),
    ),
    Profile(
        "sales",
        "sales",
        ("Account Executive", "Regional Sales Manager", "Business Development Representative"),
        (
            "Corvane Software",
            "Pellucid Packaging Group",
            "Tarnwell Medical Supplies",
            "Brightway Logistics",
        ),
        ("Chicago, IL", "Dublin, IE", "Phoenix, AZ", "Birmingham, UK"),
        (
            "Closed $2.4M in new annual recurring revenue, 128% of quota.",
            "Built a pipeline of 60 enterprise accounts using Salesforce and LinkedIn Sales Navigator.",
            "Negotiated a 3-year framework agreement worth €1.1M.",
            "Mentored 4 junior representatives on discovery and objection handling.",
            "Grew regional revenue 35% year over year across 3 territories.",
            "Ran quarterly business reviews with C-level stakeholders.",
        ),
        (
            ("BA Business Studies", "University of Harrowgate"),
            ("BSc Marketing", "Lakeshore State University"),
        ),
        (
            "Salesforce",
            "MEDDIC",
            "Pipeline forecasting",
            "Negotiation",
            "HubSpot CRM",
            "Account planning",
            "Cold outreach",
            "Contract management",
        ),
        ("Certified Inside Sales Professional", "Salesforce Administrator", "Sandler Foundations"),
        "Quota-carrying sales professional with a record of building enterprise pipelines and closing multi-year deals.",
        ("MEDDIC", "Salesforce", "€1.1M"),
    ),
    Profile(
        "pm",
        "project_management",
        ("Project Manager", "Senior Programme Manager", "Project Coordinator"),
        (
            "Halcyon Infrastructure Group",
            "Brennick Consulting",
            "Aurelia Health Systems",
            "Calder Rail Partners",
        ),
        ("London, UK", "Sydney, NSW", "Boston, MA", "Wellington, NZ"),
        (
            "Delivered a £6.5M hospital IT rollout on time and 4% under budget.",
            "Ran PRINCE2 governance for a portfolio of 9 projects.",
            "Introduced Scrum ceremonies and Jira dashboards for 3 delivery teams.",
            "Managed RAID logs and weekly reporting to a steering committee.",
            "Coordinated 40 stakeholders across procurement, legal and engineering.",
            "Reduced change-request turnaround from 15 to 6 days.",
        ),
        (
            ("MSc Project Management", "Calderwood University"),
            ("BEng Civil Engineering", "University of Ravensholt"),
        ),
        (
            "PRINCE2",
            "Agile/Scrum",
            "MS Project",
            "Jira",
            "Stakeholder management",
            "Risk management",
            "Budget control",
            "Vendor management",
        ),
        ("PMP", "PRINCE2 Practitioner", "Certified ScrumMaster (CSM)"),
        "Project manager delivering technology and infrastructure programmes using PRINCE2 and Agile/Scrum.",
        ("PRINCE2", "Agile/Scrum", "PMP", "£6.5M"),
    ),
    Profile(
        "fin",
        "finance",
        ("Financial Analyst", "FP&A Manager", "Investment Operations Analyst"),
        (
            "Greyfield Capital Partners",
            "Oakhurst Manufacturing plc",
            "Lumen Retail Holdings",
            "Strathmore Insurance",
        ),
        ("New York, NY", "Frankfurt, DE", "Edinburgh, UK", "Singapore"),
        (
            "Built a 3-statement model in Excel/VBA used for the annual budget of $420M.",
            "Automated month-end variance reporting with Python and Power BI, saving 3 days.",
            "Analysed capex proposals using NPV, IRR and payback.",
            "Prepared board packs and KPI dashboards for the CFO.",
            "Led a reforecast that identified $3.1M of cost savings.",
            "Reconciled intercompany balances across 7 legal entities under IFRS 16.",
        ),
        (("BSc Economics", "University of Elmsworth"), ("MSc Finance", "Kestrel Business School")),
        (
            "Financial modelling",
            "Excel/VBA",
            "Power BI",
            "SQL",
            "Python",
            "IFRS",
            "Variance analysis",
            "SAP S/4HANA",
        ),
        (
            "CFA Level II Candidate",
            "ACCA Affiliate",
            "Financial Modelling & Valuation Analyst (FMVA)",
        ),
        "Finance professional specialising in forecasting, financial modelling and management reporting.",
        ("Excel/VBA", "IFRS 16", "SAP S/4HANA", "NPV"),
    ),
    Profile(
        "social",
        "social_care",
        ("Social Worker", "Senior Practitioner", "Family Support Worker"),
        (
            "Fernhill County Council",
            "Brightpath Family Services",
            "Harbour Lane Trust",
            "Riverside Children's Services",
        ),
        ("Cardiff, UK", "Auckland, NZ", "Portland, OR", "Belfast, UK"),
        (
            "Held a caseload of 22 children and families under Section 17 and Section 47.",
            "Wrote court reports and care plans for public-law proceedings.",
            "Chaired multi-agency child-protection conferences.",
            "Supported 15 care leavers into stable housing and education.",
            "Introduced a strengths-based assessment template adopted by the team.",
            "Delivered safeguarding training to 60 school staff.",
        ),
        (
            ("BA (Hons) Social Work", "University of Ellesmere"),
            ("MA Social Work", "Corrigan University"),
        ),
        (
            "Safeguarding",
            "Risk assessment",
            "Court reports",
            "Motivational interviewing",
            "Care planning",
            "Multi-agency working",
            "Mosaic case system",
            "Trauma-informed practice",
        ),
        ("Social Work England Registration", "Practice Educator Stage 1", "DBS Enhanced"),
        "Registered social worker experienced in child protection, family support and multi-agency practice.",
        ("Section 47", "Mosaic"),
    ),
    Profile(
        "arch",
        "architecture",
        ("Architect", "Project Architect", "Architectural Assistant (Part II)"),
        (
            "Studio Kessling",
            "Arden & Vale Architects",
            "Northlight Design Collective",
            "Marlow Partnership",
        ),
        ("Copenhagen, DK", "London, UK", "Vancouver, BC", "Rotterdam, NL"),
        (
            "Led RIBA Stages 2–5 for a 48-unit Passivhaus residential scheme.",
            "Produced construction drawings in Revit and coordinated BIM models with engineers.",
            "Secured planning consent for a Grade II listed building conversion.",
            "Ran design workshops with clients and community groups.",
            "Prepared fee proposals and programmes for projects up to £12M.",
            "Specified CLT structures and low-carbon façades.",
        ),
        (
            ("MArch Architecture (RIBA Part II)", "Ravensworth School of Architecture"),
            ("BA Architecture (RIBA Part I)", "University of Pellham"),
        ),
        (
            "Revit",
            "AutoCAD",
            "Rhino",
            "BIM coordination",
            "Passivhaus",
            "Planning applications",
            "SketchUp",
            "Adobe InDesign",
        ),
        ("ARB Registered Architect", "Certified Passivhaus Designer", "RIBA Chartered Member"),
        "Architect delivering residential and heritage projects from concept to completion with a focus on low-carbon design.",
        ("Revit", "BIM", "Passivhaus", "RIBA Stages 2–5"),
    ),
    Profile(
        "research",
        "research_science",
        ("Research Scientist", "Postdoctoral Researcher", "Laboratory Manager"),
        (
            "Institute for Molecular Ecology",
            "Halden BioSciences",
            "Vireo Genomics",
            "Ashcombe Research Centre",
        ),
        ("Cambridge, UK", "Heidelberg, DE", "San Diego, CA", "Uppsala, SE"),
        (
            "Designed CRISPR-Cas9 knockout screens in human cell lines.",
            "Analysed RNA-seq data in R (DESeq2) and Python (scikit-learn).",
            "Published 7 peer-reviewed papers, including 2 as first author.",
            "Managed a £450k grant and a lab of 6 researchers.",
            "Validated qPCR assays to ISO 15189 standards.",
            "Presented at 5 international conferences.",
        ),
        (
            ("PhD Molecular Biology", "University of Fenwick"),
            ("MSc Bioinformatics", "Ostrava Technical University"),
        ),
        (
            "CRISPR-Cas9",
            "qPCR",
            "Flow cytometry",
            "R",
            "Python",
            "Cell culture",
            "Western blotting",
            "Grant writing",
        ),
        ("Home Office PIL (Category A–D)", "GCP Certification", "Biosafety Level 2 Training"),
        "Molecular biologist combining wet-lab genetics with computational analysis of sequencing data.",
        ("CRISPR-Cas9", "RNA-seq", "qPCR", "ISO 15189"),
    ),
    Profile(
        "design",
        "graphic_design",
        ("Graphic Designer", "Senior Brand Designer", "Art Director"),
        ("Fable & Field Studio", "Pinecrest Agency", "Moniker Creative", "Lantern Publishing"),
        ("Barcelona, ES", "Brooklyn, NY", "Berlin, DE", "Bristol, UK"),
        (
            "Created brand identities for 30+ clients, from logo to guidelines.",
            "Art-directed photo shoots and campaign layouts for print and social.",
            "Built a Figma design system with 120 components.",
            "Designed packaging that lifted shelf sales by 22%.",
            "Prepared print-ready files in CMYK with bleed and Pantone spot colours.",
            "Animated motion graphics in After Effects for product launches.",
        ),
        (
            ("BA (Hons) Graphic Communication", "Northvale School of Art"),
            ("Foundation Diploma in Art & Design", "Easterly College"),
        ),
        (
            "Adobe Illustrator",
            "InDesign",
            "Photoshop",
            "Figma",
            "After Effects",
            "Typography",
            "Brand strategy",
            "Print production",
        ),
        ("Adobe Certified Professional", "D&AD New Blood Pencil", "Google UX Design Certificate"),
        "Brand designer creating identities, packaging and campaigns across print and digital.",
        ("Figma", "CMYK", "Pantone", "After Effects"),
    ),
    Profile(
        "support",
        "customer_support",
        ("Customer Support Team Lead", "Customer Success Specialist", "Technical Support Agent"),
        ("Helix Telecom", "Bramblewood Online Retail", "Quill Software Ltd", "Sunvale Utilities"),
        ("Lisbon, PT", "Glasgow, UK", "Austin, TX", "Manila, PH"),
        (
            "Led a team of 12 agents handling 3,000 tickets per week in Zendesk.",
            "Raised CSAT from 82% to 94% and cut first-response time to 2 hours.",
            "Wrote 80 knowledge-base articles that deflected 15% of tickets.",
            "Handled escalations for enterprise customers under a 99.9% SLA.",
            "Ran QA reviews and weekly coaching sessions.",
            "Supported customers in English, Portuguese and Spanish.",
        ),
        (
            ("BA Communication Studies", "University of Calloway"),
            ("Certificate in IT Support", "Brightwater College"),
        ),
        (
            "Zendesk",
            "Intercom",
            "SLA management",
            "Coaching",
            "Knowledge base",
            "Escalation handling",
            "SQL basics",
            "Jira Service Management",
        ),
        ("ITIL 4 Foundation", "HDI Support Center Analyst", "Zendesk Support Administrator"),
        "Support lead focused on customer satisfaction, clear documentation and efficient escalation handling.",
        ("Zendesk", "CSAT", "ITIL 4", "SLA"),
    ),
    Profile(
        "sec",
        "cybersecurity",
        ("Security Analyst", "SOC Team Lead", "Penetration Tester"),
        (
            "Ironbridge Security",
            "Cobalt Ridge Bank",
            "Sentinel Grid Services",
            "Fernwood Insurance",
        ),
        ("Washington, DC", "Tallinn, EE", "Reading, UK", "Toronto, ON"),
        (
            "Triaged 200+ SIEM alerts per day in Splunk and Microsoft Sentinel.",
            "Led incident response for a ransomware containment within 4 hours.",
            "Performed web and network penetration tests against OWASP Top 10 and MITRE ATT&CK.",
            "Hardened 300 Linux and Windows servers to CIS Benchmarks.",
            "Implemented ISO 27001 controls and supported the certification audit.",
            "Automated IOC enrichment with Python and the VirusTotal API.",
        ),
        (
            ("BSc Cyber Security", "University of Gresham Vale"),
            ("MSc Information Security", "Rowanmoor University"),
        ),
        (
            "Splunk",
            "Microsoft Sentinel",
            "Incident response",
            "Burp Suite",
            "Nmap",
            "Python",
            "ISO 27001",
            "TCP/IP",
        ),
        ("OSCP", "CISSP", "CompTIA Security+"),
        "Security analyst with SOC, incident-response and penetration-testing experience in regulated industries.",
        ("SIEM", "MITRE ATT&CK", "ISO 27001", "TCP/IP", "OSCP"),
    ),
)
PROFILE_BY_KEY = {p.key: p for p in PROFILES}


def _ascii(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", text) if c.isascii() and (c.isalnum() or c in "-")
    ).lower()


def make_persona(profile_key: str, index: int) -> Persona:
    """Deterministic fictional candidate number ``index`` for a profile."""
    prof = PROFILE_BY_KEY[profile_key]
    rnd = random.Random(f"{profile_key}:{index}")
    first, last = rnd.choice(FIRST), rnd.choice(LAST)
    name = f"{first} {last}"
    domain = DOMAINS[index % 3]
    email = f"{_ascii(first)}.{_ascii(last)}@{domain}"
    if rnd.random() < 0.5:
        phone = f"+1 555-01{rnd.randint(0, 99):02d}"
    else:
        phone = f"+44 20 7946 0{rnd.randint(0, 999):03d}"
    cities = list(prof.cities)
    rnd.shuffle(cities)
    titles = list(prof.titles)
    rnd.shuffle(titles)
    orgs = list(prof.orgs)
    rnd.shuffle(orgs)
    bullets = list(prof.bullets)
    rnd.shuffle(bullets)
    end_year = 2026 - rnd.randint(0, 1)
    y2 = end_year - rnd.randint(2, 4)
    y1 = y2 - rnd.randint(2, 4)
    m1, m2 = rnd.choice(MONTHS), rnd.choice(MONTHS)
    jobs = (
        Job(titles[0], orgs[0], cities[0], f"{m2} {y2}", "Present", tuple(bullets[0:3])),
        Job(
            titles[1],
            orgs[1],
            cities[1],
            f"{m1} {y1}",
            f"{rnd.choice(MONTHS)} {y2}",
            tuple(bullets[3:5]),
        ),
    )
    degrees = list(prof.degrees)
    edu_end = y1 - rnd.randint(0, 2)
    education = tuple(
        Education(deg, inst, str(edu_end - 3 - 3 * i), str(edu_end - 3 * i))
        for i, (deg, inst) in enumerate(degrees[: 1 + (index % 2)])
    )
    skills = list(prof.skills)
    rnd.shuffle(skills)
    langs = rnd.sample(LANGUAGES, 2)
    handle = f"{_ascii(first)}-{_ascii(last)}"
    links = (
        (f"linkedin.com/in/{handle}-example", f"https://linkedin.com/in/{handle}-example"),
        (f"{handle}.{domain}", f"https://{handle}.{domain}"),
    )[: 1 + (index % 2)]
    return Persona(
        key=f"{profile_key}{index:02d}",
        domain=prof.domain,
        name=name,
        title=titles[0],
        email=email,
        phone=phone,
        location=cities[0],
        links=links,
        summary=prof.summary,
        jobs=jobs,
        education=education,
        skills=tuple(skills[:7]),
        certifications=tuple(prof.certifications[: 2 + (index % 2)]),
        languages=tuple(langs),
        technical_terms=prof.technical_terms,
    )
