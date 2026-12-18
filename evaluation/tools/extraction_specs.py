"""Vocabulary for the synthetic Phase 3 extraction dataset (all content fictional).

Independence: this module is written separately from the extraction engine. Gold labels
come from the structured specs built with these tables, never from the engine. Surface
forms are this module's own lists: some are deliberately NOT taxonomy aliases, so a
missed alias is a real recall error, not an artefact.

Split pools: heading variants, bullet phrasings, header layouts and date formats are
partly split-specific (``dev``/``val``/``test``), so the held-out split contains
layouts and wording the engine was not developed against.
"""

from __future__ import annotations

# ---------------------------------------------------------------------- skills
# skill_id -> surface forms (first = most common). ``oot:`` = out of taxonomy.
SURFACES: dict[str, list[str]] = {
    # software / data / devops
    "skill:python": ["Python", "Python 3"], "skill:java": ["Java"], "skill:javascript": ["JavaScript", "JS"],
    "skill:typescript": ["TypeScript"], "skill:react": ["React", "React.js", "ReactJS"],
    "skill:nodejs": ["Node.js", "NodeJS"], "skill:django": ["Django"], "skill:spring_boot": ["Spring Boot"],
    "skill:postgresql": ["PostgreSQL", "Postgres"], "skill:mongodb": ["MongoDB"], "skill:docker": ["Docker"],
    "skill:kubernetes": ["Kubernetes", "K8s"], "skill:aws": ["AWS", "Amazon Web Services"], "skill:git": ["Git"],
    "skill:rest_api": ["REST APIs", "RESTful APIs"], "skill:microservices": ["microservices"],
    "skill:graphql": ["GraphQL"], "skill:redis": ["Redis"], "skill:ci_cd": ["CI/CD"],
    "skill:unit_testing": ["unit testing"], "skill:sql": ["SQL"], "skill:pandas": ["pandas", "Pandas"],
    "skill:numpy": ["NumPy"], "skill:scikit_learn": ["scikit-learn", "sklearn"], "skill:tensorflow": ["TensorFlow"],
    "skill:pytorch": ["PyTorch"], "skill:tableau": ["Tableau"], "skill:power_bi": ["Power BI", "PowerBI"],
    "skill:statistics": ["statistics", "statistical analysis"], "skill:machine_learning": ["machine learning"],
    "skill:spark": ["Apache Spark", "PySpark"], "skill:airflow": ["Apache Airflow"], "skill:snowflake": ["Snowflake"],
    "skill:jupyter": ["Jupyter"], "skill:data_visualization": ["data visualisation", "data visualization"],
    "skill:a_b_testing": ["A/B testing"], "skill:r_lang": ["R programming"], "skill:azure": ["Azure", "Microsoft Azure"],
    "skill:gcp": ["GCP", "Google Cloud Platform"], "skill:terraform": ["Terraform"], "skill:ansible": ["Ansible"],
    "skill:helm": ["Helm charts"], "skill:jenkins": ["Jenkins"], "skill:github_actions": ["GitHub Actions"],
    "skill:linux": ["Linux"], "skill:bash": ["Bash", "shell scripting"], "skill:prometheus": ["Prometheus"],
    "skill:grafana": ["Grafana"], "skill:nginx": ["Nginx", "NGINX"], "skill:tcp_ip": ["TCP/IP"],
    "skill:cybersecurity": ["cybersecurity", "cyber security"], "skill:oauth": ["OAuth 2.0", "OAuth"],
    "skill:windows_server": ["Windows Server"], "skill:selenium": ["Selenium"],
    # office / business tools
    "skill:excel": ["Microsoft Excel", "MS Excel", "Excel"], "skill:word": ["Microsoft Word", "MS Word"],
    "skill:powerpoint": ["PowerPoint", "MS PowerPoint"], "skill:ms_office": ["Microsoft Office", "MS Office"],
    "skill:outlook": ["Microsoft Outlook", "Outlook"], "skill:google_workspace": ["Google Workspace", "G Suite"],
    "skill:sap": ["SAP"], "skill:quickbooks": ["QuickBooks"], "skill:xero": ["Xero"], "skill:salesforce": ["Salesforce"],
    "skill:hubspot": ["HubSpot"], "skill:zendesk": ["Zendesk"], "skill:canva": ["Canva"],
    "skill:adobe_photoshop": ["Adobe Photoshop", "Photoshop"], "skill:google_analytics": ["Google Analytics"],
    "skill:google_ads": ["Google Ads"], "skill:wordpress": ["WordPress"], "skill:workday": ["Workday"],
    "skill:hris": ["HRIS"], "skill:ehr": ["electronic health records", "EHR systems"], "skill:wms": ["warehouse management systems"],
    "skill:moodle": ["Moodle"], "skill:opera_pms": ["Opera PMS"], "skill:autocad": ["AutoCAD"],
    "skill:solidworks": ["SolidWorks"], "skill:matlab": ["MATLAB"], "skill:jira": ["Jira"],
    # domain skills
    "skill:financial_reporting": ["financial reporting"], "skill:reconciliation": ["bank reconciliations", "account reconciliation"],
    "skill:accounts_payable": ["accounts payable"], "skill:accounts_receivable": ["accounts receivable"],
    "skill:bookkeeping": ["bookkeeping"], "skill:ifrs": ["IFRS"], "skill:taxation": ["taxation", "tax compliance"],
    "skill:auditing": ["auditing", "internal audit"], "skill:budgeting": ["budgeting"], "skill:forecasting": ["forecasting"],
    "skill:cost_accounting": ["cost accounting"], "skill:financial_analysis": ["financial analysis"],
    "skill:credit_analysis": ["credit analysis"], "skill:kyc": ["KYC"], "skill:aml": ["AML", "anti-money laundering"],
    "skill:loan_processing": ["loan processing"], "skill:retail_banking": ["retail banking"], "skill:treasury": ["treasury operations"],
    "skill:risk_management": ["risk management"], "skill:seo": ["SEO", "search engine optimisation"], "skill:sem": ["SEM"],
    "skill:content_marketing": ["content marketing"], "skill:social_media_marketing": ["social media marketing"],
    "skill:email_marketing": ["email marketing"], "skill:copywriting": ["copywriting"], "skill:market_research": ["market research"],
    "skill:brand_management": ["brand management"], "skill:recruitment": ["recruitment", "talent acquisition"],
    "skill:onboarding": ["employee onboarding"], "skill:payroll": ["payroll", "payroll processing"],
    "skill:performance_management": ["performance management"], "skill:employee_relations": ["employee relations"],
    "skill:labour_law": ["labour law"], "skill:training_development": ["training and development"],
    "skill:compensation_benefits": ["compensation and benefits"], "skill:patient_care": ["patient care"],
    "skill:medication_administration": ["medication administration"], "skill:infection_control": ["infection control"],
    "skill:wound_care": ["wound care"], "skill:vital_signs": ["vital signs monitoring"],
    "skill:clinical_documentation": ["clinical documentation"], "skill:triage": ["triage"], "skill:phlebotomy": ["phlebotomy"],
    "skill:lesson_planning": ["lesson planning"], "skill:curriculum_development": ["curriculum development"],
    "skill:classroom_management": ["classroom management"], "skill:student_assessment": ["student assessment"],
    "skill:elearning": ["e-learning"], "skill:special_education": ["special education"],
    "skill:supply_chain_management": ["supply chain management"], "skill:procurement": ["procurement"],
    "skill:inventory_management": ["inventory management", "inventory control"], "skill:warehouse_management": ["warehouse management"],
    "skill:logistics_planning": ["logistics planning"], "skill:fleet_management": ["fleet management"],
    "skill:demand_planning": ["demand planning"], "skill:import_export": ["import and export documentation"],
    "skill:data_entry": ["data entry"], "skill:calendar_management": ["calendar management", "diary management"],
    "skill:office_administration": ["office administration"], "skill:records_management": ["records management"],
    "skill:customer_service": ["customer service"], "skill:complaint_handling": ["complaint handling"],
    "skill:call_centre": ["call centre operations", "call center operations"], "skill:crm": ["CRM", "CRM software"],
    "skill:food_safety": ["food safety", "HACCP"], "skill:front_office": ["front office operations"],
    "skill:guest_relations": ["guest relations"], "skill:housekeeping": ["housekeeping"], "skill:event_planning": ["event planning"],
    "skill:food_and_beverage": ["food and beverage service"], "skill:revenue_management": ["revenue management"],
    "skill:hvac": ["HVAC"], "skill:plc_programming": ["PLC programming"], "skill:electrical_design": ["electrical design"],
    "skill:preventive_maintenance": ["preventive maintenance"], "skill:quality_control": ["quality control"],
    "skill:lean_manufacturing": ["lean manufacturing"], "skill:six_sigma": ["Six Sigma"],
    "skill:health_and_safety": ["health and safety"], "skill:project_management": ["project management"],
    "skill:agile": ["Agile"], "skill:scrum": ["Scrum"],
    # soft skills (claims)
    "skill:communication": ["communication"], "skill:teamwork": ["teamwork"], "skill:problem_solving": ["problem-solving", "problem solving"],
    "skill:time_management": ["time management"], "skill:attention_to_detail": ["attention to detail"],
    "skill:adaptability": ["adaptability"],
    # out of taxonomy (real skills the curated taxonomy does not contain)
    "oot:quarkus": ["Quarkus"], "oot:pulumi": ["Pulumi"], "oot:zoho_books": ["Zoho Books"], "oot:mailchimp": ["Mailchimp"],
    "oot:cerner": ["Cerner"], "oot:odoo": ["Odoo"], "oot:blackboard": ["Blackboard"], "oot:tally": ["Tally ERP"],
    "oot:kibana": ["Kibana"], "oot:svelte": ["Svelte"], "oot:hootsuite": ["Hootsuite"], "oot:bamboohr": ["BambooHR"],
    "oot:asana": ["Asana"], "oot:trello": ["Trello"],
}  # fmt: skip

