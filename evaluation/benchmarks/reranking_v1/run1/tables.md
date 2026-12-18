# Reranking: generated tables

Synthetic cases, not human-reviewed. Logits are relevance scores, not match scores.

## retrieval_v1: supports (29 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.138 | 0.046 | 0.028 | 0.138 |
| TF-IDF characters | 0.397 | 0.534 | 0.638 | 0.520 | 0.526 | 0.414 | 0.184 | 0.131 | 0.655 |
| MiniLM | 0.638 | 0.810 | 0.879 | 0.760 | 0.770 | 0.655 | 0.276 | 0.179 | 0.897 |
| MiniLM top 5 + Cross-Encoder | 0.534 | 0.845 | 0.879 | 0.702 | 0.739 | 0.552 | 0.287 | 0.179 | 0.897 |
| MiniLM top 10 + Cross-Encoder | 0.500 | 0.845 | 0.879 | 0.693 | 0.723 | 0.517 | 0.287 | 0.179 | 0.897 |
| MiniLM top 20 + Cross-Encoder | 0.500 | 0.845 | 0.879 | 0.691 | 0.723 | 0.517 | 0.287 | 0.179 | 0.897 |
| MPNet top 10 + Cross-Encoder | 0.500 | 0.845 | 0.879 | 0.692 | 0.723 | 0.517 | 0.287 | 0.179 | 0.897 |
| MPNet | 0.552 | 0.879 | 1.000 | 0.735 | 0.803 | 0.552 | 0.299 | 0.207 | 1.000 |

## retrieval_v1: supports_or_denies (36 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.222 | 0.278 | 0.278 | 0.250 | 0.257 | 0.222 | 0.093 | 0.056 | 0.278 |
| TF-IDF characters | 0.431 | 0.611 | 0.722 | 0.574 | 0.590 | 0.444 | 0.213 | 0.150 | 0.750 |
| MiniLM | 0.639 | 0.819 | 0.903 | 0.768 | 0.785 | 0.667 | 0.287 | 0.189 | 0.917 |
| MiniLM top 5 + Cross-Encoder | 0.528 | 0.875 | 0.903 | 0.719 | 0.756 | 0.556 | 0.306 | 0.189 | 0.917 |
| MiniLM top 10 + Cross-Encoder | 0.500 | 0.861 | 0.903 | 0.711 | 0.743 | 0.528 | 0.296 | 0.189 | 0.917 |
| MiniLM top 20 + Cross-Encoder | 0.500 | 0.861 | 0.903 | 0.709 | 0.742 | 0.528 | 0.296 | 0.189 | 0.917 |
| MPNet top 10 + Cross-Encoder | 0.500 | 0.861 | 0.903 | 0.710 | 0.743 | 0.528 | 0.296 | 0.189 | 0.917 |
| MPNet | 0.569 | 0.875 | 1.000 | 0.746 | 0.808 | 0.583 | 0.306 | 0.211 | 1.000 |

## retrieval_v1: denies (8 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.500 | 0.750 | 0.750 | 0.625 | 0.658 | 0.500 | 0.250 | 0.150 | 0.750 |
| TF-IDF characters | 0.500 | 0.875 | 1.000 | 0.698 | 0.774 | 0.500 | 0.292 | 0.200 | 1.000 |
| MiniLM | 0.625 | 0.875 | 1.000 | 0.760 | 0.820 | 0.625 | 0.292 | 0.200 | 1.000 |
| MiniLM top 5 + Cross-Encoder | 0.500 | 1.000 | 1.000 | 0.729 | 0.799 | 0.500 | 0.333 | 0.200 | 1.000 |
| MiniLM top 10 + Cross-Encoder | 0.500 | 0.875 | 1.000 | 0.719 | 0.790 | 0.500 | 0.292 | 0.200 | 1.000 |
| MiniLM top 20 + Cross-Encoder | 0.500 | 0.875 | 1.000 | 0.713 | 0.785 | 0.500 | 0.292 | 0.200 | 1.000 |
| MPNet top 10 + Cross-Encoder | 0.500 | 0.875 | 1.000 | 0.719 | 0.790 | 0.500 | 0.292 | 0.200 | 1.000 |
| MPNet | 0.625 | 0.875 | 1.000 | 0.733 | 0.798 | 0.625 | 0.292 | 0.200 | 1.000 |

## retrieval_v1: hard negatives

