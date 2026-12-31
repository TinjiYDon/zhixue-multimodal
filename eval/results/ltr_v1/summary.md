# CEQA learned reranker v1

- data: `ceqa_v0_6.jsonl`; n=240; train=dev (73 answerable), test=131
- candidate pool: top ASR + adjacent ASR + all OCR pages; rerank top-8
- model: pairwise logistic ranker (numpy), trained on dev only; test untouched
- pool recall: dev=1.000, test=1.000

## Test metrics (primary)

| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |
|---|---:|---:|---:|---:|---:|
| fixed search top-8 | 0.878 | 0.870 | 0.748 | 0.267 | 0.706 |
| candidate pool + fused top-8 | 0.878 | 0.870 | 0.748 | 0.267 | 0.706 |
| learned reranker | 0.885 | 0.882 | 0.695 | 0.282 | 0.714 |

## Dev metrics

| system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | MRR |
|---|---:|---:|---:|---:|---:|
| fixed search top-8 | 0.973 | 0.961 | 0.849 | 0.110 | 0.704 |
| candidate pool + fused top-8 | 0.973 | 0.961 | 0.849 | 0.110 | 0.704 |
| learned reranker | 0.918 | 0.911 | 0.794 | 0.329 | 0.719 |

## Learned weights

| feature | weight |
|---|---:|
| fused | +0.2157 |
| lex | +0.2157 |
| cos | +0.0000 |
| is_asr | +0.0526 |
| is_page | -0.0526 |
| lex_x_page | +0.1519 |
| lex_x_asr | +0.1493 |
| fused_rank | -0.0369 |
| lex_rank | -0.0369 |
| t_start_rel | -0.5031 |
| t_end_rel | -0.4528 |
| span_rel | +0.2263 |
| from_end | +0.4528 |
| text_len_log | -0.1385 |
| q_len | +0.0000 |
| q_bigram_cov | +0.9417 |
| q_token_cov | +0.4075 |
| time_intent | +0.0000 |
| page_intent | +0.0000 |
| modal_intent | +0.0000 |
| time_x_center | +0.1864 |
| page_x_page | -0.6649 |
| expanded | +0.0000 |

## Notes

- This is a small-data linear ranker, not a deep model or RL.
- `pool_fixed` is the recall-ceiling control: same candidates as LTR, sorted by fused score.
- If LTR does not beat baseline, do not claim improvement; use the negative result to guide retrieval work.
- No embedding API is required; embeddings are absent, so this evaluates lexical/temporal/page features only.