# ---------------------------------------------------------------------- domains
DOMAINS: dict[str, dict[str, object]] = {
    "software": {
        "titles": ["Software Engineer", "Backend Developer", "Full Stack Developer", "Software Developer"],
        "skills": ["skill:python", "skill:java", "skill:javascript", "skill:typescript", "skill:react", "skill:nodejs",
                   "skill:django", "skill:spring_boot", "skill:postgresql", "skill:mongodb", "skill:docker",
                   "skill:kubernetes", "skill:aws", "skill:git", "skill:rest_api", "skill:microservices",
                   "skill:graphql", "skill:redis", "skill:ci_cd", "skill:unit_testing"],
        "oot": ["oot:quarkus", "oot:svelte", "oot:trello"],
        "fields": ["Computer Science", "Software Engineering", "Information Technology"],
        "certs": [("AWS Certified Developer – Associate", "Amazon Web Services", "skill:aws"),
                  ("Oracle Certified Professional, Java SE 11 Developer", "Oracle", "skill:java")],
        "employers": ["Bluewave Software (Pvt) Ltd", "Northstar Digital", "Kandy Code Labs", "Brightpath Technologies Ltd"],
    },
    "data": {
        "titles": ["Data Analyst", "Data Scientist", "Business Intelligence Analyst", "Data Engineer"],
        "skills": ["skill:python", "skill:sql", "skill:pandas", "skill:numpy", "skill:scikit_learn", "skill:tensorflow",
                   "skill:pytorch", "skill:tableau", "skill:power_bi", "skill:statistics", "skill:machine_learning",
                   "skill:spark", "skill:airflow", "skill:snowflake", "skill:jupyter", "skill:data_visualization",
                   "skill:a_b_testing", "skill:r_lang"],
        "oot": ["oot:kibana", "oot:asana"],
        "fields": ["Data Science", "Statistics", "Mathematics"],
        "certs": [("Microsoft Certified: Power BI Data Analyst Associate", "Microsoft", "skill:power_bi"),
                  ("Tableau Desktop Specialist", "Tableau", "skill:tableau")],
        "employers": ["Lumen Insights", "Quantica Analytics (Pvt) Ltd", "Meridian Data Co.", "Ceylon Metrics Ltd"],
    },
    "devops": {
        "titles": ["DevOps Engineer", "Cloud Engineer", "Site Reliability Engineer", "Platform Engineer"],
        "skills": ["skill:aws", "skill:azure", "skill:gcp", "skill:terraform", "skill:ansible", "skill:docker",
                   "skill:kubernetes", "skill:helm", "skill:jenkins", "skill:github_actions", "skill:linux",
                   "skill:bash", "skill:prometheus", "skill:grafana", "skill:nginx", "skill:ci_cd", "skill:python"],
        "oot": ["oot:pulumi", "oot:kibana"],
        "fields": ["Computer Engineering", "Information Technology", "Computer Science"],
        "certs": [("Certified Kubernetes Administrator (CKA)", "The Linux Foundation", "skill:kubernetes"),
                  ("HashiCorp Certified: Terraform Associate", "HashiCorp", "skill:terraform")],
        "employers": ["Stratus Cloud Services", "Ironclad Infrastructure Ltd", "Skyline Hosting (Pvt) Ltd"],
    },
    "security": {
        "titles": ["Security Analyst", "Cybersecurity Engineer", "SOC Analyst", "Information Security Officer"],
        "skills": ["skill:cybersecurity", "skill:linux", "skill:tcp_ip", "skill:oauth", "skill:python", "skill:bash",
                   "skill:windows_server", "skill:azure", "skill:aws", "skill:risk_management"],
        "oot": ["oot:kibana"],
        "fields": ["Cyber Security", "Computer Science", "Information Systems"],
        "certs": [("CompTIA Security+", "CompTIA", "skill:cybersecurity"),
                  ("Certified Information Systems Security Professional (CISSP)", "ISC2", "skill:cybersecurity")],
        "employers": ["Sentinel Secure Systems", "Bastion Cyber Ltd", "Harbourgate Bank PLC"],
    },
    "accounting": {
        "titles": ["Accountant", "Accounts Executive", "Financial Accountant", "Assistant Accountant"],
        "skills": ["skill:excel", "skill:quickbooks", "skill:xero", "skill:sap", "skill:financial_reporting",
                   "skill:reconciliation", "skill:accounts_payable", "skill:accounts_receivable", "skill:bookkeeping",
                   "skill:ifrs", "skill:taxation", "skill:auditing", "skill:budgeting", "skill:forecasting",
                   "skill:cost_accounting"],
        "oot": ["oot:zoho_books", "oot:tally"],
        "fields": ["Accounting", "Accounting and Finance", "Business Administration"],
        "certs": [("ACCA Affiliate", "ACCA", None), ("Certificate in Accounting and Business (CAB)", "CA Sri Lanka", None)],
        "employers": ["Greenfield Holdings PLC", "Ashford & Co. Chartered Accountants", "Palmyra Traders (Pvt) Ltd"],
    },
    "banking": {
        "titles": ["Banking Associate", "Credit Officer", "Relationship Officer", "Branch Operations Executive"],
        "skills": ["skill:credit_analysis", "skill:kyc", "skill:aml", "skill:loan_processing", "skill:retail_banking",
                   "skill:treasury", "skill:excel", "skill:financial_analysis", "skill:risk_management",
                   "skill:ms_office", "skill:customer_service"],
        "oot": ["oot:asana"],
        "fields": ["Banking and Finance", "Finance", "Economics"],
        "certs": [("Diploma in Banking and Finance", "Institute of Bankers of Sri Lanka", None),
                  ("Certified AML Specialist (CAMS)", "ACAMS", "skill:aml")],
        "employers": ["Harbourgate Bank PLC", "Lotus Finance PLC", "Seaview Savings Bank"],
    },
    "marketing": {
        "titles": ["Digital Marketing Executive", "Marketing Coordinator", "Content Marketing Specialist", "Brand Executive"],
        "skills": ["skill:seo", "skill:sem", "skill:google_analytics", "skill:google_ads", "skill:content_marketing",
                   "skill:social_media_marketing", "skill:email_marketing", "skill:hubspot", "skill:canva",
                   "skill:adobe_photoshop", "skill:copywriting", "skill:market_research", "skill:brand_management",
                   "skill:wordpress"],
        "oot": ["oot:mailchimp", "oot:hootsuite"],
        "fields": ["Marketing", "Business Management", "Mass Communication"],
        "certs": [("Google Ads Search Certification", "Google", "skill:google_ads"),
                  ("HubSpot Content Marketing Certification", "HubSpot Academy", "skill:content_marketing")],
        "employers": ["Brightside Media", "Coral Bay Brands (Pvt) Ltd", "Mosaic Creative Agency"],
    },
    "hr": {
        "titles": ["HR Executive", "Human Resources Officer", "Talent Acquisition Specialist", "HR Generalist"],
        "skills": ["skill:recruitment", "skill:onboarding", "skill:payroll", "skill:performance_management",
                   "skill:employee_relations", "skill:labour_law", "skill:workday", "skill:hris",
                   "skill:training_development", "skill:compensation_benefits", "skill:excel"],
        "oot": ["oot:bamboohr"],
        "fields": ["Human Resource Management", "Business Administration", "Psychology"],
        "certs": [("CIPD Level 5 Associate Diploma in People Management", "CIPD", None),
                  ("SHRM Certified Professional (SHRM-CP)", "SHRM", None)],
        "employers": ["Evergreen Apparel (Pvt) Ltd", "Pinnacle People Solutions", "Riverstone Group PLC"],
    },
    "healthcare": {
        "titles": ["Registered Nurse", "Staff Nurse", "Clinical Nurse", "Healthcare Assistant"],
        "skills": ["skill:patient_care", "skill:medication_administration", "skill:infection_control", "skill:wound_care",
                   "skill:vital_signs", "skill:clinical_documentation", "skill:triage", "skill:phlebotomy", "skill:ehr"],
        "oot": ["oot:cerner"],
        "fields": ["Nursing", "Nursing Science", "Health Sciences"],
        "certs": [("Basic Life Support (BLS)", "American Heart Association", None),
                  ("Advanced Cardiovascular Life Support (ACLS)", "American Heart Association", None)],
        "employers": ["Greenleaf General Hospital", "Lakeside Medical Centre", "St. Aurelia Nursing Home"],
    },
    "education": {
        "titles": ["Teacher", "Primary School Teacher", "English Teacher", "Lecturer"],
        "skills": ["skill:lesson_planning", "skill:curriculum_development", "skill:classroom_management",
                   "skill:student_assessment", "skill:elearning", "skill:moodle", "skill:special_education",
                   "skill:ms_office", "skill:powerpoint"],
        "oot": ["oot:blackboard"],
        "fields": ["Education", "English Language", "Early Childhood Education"],
        "certs": [("Teaching Knowledge Test (TKT)", "Cambridge English", None),
                  ("Postgraduate Certificate in Education", "Open Learning Institute", None)],
        "employers": ["Hillcrest International School", "Sunrise College", "Maple Grove Academy"],
    },
    "logistics": {
        "titles": ["Logistics Coordinator", "Supply Chain Executive", "Procurement Officer", "Warehouse Supervisor"],
        "skills": ["skill:supply_chain_management", "skill:procurement", "skill:inventory_management",
                   "skill:warehouse_management", "skill:logistics_planning", "skill:fleet_management",
                   "skill:demand_planning", "skill:import_export", "skill:sap", "skill:wms", "skill:excel"],
        "oot": ["oot:odoo"],
        "fields": ["Logistics and Supply Chain Management", "Business Management", "Transport Management"],
        "certs": [("CIPS Level 4 Diploma in Procurement and Supply", "CIPS", "skill:procurement"),
                  ("Certified Supply Chain Professional (CSCP)", "ASCM", "skill:supply_chain_management")],
        "employers": ["Harbour Logistics PLC", "Swiftline Freight (Pvt) Ltd", "Eastport Distribution"],
    },
    "administration": {
        "titles": ["Administrative Assistant", "Office Administrator", "Executive Assistant", "Office Coordinator"],
        "skills": ["skill:data_entry", "skill:calendar_management", "skill:office_administration",
                   "skill:records_management", "skill:ms_office", "skill:excel", "skill:word", "skill:outlook",
                   "skill:google_workspace"],
        "oot": ["oot:trello", "oot:asana"],
        "fields": ["Business Administration", "Management", "Secretarial Studies"],
        "certs": [("Certified Administrative Professional (CAP)", "IAAP", None),
                  ("Microsoft Office Specialist: Excel Associate", "Microsoft", "skill:excel")],
        "employers": ["Crestview Holdings (Pvt) Ltd", "Willow & Partners", "Granite Property Services"],
    },
    "customer_service": {
        "titles": ["Customer Service Representative", "Customer Support Executive", "Call Centre Agent", "Client Service Officer"],
        "skills": ["skill:customer_service", "skill:complaint_handling", "skill:call_centre", "skill:zendesk",
                   "skill:salesforce", "skill:crm", "skill:data_entry", "skill:ms_office"],
        "oot": ["oot:hootsuite"],
        "fields": ["Business Management", "Marketing", "Management"],
        "certs": [("Customer Service Excellence Certificate", "Institute of Customer Service", "skill:customer_service")],
        "employers": ["Brightcall Contact Centre", "Union Telecom PLC", "Swiftserve Solutions"],
    },
    "hospitality": {
        "titles": ["Front Office Executive", "Guest Relations Officer", "Food and Beverage Supervisor", "Hotel Receptionist"],
        "skills": ["skill:food_safety", "skill:front_office", "skill:guest_relations", "skill:housekeeping",
                   "skill:event_planning", "skill:food_and_beverage", "skill:revenue_management", "skill:opera_pms"],
        "oot": ["oot:asana"],
        "fields": ["Hospitality Management", "Hotel Management", "Tourism Management"],
        "certs": [("Food Safety Level 2 Certificate", "Highfield Qualifications", "skill:food_safety")],
        "employers": ["Ocean Breeze Resort", "Grand Palms Hotel (Pvt) Ltd", "Hillside Retreat"],
    },
    "engineering": {
        "titles": ["Mechanical Engineer", "Electrical Engineer", "Maintenance Engineer", "Production Engineer"],
        "skills": ["skill:autocad", "skill:solidworks", "skill:plc_programming", "skill:hvac", "skill:electrical_design",
                   "skill:preventive_maintenance", "skill:quality_control", "skill:lean_manufacturing",
                   "skill:six_sigma", "skill:health_and_safety", "skill:matlab", "skill:project_management"],
        "oot": ["oot:odoo"],
        "fields": ["Mechanical Engineering", "Electrical Engineering", "Mechatronics"],
        "certs": [("Six Sigma Green Belt", "IASSC", "skill:six_sigma"),
                  ("NEBOSH International General Certificate", "NEBOSH", "skill:health_and_safety")],
        "employers": ["Titan Manufacturing (Pvt) Ltd", "Voltline Engineering", "Ceylon Steelworks PLC"],
    },
}  # fmt: skip