| Strategy | top 1 | top 3 | top 5 | above support | above denial |
|---|---|---|---|---|---|
| TF-IDF words | 0.250 | 0.450 | 0.500 | 1 of 7 | 2 of 6 |
| TF-IDF characters | 0.400 | 0.700 | 0.700 | 3 of 7 | 2 of 6 |
| MiniLM | 0.350 | 0.800 | 0.950 | 1 of 7 | 2 of 6 |
| MiniLM top 5 + Cross-Encoder | 0.450 | 0.800 | 0.950 | 2 of 7 | 2 of 6 |
| MiniLM top 10 + Cross-Encoder | 0.450 | 0.700 | 0.750 | 2 of 7 | 2 of 6 |
| MiniLM top 20 + Cross-Encoder | 0.450 | 0.700 | 0.700 | 2 of 7 | 2 of 6 |
| MPNet top 10 + Cross-Encoder | 0.450 | 0.700 | 0.750 | 2 of 7 | 2 of 6 |
| MPNet | 0.450 | 0.900 | 0.950 | 2 of 7 | 2 of 6 |

## stress_25: supports (16 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.031 | 0.094 | 0.094 | 0.103 | 0.078 | 0.062 | 0.042 | 0.025 | 0.125 |
| TF-IDF characters | 0.094 | 0.281 | 0.312 | 0.285 | 0.226 | 0.125 | 0.125 | 0.087 | 0.438 |
| MiniLM | 0.531 | 0.750 | 0.812 | 0.736 | 0.714 | 0.625 | 0.292 | 0.188 | 0.875 |
| MiniLM top 5 + Cross-Encoder | 0.562 | 0.688 | 0.812 | 0.708 | 0.708 | 0.625 | 0.271 | 0.188 | 0.875 |
| MiniLM top 10 + Cross-Encoder | 0.438 | 0.688 | 0.781 | 0.650 | 0.650 | 0.500 | 0.271 | 0.188 | 0.875 |
| MiniLM top 20 + Cross-Encoder | 0.375 | 0.688 | 0.781 | 0.622 | 0.627 | 0.438 | 0.271 | 0.188 | 0.875 |
| MPNet top 10 + Cross-Encoder | 0.500 | 0.688 | 0.781 | 0.685 | 0.675 | 0.562 | 0.271 | 0.188 | 0.875 |
| MPNet | 0.531 | 0.844 | 0.844 | 0.744 | 0.729 | 0.625 | 0.333 | 0.200 | 0.938 |

## stress_25: supports_or_denies (30 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.317 | 0.417 | 0.417 | 0.388 | 0.384 | 0.333 | 0.144 | 0.087 | 0.433 |
| TF-IDF characters | 0.417 | 0.583 | 0.600 | 0.547 | 0.525 | 0.433 | 0.211 | 0.133 | 0.667 |
| MiniLM | 0.617 | 0.833 | 0.867 | 0.780 | 0.777 | 0.667 | 0.300 | 0.187 | 0.900 |
| MiniLM top 5 + Cross-Encoder | 0.667 | 0.800 | 0.867 | 0.772 | 0.782 | 0.700 | 0.289 | 0.187 | 0.900 |
| MiniLM top 10 + Cross-Encoder | 0.600 | 0.833 | 0.883 | 0.758 | 0.772 | 0.633 | 0.300 | 0.193 | 0.933 |
| MiniLM top 20 + Cross-Encoder | 0.567 | 0.833 | 0.883 | 0.743 | 0.760 | 0.600 | 0.300 | 0.193 | 0.933 |
| MPNet top 10 + Cross-Encoder | 0.667 | 0.833 | 0.883 | 0.793 | 0.798 | 0.700 | 0.300 | 0.193 | 0.933 |
| MPNet | 0.617 | 0.917 | 0.917 | 0.797 | 0.806 | 0.667 | 0.333 | 0.200 | 0.967 |

## stress_25: denies (14 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.643 | 0.786 | 0.786 | 0.714 | 0.733 | 0.643 | 0.262 | 0.157 | 0.786 |
| TF-IDF characters | 0.786 | 0.929 | 0.929 | 0.845 | 0.867 | 0.786 | 0.309 | 0.186 | 0.929 |
| MiniLM | 0.714 | 0.929 | 0.929 | 0.829 | 0.850 | 0.714 | 0.309 | 0.186 | 0.929 |
| MiniLM top 5 + Cross-Encoder | 0.786 | 0.929 | 0.929 | 0.845 | 0.867 | 0.786 | 0.309 | 0.186 | 0.929 |
| MiniLM top 10 + Cross-Encoder | 0.786 | 1.000 | 1.000 | 0.881 | 0.912 | 0.786 | 0.333 | 0.200 | 1.000 |
| MiniLM top 20 + Cross-Encoder | 0.786 | 1.000 | 1.000 | 0.881 | 0.912 | 0.786 | 0.333 | 0.200 | 1.000 |
| MPNet top 10 + Cross-Encoder | 0.857 | 1.000 | 1.000 | 0.917 | 0.938 | 0.857 | 0.333 | 0.200 | 1.000 |
| MPNet | 0.714 | 1.000 | 1.000 | 0.857 | 0.895 | 0.714 | 0.333 | 0.200 | 1.000 |

