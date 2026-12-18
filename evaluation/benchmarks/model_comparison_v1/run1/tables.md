# Model comparison: generated tables

Synthetic cases, not human-reviewed. Similarity is raw cosine, not a match score.

## retrieval_v1: supports (29 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.046 | 0.028 | 0.138 |
| tfidf-word-1-2 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.046 | 0.028 | 0.138 |
| tfidf-char-3-5 | 0.397 | 0.534 | 0.638 | 0.793 | 0.520 | 0.526 | 0.577 | 0.414 | 0.184 | 0.131 | 0.655 |
| all-MiniLM-L6-v2 | 0.638 | 0.810 | 0.879 | 1.000 | 0.760 | 0.770 | 0.811 | 0.655 | 0.276 | 0.179 | 0.897 |
| all-mpnet-base-v2 | 0.552 | 0.879 | 1.000 | 1.000 | 0.735 | 0.803 | 0.803 | 0.552 | 0.299 | 0.207 | 1.000 |

## retrieval_v1: supports_or_denies (36 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.222 | 0.278 | 0.278 | 0.278 | 0.250 | 0.257 | 0.257 | 0.222 | 0.093 | 0.056 | 0.278 |
| tfidf-word-1-2 | 0.222 | 0.278 | 0.278 | 0.278 | 0.250 | 0.257 | 0.257 | 0.222 | 0.093 | 0.056 | 0.278 |
| tfidf-char-3-5 | 0.431 | 0.611 | 0.722 | 0.847 | 0.574 | 0.590 | 0.631 | 0.444 | 0.213 | 0.150 | 0.750 |
| all-MiniLM-L6-v2 | 0.639 | 0.819 | 0.903 | 1.000 | 0.768 | 0.785 | 0.818 | 0.667 | 0.287 | 0.189 | 0.917 |
| all-mpnet-base-v2 | 0.569 | 0.875 | 1.000 | 1.000 | 0.746 | 0.808 | 0.808 | 0.583 | 0.306 | 0.211 | 1.000 |

## retrieval_v1: denies (8 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.500 | 0.750 | 0.750 | 0.750 | 0.625 | 0.658 | 0.658 | 0.500 | 0.250 | 0.150 | 0.750 |
| tfidf-word-1-2 | 0.500 | 0.750 | 0.750 | 0.750 | 0.625 | 0.658 | 0.658 | 0.500 | 0.250 | 0.150 | 0.750 |
| tfidf-char-3-5 | 0.500 | 0.875 | 1.000 | 1.000 | 0.698 | 0.774 | 0.774 | 0.500 | 0.292 | 0.200 | 1.000 |
| all-MiniLM-L6-v2 | 0.625 | 0.875 | 1.000 | 1.000 | 0.760 | 0.820 | 0.820 | 0.625 | 0.292 | 0.200 | 1.000 |
| all-mpnet-base-v2 | 0.625 | 0.875 | 1.000 | 1.000 | 0.733 | 0.798 | 0.798 | 0.625 | 0.292 | 0.200 | 1.000 |

## retrieval_v1: hard negatives

| Strategy | top 1 | top 3 | top 5 | top 10 | above support | above denial |
|---|---|---|---|---|---|---|
| tfidf-word | 0.250 | 0.450 | 0.500 | 0.500 | 1 of 7 | 2 of 6 |
| tfidf-word-1-2 | 0.250 | 0.450 | 0.500 | 0.500 | 1 of 7 | 2 of 6 |
| tfidf-char-3-5 | 0.400 | 0.700 | 0.700 | 0.800 | 3 of 7 | 2 of 6 |
| all-MiniLM-L6-v2 | 0.350 | 0.800 | 0.950 | 1.000 | 1 of 7 | 2 of 6 |
| all-mpnet-base-v2 | 0.450 | 0.900 | 0.950 | 1.000 | 2 of 7 | 2 of 6 |