LEVELS = ["entry", "junior", "mid", "senior", "lead"]
LEVEL_PREFIX = {
    "entry": "Trainee",
    "junior": "Junior",
    "mid": "",
    "senior": "Senior",
    "lead": "Lead",
}

FIRST = ["Amaya", "Ravindu", "Tharushi", "Kasun", "Nethmi", "Dilan", "Ishara", "Sahan", "Priya", "Arjun",
         "Mei", "Tomas", "Leila", "Jonah", "Sara", "Omar", "Elena", "Ken", "Ruth", "Malik"]  # fmt: skip
LAST = ["Perera", "Fernando", "Silva", "Jayasinghe", "Wickramasinghe", "Bandara", "Rahman", "Okafor",
        "Lindqvist", "Moreau", "Tanaka", "Novak", "Haddad", "Castillo", "Mensah", "Kowalski"]  # fmt: skip
CITIES = ["Colombo", "Kandy", "Galle", "Negombo", "Kurunegala", "London", "Singapore", "Dubai"]
INSTITUTIONS = ["Westbrook University", "Colombo Institute of Technology", "Lakeside University",
                "Northfield Metropolitan University", "Southern Institute of Management", "Royal Hill University"]  # fmt: skip
SCHOOLS = [
    "Ananda Vidyalaya",
    "Hillwood College",
    "St. Mary's College",
    "Visakha Vidyalaya",
    "Trinity Grove College",
]