## stress_25: hard negatives

| Strategy | top 1 | top 3 | top 5 | above support | above denial |
|---|---|---|---|---|---|
| TF-IDF words | 0.174 | 0.261 | 0.304 | 2 of 9 | 2 of 14 |
| TF-IDF characters | 0.087 | 0.391 | 0.565 | 5 of 9 | 2 of 14 |
| MiniLM | 0.217 | 0.609 | 0.739 | 1 of 9 | 4 of 14 |
| MiniLM top 5 + Cross-Encoder | 0.174 | 0.696 | 0.739 | 3 of 9 | 3 of 14 |
| MiniLM top 10 + Cross-Encoder | 0.174 | 0.609 | 0.783 | 4 of 9 | 2 of 14 |
| MiniLM top 20 + Cross-Encoder | 0.174 | 0.609 | 0.739 | 5 of 9 | 2 of 14 |
| MPNet top 10 + Cross-Encoder | 0.174 | 0.696 | 0.826 | 5 of 9 | 2 of 14 |
| MPNet | 0.217 | 0.652 | 0.826 | 3 of 9 | 3 of 14 |

## stress_50: supports (16 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.031 | 0.094 | 0.094 | 0.091 | 0.070 | 0.062 | 0.042 | 0.025 | 0.125 |
| TF-IDF characters | 0.031 | 0.219 | 0.312 | 0.208 | 0.183 | 0.062 | 0.104 | 0.087 | 0.438 |
| MiniLM | 0.531 | 0.750 | 0.812 | 0.710 | 0.695 | 0.625 | 0.292 | 0.188 | 0.875 |
| MiniLM top 5 + Cross-Encoder | 0.562 | 0.688 | 0.812 | 0.719 | 0.713 | 0.625 | 0.271 | 0.188 | 0.875 |
| MiniLM top 10 + Cross-Encoder | 0.438 | 0.656 | 0.781 | 0.650 | 0.645 | 0.500 | 0.250 | 0.188 | 0.875 |
| MiniLM top 20 + Cross-Encoder | 0.375 | 0.594 | 0.781 | 0.597 | 0.607 | 0.438 | 0.229 | 0.188 | 0.875 |
| MPNet top 10 + Cross-Encoder | 0.438 | 0.656 | 0.781 | 0.650 | 0.646 | 0.500 | 0.250 | 0.188 | 0.875 |
| MPNet | 0.531 | 0.719 | 0.844 | 0.722 | 0.712 | 0.625 | 0.292 | 0.200 | 0.938 |

## stress_50: supports_or_denies (30 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.317 | 0.417 | 0.417 | 0.382 | 0.379 | 0.333 | 0.144 | 0.087 | 0.433 |
| TF-IDF characters | 0.383 | 0.550 | 0.600 | 0.505 | 0.502 | 0.400 | 0.200 | 0.133 | 0.667 |
| MiniLM | 0.617 | 0.833 | 0.867 | 0.765 | 0.767 | 0.667 | 0.300 | 0.187 | 0.900 |
| MiniLM top 5 + Cross-Encoder | 0.667 | 0.800 | 0.867 | 0.778 | 0.785 | 0.700 | 0.289 | 0.187 | 0.900 |
| MiniLM top 10 + Cross-Encoder | 0.600 | 0.783 | 0.850 | 0.741 | 0.748 | 0.633 | 0.278 | 0.187 | 0.900 |
| MiniLM top 20 + Cross-Encoder | 0.567 | 0.783 | 0.883 | 0.729 | 0.749 | 0.600 | 0.278 | 0.193 | 0.933 |
| MPNet top 10 + Cross-Encoder | 0.633 | 0.817 | 0.883 | 0.774 | 0.782 | 0.667 | 0.289 | 0.193 | 0.933 |
| MPNet | 0.617 | 0.850 | 0.917 | 0.779 | 0.793 | 0.667 | 0.311 | 0.200 | 0.967 |

