# Learned reranker · v0.6 + long course

- train: v0.6 dev 73 + long dev 47 answerable
- test: v0.6 131 / long 55 answerable
- model: pairwise logistic ranker (numpy); no embeddings/API; trained on dev only

## v06_test (n=131, candidate-pool recall=1.000)

| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |
|---|---:|---:|---:|---:|---:|
| fixed search top-8 | 0.878 | 0.870 | 0.748 | 0.267 | 0.706 |
| pool + fused top-8 | 0.878 | 0.870 | 0.748 | 0.267 | 0.706 |
| learned reranker | 1.000 | 1.000 | 0.580 | 0.603 | 0.794 |

## long_test (n=55, candidate-pool recall=0.964)

| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |
|---|---:|---:|---:|---:|---:|
| fixed search top-8 | 0.545 | 0.536 | 0.545 | 0.000 | 0.370 |
| pool + fused top-8 | 0.545 | 0.536 | 0.545 | 0.000 | 0.370 |
| learned reranker | 0.273 | 0.273 | 0.273 | 0.000 | 0.132 |

## Feature weights

| feature | weight |
|---|---:|
| fused | +0.2607 |
| lex | +0.2607 |
| cos | +0.0000 |
| is_asr | +0.2562 |
| is_page | -0.2562 |
| lex_x_page | +0.1697 |
| lex_x_asr | +0.1642 |
| fused_rank | -0.0629 |
| lex_rank | -0.0629 |
| t_start_rel | -0.3300 |
| t_end_rel | -0.2828 |
| span_rel | +0.4157 |
| from_end | +0.2828 |
| text_len_log | +0.1256 |
| q_len | +0.0000 |
| q_bigram_cov | -0.1051 |
| q_token_cov | +0.2047 |
| time_intent | +0.0000 |
| page_intent | +0.0000 |
| modal_intent | +0.0000 |
| time_x_center | -0.1624 |
| page_x_page | -0.2401 |
| expanded | -0.1709 |

## Notes

- `PageAcc@1` is structurally 0 for a top-1 ASR evidence; LTR can choose a page only if features support it.
- A positive/negative result here should be reported as-is; this is a small-data linear ranker, not a deep model.