# ---------------------------------------------------------------------- split pools
HEADINGS: dict[str, dict[str, list[str]]] = {
    "summary": {"dev": ["Professional Summary", "Summary", "PROFILE"], "val": ["Career Objective", "About Me", "Profile"],
                "test": ["Personal Statement", "Career Summary", "OBJECTIVE"]},
    "experience": {"dev": ["Work Experience", "EXPERIENCE", "Professional Experience"],
                   "val": ["Employment History", "Work History", "Experience"],
                   "test": ["Career History", "Relevant Experience", "WORK EXPERIENCE"]},
    "internships": {"dev": ["Internships"], "val": ["Internship Experience"], "test": ["Industrial Training"]},
    "education": {"dev": ["Education", "EDUCATION", "Academic Qualifications"],
                  "val": ["Educational Background", "Qualifications", "Education"],
                  "test": ["Academic Background", "Education & Training", "EDUCATIONAL QUALIFICATIONS"]},
    "skills": {"dev": ["Skills", "Technical Skills", "Key Skills"], "val": ["Core Competencies", "Skills & Tools", "SKILLS"],
               "test": ["Areas of Expertise", "Technical Proficiencies", "Skills Summary"]},
    "certifications": {"dev": ["Certifications", "Licenses & Certifications"],
                       "val": ["Professional Certifications", "Certificates"],
                       "test": ["Courses & Certifications", "Credentials"]},
    "projects": {"dev": ["Projects", "Personal Projects"], "val": ["Key Projects", "Academic Projects"],
                 "test": ["Selected Projects", "Project Experience"]},
    "languages": {"dev": ["Languages"], "val": ["Language Skills", "LANGUAGES"], "test": ["Languages Spoken", "Language Proficiency"]},
    "volunteering": {"dev": ["Volunteer Experience"], "val": ["Volunteering"], "test": ["Community Involvement"]},
}  # fmt: skip