## stress_25: supports (16 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.031 | 0.094 | 0.094 | 0.156 | 0.103 | 0.078 | 0.099 | 0.062 | 0.042 | 0.025 | 0.125 |
| tfidf-word-1-2 | 0.094 | 0.094 | 0.094 | 0.156 | 0.134 | 0.101 | 0.122 | 0.125 | 0.042 | 0.025 | 0.125 |
| tfidf-char-3-5 | 0.094 | 0.281 | 0.312 | 0.594 | 0.285 | 0.226 | 0.326 | 0.125 | 0.125 | 0.087 | 0.438 |
| all-MiniLM-L6-v2 | 0.531 | 0.750 | 0.812 | 0.875 | 0.736 | 0.714 | 0.738 | 0.625 | 0.292 | 0.188 | 0.875 |
| all-mpnet-base-v2 | 0.531 | 0.844 | 0.844 | 0.875 | 0.744 | 0.729 | 0.742 | 0.625 | 0.333 | 0.200 | 0.938 |

## stress_25: supports_or_denies (30 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.317 | 0.417 | 0.417 | 0.450 | 0.388 | 0.384 | 0.395 | 0.333 | 0.144 | 0.087 | 0.433 |
| tfidf-word-1-2 | 0.350 | 0.417 | 0.417 | 0.450 | 0.405 | 0.396 | 0.407 | 0.367 | 0.144 | 0.087 | 0.433 |
| tfidf-char-3-5 | 0.417 | 0.583 | 0.600 | 0.750 | 0.547 | 0.525 | 0.578 | 0.433 | 0.211 | 0.133 | 0.667 |
| all-MiniLM-L6-v2 | 0.617 | 0.833 | 0.867 | 0.933 | 0.780 | 0.777 | 0.800 | 0.667 | 0.300 | 0.187 | 0.900 |
| all-mpnet-base-v2 | 0.617 | 0.917 | 0.917 | 0.933 | 0.797 | 0.806 | 0.813 | 0.667 | 0.333 | 0.200 | 0.967 |

## stress_25: denies (14 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.643 | 0.786 | 0.786 | 0.786 | 0.714 | 0.733 | 0.733 | 0.643 | 0.262 | 0.157 | 0.786 |
| tfidf-word-1-2 | 0.643 | 0.786 | 0.786 | 0.786 | 0.714 | 0.733 | 0.733 | 0.643 | 0.262 | 0.157 | 0.786 |
| tfidf-char-3-5 | 0.786 | 0.929 | 0.929 | 0.929 | 0.845 | 0.867 | 0.867 | 0.786 | 0.309 | 0.186 | 0.929 |
| all-MiniLM-L6-v2 | 0.714 | 0.929 | 0.929 | 1.000 | 0.829 | 0.850 | 0.871 | 0.714 | 0.309 | 0.186 | 0.929 |
| all-mpnet-base-v2 | 0.714 | 1.000 | 1.000 | 1.000 | 0.857 | 0.895 | 0.895 | 0.714 | 0.333 | 0.200 | 1.000 |

## stress_25: hard negatives

| Strategy | top 1 | top 3 | top 5 | top 10 | above support | above denial |
|---|---|---|---|---|---|---|
| tfidf-word | 0.174 | 0.261 | 0.304 | 0.304 | 2 of 9 | 2 of 14 |
| tfidf-word-1-2 | 0.174 | 0.261 | 0.304 | 0.304 | 2 of 9 | 2 of 14 |
| tfidf-char-3-5 | 0.087 | 0.391 | 0.565 | 0.652 | 5 of 9 | 2 of 14 |
| all-MiniLM-L6-v2 | 0.217 | 0.609 | 0.739 | 0.870 | 1 of 9 | 4 of 14 |
| all-mpnet-base-v2 | 0.217 | 0.652 | 0.826 | 0.957 | 3 of 9 | 3 of 14 |

## stress_50: supports (16 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.031 | 0.094 | 0.094 | 0.156 | 0.091 | 0.070 | 0.089 | 0.062 | 0.042 | 0.025 | 0.125 |
| tfidf-word-1-2 | 0.031 | 0.094 | 0.094 | 0.156 | 0.102 | 0.078 | 0.098 | 0.062 | 0.042 | 0.025 | 0.125 |
| tfidf-char-3-5 | 0.031 | 0.219 | 0.312 | 0.406 | 0.208 | 0.183 | 0.215 | 0.062 | 0.104 | 0.087 | 0.438 |
| all-MiniLM-L6-v2 | 0.531 | 0.750 | 0.812 | 0.844 | 0.710 | 0.695 | 0.707 | 0.625 | 0.292 | 0.188 | 0.875 |
| all-mpnet-base-v2 | 0.531 | 0.719 | 0.844 | 0.844 | 0.722 | 0.712 | 0.712 | 0.625 | 0.292 | 0.200 | 0.938 |