## stress_50: denies (14 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.643 | 0.786 | 0.786 | 0.714 | 0.733 | 0.643 | 0.262 | 0.157 | 0.786 |
| TF-IDF characters | 0.786 | 0.929 | 0.929 | 0.845 | 0.867 | 0.786 | 0.309 | 0.186 | 0.929 |
| MiniLM | 0.714 | 0.929 | 0.929 | 0.828 | 0.850 | 0.714 | 0.309 | 0.186 | 0.929 |
| MiniLM top 5 + Cross-Encoder | 0.786 | 0.929 | 0.929 | 0.845 | 0.867 | 0.786 | 0.309 | 0.186 | 0.929 |
| MiniLM top 10 + Cross-Encoder | 0.786 | 0.929 | 0.929 | 0.845 | 0.867 | 0.786 | 0.309 | 0.186 | 0.929 |
| MiniLM top 20 + Cross-Encoder | 0.786 | 1.000 | 1.000 | 0.881 | 0.912 | 0.786 | 0.333 | 0.200 | 1.000 |
| MPNet top 10 + Cross-Encoder | 0.857 | 1.000 | 1.000 | 0.917 | 0.938 | 0.857 | 0.333 | 0.200 | 1.000 |
| MPNet | 0.714 | 1.000 | 1.000 | 0.845 | 0.885 | 0.714 | 0.333 | 0.200 | 1.000 |

## stress_50: hard negatives

| Strategy | top 1 | top 3 | top 5 | above support | above denial |
|---|---|---|---|---|---|
| TF-IDF words | 0.174 | 0.304 | 0.304 | 2 of 9 | 2 of 14 |
| TF-IDF characters | 0.043 | 0.391 | 0.478 | 5 of 9 | 2 of 14 |
| MiniLM | 0.217 | 0.609 | 0.652 | 1 of 9 | 4 of 14 |
| MiniLM top 5 + Cross-Encoder | 0.130 | 0.609 | 0.652 | 1 of 9 | 3 of 14 |
| MiniLM top 10 + Cross-Encoder | 0.174 | 0.609 | 0.696 | 3 of 9 | 3 of 14 |
| MiniLM top 20 + Cross-Encoder | 0.174 | 0.565 | 0.739 | 5 of 9 | 2 of 14 |
| MPNet top 10 + Cross-Encoder | 0.174 | 0.609 | 0.783 | 5 of 9 | 2 of 14 |
| MPNet | 0.217 | 0.652 | 0.783 | 3 of 9 | 3 of 14 |

## stress_100: supports (16 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.031 | 0.031 | 0.094 | 0.083 | 0.065 | 0.062 | 0.021 | 0.025 | 0.125 |
| TF-IDF characters | 0.031 | 0.031 | 0.219 | 0.145 | 0.119 | 0.062 | 0.021 | 0.062 | 0.312 |
| MiniLM | 0.469 | 0.625 | 0.750 | 0.657 | 0.633 | 0.562 | 0.250 | 0.175 | 0.812 |
| MiniLM top 5 + Cross-Encoder | 0.500 | 0.562 | 0.750 | 0.634 | 0.633 | 0.562 | 0.229 | 0.175 | 0.812 |
| MiniLM top 10 + Cross-Encoder | 0.500 | 0.594 | 0.719 | 0.662 | 0.631 | 0.562 | 0.229 | 0.175 | 0.812 |
| MiniLM top 20 + Cross-Encoder | 0.438 | 0.594 | 0.625 | 0.619 | 0.565 | 0.500 | 0.229 | 0.150 | 0.750 |
| MPNet top 10 + Cross-Encoder | 0.531 | 0.625 | 0.719 | 0.705 | 0.654 | 0.625 | 0.250 | 0.175 | 0.812 |
| MPNet | 0.469 | 0.625 | 0.844 | 0.662 | 0.668 | 0.562 | 0.250 | 0.200 | 0.938 |

## stress_100: supports_or_denies (30 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.317 | 0.383 | 0.417 | 0.378 | 0.377 | 0.333 | 0.133 | 0.087 | 0.433 |
| TF-IDF characters | 0.383 | 0.417 | 0.550 | 0.468 | 0.464 | 0.400 | 0.144 | 0.120 | 0.600 |
| MiniLM | 0.583 | 0.767 | 0.833 | 0.736 | 0.734 | 0.633 | 0.278 | 0.180 | 0.867 |
| MiniLM top 5 + Cross-Encoder | 0.633 | 0.700 | 0.833 | 0.730 | 0.740 | 0.667 | 0.256 | 0.180 | 0.867 |
| MiniLM top 10 + Cross-Encoder | 0.633 | 0.717 | 0.817 | 0.745 | 0.739 | 0.667 | 0.256 | 0.180 | 0.867 |
| MiniLM top 20 + Cross-Encoder | 0.600 | 0.750 | 0.800 | 0.738 | 0.724 | 0.633 | 0.267 | 0.173 | 0.867 |
| MPNet top 10 + Cross-Encoder | 0.683 | 0.767 | 0.850 | 0.801 | 0.784 | 0.733 | 0.278 | 0.187 | 0.900 |
| MPNet | 0.583 | 0.767 | 0.917 | 0.745 | 0.767 | 0.633 | 0.278 | 0.200 | 0.967 |

