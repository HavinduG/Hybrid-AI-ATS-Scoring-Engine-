# NLI evaluation: generated tables

Synthetic cases with the author's labels, not human-reviewed.

## NLI classes, held-out test

| NLI Class | Precision | Recall | F1 | Sample Count |
|---|---|---|---|---|
| contradiction | 80.0% | 69.0% | 74.1% | 29 |
| entailment | 66.7% | 62.5% | 64.5% | 32 |
| neutral | 48.8% | 57.1% | 52.6% | 35 |
| macro | 65.1% | 62.9% | 63.7% | 96 |

## NLI classes, dev

| NLI Class | Precision | Recall | F1 | Sample Count |
|---|---|---|---|---|
| contradiction | 73.9% | 81.0% | 77.3% | 21 |
| entailment | 64.7% | 47.8% | 55.0% | 23 |
| neutral | 56.2% | 64.3% | 60.0% | 28 |
| macro | 65.0% | 64.4% | 64.1% | 72 |

## NLI classes, val

| NLI Class | Precision | Recall | F1 | Sample Count |
|---|---|---|---|---|
| contradiction | 81.2% | 86.7% | 83.9% | 15 |
| entailment | 63.6% | 46.7% | 53.8% | 15 |
| neutral | 52.4% | 61.1% | 56.4% | 18 |
| macro | 65.8% | 64.8% | 64.7% | 48 |

## Confusion, held-out test (rows: label, columns: prediction)

| Label | contradiction | entailment | neutral |
|---|---|---|---|
| contradiction | 20 | 0 | 9 |
| entailment | 0 | 20 | 12 |
| neutral | 5 | 10 | 20 |

## Requirement matching, held-out test

| Strategy | Confirmed Precision | Confirmed Recall | F1 | False Confirmations | False Downgrades | Abstention | Coverage | Pairs |
|---|---|---|---|---|---|---|---|---|
| A engine (step 4.2) | 72.970 | 84.380 | 78.260 | 10 | 0 | 22.920 | 39.580 | 0 |
| C engine + NLI, advisory | 72.970 | 84.380 | 78.260 | 10 | 0 | 22.920 | 39.580 | 90 |
| C engine + NLI, B-contradiction | 77.140 | 84.380 | 80.600 | 8 | 0 | 25.000 | 37.500 | 90 |
| C engine + NLI, B-neutral | 77.420 | 75.000 | 76.190 | 7 | 4 | 30.210 | 32.290 | 90 |
| C engine + NLI, C | 77.420 | 75.000 | 76.190 | 7 | 4 | 30.210 | 32.290 | 90 |
| B NLI only | 66.670 | 62.500 | 64.520 | 10 | 12 | 42.710 | 31.250 | 116 |
| selective: confirmed only | 77.140 | 84.380 | 80.600 | 8 | 0 | 25.000 | 37.500 | 38 |
| selective: unresolved only | 72.970 | 84.380 | 78.260 | 10 | 0 | 22.920 | 39.580 | 43 |
| A engine, long CV | 72.970 | 84.380 | 78.260 | 10 | 0 | 22.920 | 39.580 | 0 |
| C engine + NLI, long CV | 77.140 | 84.380 | 80.600 | 8 | 0 | 25.000 | 37.500 | 90 |
| D MiniLM top 5 + NLI, long CV | 77.140 | 84.380 | 80.600 | 8 | 0 | 25.000 | 37.500 | 193 |
| D MiniLM top 10 + NLI, long CV | 77.140 | 84.380 | 80.600 | 8 | 0 | 25.000 | 37.500 | 315 |
| D MiniLM top 20 + NLI, long CV | 77.140 | 84.380 | 80.600 | 8 | 0 | 25.000 | 37.500 | 563 |

## Requirement matching, exposed regression sets

| Strategy | Confirmed Precision | Confirmed Recall | F1 | False Confirmations | False Downgrades | Abstention |
|---|---|---|---|---|---|---|
| challenge_82, before | 79.490 | 91.180 | 84.930 | 8 | 0 | 20.730 |
| challenge_82, after | 81.080 | 88.240 | 84.510 | 7 | 1 | 23.170 |
| reliability_v1, before | 100.000 | 98.820 | 99.410 | 0 | 0 | 10.360 |
| reliability_v1, after | 100.000 | 95.290 | 97.590 | 0 | 3 | 11.710 |