# Work bullets with one or two skills ({a}, {b}); neutral filler (no skill words).
WORK_BULLETS: dict[str, list[str]] = {
    "dev": ["Developed internal tools using {a} and {b}.", "Maintained daily workflows in {a}.",
            "Implemented {a} for a regional client.", "Improved weekly processes with {a}.",
            "Supported {a} and {b} for the operations unit."],
    "val": ["Built and supported services with {a}.", "Worked daily with {a} and {b} on client deliverables.",
            "Applied {a} to day-to-day assignments.", "Responsible for {a} across two branches.",
            "Handled {a} tasks for senior stakeholders."],
    "test": ["Used {a} to streamline monthly processes.", "Introduced {a} across three departments.",
             "Took ownership of {a} and {b} for the regional office.", "Delivered {a} work for key accounts.",
             "Hands-on work with {a} and {b} every week."],
}  # fmt: skip
ACHIEVEMENT_BULLETS: dict[str, list[tuple[str, str]]] = {  # (template, metric type)
    "dev": [("Reduced turnaround time by {pct}% using {a}.", "percentage_change"),
            ("Managed a budget of ${money}.", "currency"), ("Processed {n} invoices per month.", "count")],
    "val": [("Increased client retention by {pct}% through {a}.", "percentage_change"),
            ("Handled {n} customer requests per week.", "count"), ("Oversaw annual spend of ${money}.", "currency")],
    "test": [("Cut monthly costs by {pct}% with {a}.", "percentage_change"),
             ("Resolved {n} support tickets per month.", "count"), ("Secured contracts worth ${money}.", "currency")],
}  # fmt: skip
LEAD_BULLETS = {
    "dev": "Led a team of {n} staff on a branch-wide upgrade.",
    "val": "Led a team of {n} colleagues during a system migration.",
    "test": "Supervised a team of {n} employees across two shifts.",
}
DISTRACTOR_BULLETS = ["Upgraded the internal portal to version 4.2 in 2021.", "Joined the company in March 2019 as a trainee.",
                      "Attended the 2022 annual regional conference."]  # fmt: skip