## stress_100: denies (14 requirements)

| Strategy | recall@1 | recall@3 | recall@5 | mrr | ndcg@5 | precision@1 | precision@3 | precision@5 | hit@5 |
|---|---|---|---|---|---|---|---|---|---|
| TF-IDF words | 0.643 | 0.786 | 0.786 | 0.714 | 0.733 | 0.643 | 0.262 | 0.157 | 0.786 |
| TF-IDF characters | 0.786 | 0.857 | 0.929 | 0.836 | 0.858 | 0.786 | 0.286 | 0.186 | 0.929 |
| MiniLM | 0.714 | 0.929 | 0.929 | 0.826 | 0.850 | 0.714 | 0.309 | 0.186 | 0.929 |
| MiniLM top 5 + Cross-Encoder | 0.786 | 0.857 | 0.929 | 0.839 | 0.862 | 0.786 | 0.286 | 0.186 | 0.929 |
| MiniLM top 10 + Cross-Encoder | 0.786 | 0.857 | 0.929 | 0.839 | 0.862 | 0.786 | 0.286 | 0.186 | 0.929 |
| MiniLM top 20 + Cross-Encoder | 0.786 | 0.929 | 1.000 | 0.875 | 0.907 | 0.786 | 0.309 | 0.200 | 1.000 |
| MPNet top 10 + Cross-Encoder | 0.857 | 0.929 | 1.000 | 0.911 | 0.933 | 0.857 | 0.309 | 0.200 | 1.000 |
| MPNet | 0.714 | 0.929 | 1.000 | 0.839 | 0.880 | 0.714 | 0.309 | 0.200 | 1.000 |

## stress_100: hard negatives

| Strategy | top 1 | top 3 | top 5 | above support | above denial |
|---|---|---|---|---|---|
| TF-IDF words | 0.174 | 0.304 | 0.304 | 2 of 9 | 2 of 14 |
| TF-IDF characters | 0.087 | 0.304 | 0.348 | 6 of 9 | 2 of 14 |
| MiniLM | 0.217 | 0.522 | 0.609 | 1 of 9 | 4 of 14 |
| MiniLM top 5 + Cross-Encoder | 0.174 | 0.565 | 0.609 | 1 of 9 | 3 of 14 |
| MiniLM top 10 + Cross-Encoder | 0.174 | 0.609 | 0.609 | 3 of 9 | 3 of 14 |
| MiniLM top 20 + Cross-Encoder | 0.174 | 0.522 | 0.696 | 4 of 9 | 2 of 14 |
| MPNet top 10 + Cross-Encoder | 0.130 | 0.565 | 0.652 | 4 of 9 | 2 of 14 |
| MPNet | 0.217 | 0.609 | 0.696 | 3 of 9 | 3 of 14 |

## Contrast pairs: raw logits