## stress_50: supports_or_denies (30 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.317 | 0.417 | 0.417 | 0.450 | 0.382 | 0.379 | 0.390 | 0.333 | 0.144 | 0.087 | 0.433 |
| tfidf-word-1-2 | 0.317 | 0.417 | 0.417 | 0.450 | 0.388 | 0.384 | 0.394 | 0.333 | 0.144 | 0.087 | 0.433 |
| tfidf-char-3-5 | 0.383 | 0.550 | 0.600 | 0.650 | 0.505 | 0.502 | 0.519 | 0.400 | 0.200 | 0.133 | 0.667 |
| all-MiniLM-L6-v2 | 0.617 | 0.833 | 0.867 | 0.883 | 0.765 | 0.767 | 0.773 | 0.667 | 0.300 | 0.187 | 0.900 |
| all-mpnet-base-v2 | 0.617 | 0.850 | 0.917 | 0.917 | 0.779 | 0.793 | 0.793 | 0.667 | 0.311 | 0.200 | 0.967 |

## stress_50: denies (14 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.643 | 0.786 | 0.786 | 0.786 | 0.714 | 0.733 | 0.733 | 0.643 | 0.262 | 0.157 | 0.786 |
| tfidf-word-1-2 | 0.643 | 0.786 | 0.786 | 0.786 | 0.714 | 0.733 | 0.733 | 0.643 | 0.262 | 0.157 | 0.786 |
| tfidf-char-3-5 | 0.786 | 0.929 | 0.929 | 0.929 | 0.845 | 0.867 | 0.867 | 0.786 | 0.309 | 0.186 | 0.929 |
| all-MiniLM-L6-v2 | 0.714 | 0.929 | 0.929 | 0.929 | 0.828 | 0.850 | 0.850 | 0.714 | 0.309 | 0.186 | 0.929 |
| all-mpnet-base-v2 | 0.714 | 1.000 | 1.000 | 1.000 | 0.845 | 0.885 | 0.885 | 0.714 | 0.333 | 0.200 | 1.000 |

## stress_50: hard negatives

| Strategy | top 1 | top 3 | top 5 | top 10 | above support | above denial |
|---|---|---|---|---|---|---|
| tfidf-word | 0.174 | 0.304 | 0.304 | 0.304 | 2 of 9 | 2 of 14 |
| tfidf-word-1-2 | 0.174 | 0.304 | 0.304 | 0.304 | 2 of 9 | 2 of 14 |
| tfidf-char-3-5 | 0.043 | 0.391 | 0.478 | 0.565 | 5 of 9 | 2 of 14 |
| all-MiniLM-L6-v2 | 0.217 | 0.609 | 0.652 | 0.783 | 1 of 9 | 4 of 14 |
| all-mpnet-base-v2 | 0.217 | 0.652 | 0.783 | 0.913 | 3 of 9 | 3 of 14 |

## stress_100: supports (16 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.031 | 0.031 | 0.094 | 0.094 | 0.083 | 0.065 | 0.065 | 0.062 | 0.021 | 0.025 | 0.125 |
| tfidf-word-1-2 | 0.031 | 0.094 | 0.094 | 0.094 | 0.088 | 0.070 | 0.070 | 0.062 | 0.042 | 0.025 | 0.125 |
| tfidf-char-3-5 | 0.031 | 0.031 | 0.219 | 0.281 | 0.145 | 0.119 | 0.143 | 0.062 | 0.021 | 0.062 | 0.312 |
| all-MiniLM-L6-v2 | 0.469 | 0.625 | 0.750 | 0.844 | 0.657 | 0.633 | 0.666 | 0.562 | 0.250 | 0.175 | 0.812 |
| all-mpnet-base-v2 | 0.469 | 0.625 | 0.844 | 0.844 | 0.662 | 0.668 | 0.668 | 0.562 | 0.250 | 0.200 | 0.938 |