## Latency (ms, engine included)

| Strategy | Pair Count (S / M / L) | Small | Medium | Large | Peak MB |
|---|---|---|---|---|---|
| engine | 0 / 0 / 0 | 39 | 110 | 183 | 1290 |
| confirmed | 7 / 30 / 47 | 490 | 1593 | 1957 | 1290 |
| named | 10 / 34 / 131 | 612 | 1928 | 5181 | 1290 |
| top 5 | 55 / 138 / 278 | 3042 | 7308 | 11127 | 1291 |
| top 10 | 110 / 273 / 528 | 5744 | 13878 | 19979 | 1292 |
| top 20 | 220 / 541 / 1046 | 10958 | 19252 | 38697 | 1293 |

## Batches

| Pairs | Batch | Median ms | Pairs per second |
|---|---|---|---|
| 10.000 | 4.000 | 567 | 20.200 |
| 10.000 | 8.000 | 483 | 24.200 |
| 10.000 | 16.000 | 368 | 32.200 |
| 10.000 | 32.000 | 365 | 32.100 |
| 25.000 | 4.000 | 1366 | 20.900 |
| 25.000 | 8.000 | 1067 | 27.500 |
| 25.000 | 16.000 | 857 | 34.400 |
| 25.000 | 32.000 | 869 | 35.200 |
| 50.000 | 4.000 | 2562 | 22.800 |
| 50.000 | 8.000 | 2009 | 29.500 |
| 50.000 | 16.000 | 1799 | 31.800 |
| 50.000 | 32.000 | 1768 | 32.500 |
| 100.000 | 4.000 | 7183 | 13.900 |
| 100.000 | 8.000 | 5420 | 18.500 |
| 100.000 | 16.000 | 4830 | 20.700 |
| 100.000 | 32.000 | 4846 | 20.600 |
| 250.000 | 4.000 | 18031 | 13.900 |
| 250.000 | 8.000 | 9790 | 29.400 |
| 250.000 | 16.000 | 8323 | 35.500 |
| 250.000 | 32.000 | 8704 | 33.800 |
| 500.000 | 4.000 | 26481 | 21.300 |
| 500.000 | 8.000 | 19724 | 29.000 |
| 500.000 | 16.000 | 17112 | 33.500 |
| 500.000 | 32.000 | 17287 | 34.200 |

## Every held-out pair

