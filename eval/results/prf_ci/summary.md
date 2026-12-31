# PRF + page fusion vs lexical baseline (paired bootstrap, 2000 resamples)

## v06 test (n=131)

| metric | baseline | PRF+page fusion | delta | 95% CI |
|---|---:|---:|---:|---:|
| hit8 | 0.878 | 0.992 | +0.115 | [+0.061, +0.168] |
| ecr | 0.870 | 0.992 | +0.122 | [+0.069, +0.179] |
| tiou | 0.549 | 0.555 | +0.005 | [-0.020, +0.030] |
| pageacc | 0.267 | 0.664 | +0.397 | [+0.298, +0.488] |

## long test (n=55)

| metric | baseline | PRF+page fusion | delta | 95% CI |
|---|---:|---:|---:|---:|
| hit8 | 0.636 | 0.636 | +0.000 | [-0.054, +0.054] |
| ecr | 0.636 | 0.636 | +0.000 | [-0.054, +0.054] |
| tiou | 0.324 | 0.343 | +0.019 | [-0.006, +0.053] |
| pageacc | 0.145 | 0.091 | -0.054 | [-0.145, +0.018] |

Caveat: v0.6 test n=131, long test n=55; CIs are wide; do not overinterpret.
Page fusion attaches an OCR page to ASR evidence; it is not a learned component.