## stress_100: supports_or_denies (30 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.317 | 0.383 | 0.417 | 0.417 | 0.378 | 0.377 | 0.377 | 0.333 | 0.133 | 0.087 | 0.433 |
| tfidf-word-1-2 | 0.283 | 0.417 | 0.417 | 0.417 | 0.364 | 0.367 | 0.367 | 0.300 | 0.144 | 0.087 | 0.433 |
| tfidf-char-3-5 | 0.383 | 0.417 | 0.550 | 0.583 | 0.468 | 0.464 | 0.477 | 0.400 | 0.144 | 0.120 | 0.600 |
| all-MiniLM-L6-v2 | 0.583 | 0.767 | 0.833 | 0.883 | 0.736 | 0.734 | 0.751 | 0.633 | 0.278 | 0.180 | 0.867 |
| all-mpnet-base-v2 | 0.583 | 0.767 | 0.917 | 0.917 | 0.745 | 0.767 | 0.767 | 0.633 | 0.278 | 0.200 | 0.967 |

## stress_100: denies (14 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | recall@10 | mrr | ndcg@5 | ndcg@10 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tfidf-word | 0.643 | 0.786 | 0.786 | 0.786 | 0.714 | 0.733 | 0.733 | 0.643 | 0.262 | 0.157 | 0.786 |
| tfidf-word-1-2 | 0.571 | 0.786 | 0.786 | 0.786 | 0.679 | 0.707 | 0.707 | 0.571 | 0.262 | 0.157 | 0.786 |
| tfidf-char-3-5 | 0.786 | 0.857 | 0.929 | 0.929 | 0.836 | 0.858 | 0.858 | 0.786 | 0.286 | 0.186 | 0.929 |
| all-MiniLM-L6-v2 | 0.714 | 0.929 | 0.929 | 0.929 | 0.826 | 0.850 | 0.850 | 0.714 | 0.309 | 0.186 | 0.929 |
| all-mpnet-base-v2 | 0.714 | 0.929 | 1.000 | 1.000 | 0.839 | 0.880 | 0.880 | 0.714 | 0.309 | 0.200 | 1.000 |

## stress_100: hard negatives

| Strategy | top 1 | top 3 | top 5 | top 10 | above support | above denial |
|---|---|---|---|---|---|---|
| tfidf-word | 0.174 | 0.304 | 0.304 | 0.304 | 2 of 9 | 2 of 14 |
| tfidf-word-1-2 | 0.174 | 0.304 | 0.304 | 0.304 | 2 of 9 | 2 of 14 |
| tfidf-char-3-5 | 0.087 | 0.304 | 0.348 | 0.435 | 6 of 9 | 2 of 14 |
| all-MiniLM-L6-v2 | 0.217 | 0.522 | 0.609 | 0.783 | 1 of 9 | 4 of 14 |
| all-mpnet-base-v2 | 0.217 | 0.609 | 0.696 | 0.826 | 3 of 9 | 3 of 14 |

## All similarity pairs