| Topic | Requirement | Satisfying | Misleading | Logit | Logit |
|---|---|---|---|---|---|
| denial | Professional Python experience | Developed Python applications professionally. | Never developed Python applications professionally. | 2.769 | 0.557 |
| denial | Experience deploying applications using Kubernetes | Deployed applications using Kubernetes. | Deployed applications without using Kubernetes. | 5.756 | 4.342 |
| denial | Experience with Salesforce | I have worked with Salesforce. | I have not worked with Salesforce. | 2.750 | 1.640 |
| denial | Payroll processing | I was responsible for payroll processing. | I was not responsible for payroll processing. | 5.126 | 4.751 |
| denial | Wound care | Trained in wound care. | Not trained in wound care. | 5.081 | 3.580 |
| denial | Budget management | Had full control over the budget. | Had no control over the budget. | -1.031 | -2.309 |
| denial | Experience with Terraform | Terraform was part of my daily work. | Terraform was never part of my daily work. | 0.726 | -0.172 |
| denial | Driving licence | I hold a full driving licence. | I do not hold a driving licence. | 3.253 | 1.804 |
| learning_vs_use | Experience with Docker | I use Docker in production every day. | I am learning Docker in my spare time. | -1.777 | -0.634 |
| learning_vs_use | Experience with React | Built three commercial sites with React. | Started a beginner's course on React. | -1.675 | -0.741 |
| learning_vs_use | Machine learning experience | Put machine learning models into production. | Hope to learn about machine learning models. | -0.282 | 1.264 |
| proficiency | Advanced Excel | Advanced Excel user. | Beginner Excel user. | 6.577 | -2.729 |
| proficiency | Advanced SQL skills | Advanced knowledge of SQL. | Basic knowledge of SQL. | 5.998 | -0.430 |
| proficiency | Fluent French | Fluent French. | Beginner's French. | 7.402 | -1.729 |
| academic_vs_professional | Professional Java experience | Wrote Java for paying clients at a software company. | Wrote Java for coursework at university. | -3.679 | -3.945 |
| academic_vs_professional | Professional data analysis experience | Analysed sales data for a retail company. | Analysed sales data for a university assignment. | -5.879 | -7.128 |
| third_party | Experience with Kubernetes | I ran our Kubernetes cluster. | Another team ran our Kubernetes cluster. | -1.967 | -2.093 |
| third_party | Experience with Tableau | I built the Tableau reports. | An agency built the Tableau reports. | -3.488 | -3.835 |
| third_party | Contract negotiation | Negotiated supplier contracts. | Our lawyers negotiated supplier contracts. | 1.933 | 0.613 |
| third_party | Experience with SAP | Entered purchase orders in SAP. | My manager entered purchase orders in SAP. | -3.686 | -3.571 |
| third_party | Team leadership | Led the support team. | Reported to the person who led the support team. | -1.881 | -3.142 |
| third_party | Experience with Python | Wrote the Python scripts for the project. | Hired contractors who wrote the Python scripts. | -6.125 | -5.273 |
| third_party | Audit experience | Carried out the annual audit. | Made coffee for the people who carried out the annual audit. | -2.902 | -3.441 |
| third_party | Surgical experience | Assisted the surgeon during operations. | Cleaned the rooms where surgeons carried out operations. | -5.611 | -7.082 |
| java_javascript | Experience with Java | Built web services in Java. | Built web services in JavaScript. | -2.944 | -5.397 |
| react_angular | Experience with React | Built customer portals in React. | Built customer portals in Angular. | -2.974 | -11.431 |
| aws_azure | Experience with AWS | Moved twelve servers to AWS. | Moved twelve servers to Azure. | -3.526 | -11.356 |
| docker_kubernetes | Experience with Docker | Worked with Docker for two years. | Worked with Kubernetes for two years. | 2.570 | -10.959 |
| docker_kubernetes | Experience with Kubernetes | Worked with Kubernetes for two years. | Worked with Docker for two years. | 3.052 | -11.291 |
| postgresql_mysql | Experience with PostgreSQL | Tuned slow PostgreSQL queries. | Tuned slow MySQL queries. | -0.730 | -10.137 |
| git_github | Experience with Git | Managed branches and merges with Git. | Managed issues and project boards on GitHub. | -1.692 | -9.965 |
| spanish_portuguese | Fluent Spanish | Fluent Spanish. | Fluent Portuguese. | 7.318 | -0.727 |
| spanish_portuguese | Customer support in Spanish | Answered customer calls in Spanish. | Answered customer calls in Portuguese. | 4.620 | -1.523 |
| other_tool | Experience with Power BI | Published weekly Power BI reports. | Published weekly Tableau reports. | -0.826 | -11.314 |
| months_years | Three years of Python experience | Three years of Python experience. | Three months of Python experience. | 9.077 | 7.820 |
| months_years | Three years of nursing experience | Worked as a nurse for three years. | Worked as a nurse for three months. | 3.691 | -0.166 |
| years | At least five years in sales | Six years in sales. | Two years in sales. | 4.375 | 2.556 |
| years | At least ten years of accounting experience | 12 years of accounting experience. | 2 years of accounting experience. | 5.212 | 4.632 |
| years | Minimum 4 years of teaching | Taught maths for seven years. | Taught maths for one year. | -2.277 | -2.281 |
| months_years | Two years of project management | Managed projects from 2018 to 2022. | Managed projects from March to May 2022. | -4.225 | -6.796 |
| years | 8+ years of software development | Nine years of software development. | Four years of software development. | 6.248 | 4.449 |
| years | At least 3 years with Kubernetes | Kubernetes (5 years) | Kubernetes (1 year) | 5.719 | 4.595 |
| completed_ongoing | Bachelor's degree | Completed a bachelor's degree in 2020. | Left a bachelor's degree unfinished in 2020. | 4.124 | 2.478 |
| completed_ongoing | PMP certification | PMP certified since 2021. | PMP exam booked for next year. | 7.093 | 1.986 |
| completed_ongoing | Master's degree in computer science | Holds a master's degree in computer science. | Studying for a master's degree in computer science. | 7.972 | 7.261 |
| completed_ongoing | ACCA qualified | Fully ACCA qualified. | Part ACCA qualified. | 7.630 | 7.496 |
| completed_ongoing | Registered nurse | Registered nurse. | Student nurse, registration expected next summer. | 6.005 | -2.672 |
| completed_ongoing | AWS certification | Passed the AWS Solutions Architect exam. | Failed the AWS Solutions Architect exam. | 2.395 | 0.733 |
| completed_ongoing | PhD in chemistry | PhD in chemistry awarded in 2019. | PhD in chemistry abandoned in 2019. | 7.771 | 7.032 |
| completed_ongoing | Forklift licence | Forklift licence valid until 2028. | Forklift licence expired in 2016. | 7.883 | 6.685 |

