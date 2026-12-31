# Domain-specific learned reranker

- v0.6 dev 73 / test 131; long dev 47 / test 55
- separate models per domain; trained on dev only; test untouched

## v06_test (n=131, pool recall=1.000)

| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |
|---|---:|---:|---:|---:|---:|
| fixed search top-8 | 0.878 | 0.870 | 0.748 | 0.267 | 0.706 |
| pool + fused top-8 | 0.878 | 0.870 | 0.748 | 0.267 | 0.706 |
| learned reranker | 0.893 | 0.885 | 0.718 | 0.298 | 0.742 |

## long_test (n=55, pool recall=1.000)

| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |
|---|---:|---:|---:|---:|---:|
| fixed search top-8 | 0.636 | 0.636 | 0.527 | 0.145 | 0.461 |
| pool + fused top-8 | 0.636 | 0.636 | 0.527 | 0.145 | 0.461 |
| learned reranker | 0.473 | 0.464 | 0.164 | 0.200 | 0.288 |

## Weights (v0.6)

| feature | weight |
|---|---:|
| fused | +1.0000 |
| lex | -0.3907 |
| cos | +0.0000 |
| is_asr | +0.0875 |
| is_page | -0.0875 |
| lex_x_page | -0.2470 |
| lex_x_asr | -0.2872 |
| fused_rank | -0.3383 |
| lex_rank | -0.3383 |
| t_start_rel | -0.0018 |
| t_end_rel | +0.0050 |
| span_rel | +0.0266 |
| from_end | -0.0050 |
| text_len_log | +0.0828 |
| q_len | +0.0000 |
| q_bigram_cov | +0.1690 |
| q_token_cov | +0.5548 |
| time_intent | +0.0000 |
| page_intent | +0.0000 |
| modal_intent | +0.0000 |
| time_x_center | -0.0225 |
| page_x_page | -0.1247 |
| temp_score | +0.3144 |
| time_gap | -0.4388 |
| page_proximity | +0.0344 |
| expanded | +0.0000 |

## Weights (long)

| feature | weight |
|---|---:|
| fused | +1.0000 |
| lex | -0.3620 |
| cos | +0.0000 |
| is_asr | -0.0258 |
| is_page | +0.0258 |
| lex_x_page | -0.1444 |
| lex_x_asr | -0.3172 |
| fused_rank | +0.0843 |
| lex_rank | +0.0843 |
| t_start_rel | -0.4536 |
| t_end_rel | -0.4468 |
| span_rel | +0.3446 |
| from_end | +0.4468 |
| text_len_log | -0.0416 |
| q_len | +0.0000 |
| q_bigram_cov | +0.1384 |
| q_token_cov | +0.1894 |
| time_intent | +0.0000 |
| page_intent | +0.0000 |
| modal_intent | +0.0000 |
| time_x_center | -0.0287 |
| page_x_page | +0.0855 |
| temp_score | +0.0050 |
| time_gap | -0.1546 |
| page_proximity | +0.1353 |
| expanded | -0.0030 |