NEGATED = {
    "dev": "No experience with {a}.",
    "val": "Have not yet worked with {a}.",
    "test": "No hands-on exposure to {a}.",
}
LEARNING = {
    "dev": "Currently learning {a}.",
    "val": "Currently studying {a} in my spare time.",
    "test": "Self-learning {a} through online courses.",
}
THIRD = {
    "dev": "Supported a team that used {a} for reporting.",
    "val": "Worked alongside engineers who used {a}.",
    "test": "Collaborated with a vendor team that used {a}.",
}
SUMMARY = {"dev": "{level} {title} with {years} years of experience. Strong {s1} and {s2} skills.",
           "val": "Motivated {title} with {years} years in the field. Known for {s1} and {s2}.",
           "test": "{title} bringing {years} years of practical experience, with good {s1} and {s2}."}  # fmt: skip

DATE_FORMATS = {
    "dev": ["mon", "month_full", "numeric_slash"],
    "val": ["mon", "iso_month", "month_full"],
    "test": ["mon", "month_full", "numeric_dot", "year_only"],
}
PRESENT_WORDS = {
    "dev": ["Present", "Current"],
    "val": ["Present", "Now"],
    "test": ["Present", "Date"],
}
HEADER_LAYOUTS = {
    "dev": ["pipe", "two_line", "grouped"],
    "val": ["pipe", "two_line", "at_paren"],
    "test": ["pipe", "grouped", "at_paren", "date_first"],
}
LANG_LEVELS = [
    "Native",
    "Fluent",
    "Professional working proficiency",
    "Intermediate",
    "Basic",
    "B2",
    "C1",
]

# ---------------------------------------------------------------------- job descriptions
JD_HEADINGS: dict[str, dict[str, list[str]]] = {
    "company": {"dev": ["About Us"], "val": ["Who We Are"], "test": ["About the Company"]},
    "responsibilities": {"dev": ["Responsibilities", "Key Responsibilities"], "val": ["What You'll Do", "Duties"],
                         "test": ["Your Role", "Main Duties"]},
    "requirements": {"dev": ["Requirements", "Required Qualifications"], "val": ["Essential Criteria", "Must Have"],
                     "test": ["Minimum Qualifications", "Essential Requirements"]},
    "skills": {"dev": ["What We're Looking For"], "val": ["About You"], "test": ["Your Profile"]},
    "preferred": {"dev": ["Nice to Have", "Preferred Qualifications"], "val": ["Desirable", "Bonus Points"],
                  "test": ["Desirable Criteria", "Good to Have"]},
    "benefits": {"dev": ["Benefits"], "val": ["What We Offer"], "test": ["Perks and Benefits"]},
    "application": {"dev": ["How to Apply"], "val": ["Application Process"], "test": ["To Apply"]},
}  # fmt: skip