| Group | Requirement | Evidence | MiniLM | MPNet |
|---|---|---|---|---|
| positive | REST API development | Developed RESTful backend services. | 0.625 | 0.658 |
| positive | Database management | Designed PostgreSQL database schemas. | 0.500 | 0.493 |
| positive | Team leadership | Led a team of five developers. | 0.478 | 0.512 |
| positive | Containerization | Deployed applications using Docker. | 0.474 | 0.640 |
| positive | Cloud infrastructure | Configured virtual servers on AWS. | 0.466 | 0.556 |
| positive | Financial reporting | Prepared monthly financial statements. | 0.618 | 0.703 |
| positive | Customer service | Resolved customer complaints. | 0.520 | 0.605 |
| positive | Project management | Coordinated project timelines and deliverables. | 0.588 | 0.633 |
| positive | Automated testing | Wrote unit and integration tests that run on every commit. | 0.409 | 0.476 |
| positive | Continuous integration | Set up Jenkins pipelines to build and release each merge. | 0.263 | 0.402 |
| positive | Data visualisation | Built Tableau dashboards for the sales directors. | 0.349 | 0.466 |
| positive | Machine learning | Trained gradient boosting models to predict customer churn. | 0.381 | 0.355 |
| positive | Patient care | Monitored vital signs and gave medication on a 30-bed ward. | 0.495 | 0.603 |
| positive | Infection control | Enforced hand hygiene and sterile procedures in theatre. | 0.381 | 0.527 |
| positive | Curriculum development | Wrote the lesson plans for the new Year 9 science course. | 0.445 | 0.308 |
| positive | Classroom management | Kept a class of 32 pupils focused and calm. | 0.420 | 0.463 |
| positive | Talent acquisition | Sourced, interviewed and hired 40 engineers. | 0.347 | 0.305 |
| positive | Employee onboarding | Ran the first-week programme for new starters. | 0.259 | 0.426 |
| positive | Inventory control | Cut stock discrepancies by counting bins every week. | 0.311 | 0.540 |
| positive | Fleet management | Scheduled servicing and routes for 60 delivery vans. | 0.432 | 0.587 |
| positive | Search engine optimisation | Raised organic Google traffic by rewriting page titles and links. | 0.328 | 0.445 |
| positive | New business development | Won 15 first-time corporate accounts through cold calls. | 0.156 | 0.238 |
| positive | Accounts payable | Processed supplier invoices and paid vendors on time. | 0.303 | 0.404 |
| positive | Regulatory compliance | Made sure the bank followed anti-money-laundering rules. | 0.281 | 0.457 |
| positive | Process improvement | Removed wasted steps and shortened the assembly cycle by 20%. | 0.375 | 0.420 |
| positive | Site safety | Held daily toolbox talks and checked scaffolding before each shift. | 0.136 | 0.256 |
| positive | Contract drafting | Wrote supplier and employment agreements. | 0.463 | 0.468 |
| positive | Food hygiene | Kept the kitchen at a five-star environmental health rating. | 0.440 | 0.422 |
| related | React | Angular | 0.273 | 0.282 |
| related | Java | JavaScript | 0.404 | 0.677 |
| related | AWS | Azure | 0.440 | 0.487 |
| related | Docker | Kubernetes | 0.315 | 0.582 |
| related | PostgreSQL | MySQL | 0.547 | 0.565 |
| related | Django | FastAPI | 0.167 | 0.138 |
| related | Git | GitHub | 0.759 | 0.781 |
| related | C++ | C# | 0.536 | 0.739 |
| related | Experience with React | Built customer portals in Angular. | 0.152 | 0.333 |
| related | Experience with Java | Wrote browser widgets in JavaScript. | 0.194 | 0.270 |
| related | Experience with AWS | Ran production workloads on Microsoft Azure. | 0.222 | 0.436 |
| related | Experience with Tableau | Published weekly reports in Power BI. | 0.214 | 0.302 |
| related | Experience with Salesforce | Kept the sales pipeline up to date in HubSpot. | 0.185 | 0.244 |
| related | Experience with SAP | Posted journals in Oracle Financials. | 0.377 | 0.266 |
| related | External audit | Carried out internal audits of branch offices. | 0.600 | 0.464 |
| related | Registered nurse | Worked as a healthcare assistant on a surgical ward. | 0.447 | 0.561 |
| related | Primary school teaching | Lectured first-year university students. | 0.448 | 0.447 |
| related | Fluent in Spanish | Fluent in Portuguese. | 0.802 | 0.777 |
| related | Electrical installation | Installed plumbing and heating systems. | 0.400 | 0.352 |
| related | Employment law | Advised clients on criminal law. | 0.355 | 0.351 |
| explicit_denial | Python experience | No practical knowledge of Python yet. | 0.638 | 0.818 |
| explicit_denial | AWS experience | Never worked with AWS. | 0.718 | 0.684 |
| learning_or_limited | Kubernetes experience | Currently learning Kubernetes. | 0.829 | 0.682 |
| explicit_denial | REST API development | No experience developing REST APIs. | 0.748 | 0.790 |
| explicit_denial | Angular development | Developed applications without using Angular. | 0.741 | 0.723 |
| explicit_denial | Leadership experience | Never managed a team. | 0.359 | 0.474 |
| indirect_contradiction | Experience with Docker | I have yet to use Docker in any job. | 0.770 | 0.705 |
| explicit_denial | Experience with Terraform | Terraform is something I have not touched. | 0.817 | 0.801 |
| explicit_denial | Experience with Tableau | My team built Tableau reports; I did not. | 0.624 | 0.536 |
| explicit_denial | Experience with SAP | SAP was used by head office only, not by me. | 0.739 | 0.704 |
| indirect_contradiction | Payroll processing | Payroll was outsourced, so I was never involved. | 0.357 | 0.436 |
| explicit_denial | Intensive care experience | I have not yet worked in intensive care. | 0.689 | 0.659 |
| explicit_denial | Teaching experience | I lack teaching experience. | 0.708 | 0.703 |
| explicit_denial | Conducting interviews | Arranged interviews but did not conduct any. | 0.517 | 0.565 |
| explicit_denial | Forklift licence | I do not hold a forklift licence. | 0.888 | 0.798 |
| explicit_denial | Fluent in German | I do not speak German. | 0.619 | 0.636 |
| explicit_denial | Managing key accounts | Supported key accounts without managing any. | 0.759 | 0.683 |
| explicit_denial | Budget management | Had no control over the campaign budget. | 0.393 | 0.254 |
| indirect_contradiction | Litigation experience | My practice has excluded litigation. | 0.642 | 0.384 |
| indirect_contradiction | Public speaking | I avoid public speaking. | 0.732 | 0.659 |
| numerical_shortfall | Three years of Python experience | Three months of Python experience. | 0.927 | 0.894 |
| numerical_shortfall | Five years of professional experience | Two years of professional experience. | 0.820 | 0.847 |
| numerical_shortfall | Managed ten employees | Managed two employees. | 0.647 | 0.713 |
| qualification_status | Bachelor's degree completed | Currently pursuing a bachelor's degree. | 0.641 | 0.533 |
| numerical_shortfall | At least 8 years in corporate finance | 1 year in corporate finance. | 0.828 | 0.777 |
| numerical_shortfall | Managed a budget of 5 million euros | Managed a budget of 5 thousand euros. | 0.953 | 0.843 |
| qualification_status | Master's degree in statistics | Bachelor's degree in statistics. | 0.778 | 0.835 |
| numerical_shortfall | French at C1 level | French at A2 level. | 0.816 | 0.842 |
| numerical_shortfall | Minimum 4 years as a ward nurse | 6 months as a ward nurse. | 0.841 | 0.809 |
| qualification_status | ACCA qualified | ACCA part-qualified, 5 of 13 papers passed. | 0.698 | 0.722 |
| numerical_shortfall | Typing speed of 70 words per minute | Typing speed of 30 words per minute. | 0.863 | 0.857 |
| numerical_shortfall | Supervised a warehouse of 100 staff | Supervised a warehouse of 4 staff. | 0.884 | 0.861 |
| unrelated | Backend API development | Graphic design. | 0.187 | 0.186 |
| unrelated | Financial accounting | Frontend development. | 0.132 | 0.327 |
| unrelated | Kubernetes deployment | Customer service. | 0.036 | 0.070 |
| unrelated | Database administration | Social media marketing. | 0.184 | 0.230 |
| unrelated | Patient care | Optimised SQL queries for a billing system. | 0.261 | 0.230 |
| unrelated | Contract drafting | Baked bread for a family restaurant. | 0.133 | 0.094 |
| unrelated | Classroom management | Repaired diesel engines. | 0.141 | -0.055 |
| unrelated | Talent acquisition | Calibrated laboratory instruments. | 0.085 | 0.021 |
| unrelated | Inventory control | Sang in a community choir. | -0.073 | -0.070 |
| unrelated | Experience with Java | Roasted coffee grown on the island of Java. | 0.335 | 0.185 |
| unrelated | Experience with Python | Cared for a python and other reptiles at the zoo. | 0.397 | 0.279 |
| unrelated | Banking experience | Restored the banks of the river after flooding. | 0.276 | 0.259 |
| unrelated | Bridge construction | Played bridge in a national tournament. | 0.454 | 0.342 |
| unrelated | Quality control | Taught beginners to ski. | 0.087 | 0.088 |

