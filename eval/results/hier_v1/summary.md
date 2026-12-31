# Lecture-routed hierarchical retrieval (long course)

- route accuracy (test): top1=0.509, top2=0.746, n=55
- baseline: full-course PRF + page fusion; routed: lecture top-n -> PRF + page fusion

## dev

| method | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | latency ms/query |
|---|---:|---:|---:|---:|---:|
| full | 0.425 | 0.401 | 0.236 | 0.085 | 232.9 |
| route_top1 | 0.468 | 0.443 | 0.229 | 0.085 | 291.1 |
| route_top2 | 0.425 | 0.401 | 0.231 | 0.085 | 281.5 |

## test

| method | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 | latency ms/query |
|---|---:|---:|---:|---:|---:|
| full | 0.636 | 0.636 | 0.343 | 0.091 | 224.6 |
| route_top1 | 0.382 | 0.382 | 0.226 | 0.054 | 255.4 |
| route_top2 | 0.509 | 0.509 | 0.304 | 0.073 | 226.2 |

## Notes

- Routing is lexical/fused, no API and no training.
- Page IDs use `scenes_full_union.json` (old 7–29 + full 100–257).
- Full-course PRF is a strong baseline; routed retrieval must beat it, not just look better than B4.
