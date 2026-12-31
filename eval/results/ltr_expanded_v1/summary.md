# LTR retrained with weak auto expansion

- train: v0.6 dev 73 + long dev 47 + auto weak 459
- test: human test only; auto data never in test

| set | system | Hit@8 | ECR | tIoU@0.3 | PageAcc@1 |
|---|---|---:|---:|---:|---:|
| v06_test | fixed search | 0.878 | 0.870 | 0.748 | 0.267 |
| v06_test | LTR+auto | 0.649 | 0.645 | 0.649 | 0.030 |
| long_test | fixed search | 0.636 | 0.636 | 0.527 | 0.145 |
| long_test | LTR+auto | 0.509 | 0.509 | 0.473 | 0.000 |

Caveat: auto labels are weak supervision, not human double annotation.