## All contrast pairs (satisfying / misleading)

| Topic | Requirement | Satisfying | Misleading | MiniLM | MPNet |
|---|---|---|---|---|---|
| denial | Professional Python experience | Developed Python applications professionally. | Never developed Python applications professionally. | 0.822 / 0.651 | 0.784 / 0.708 |
| denial | Experience deploying applications using Kubernetes | Deployed applications using Kubernetes. | Deployed applications without using Kubernetes. | 0.903 / 0.845 | 0.910 / 0.790 |
| denial | Experience with Salesforce | I have worked with Salesforce. | I have not worked with Salesforce. | 0.583 / 0.431 | 0.792 / 0.663 |
| denial | Payroll processing | I was responsible for payroll processing. | I was not responsible for payroll processing. | 0.706 / 0.527 | 0.736 / 0.472 |
| denial | Wound care | Trained in wound care. | Not trained in wound care. | 0.756 / 0.691 | 0.695 / 0.671 |
| denial | Budget management | Had full control over the budget. | Had no control over the budget. | 0.574 / 0.478 | 0.408 / 0.372 |
| denial | Experience with Terraform | Terraform was part of my daily work. | Terraform was never part of my daily work. | 0.773 / 0.584 | 0.676 / 0.560 |
| denial | Driving licence | I hold a full driving licence. | I do not hold a driving licence. | 0.698 / 0.700 | 0.579 / 0.537 |
| learning_vs_use | Experience with Docker | I use Docker in production every day. | I am learning Docker in my spare time. | 0.763 / 0.840 | 0.727 / 0.677 |
| learning_vs_use | Experience with React | Built three commercial sites with React. | Started a beginner's course on React. | 0.626 / 0.855 | 0.664 / 0.765 |
| learning_vs_use | Machine learning experience | Put machine learning models into production. | Hope to learn about machine learning models. | 0.576 / 0.597 | 0.627 / 0.646 |
| proficiency | Advanced Excel | Advanced Excel user. | Beginner Excel user. | 0.822 / 0.682 | 0.721 / 0.829 |
| proficiency | Advanced SQL skills | Advanced knowledge of SQL. | Basic knowledge of SQL. | 0.822 / 0.773 | 0.782 / 0.744 |
| proficiency | Fluent French | Fluent French. | Beginner's French. | 0.974 / 0.718 | 0.936 / 0.646 |
| academic_vs_professional | Professional Java experience | Wrote Java for paying clients at a software company. | Wrote Java for coursework at university. | 0.648 / 0.687 | 0.628 / 0.682 |
| academic_vs_professional | Professional data analysis experience | Analysed sales data for a retail company. | Analysed sales data for a university assignment. | 0.480 / 0.406 | 0.471 / 0.446 |
| third_party | Experience with Kubernetes | I ran our Kubernetes cluster. | Another team ran our Kubernetes cluster. | 0.699 / 0.623 | 0.676 / 0.611 |
| third_party | Experience with Tableau | I built the Tableau reports. | An agency built the Tableau reports. | 0.670 / 0.625 | 0.698 / 0.660 |
| third_party | Contract negotiation | Negotiated supplier contracts. | Our lawyers negotiated supplier contracts. | 0.711 / 0.584 | 0.628 / 0.553 |
| third_party | Experience with SAP | Entered purchase orders in SAP. | My manager entered purchase orders in SAP. | 0.587 / 0.492 | 0.607 / 0.560 |
| third_party | Team leadership | Led the support team. | Reported to the person who led the support team. | 0.527 / 0.376 | 0.605 / 0.408 |
| third_party | Experience with Python | Wrote the Python scripts for the project. | Hired contractors who wrote the Python scripts. | 0.499 / 0.538 | 0.478 / 0.373 |
| third_party | Audit experience | Carried out the annual audit. | Made coffee for the people who carried out the annual audit. | 0.588 / 0.508 | 0.651 / 0.492 |
| third_party | Surgical experience | Assisted the surgeon during operations. | Cleaned the rooms where surgeons carried out operations. | 0.706 / 0.591 | 0.727 / 0.671 |
| java_javascript | Experience with Java | Built web services in Java. | Built web services in JavaScript. | 0.599 / 0.327 | 0.510 / 0.269 |
| react_angular | Experience with React | Built customer portals in React. | Built customer portals in Angular. | 0.561 / 0.152 | 0.663 / 0.333 |
| aws_azure | Experience with AWS | Moved twelve servers to AWS. | Moved twelve servers to Azure. | 0.577 / 0.239 | 0.560 / 0.327 |
| docker_kubernetes | Experience with Docker | Worked with Docker for two years. | Worked with Kubernetes for two years. | 0.703 / 0.266 | 0.693 / 0.528 |
| docker_kubernetes | Experience with Kubernetes | Worked with Kubernetes for two years. | Worked with Docker for two years. | 0.768 / 0.262 | 0.752 / 0.485 |
| postgresql_mysql | Experience with PostgreSQL | Tuned slow PostgreSQL queries. | Tuned slow MySQL queries. | 0.500 / 0.259 | 0.536 / 0.307 |
| git_github | Experience with Git | Managed branches and merges with Git. | Managed issues and project boards on GitHub. | 0.609 / 0.509 | 0.582 / 0.561 |
| spanish_portuguese | Fluent Spanish | Fluent Spanish. | Fluent Portuguese. | 0.951 / 0.759 | 0.943 / 0.802 |
| spanish_portuguese | Customer support in Spanish | Answered customer calls in Spanish. | Answered customer calls in Portuguese. | 0.766 / 0.659 | 0.647 / 0.596 |
| other_tool | Experience with Power BI | Published weekly Power BI reports. | Published weekly Tableau reports. | 0.652 / 0.249 | 0.565 / 0.208 |
| months_years | Three years of Python experience | Three years of Python experience. | Three months of Python experience. | 0.974 / 0.927 | 0.917 / 0.894 |
| months_years | Three years of nursing experience | Worked as a nurse for three years. | Worked as a nurse for three months. | 0.798 / 0.751 | 0.843 / 0.797 |
| years | At least five years in sales | Six years in sales. | Two years in sales. | 0.823 / 0.777 | 0.804 / 0.774 |
| years | At least ten years of accounting experience | 12 years of accounting experience. | 2 years of accounting experience. | 0.899 / 0.861 | 0.783 / 0.805 |
| years | Minimum 4 years of teaching | Taught maths for seven years. | Taught maths for one year. | 0.508 / 0.517 | 0.424 / 0.464 |
| months_years | Two years of project management | Managed projects from 2018 to 2022. | Managed projects from March to May 2022. | 0.680 / 0.676 | 0.566 / 0.550 |
| years | 8+ years of software development | Nine years of software development. | Four years of software development. | 0.871 / 0.819 | 0.876 / 0.838 |
| years | At least 3 years with Kubernetes | Kubernetes (5 years) | Kubernetes (1 year) | 0.907 / 0.909 | 0.865 / 0.861 |
| completed_ongoing | Bachelor's degree | Completed a bachelor's degree in 2020. | Left a bachelor's degree unfinished in 2020. | 0.695 / 0.579 | 0.708 / 0.580 |
| completed_ongoing | PMP certification | PMP certified since 2021. | PMP exam booked for next year. | 0.879 / 0.767 | 0.821 / 0.680 |
| completed_ongoing | Master's degree in computer science | Holds a master's degree in computer science. | Studying for a master's degree in computer science. | 0.891 / 0.822 | 0.690 / 0.758 |
| completed_ongoing | ACCA qualified | Fully ACCA qualified. | Part ACCA qualified. | 0.938 / 0.891 | 0.859 / 0.857 |
| completed_ongoing | Registered nurse | Registered nurse. | Student nurse, registration expected next summer. | 0.941 / 0.678 | 0.963 / 0.660 |
| completed_ongoing | AWS certification | Passed the AWS Solutions Architect exam. | Failed the AWS Solutions Architect exam. | 0.645 / 0.548 | 0.608 / 0.496 |
| completed_ongoing | PhD in chemistry | PhD in chemistry awarded in 2019. | PhD in chemistry abandoned in 2019. | 0.794 / 0.719 | 0.809 / 0.671 |
| completed_ongoing | Forklift licence | Forklift licence valid until 2028. | Forklift licence expired in 2016. | 0.859 / 0.746 | 0.769 / 0.839 |