| Id | Category | Premise | Hypothesis | Label | Prediction | C / E / N |
|---|---|---|---|---|---|---|
| t-ansible:1 | clear_entailment | Patched 300 servers every month with Ansible. | The candidate has experience using Ansible. | entailment | neutral | 0.00 / 0.01 / 0.99 |
| t-ansible:2 | indirect_negation | With Ansible I would be starting from zero. | The candidate has experience using Ansible. | contradiction | neutral | 0.01 / 0.02 / 0.97 |
| t-ansible:3 | third_party | The operations team patched our servers with Ansible. | The candidate has experience using Ansible. | neutral | contradiction | 0.56 / 0.04 / 0.40 |
| t-ansible:4 | learning | Teaching myself Ansible at weekends. | The candidate has experience using Ansible. | neutral | neutral | 0.05 / 0.44 / 0.51 |
| t-kafka:1 | clear_entailment | Connected the shop and the warehouse through Kafka. | The candidate has experience using Kafka. | entailment | neutral | 0.00 / 0.01 / 0.99 |
| t-kafka:2 | explicit_negation | At no time have I used Kafka. | The candidate has experience using Kafka. | contradiction | neutral | 0.03 / 0.04 / 0.94 |
| t-kafka:3 | passive | Listened to a conference talk on Kafka. | The candidate has experience using Kafka. | neutral | neutral | 0.01 / 0.02 / 0.98 |
| t-kafka:4 | comparative | We chose RabbitMQ over Kafka, so I never got to use it. | The candidate has experience using Kafka. | contradiction | neutral | 0.01 / 0.01 / 0.98 |
| t-php:1 | historical | Earned my living with PHP between 2005 and 2011. | The candidate has experience using PHP. | entailment | entailment | 0.00 / 0.96 / 0.04 |
| t-php:2 | clear_contradiction | I have not written a single line of PHP. | The candidate has experience using PHP. | contradiction | contradiction | 0.85 / 0.01 / 0.14 |
| t-php:3 | third_party | Took over customers from a PHP agency. | The candidate has experience using PHP. | neutral | entailment | 0.00 / 0.92 / 0.08 |
| t-php:4 | double_negation | It is not true that I have never used PHP; I built two shops with it. | The candidate has experience using PHP. | entailment | entailment | 0.01 / 0.92 / 0.07 |
| t-powerbi:1 | clear_entailment | Replaced paper reports with Power BI. | The candidate has experience using Power BI. | entailment | neutral | 0.00 / 0.00 / 1.00 |
| t-powerbi:2 | indirect_negation | Power BI is missing from my experience. | The candidate has experience using Power BI. | contradiction | contradiction | 0.98 / 0.01 / 0.01 |
| t-powerbi:3 | passive | Was given a Power BI report each Monday. | The candidate has experience using Power BI. | neutral | neutral | 0.00 / 0.03 / 0.97 |
| t-powerbi:4 | comparative | I prefer Power BI to Tableau, having worked with both. | The candidate has experience using Power BI. | entailment | entailment | 0.00 / 0.89 / 0.11 |
| t-excel-adv:1 | level | Excel (advanced) | The candidate has advanced knowledge of Excel. | entailment | neutral | 0.00 / 0.25 / 0.75 |
| t-excel-adv:2 | level | I can open an Excel file, but that is about it. | The candidate has advanced knowledge of Excel. | contradiction | neutral | 0.01 / 0.00 / 0.99 |
| t-excel-adv:3 | level | Excel (elementary) | The candidate has advanced knowledge of Excel. | contradiction | contradiction | 1.00 / 0.00 / 0.00 |
| t-excel-adv:4 | level | Entered delivery notes into Excel. | The candidate has advanced knowledge of Excel. | neutral | neutral | 0.00 / 0.00 / 1.00 |
| t-docker-prof:1 | clear_entailment | Shipped a payment product in Docker containers for a bank. | The candidate has professional experience using Docker. | entailment | neutral | 0.00 / 0.00 / 0.99 |
| t-docker-prof:2 | scoped | Docker is a hobby of mine; no employer has ever paid me for it. | The candidate has professional experience using Docker. | contradiction | contradiction | 0.99 / 0.00 / 0.01 |
| t-docker-prof:3 | scoped | Ran Docker for a student project. | The candidate has professional experience using Docker. | neutral | contradiction | 0.99 / 0.00 / 0.00 |
| t-docker-prof:4 | third_party | The supplier delivered its software in Docker. | The candidate has professional experience using Docker. | neutral | neutral | 0.01 / 0.00 / 0.99 |
| t-angular:1 | clear_entailment | Programmed the Angular front end of a travel site. | The candidate has hands-on experience with Angular. | entailment | neutral | 0.00 / 0.02 / 0.98 |
| t-angular:2 | comparative | I have only done front ends in React, not in Angular. | The candidate has hands-on experience with Angular. | contradiction | neutral | 0.04 / 0.00 / 0.96 |
| t-angular:3 | related_skill | Built a travel site with React. | The candidate has hands-on experience with Angular. | neutral | contradiction | 0.99 / 0.00 / 0.01 |
| t-angular:4 | third_party | Shared a project room with the Angular developers. | The candidate has hands-on experience with Angular. | neutral | neutral | 0.00 / 0.02 / 0.98 |
| t-linux:1 | double_negation | I have never worked on anything but Linux. | The candidate has experience using Linux. | entailment | entailment | 0.03 / 0.70 / 0.28 |
| t-linux:2 | clear_contradiction | I have only ever used Windows, never Linux. | The candidate has experience using Linux. | contradiction | contradiction | 0.96 / 0.00 / 0.04 |
| t-linux:3 | neutral | Linux turned thirty a few years ago. | The candidate has experience using Linux. | neutral | neutral | 0.01 / 0.02 / 0.97 |
| t-linux:4 | clear_entailment | Looked after forty Linux servers. | The candidate has experience using Linux. | entailment | entailment | 0.00 / 0.76 / 0.24 |
| t-python-years:1 | numeric | Four years of professional Python experience. | The candidate has at least three years of professional Python experience. | entailment | entailment | 0.00 / 0.99 / 0.01 |
| t-python-years:2 | numeric | Six months of professional Python experience. | The candidate has at least three years of professional Python experience. | contradiction | contradiction | 0.95 / 0.01 / 0.04 |
| t-python-years:3 | numeric | Professional Python experience: 2 years | The candidate has at least three years of professional Python experience. | contradiction | contradiction | 0.98 / 0.00 / 0.02 |
| t-python-years:4 | numeric | Professional Python experience at a bank. | The candidate has at least three years of professional Python experience. | neutral | neutral | 0.00 / 0.00 / 1.00 |
| t-nursing-years:1 | numeric | Nurse with 12 years of nursing experience. | The candidate has at least 5 years of nursing experience. | entailment | entailment | 0.00 / 0.98 / 0.02 |
| t-nursing-years:2 | numeric | Newly qualified nurse with 1 year of nursing experience. | The candidate has at least 5 years of nursing experience. | contradiction | contradiction | 0.99 / 0.00 / 0.01 |
| t-nursing-years:3 | numeric | Experienced nurse. | The candidate has at least 5 years of nursing experience. | neutral | neutral | 0.00 / 0.00 / 1.00 |
| t-nursing-years:4 | numeric | Just under 4 years of nursing experience. | The candidate has at least 5 years of nursing experience. | contradiction | contradiction | 0.96 / 0.01 / 0.04 |
| t-infection:1 | clear_entailment | Was responsible for infection control on two wards. | The candidate has experience with infection control. | entailment | entailment | 0.02 / 0.67 / 0.31 |
| t-infection:2 | explicit_negation | I have no background in infection control. | The candidate has experience with infection control. | contradiction | contradiction | 1.00 / 0.00 / 0.00 |
| t-infection:3 | passive | Received the infection control newsletter. | The candidate has experience with infection control. | neutral | neutral | 0.00 / 0.01 / 0.99 |
| t-infection:4 | third_party | Infection control was handled by a specialist nurse. | The candidate has experience with infection control. | neutral | entailment | 0.00 / 0.51 / 0.49 |
| t-medication:1 | historical | Medication administration was part of my work until 2018. | The candidate has experience with medication administration. | entailment | entailment | 0.14 / 0.51 / 0.35 |
| t-medication:2 | indirect_negation | Medication administration was off limits for me as an assistant. | The candidate has experience with medication administration. | contradiction | neutral | 0.01 / 0.04 / 0.95 |
| t-medication:3 | passive | Observed medication administration during a placement. | The candidate has experience with medication administration. | neutral | entailment | 0.01 / 0.64 / 0.35 |
| t-medication:4 | clear_entailment | Carried out medication administration for 30 residents. | The candidate has experience with medication administration. | entailment | neutral | 0.10 / 0.07 / 0.83 |
| t-bookkeeping:1 | clear_entailment | Did the bookkeeping for a family hotel. | The candidate has experience with bookkeeping. | entailment | entailment | 0.00 / 0.81 / 0.19 |
| t-bookkeeping:2 | explicit_negation | I have never done any bookkeeping. | The candidate has experience with bookkeeping. | contradiction | contradiction | 0.99 / 0.00 / 0.01 |
| t-bookkeeping:3 | third_party | Our accountant took care of the bookkeeping. | The candidate has experience with bookkeeping. | neutral | contradiction | 0.59 / 0.07 / 0.34 |
| t-bookkeeping:4 | learning | Attending an evening class in bookkeeping. | The candidate has experience with bookkeeping. | neutral | neutral | 0.00 / 0.45 / 0.55 |
| t-procurement:1 | clear_entailment | Headed procurement of packaging material. | The candidate has experience with procurement. | entailment | entailment | 0.00 / 0.64 / 0.36 |
| t-procurement:2 | indirect_negation | Procurement is the one department I have not worked in. | The candidate has experience with procurement. | contradiction | neutral | 0.09 / 0.12 / 0.79 |
| t-procurement:3 | passive | Forwarded requests to the procurement department. | The candidate has experience with procurement. | neutral | neutral | 0.00 / 0.00 / 1.00 |
| t-procurement:4 | comparative | I have spent longer in procurement than in sales. | The candidate has experience with procurement. | entailment | entailment | 0.00 / 0.98 / 0.02 |
| t-degree:1 | qualification | Bachelor of Arts in English, University of Kent, 2009 - 2012 | The candidate has completed a bachelor's degree. | entailment | entailment | 0.00 / 0.99 / 0.01 |
| t-degree:2 | qualification | I never finished my bachelor's degree. | The candidate has completed a bachelor's degree. | contradiction | contradiction | 0.97 / 0.02 / 0.01 |
| t-degree:3 | qualification | Third-year student in a bachelor's degree programme. | The candidate has completed a bachelor's degree. | neutral | entailment | 0.00 / 0.98 / 0.01 |
| t-degree:4 | third_party | Taught students on the bachelor's degree course. | The candidate has completed a bachelor's degree. | neutral | entailment | 0.00 / 0.97 / 0.03 |
| t-teaching:1 | clear_entailment | Responsible for lesson planning in years 5 and 6. | The candidate has experience with lesson planning. | entailment | entailment | 0.01 / 0.87 / 0.11 |
| t-teaching:2 | explicit_negation | As a school caretaker I did no lesson planning. | The candidate has experience with lesson planning. | contradiction | contradiction | 0.67 / 0.06 / 0.28 |
| t-teaching:3 | third_party | Other teachers did the lesson planning. | The candidate has experience with lesson planning. | neutral | entailment | 0.03 / 0.74 / 0.23 |
| t-teaching:4 | double_negation | No week went by without me doing the lesson planning. | The candidate has experience with lesson planning. | entailment | entailment | 0.00 / 0.94 / 0.06 |
| t-german:1 | level | Fluent in German and English. | The candidate is fluent in German. | entailment | neutral | 0.01 / 0.05 / 0.94 |
| t-german:2 | level | I cannot hold a conversation in German. | The candidate is fluent in German. | contradiction | contradiction | 1.00 / 0.00 / 0.00 |
| t-german:3 | level | German (beginner) | The candidate is fluent in German. | contradiction | contradiction | 0.96 / 0.00 / 0.04 |
| t-german:4 | third_party | Worked for a German company. | The candidate is fluent in German. | neutral | neutral | 0.00 / 0.00 / 1.00 |
| t-nurse-licence:1 | qualification | Registered nurse licence, valid until 2028 | The candidate holds a registered nurse licence. | entailment | entailment | 0.00 / 0.97 / 0.03 |
| t-nurse-licence:2 | qualification | My application for a registered nurse licence was turned down. | The candidate holds a registered nurse licence. | contradiction | contradiction | 0.84 / 0.05 / 0.11 |
| t-nurse-licence:3 | qualification | Applied for a registered nurse licence. | The candidate holds a registered nurse licence. | neutral | entailment | 0.00 / 0.97 / 0.02 |
| t-nurse-licence:4 | third_party | Filed the registered nurse licence of every new colleague. | The candidate holds a registered nurse licence. | neutral | entailment | 0.00 / 0.96 / 0.04 |
| t-ccna:1 | qualification | CCNA, passed in 2022 | The candidate holds the CCNA certification. | entailment | entailment | 0.01 / 0.85 / 0.14 |
| t-ccna:2 | qualification | I do not hold the CCNA certification, only the course certificate. | The candidate holds the CCNA certification. | contradiction | contradiction | 0.93 / 0.02 / 0.05 |
| t-ccna:3 | qualification | CCNA, exam scheduled for June 2027 | The candidate holds the CCNA certification. | neutral | neutral | 0.00 / 0.23 / 0.76 |
| t-ccna:4 | learning | Studied the CCNA material. | The candidate holds the CCNA certification. | neutral | neutral | 0.01 / 0.01 / 0.98 |
| t-hubspot:1 | clear_entailment | Ran all email campaigns through HubSpot. | The candidate has experience using HubSpot. | entailment | neutral | 0.00 / 0.08 / 0.92 |
| t-hubspot:2 | indirect_negation | HubSpot is a blank page for me. | The candidate has experience using HubSpot. | contradiction | contradiction | 0.51 / 0.03 / 0.46 |
| t-hubspot:3 | third_party | Marketing colleagues kept their contacts in HubSpot. | The candidate has experience using HubSpot. | neutral | neutral | 0.01 / 0.26 / 0.73 |
| t-hubspot:4 | related_skill | Ran email campaigns through Mailchimp. | The candidate has experience using HubSpot. | neutral | contradiction | 0.89 / 0.00 / 0.11 |
| t-analytics:1 | clear_entailment | Tracked visitor numbers in Google Analytics. | The candidate has experience using Google Analytics. | entailment | neutral | 0.00 / 0.02 / 0.98 |
| t-analytics:2 | explicit_negation | I lack any experience with Google Analytics. | The candidate has experience using Google Analytics. | contradiction | contradiction | 0.99 / 0.00 / 0.01 |
| t-analytics:3 | neutral | Google Analytics changed a lot in 2023. | The candidate has experience using Google Analytics. | neutral | neutral | 0.02 / 0.01 / 0.97 |
| t-analytics:4 | learning | Signed up for a Google Analytics course. | The candidate has experience using Google Analytics. | neutral | entailment | 0.00 / 0.88 / 0.12 |
| t-foodsafety:1 | clear_entailment | Carried out daily food safety checks in a hotel kitchen. | The candidate has experience with food safety. | entailment | neutral | 0.00 / 0.20 / 0.80 |
| t-foodsafety:2 | explicit_negation | Food safety was never my responsibility. | The candidate has experience with food safety. | contradiction | neutral | 0.06 / 0.01 / 0.94 |
| t-foodsafety:3 | third_party | An inspector visited us to check food safety. | The candidate has experience with food safety. | neutral | entailment | 0.00 / 0.76 / 0.24 |
| t-foodsafety:4 | historical | Formerly in charge of food safety at a canteen. | The candidate has experience with food safety. | entailment | entailment | 0.00 / 0.97 / 0.02 |
| t-sql-familiar:1 | scoped | Familiar with SQL, although I have not used it at work. | The candidate is familiar with SQL. | entailment | neutral | 0.00 / 0.03 / 0.97 |
| t-sql-familiar:2 | indirect_negation | SQL means nothing to me. | The candidate is familiar with SQL. | contradiction | neutral | 0.13 / 0.02 / 0.85 |
| t-sql-familiar:3 | level | Basic SQL from a university course. | The candidate is familiar with SQL. | entailment | entailment | 0.00 / 0.93 / 0.07 |
| t-sql-familiar:4 | third_party | The database team answered our SQL questions. | The candidate is familiar with SQL. | neutral | neutral | 0.01 / 0.04 / 0.95 |
| t-scrum:1 | clear_entailment | Scrum master for two product teams. | The candidate has experience with Scrum. | entailment | entailment | 0.00 / 0.97 / 0.03 |
| t-scrum:2 | comparative | Every project I joined was run as waterfall, never as Scrum. | The candidate has experience with Scrum. | contradiction | contradiction | 0.91 / 0.02 / 0.07 |
| t-scrum:3 | neutral | I believe Scrum is often misunderstood. | The candidate has experience with Scrum. | neutral | neutral | 0.01 / 0.00 / 0.99 |
| t-scrum:4 | learning | Planning to take a Scrum course. | The candidate has experience with Scrum. | neutral | neutral | 0.10 / 0.02 / 0.88 |
