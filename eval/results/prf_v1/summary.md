# PRF retrieval + page fusion (cached embeddings, no API at eval time)

Formula: `score = alpha*lex + (1-alpha)*cos(seed_vector, node_vector)`; seed = average of top-3 lexical ASR nodes.

## CEQA v0.6

| split | alpha | fuse page | n | Hit@8 | ECR | tIoU | PageAcc@1 |
|---|---:|---|---:|---:|---:|---:|---:|
| dev | 1.0 | False | 73 | 0.973 | 0.961 | 0.704 | 0.110 |
| dev | 1.0 | True | 73 | 1.000 | 0.995 | 0.704 | 0.753 |
| dev | 0.8 | False | 73 | 1.000 | 0.989 | 0.658 | 0.096 |
| dev | 0.8 | True | 73 | 1.000 | 1.000 | 0.658 | 0.781 |
| test | 1.0 | False | 131 | 0.878 | 0.870 | 0.549 | 0.267 |
| test | 1.0 | True | 131 | 0.985 | 0.985 | 0.549 | 0.672 |
| test | 0.8 | False | 131 | 0.901 | 0.897 | 0.555 | 0.199 |
| test | 0.8 | True | 131 | 0.992 | 0.992 | 0.555 | 0.664 |

## 64.95-min long course

| split | alpha | fuse page | n | Hit@8 | ECR | tIoU | PageAcc@1 |
|---|---:|---|---:|---:|---:|---:|---:|
| dev | 1.0 | False | 47 | 0.511 | 0.475 | 0.234 | 0.043 |
| dev | 1.0 | True | 47 | 0.575 | 0.539 | 0.234 | 0.106 |
| dev | 0.8 | False | 47 | 0.362 | 0.337 | 0.236 | 0.021 |
| dev | 0.8 | True | 47 | 0.425 | 0.401 | 0.236 | 0.085 |
| test | 1.0 | False | 55 | 0.636 | 0.636 | 0.324 | 0.145 |
| test | 1.0 | True | 55 | 0.636 | 0.636 | 0.324 | 0.145 |
| test | 0.8 | False | 55 | 0.636 | 0.636 | 0.343 | 0.091 |
| test | 0.8 | True | 55 | 0.636 | 0.636 | 0.343 | 0.091 |

## Caveat

- Cached vectors are from `text-embedding-v3`; this is PRF query expansion, not a new model.
- If cache is absent, falls back to lexical search.
- Long course PageAcc@1 stays 0 because its top-1 evidence is ASR; page fusion is not enough there.
- Read this as a retrieval diagnostic, not a state-of-the-art claim.
