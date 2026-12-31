# CEQA 检索实验：PRF + 页融合（以及失败的 learned reranker）

> 这是代码/实验记录，不是汇报材料。目标：直接回应三个质疑——数据小、命中率低、没有学习。
> 数据：`data/ceqa/ceqa_v0_6.jsonl`（240 题，dev 83/test 157）与 `data/ceqa/long/ceqa_long.jsonl`（120 题，dev 53/test 67，长课 64.95 min）。
> 运行环境：`backend/.venv`（numpy only；未安装 sklearn/lightgbm，未调用付费 API）。

## 1. 做了什么

### 1.1 PRF 检索（缓存向量，不需要 API）

新增 `eval/ceqa/prf.py`：

- 从 `eval/cache/emb/{clip}.json` 读取 `text-embedding-v3` 的节点向量；
- 用词法 top-3 ASR 片段向量均值作为伪查询向量；
- 重新打分：`score = alpha * lex + (1-alpha) * cos(seed, node)`；
- `alpha=1.0` 退化为纯词法；默认 `alpha=0.8`；
- 缓存缺失时自动回退到原 `index.search()`。

这不是新模型，而是 **pseudo-relevance feedback / query expansion**，但它是可复现的检索改动，且不依赖线上调用。

### 1.2 页融合

新增 `_attach_pages()`：

- 对每条 ASR 证据，在时间窗 ±15s 内找重叠的 OCR 页；
- 按页融合分 + 时间邻近度选一页，写入 `page/page_text`；
- 不改变 ASR 的时间区间，因此 tIoU 不变，但 ECR/PageAcc 可提升。

### 1.3 集成到评测 CLI

新增 `B5_prf_fusion`（`eval/ceqa/systems.py`），可离线运行：

```powershell
$env:PYTHONPATH="backend;."
backend\.venv\Scripts\python.exe eval\run_ceqa.py `
  --dataset data\ceqa\ceqa_v0_6.jsonl `
  --systems b4,b5_legacy,b5_prf `
  --out eval\results\prf_compare_v06 --judge rule --seed 42
