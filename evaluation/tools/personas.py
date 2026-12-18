"""Synthetic CV content. Every person, organisation and contact detail is fictional.

* E-mail domains are reserved example domains (example.com/.org/.net, RFC 2606).
* Phone numbers use ranges reserved for fiction: +1 555-01xx (NANP) and
  +44 20 7946 0xxx (Ofcom drama numbers).
* Organisation names are invented.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Job:
    title: str
    org: str
    location: str
    start: str
    end: str
    bullets: tuple[str, ...]


@dataclass(frozen=True)
class Education:
    degree: str
    institution: str
    start: str
    end: str
    detail: str = ""


@dataclass(frozen=True)
class Persona:
    key: str
    domain: str
    name: str
    title: str
    email: str
    phone: str
    location: str
    links: tuple[tuple[str, str], ...]  # (display text, url)
    summary: str
    jobs: tuple[Job, ...]
    education: tuple[Education, ...]
    skills: tuple[str, ...]
    certifications: tuple[str, ...]
    languages: tuple[str, ...]
    technical_terms: tuple[str, ...] = field(default_factory=tuple)


PERSONAS: tuple[Persona, ...] = (
    Persona(
        key="swe",
        domain="software_engineering",
        name="Jordan Ellison",
        title="Senior Software Engineer",
        email="jordan.ellison@example.com",
        phone="+1 555-0142",
        location="Austin, TX",
        links=(
            ("github.com/jellison-dev", "https://github.com/jellison-dev"),
            ("jellison.example.org", "https://jellison.example.org"),
        ),
        summary="Backend engineer with 8 years of experience building distributed services in C#, .NET and Node.js, with a focus on reliability and CI/CD automation.",
        jobs=(
            Job(
                "Senior Software Engineer",
                "Northwind Cloud Systems",
                "Austin, TX",
                "Mar 2020",
                "Present",
                (
                    "Led migration of 14 ASP.NET services to .NET 8 and Kubernetes, cutting deployment time by 60%.",
                    "Designed a REST API gateway handling 4,000 requests per second with PostgreSQL and Redis.",
                    "Introduced CI/CD pipelines with GitHub Actions and automated contract tests.",
                ),
            ),
            Job(
                "Software Engineer",
                "Brightline Logistics",
                "Dallas, TX",
                "Jun 2016",
                "Feb 2020",
                (
                    "Built Node.js and React.js tooling for warehouse routing.",
                    "Maintained C++ telemetry agents communicating over TCP/IP.",
                ),
            ),
        ),
        education=(
            Education(
                "BSc Computer Science",
                "University of Westbrook",
                "2012",
                "2016",
                "First-class honours",
            ),
        ),
        skills=(
            "C#",
            ".NET",
            "ASP.NET",
            "C++",
            "Node.js",
            "React.js",
            "Next.js",
            "PostgreSQL",
            "AWS",
            "Kubernetes",
            "CI/CD",
            "TCP/IP",
        ),
        certifications=("AWS Certified Solutions Architect - Associate",),
        languages=("English (native)", "Spanish (B2)"),
        technical_terms=(
            "C#",
            ".NET",
            "ASP.NET",
            "C++",
            "Node.js",
            "React.js",
            "Next.js",
            "CI/CD",
            "TCP/IP",
            "REST API",
            "PostgreSQL",
            "AWS",
        ),
    ),
    Persona(
        key="data",
        domain="data_science",
        name="Priya Raman-Okafor",
        title="Data Scientist",
        email="priya.raman@example.net",
        phone="+44 20 7946 0123",
        location="Manchester, UK",
        links=(
            (
                "linkedin.com/in/priya-raman-example",
                "https://www.linkedin.com/in/priya-raman-example",
            ),
        ),
        summary="Data scientist specialising in forecasting and causal inference with Python 3.11, SQL and Spark for retail and energy clients.",
        jobs=(
            Job(
                "Data Scientist",
                "Meridian Analytics Ltd",
                "Manchester",
                "Sep 2021",
                "Present",
                (
                    "Built demand-forecasting models in Python 3.11 and scikit-learn that reduced stock-outs by 18%.",
                    "Deployed models on Azure ML with MLflow tracking and automated retraining.",
                    "Ran A/B tests and uplift analyses for 3 national retail campaigns.",
                ),
            ),
            Job(
                "Junior Data Analyst",
                "Pennine Energy Co.",
                "Leeds",
                "Jul 2019",
                "Aug 2021",
                (
                    "Automated reporting with SQL, Power BI and dbt.",
                    "Cleaned smart-meter data sets of 2 billion rows using PySpark.",
                ),
            ),
        ),
        education=(
            Education(
                "MSc Data Science", "University of Calderbridge", "2018", "2019", "Distinction"
            ),
            Education("BSc Mathematics", "University of Calderbridge", "2015", "2018"),
        ),
        skills=(
            "Python 3.11",
            "SQL",
            "scikit-learn",
            "PySpark",
            "Azure ML",
            "MLflow",
            "Power BI",
            "dbt",
            "A/B testing",
        ),
        certifications=("Microsoft Certified: Azure Data Scientist Associate",),
        languages=("English (native)", "Tamil (fluent)"),
        technical_terms=("Python 3.11", "scikit-learn", "PySpark", "A/B", "MLflow", "Power BI"),
    ),
    Persona(
        key="nurse",
        domain="healthcare",
        name="Sam Whitcombe",
        title="Registered Nurse (Critical Care)",
        email="s.whitcombe@example.org",
        phone="+44 20 7946 0456",
        location="Bristol, UK",
        links=(),
        summary="Registered nurse with 6 years in adult intensive care, experienced in ventilated patients, sepsis management and mentoring student nurses.",
        jobs=(
            Job(
                "Senior Staff Nurse, ICU",
                "Avonmere General Hospital",
                "Bristol",
                "Apr 2021",
                "Present",
                (
                    "Care for up to 2 ventilated patients per shift in a 24-bed intensive care unit.",
                    "Lead the unit's sepsis audit; compliance with the 1-hour bundle rose to 92%.",
                    "Mentor 6 student nurses per year as a practice assessor.",
                ),
            ),
            Job(
                "Staff Nurse",
                "Severnside Community Hospital",
                "Gloucester",
                "Sep 2018",
                "Mar 2021",
                (
                    "Delivered post-operative care on a 30-bed surgical ward.",
                    "Administered IV therapy and managed central venous catheters.",
                ),
            ),
        ),
        education=(
            Education("BSc (Hons) Adult Nursing", "University of the Severn", "2015", "2018"),
        ),
        skills=(
            "Critical care",
            "Mechanical ventilation",
            "Sepsis management",
            "IV therapy",
            "Patient assessment (NEWS2)",
            "Clinical audit",
        ),
        certifications=("Advanced Life Support (ALS)", "NMC registration 18A1234E"),
        languages=("English (native)", "Welsh (basic)"),
        technical_terms=("NEWS2", "ALS", "ICU", "IV therapy"),
    ),
    Persona(
        key="acct",
        domain="finance",
        name="Marta Kowalczyk",
        title="Chartered Accountant",
        email="marta.kowalczyk@example.com",
        phone="+1 555-0177",
        location="Chicago, IL",
        links=(("marta-kowalczyk.example.com", "https://marta-kowalczyk.example.com"),),
        summary="ACCA-qualified accountant with expertise in IFRS 16 lease accounting, consolidation and SAP S/4HANA migrations.",
        jobs=(
            Job(
                "Senior Financial Accountant",
                "Lakeshore Industrial Group",
                "Chicago, IL",
                "Jan 2020",
                "Present",
                (
                    "Own the month-end close for 9 entities and the IFRS 16 lease register.",
                    "Led the finance workstream of the SAP S/4HANA migration.",
                    "Reduced the close cycle from 8 to 5 working days.",
                ),
            ),
            Job(
                "Audit Associate",
                "Harrow & Vance LLP",
                "Milwaukee, WI",
                "Sep 2016",
                "Dec 2019",
                (
                    "Audited manufacturing and retail clients with revenues up to $400m.",
                    "Tested internal controls under SOX 404.",
                ),
            ),
        ),
        education=(Education("BA Accounting and Finance", "Lakeview University", "2013", "2016"),),
        skills=(
            "IFRS 16",
            "US GAAP",
            "Consolidation",
            "SAP S/4HANA",
            "SOX 404",
            "Excel (VBA)",
            "Power Query",
        ),
        certifications=("ACCA", "CPA (Illinois)"),
        languages=("English (fluent)", "Polish (native)"),
        technical_terms=("IFRS 16", "US GAAP", "SAP S/4HANA", "SOX 404", "Excel (VBA)"),
    ),
    Persona(
        key="mkt",
        domain="marketing",
        name="Léa Fontaine",
        title="Digital Marketing Manager",
        email="lea.fontaine@example.net",
        phone="+1 555-0118",
        location="Montréal, QC",
        links=(
            (
                "linkedin.com/in/lea-fontaine-example",
                "https://www.linkedin.com/in/lea-fontaine-example",
            ),
        ),
        summary="Marketing manager with 7 years leading B2B demand generation, SEO/SEM and marketing automation in HubSpot and Salesforce.",
        jobs=(
            Job(
                "Digital Marketing Manager",
                "Copperleaf Software",
                "Montréal, QC",
                "May 2021",
                "Present",
                (
                    "Grew marketing-qualified leads by 74% year over year through SEO/SEM and webinars.",
                    "Managed a CAD $1.2m annual budget across Google Ads and LinkedIn.",
                    "Implemented lead scoring in HubSpot synced with Salesforce.",
                ),
            ),
            Job(
                "Marketing Specialist",
                "Atelier Nord Agency",
                "Québec City, QC",
                "Aug 2017",
                "Apr 2021",
                (
                    "Produced bilingual campaigns for 12 consumer brands.",
                    "Reported on campaign ROI with Google Analytics 4.",
                ),
            ),
        ),
        education=(Education("BCom Marketing", "Université du Saint-Laurent", "2013", "2017"),),
        skills=(
            "SEO/SEM",
            "HubSpot",
            "Salesforce",
            "Google Ads",
            "Google Analytics 4",
            "Content strategy",
            "A/B testing",
        ),
        certifications=("HubSpot Marketing Hub Certification", "Google Ads Search Certification"),
        languages=("French (native)", "English (C2)"),
        technical_terms=("SEO/SEM", "HubSpot", "Google Analytics 4", "B2B"),
    ),
    Persona(
        key="civil",
        domain="civil_engineering",
        name="Tomasz Brennan",
        title="Civil Engineer (Structures)",
        email="t.brennan@example.org",
        phone="+44 20 7946 0789",
        location="Dublin, Ireland",
        links=(),
        summary="Chartered structural engineer designing bridges and multi-storey concrete frames to Eurocode 2, with BIM coordination in Revit and AutoCAD Civil 3D.",
        jobs=(
            Job(
                "Structural Engineer",
                "Liffey Consulting Engineers",
                "Dublin",
                "Feb 2019",
                "Present",
                (
                    "Designed post-tensioned slabs for a 14-storey residential block to Eurocode 2.",
                    "Coordinated federated BIM models in Revit across 5 design disciplines.",
                    "Supervised site inspections and prepared ISO 9001 quality records.",
                ),
            ),
            Job(
                "Graduate Engineer",
                "Shannon Infrastructure Partners",
                "Limerick",
                "Sep 2016",
                "Jan 2019",
                (
                    "Assessed 30 masonry arch bridges using finite-element analysis.",
                    "Produced drainage layouts in AutoCAD Civil 3D.",
                ),
            ),
        ),
        education=(
            Education(
                "MEng Civil and Structural Engineering", "Trinity Vale University", "2011", "2016"
            ),
        ),
        skills=(
            "Eurocode 2",
            "Revit",
            "AutoCAD Civil 3D",
            "Finite-element analysis",
            "Post-tensioned concrete",
            "ISO 9001",
        ),
        certifications=("Chartered Engineer (CEng)",),
        languages=("English (native)", "Polish (conversational)"),
        technical_terms=("Eurocode 2", "AutoCAD Civil 3D", "ISO 9001", "Revit"),
    ),
    Persona(
        key="teach",
        domain="education",
        name="Amara Nwosu",
        title="Secondary Science Teacher",
        email="amara.nwosu@example.com",
        phone="+44 20 7946 0611",
        location="Leicester, UK",
        links=(),
        summary="Qualified physics and chemistry teacher (QTS) with 5 years teaching GCSE and A-level, leading STEM outreach and data-informed intervention.",
        jobs=(
            Job(
                "Teacher of Science",
                "Riverside Academy",
                "Leicester",
                "Sep 2020",
                "Present",
                (
                    "Teach physics and chemistry to 180 students across Key Stages 3-5.",
                    "Raised the A-level physics pass rate at grades A*-B from 48% to 66%.",
                    "Coordinate the STEM club and an annual robotics competition.",
                ),
            ),
            Job(
                "Trainee Teacher",
                "Charnwood High School",
                "Loughborough",
                "Sep 2019",
                "Jul 2020",
                ("Completed PGCE placements in two comprehensive schools.",),
            ),
        ),
        education=(
            Education("PGCE Secondary Science", "University of East Mercia", "2019", "2020"),
            Education("BSc Physics", "University of East Mercia", "2016", "2019"),
        ),
        skills=(
            "Curriculum planning",
            "GCSE and A-level physics",
            "Assessment for learning",
            "Safeguarding",
            "Google Classroom",
        ),
        certifications=("Qualified Teacher Status (QTS)", "DBS check (enhanced)"),
        languages=("English (native)", "Igbo (fluent)"),
        technical_terms=("QTS", "PGCE", "GCSE", "A-level", "A*-B"),
    ),
    Persona(
        key="hr",
        domain="human_resources",
        name="Daniel Ortega",
        title="HR Business Partner",
        email="daniel.ortega@example.net",
        phone="+1 555-0193",
        location="Phoenix, AZ",
        links=(
            (
                "linkedin.com/in/daniel-ortega-hr-example",
                "https://www.linkedin.com/in/daniel-ortega-hr-example",
            ),
        ),
        summary="SHRM-CP certified HR business partner supporting 900 employees across operations and engineering, focused on workforce planning and employee relations.",
        jobs=(
            Job(
                "HR Business Partner",
                "Sonoran Manufacturing Inc.",
                "Phoenix, AZ",
                "Jan 2021",
                "Present",
                (
                    "Partner with 6 directors on organisation design and workforce planning.",
                    "Reduced voluntary turnover from 21% to 14% through stay interviews and career paths.",
                    "Implemented Workday performance management for 900 employees.",
                ),
            ),
            Job(
                "HR Generalist",
                "Desert Bloom Health",
                "Tucson, AZ",
                "Jun 2017",
                "Dec 2020",
                (
                    "Handled employee-relations cases and FMLA administration.",
                    "Ran onboarding for 250 new hires per year.",
                ),
            ),
        ),
        education=(
            Education("BS Human Resource Management", "Arizona Mesa University", "2013", "2017"),
        ),
        skills=(
            "Workforce planning",
            "Employee relations",
            "Workday HCM",
            "FMLA/ADA compliance",
            "Compensation benchmarking",
        ),
        certifications=("SHRM-CP",),
        languages=("English (native)", "Spanish (native)"),
        technical_terms=("SHRM-CP", "Workday HCM", "FMLA/ADA"),
    ),
    Persona(
        key="mech",
        domain="mechanical_engineering",
        name="Henrik Solberg",
        title="Mechanical Design Engineer",
        email="henrik.solberg@example.org",
        phone="+1 555-0165",
        location="Detroit, MI",
        links=(("solberg-portfolio.example.com", "https://solberg-portfolio.example.com"),),
        summary="Mechanical engineer with 9 years in automotive thermal systems, skilled in SolidWorks, ANSYS Fluent CFD and GD&T per ASME Y14.5.",
        jobs=(
            Job(
                "Senior Mechanical Design Engineer",
                "Great Lakes Thermal Systems",
                "Detroit, MI",
                "Aug 2019",
                "Present",
                (
                    "Designed EV battery cooling plates, lowering peak cell temperature by 7 °C.",
                    "Ran ANSYS Fluent CFD studies and correlated them with rig tests to within ±5%.",
                    "Released drawings with GD&T per ASME Y14.5 to 4 tier-1 suppliers.",
                ),
            ),
            Job(
                "Design Engineer",
                "Huron Axle Components",
                "Toledo, OH",
                "Jul 2015",
                "Jul 2019",
                (
                    "Owned DFMEA for an e-axle housing programme.",
                    "Cut prototype lead time by 30% using 3D-printed fixtures.",
                ),
            ),
        ),
        education=(
            Education(
                "MSc Mechanical Engineering", "Northfield Institute of Technology", "2013", "2015"
            ),
        ),
        skills=(
            "SolidWorks",
            "ANSYS Fluent",
            "GD&T (ASME Y14.5)",
            "DFMEA",
            "Thermal management",
            "MATLAB/Simulink",
        ),
        certifications=("Certified SolidWorks Professional (CSWP)",),
        languages=("English (fluent)", "Norwegian (native)"),
        technical_terms=(
            "ANSYS Fluent",
            "GD&T",
            "ASME Y14.5",
            "DFMEA",
            "MATLAB/Simulink",
            "±5%",
            "7 °C",
        ),
    ),
    Persona(
        key="legal",
        domain="legal",
        name="Grace Adeyemi-Hart",
        title="Senior Paralegal",
        email="grace.adeyemi@example.com",
        phone="+44 20 7946 0952",
        location="London, UK",
        links=(),
        summary="Senior paralegal in commercial litigation with e-disclosure expertise (Relativity) and experience supporting High Court proceedings.",
        jobs=(
            Job(
                "Senior Paralegal",
                "Ashby Rowe LLP",
                "London",
                "Mar 2020",
                "Present",
                (
                    "Manage e-disclosure for cases with up to 1.4 million documents in Relativity.",
                    "Prepare trial bundles and witness statements for High Court hearings.",
                    "Supervise 3 junior paralegals and a document-review team.",
                ),
            ),
            Job(
                "Paralegal",
                "Fenwick Lane Solicitors",
                "Reading",
                "Oct 2017",
                "Feb 2020",
                (
                    "Supported property litigation and lease renewals under the Landlord and Tenant Act 1954.",
                ),
            ),
        ),
        education=(Education("LLB Law", "University of Kingsmere", "2014", "2017", "2:1"),),
        skills=(
            "Commercial litigation",
            "E-disclosure",
            "Relativity",
            "Trial bundles",
            "Legal research (Westlaw)",
        ),
        certifications=("CILEx Level 3 Diploma",),
        languages=("English (native)", "Yoruba (conversational)"),
        technical_terms=("Relativity", "Westlaw", "CILEx", "LLB"),
    ),
    Persona(
        key="logi",
        domain="logistics",
        name="Chen Wei-Lin",
        title="Logistics Coordinator",
        email="chen.weilin@example.net",
        phone="+1 555-0131",
        location="Seattle, WA",
        links=(),
        summary="Logistics coordinator managing ocean and air freight for consumer electronics, skilled in SAP EWM, Incoterms 2020 and customs compliance.",
        jobs=(
            Job(
                "Logistics Coordinator",
                "Cascadia Freight Partners",
                "Seattle, WA",
                "Apr 2021",
                "Present",
                (
                    "Coordinate 120 inbound containers per month from Asia under Incoterms 2020.",
                    "Configured SAP EWM wave picking, improving dock-to-stock time by 22%.",
                    "Prepared ISF and customs entries with zero penalties in 2023.",
                ),
            ),
            Job(
                "Warehouse Supervisor",
                "Puget Distribution Co.",
                "Tacoma, WA",
                "May 2018",
                "Mar 2021",
                ("Led a team of 15 across two shifts with 99.6% inventory accuracy.",),
            ),
        ),
        education=(
            Education("BA Supply Chain Management", "Evergreen Coast University", "2014", "2018"),
        ),
        skills=(
            "SAP EWM",
            "Incoterms 2020",
            "Customs compliance (ISF)",
            "Freight forwarding",
            "Lean / 5S",
        ),
        certifications=("APICS CLTD",),
        languages=("English (fluent)", "Mandarin (native)"),
        technical_terms=("SAP EWM", "Incoterms 2020", "ISF", "APICS CLTD", "5S"),
    ),
    Persona(
        key="ux",
        domain="design",
        name="Noor Haddad",
        title="Senior UX Designer",
        email="noor.haddad@example.org",
        phone="+1 555-0108",
        location="Denver, CO",
        links=(
            ("noorhaddad.example.com", "https://noorhaddad.example.com"),
            ("dribbble.com/noor-example", "https://dribbble.com/noor-example"),
        ),
        summary="Product designer with 7 years designing B2B SaaS, accessible design systems (WCAG 2.2 AA) and research-led prototypes in Figma.",
        jobs=(
            Job(
                "Senior UX Designer",
                "Summitline SaaS",
                "Denver, CO",
                "Jun 2020",
                "Present",
                (
                    "Built a Figma design system of 140 components meeting WCAG 2.2 AA.",
                    "Ran 60+ usability sessions that informed a checkout redesign (+11% conversion).",
                    "Partnered with engineers on React design tokens.",
                ),
            ),
            Job(
                "UX/UI Designer",
                "Foothill Digital Studio",
                "Boulder, CO",
                "Jan 2017",
                "May 2020",
                ("Designed mobile apps for 9 clients from discovery to launch.",),
            ),
        ),
        education=(
            Education("BFA Interaction Design", "Rocky Plains College of Art", "2012", "2016"),
        ),
        skills=(
            "Figma",
            "Design systems",
            "WCAG 2.2 AA",
            "Usability testing",
            "Prototyping",
            "UX/UI",
        ),
        certifications=("NN/g UX Certification",),
        languages=("English (fluent)", "Arabic (native)"),
        technical_terms=("WCAG 2.2 AA", "UX/UI", "NN/g", "Figma"),
    ),
)

BY_KEY = {p.key: p for p in PERSONAS}