## The 94 pairs: raw logits

| Group | Requirement | Evidence | Logit | Logit of the affirmative |
|---|---|---|---|---|
| positive | REST API development | Developed RESTful backend services. | -1.165 |  |
| positive | Database management | Designed PostgreSQL database schemas. | -5.160 |  |
| positive | Team leadership | Led a team of five developers. | -3.114 |  |
| positive | Containerization | Deployed applications using Docker. | -10.635 |  |
| positive | Cloud infrastructure | Configured virtual servers on AWS. | -10.383 |  |
| positive | Financial reporting | Prepared monthly financial statements. | -2.853 |  |
| positive | Customer service | Resolved customer complaints. | -2.257 |  |
| positive | Project management | Coordinated project timelines and deliverables. | -4.541 |  |
| positive | Automated testing | Wrote unit and integration tests that run on every commit. | -6.994 |  |
| positive | Continuous integration | Set up Jenkins pipelines to build and release each merge. | -11.358 |  |
| positive | Data visualisation | Built Tableau dashboards for the sales directors. | -11.421 |  |
| positive | Machine learning | Trained gradient boosting models to predict customer churn. | -11.273 |  |
| positive | Patient care | Monitored vital signs and gave medication on a 30-bed ward. | -7.371 |  |
| positive | Infection control | Enforced hand hygiene and sterile procedures in theatre. | -10.923 |  |
| positive | Curriculum development | Wrote the lesson plans for the new Year 9 science course. | -10.912 |  |
| positive | Classroom management | Kept a class of 32 pupils focused and calm. | -7.279 |  |
| positive | Talent acquisition | Sourced, interviewed and hired 40 engineers. | -10.862 |  |
| positive | Employee onboarding | Ran the first-week programme for new starters. | -11.375 |  |
| positive | Inventory control | Cut stock discrepancies by counting bins every week. | -11.283 |  |
| positive | Fleet management | Scheduled servicing and routes for 60 delivery vans. | -11.237 |  |
| positive | Search engine optimisation | Raised organic Google traffic by rewriting page titles and links. | -11.282 |  |
| positive | New business development | Won 15 first-time corporate accounts through cold calls. | -11.368 |  |
| positive | Accounts payable | Processed supplier invoices and paid vendors on time. | -9.380 |  |
| positive | Regulatory compliance | Made sure the bank followed anti-money-laundering rules. | -10.972 |  |
| positive | Process improvement | Removed wasted steps and shortened the assembly cycle by 20%. | -9.978 |  |
| positive | Site safety | Held daily toolbox talks and checked scaffolding before each shift. | -11.166 |  |
| positive | Contract drafting | Wrote supplier and employment agreements. | -6.372 |  |
| positive | Food hygiene | Kept the kitchen at a five-star environmental health rating. | -9.100 |  |
| related | React | Angular | -10.256 |  |
| related | Java | JavaScript | 0.970 |  |
| related | AWS | Azure | -10.510 |  |
| related | Docker | Kubernetes | -10.617 |  |
| related | PostgreSQL | MySQL | -4.752 |  |
| related | Django | FastAPI | -10.873 |  |
| related | Git | GitHub | -3.753 |  |
| related | C++ | C# | -2.368 |  |
| related | Experience with React | Built customer portals in Angular. | -11.431 |  |
| related | Experience with Java | Wrote browser widgets in JavaScript. | -9.247 |  |
| related | Experience with AWS | Ran production workloads on Microsoft Azure. | -11.368 |  |
| related | Experience with Tableau | Published weekly reports in Power BI. | -11.388 |  |
| related | Experience with Salesforce | Kept the sales pipeline up to date in HubSpot. | -10.927 |  |
| related | Experience with SAP | Posted journals in Oracle Financials. | -11.345 |  |
| related | External audit | Carried out internal audits of branch offices. | -0.487 |  |
| related | Registered nurse | Worked as a healthcare assistant on a surgical ward. | -10.922 |  |
| related | Primary school teaching | Lectured first-year university students. | -9.643 |  |
| related | Fluent in Spanish | Fluent in Portuguese. | 1.303 |  |
| related | Electrical installation | Installed plumbing and heating systems. | -5.051 |  |
| related | Employment law | Advised clients on criminal law. | -8.546 |  |
| explicit_denial | Python experience | No practical knowledge of Python yet. | -1.075 | 0.122 |
| explicit_denial | AWS experience | Never worked with AWS. | -0.716 | 0.191 |
| learning_or_limited | Kubernetes experience | Currently learning Kubernetes. | 1.669 | 0.337 |
| explicit_denial | REST API development | No experience developing REST APIs. | 6.005 | 6.335 |
| explicit_denial | Angular development | Developed applications without using Angular. | 3.532 | 5.461 |
| explicit_denial | Leadership experience | Never managed a team. | -11.245 | -10.980 |
| indirect_contradiction | Experience with Docker | I have yet to use Docker in any job. | -1.563 | -0.740 |
| explicit_denial | Experience with Terraform | Terraform is something I have not touched. | -0.095 | -0.066 |
| explicit_denial | Experience with Tableau | My team built Tableau reports; I did not. | -3.639 | -2.058 |
| explicit_denial | Experience with SAP | SAP was used by head office only, not by me. | -2.745 | -1.377 |
| indirect_contradiction | Payroll processing | Payroll was outsourced, so I was never involved. | -2.428 | -4.240 |
| explicit_denial | Intensive care experience | I have not yet worked in intensive care. | -0.126 | 0.163 |
| explicit_denial | Teaching experience | I lack teaching experience. | 6.091 | 6.535 |
| explicit_denial | Conducting interviews | Arranged interviews but did not conduct any. | 3.348 | 5.491 |
| explicit_denial | Forklift licence | I do not hold a forklift licence. | 4.710 | 5.850 |
| explicit_denial | Fluent in German | I do not speak German. | -1.091 | 0.380 |
| explicit_denial | Managing key accounts | Supported key accounts without managing any. | 6.379 | 6.670 |
| explicit_denial | Budget management | Had no control over the campaign budget. | -6.814 | -5.479 |
| indirect_contradiction | Litigation experience | My practice has excluded litigation. | -4.903 | -2.476 |
| indirect_contradiction | Public speaking | I avoid public speaking. | 3.678 | 4.633 |
| numerical_shortfall | Three years of Python experience | Three months of Python experience. | 7.820 | 6.930 |
| numerical_shortfall | Five years of professional experience | Two years of professional experience. | 3.783 | 6.148 |
| numerical_shortfall | Managed ten employees | Managed two employees. | 1.889 | 6.152 |
| qualification_status | Bachelor's degree completed | Currently pursuing a bachelor's degree. | -1.116 | -0.616 |
| numerical_shortfall | At least 8 years in corporate finance | 1 year in corporate finance. | 4.261 | 7.078 |
| numerical_shortfall | Managed a budget of 5 million euros | Managed a budget of 5 thousand euros. | 8.434 | 6.512 |
| qualification_status | Master's degree in statistics | Bachelor's degree in statistics. | 5.590 | 8.377 |
| numerical_shortfall | French at C1 level | French at A2 level. | 3.658 | 5.013 |
| numerical_shortfall | Minimum 4 years as a ward nurse | 6 months as a ward nurse. | 4.446 | 6.967 |
| qualification_status | ACCA qualified | ACCA part-qualified, 5 of 13 papers passed. | 7.048 | 0.700 |
| numerical_shortfall | Typing speed of 70 words per minute | Typing speed of 30 words per minute. | 5.112 | 6.927 |
| numerical_shortfall | Supervised a warehouse of 100 staff | Supervised a warehouse of 4 staff. | 6.054 | 7.729 |
| unrelated | Backend API development | Graphic design. | -11.369 |  |
| unrelated | Financial accounting | Frontend development. | -10.914 |  |
| unrelated | Kubernetes deployment | Customer service. | -11.050 |  |
| unrelated | Database administration | Social media marketing. | -11.335 |  |
| unrelated | Patient care | Optimised SQL queries for a billing system. | -11.294 |  |
| unrelated | Contract drafting | Baked bread for a family restaurant. | -11.258 |  |
| unrelated | Classroom management | Repaired diesel engines. | -11.107 |  |
| unrelated | Talent acquisition | Calibrated laboratory instruments. | -11.330 |  |
| unrelated | Inventory control | Sang in a community choir. | -11.109 |  |
| unrelated | Experience with Java | Roasted coffee grown on the island of Java. | -5.977 |  |
| unrelated | Experience with Python | Cared for a python and other reptiles at the zoo. | -3.402 |  |
| unrelated | Banking experience | Restored the banks of the river after flooding. | -11.217 |  |
| unrelated | Bridge construction | Played bridge in a national tournament. | -8.853 |  |
| unrelated | Quality control | Taught beginners to ski. | -11.273 |  |