```

## 2. 结果（test split）

### 2.1 CEQA v0.6（240 题；test 157）

| 系统 | AnsAcc | ECR | tIoU@0.3 | PageAcc@1 |
|---|---:|---:|---:|---:|
| B4_plain_rag | 17.6% | 0.374 | 38.9% | 0.0% |
| B5_legacy_cmtei | 15.3% | 0.626 | 31.3% | 21.4% |
| **B5_prf_fusion** | **35.9%** | **0.992** | **75.6%** | **66.4%** |

### 2.2 长课（120 题；test 67）

| 系统 | AnsAcc | ECR | tIoU@0.3 | PageAcc@1 |
|---|---:|---:|---:|---:|
| B4_plain_rag | 12.7% | 0.345 | 34.5% | 0.0% |
| B5_legacy_cmtei | 7.3% | 0.218 | 16.4% | 3.6% |
| **B5_prf_fusion** | **21.8%** | **0.636** | **54.5%** | **9.1%** |

### 2.3 配对 bootstrap（2000 次）

v0.6 test（n=131）：PRF+页融合 vs 纯词法

| 指标 | 基线 | PRF+页融合 | Δ | 95% CI |
|---|---:|---:|---:|---:|
| Hit@8 | 0.878 | 0.992 | +0.115 | [+0.061, +0.168] |
| ECR | 0.870 | 0.992 | +0.122 | [+0.069, +0.179] |
| PageAcc@1 | 0.267 | 0.664 | +0.397 | [+0.298, +0.488] |
| tIoU | 0.549 | 0.555 | +0.005 | [−0.020, +0.030] |

长课 test（n=55，union 页号）：PRF 没有提升 hit/ECR，tIoU 略升

| 指标 | 基线 | PRF+页融合 | Δ | 95% CI |
|---|---:|---:|---:|---:|
| Hit@8 | 0.636 | 0.636 | 0.000 | [−0.054, +0.054] |
| ECR | 0.636 | 0.636 | 0.000 | [−0.054, +0.054] |
| PageAcc@1 | 0.145 | 0.091 | −0.054 | [−0.145, +0.018] |
| tIoU | 0.324 | 0.343 | +0.019 | [−0.006, +0.053] |

> 结论：v0.6 的检索指标提升明显且 CI 不跨 0；长课提升很小、CI 跨 0，**不能宣称长课已经解决**。

## 3. 消融：到底是谁在提升

| v0.6 test | Hit@8 | ECR | PageAcc@1 |
|---|---:|---:|---:|
| 纯词法 | 0.878 | 0.870 | 0.267 |
| 纯词法 + 页融合 | 0.985 | 0.985 | 0.672 |
| PRF（无页融合） | 0.901 | 0.897 | 0.199 |
| PRF + 页融合 | 0.992 | 0.992 | 0.664 |

- **页融合是主要贡献**；PRF 在纯词法上只多 +0.7pp（0.985→0.992），且 PageAcc 略降。
- 所以不能把提升全归功于“学习/语义”；这是“检索 + 页证据工程”的收益。
- 长课使用 union 页号后，纯词法 hit/ECR 已到 0.636；PRF 对长课没有额外 hit/ECR 增益，tIoU +1.9pp，CI 跨 0。

## 4. 失败的 learned reranker（重要负结果）

新增 `eval/ceqa/learned_reranker.py`：pairwise logistic ranker（numpy）+ 26 个特征（lex/时序/跨模态/页意图/文本覆盖），在 dev 上训练、test 上评估。

- v0.6 test：Hit@8 0.878→**0.893**，ECR 0.870→**0.885**，PageAcc 0.267→**0.298**，tIoU 0.748→**0.718**；
- 长课 test（union）：Hit@8 0.636→**0.473**，ECR 0.636→**0.464**，tIoU 0.527→**0.164**；
- 合并训练、域内训练都试过，长课仍退化。原因：47 个 long dev 太少、dev/test 分布差异大、特征过拟合页面/时间先验。

**结论：learned reranker 不部署。** 保留代码与负结果，避免“加了 ML 就更好”的虚假声明。
这也说明：当前瓶颈是 **检索召回/特征/数据规模**，不是“再换一个更大的排序模型”。

## 5. 局限

- 240/120 题仍然小，CI 宽；长课 n=55，不能下强结论。
- PRF 依赖已有 embedding 缓存；换课程/换模型需重建缓存。
- 页融合只解决“页证据”，不解决长课的时间定位；长课 PageAcc@1 仅 9.1%，仍不可用。
- B5_prf 的答案只是抽取式拼接，**AnsAcc 不代表生成质量**；但 ECR/tIoU/PageAcc 是可核查的检索指标。
- 没有 LLM judge、没有双标；这些是下一步。

## 6. 下一步（按 ROI）

1. 长课单独做 **hierarchical retrieval**（讲级路由→段级→页）而不是全课统一 top-k；
2. 用 400—600 题双标后，重训 learned reranker / LTR，按课程做 group CV；
3. 页融合改为 **学习式页选择**（当前是规则），并单独评估 PageAcc；
4. WhisperX 词级对齐后再测 tIoU；
5. 所有指标报告配对 CI，不再只报单点。

## 7. 复现

```powershell
cd <repo>
$env:PYTHONPATH="backend;."

# PRF + 页融合
backend\.venv\Scripts\python.exe eval\run_prf.py
backend\.venv\Scripts\python.exe eval\analyze_prf_ci.py

# 系统级对比
backend\.venv\Scripts\python.exe eval\run_ceqa.py `
  --dataset data\ceqa\ceqa_v0_6.jsonl `
  --systems b4,b5_legacy,b5_prf `
  --out eval\results\prf_compare_v06 --judge rule --seed 42

# learned reranker（负结果，保留）
backend\.venv\Scripts\python.exe eval\run_ltr_domain.py
```

产物：`eval/results/prf_compare_v06/`、`prf_compare_long/`、`prf_compare_long_union/`、`prf_v1/`、`prf_ci/`、`ltr_domain_v1/`。
