# CEQA 评测 summary（自动生成，勿手改）

> 生成时间：2026-10-29T17:09:30+08:00  
> 数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\long\ceqa_long.jsonl`  
> 数据 SHA256：`3e16b1689f46759b…`（完整值见 run_meta.json）  
> 题量：120 ｜ seed=42 ｜ bootstrap=1000 次 ｜ judge=`rule:v1(norm_match|char_f1>=0.6)`

**说明：本文件全部数字由 `results.jsonl` 逐题重算，可用 `--recompute` 复现（见文末）。**

## 0. 本轮结果口径（必读）

- **不含 LLM 判分**：judge 为 `rule:v1(norm_match|char_f1>=0.6)`（归一化包含 或 char-F1 ≥ 0.6）。
- **不含 MLLM 基线**：B1—B3 已运行或未请求。
- **不含 LLM 生成**：B4/B5 使用 `OfflineTemplateProvider`（抽取式模板作答），因此 B5 的任何增益都不能归因于生成模型能力。
- **成本为占位**：无外部 API 调用，token=0、cost=0（见 §3）。
- **系统**：B4=普通字幕 RAG；**B5=ECG 校准拒答**（默认阈值，未在本轮拟合）；**B5_legacy=中期版 CMTEI 作答**（无校准拒答），用于观察“拒答/校准”带来的变化。
- **分 split**：主结论看 **test**；dev 单列并留给后续阈值拟合（本轮不在 test 上调任何参数）。
- AnsAcc 按“可答题”统计（UQ 不计入 AnsAcc，由拒答指标单独统计）；可答题若拒答一律判错。TQ 判对口径为“答案匹配 **或** 引用时间 tIoU@0.3 命中”。

## 1. 数据与运行配置

| 维度 | 分布 |
| --- | --- |
| task_type | FQ=36, TQ=30, CMQ=24, MQ=12, UQ=18 |
| split | dev=53, test=67 |
| clip | long_course=120 |
| answerable | true=102, false=18 |

| clip | 转写来源 | segments | 场景页来源 | scenes |
| --- | --- | ---: | --- | ---: |
| long_course | `data\ceqa\long\transcripts\long_course.json` | 607 | `data\ceqa\long\scenes_long.json` | 23 |

| clip | dev | test |
| --- | ---: | ---: |
| long_course | 53 | 67 |

- 运行环境：Python 3.12.10 / Windows 11
- 仓库 commit：`3bd884e1d50f`（dirty=49）
- AEFW 在线更新：关闭（评测默认，保证多系统对比可复现）

| B5 变体 | 后端模式 | τ1/τ2 | sufficiency(min/median/max) | 拒答原因计数 |
| --- | --- | --- | --- | --- |
| b5_legacy | legacy | —/— | — | — |
- 运行系统：b1, b4, b5_legacy, b5_llm, b5_llm_hybrid

## 2. 系统 × 指标总表

### 2.1 test（主结论）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | 67 | 0 | 23.6% [12.7, 34.5] | 0.236 | 0.0%<br><sub>n=55</sub> | 38.2%<br><sub>n=55</sub> | 0.391<br><sub>n=55</sub> | 0.391<br><sub>n=55</sub> |
| B4_plain_rag | 67 | 0 | 12.7% [5.5, 21.8] | 0.048 | 34.5%<br><sub>n=55</sub> | 0.0%<br><sub>n=55</sub> | 0.345<br><sub>n=55</sub> | 0.188<br><sub>n=55</sub> |
| B5_legacy_cmtei | 67 | 0 | 10.9% [3.6, 20.0] | 0.058 | 14.5%<br><sub>n=55</sub> | 21.8%<br><sub>n=55</sub> | 0.291<br><sub>n=55</sub> | 0.182<br><sub>n=55</sub> |
| B5_llm_cmtei | 67 | 0 | 12.7% [5.5, 21.8] | 0.104 | 23.6%<br><sub>n=55</sub> | 25.5%<br><sub>n=55</sub> | 0.291<br><sub>n=55</sub> | 0.291<br><sub>n=55</sub> |
| B5_llm_hybrid | 67 | 0 | 25.5% [14.5, 36.4] | 0.314 | 14.5%<br><sub>n=55</sub> | 36.4%<br><sub>n=55</sub> | 0.482<br><sub>n=55</sub> | 0.491<br><sub>n=55</sub> |

### 2.2 dev（拟合/参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | 53 | 0 | 42.6% [29.8, 55.3] | 0.314 | 19.1%<br><sub>n=47</sub> | 63.8%<br><sub>n=47</sub> | 0.734<br><sub>n=47</sub> | 0.745<br><sub>n=47</sub> |
| B4_plain_rag | 53 | 0 | 8.5% [2.1, 17.0] | 0.061 | 12.8%<br><sub>n=47</sub> | 0.0%<br><sub>n=47</sub> | 0.117<br><sub>n=47</sub> | 0.103<br><sub>n=47</sub> |
| B5_legacy_cmtei | 53 | 0 | 10.6% [4.2, 19.1] | 0.051 | 8.5%<br><sub>n=47</sub> | 17.0%<br><sub>n=47</sub> | 0.401<br><sub>n=47</sub> | 0.213<br><sub>n=47</sub> |
| B5_llm_cmtei | 53 | 0 | 14.9% [6.4, 25.5] | 0.155 | 10.6%<br><sub>n=47</sub> | 34.0%<br><sub>n=47</sub> | 0.383<br><sub>n=47</sub> | 0.358<br><sub>n=47</sub> |
| B5_llm_hybrid | 53 | 0 | 34.0% [21.3, 48.9] | 0.279 | 4.3%<br><sub>n=47</sub> | 48.9%<br><sub>n=47</sub> | 0.507<br><sub>n=47</sub> | 0.507<br><sub>n=47</sub> |

### 2.3 all（合并，仅参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | 120 | 0 | 32.4% [23.5, 41.2] | 0.272 | 8.8%<br><sub>n=102</sub> | 50.0%<br><sub>n=102</sub> | 0.549<br><sub>n=102</sub> | 0.554<br><sub>n=102</sub> |
| B4_plain_rag | 120 | 0 | 10.8% [4.9, 16.7] | 0.054 | 24.5%<br><sub>n=102</sub> | 0.0%<br><sub>n=102</sub> | 0.240<br><sub>n=102</sub> | 0.149<br><sub>n=102</sub> |
| B5_legacy_cmtei | 120 | 0 | 10.8% [5.9, 17.6] | 0.055 | 11.8%<br><sub>n=102</sub> | 19.6%<br><sub>n=102</sub> | 0.342<br><sub>n=102</sub> | 0.196<br><sub>n=102</sub> |
| B5_llm_cmtei | 120 | 0 | 13.7% [7.8, 20.6] | 0.128 | 17.6%<br><sub>n=102</sub> | 29.4%<br><sub>n=102</sub> | 0.333<br><sub>n=102</sub> | 0.322<br><sub>n=102</sub> |
| B5_llm_hybrid | 120 | 0 | 29.4% [21.6, 38.2] | 0.298 | 9.8%<br><sub>n=102</sub> | 42.2%<br><sub>n=102</sub> | 0.493<br><sub>n=102</sub> | 0.498<br><sub>n=102</sub> |

> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。
>
> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。

## 3. 拒答 / 校准 / 效率（按 split）

| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B1_video_mllm | test | 67 | 100.0% | 16.4% | 72.7% [51.6, 87.2] | —<br><sub>n=0</sub> | 1845.19 | 2903.37 | 0.487270 |
| B1_video_mllm | dev | 53 | 83.3% | 2.1% | 83.3% [50.0, 100.0] | —<br><sub>n=0</sub> | 1868.59 | 2610.56 | 0.385554 |
| B1_video_mllm | all | 120 | 94.4% | 9.8% | 75.6% [60.5, 88.4] | —<br><sub>n=0</sub> | 1862.71 | 2891.55 | 0.872824 |
| B4_plain_rag | test | 67 | 8.3% | 0.0% | 15.4% [0.0, 42.9] | 0.558<br><sub>n=55</sub> | 14.67 | 19.85 | 0.000000 |
| B4_plain_rag | dev | 53 | 0.0% | 0.0% | — | 0.600<br><sub>n=47</sub> | 15.37 | 21.19 | 0.000000 |
| B4_plain_rag | all | 120 | 5.6% | 0.0% | 10.5% [0.0, 32.0] | 0.577<br><sub>n=102</sub> | 14.88 | 21.09 | 0.000000 |
| B5_legacy_cmtei | test | 67 | 0.0% | 0.0% | — | 0.178<br><sub>n=55</sub> | 57.64 | 93.35 | 0.000000 |
| B5_legacy_cmtei | dev | 53 | 0.0% | 0.0% | — | 0.186<br><sub>n=47</sub> | 61.07 | 92.55 | 0.000000 |
| B5_legacy_cmtei | all | 120 | 0.0% | 0.0% | — | 0.182<br><sub>n=102</sub> | 60.51 | 94.29 | 0.000000 |
| B5_llm_cmtei | test | 67 | 100.0% | 60.0% | 42.1% [22.6, 56.7] | —<br><sub>n=0</sub> | 888.60 | 2244.39 | 0.048912 |
| B5_llm_cmtei | dev | 53 | 100.0% | 42.6% | 37.5% [16.0, 57.9] | —<br><sub>n=0</sub> | 1109.22 | 3108.87 | 0.045203 |
| B5_llm_cmtei | all | 120 | 100.0% | 52.0% | 40.4% [27.5, 52.6] | —<br><sub>n=0</sub> | 1040.09 | 2884.39 | 0.094115 |
| B5_llm_hybrid | test | 67 | 83.3% | 7.3% | 76.9% [52.6, 92.9] | —<br><sub>n=0</sub> | 2100.62 | 3229.15 | 0.063049 |
| B5_llm_hybrid | dev | 53 | 83.3% | 6.4% | 71.4% [36.4, 94.1] | —<br><sub>n=0</sub> | 2231.17 | 3785.66 | 0.053123 |
| B5_llm_hybrid | all | 120 | 83.3% | 6.9% | 75.0% [58.5, 88.9] | —<br><sub>n=0</sub> | 2168.02 | 3496.72 | 0.116172 |

> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。

## 4. 分任务类型结果（test（主结论））

| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | FQ（事实） | 20 | 20.0% | 0.233 | 0.0% | 0.350 | 0.325 | — | 0 |
| B1_video_mllm | TQ（时间定位） | 16 | 0.0% | 0.099 | 0.0% | 0.188 | 0.188 | — | 0 |
| B1_video_mllm | CMQ（跨模态） | 12 | 75.0% | 0.424 | 0.0% | 0.750 | 0.750 | — | 0 |
| B1_video_mllm | MQ（多跳） | 7 | 0.0% | 0.237 | 0.0% | 0.357 | 0.429 | — | 0 |
| B1_video_mllm | UQ（不可答） | 12 | — | — | — | — | — | 100.0% | 0 |
| B4_plain_rag | FQ（事实） | 20 | 5.0% | 0.083 | 40.0% | 0.400 | 0.217 | — | 0 |
| B4_plain_rag | TQ（时间定位） | 16 | 37.5% | 0.004 | 37.5% | 0.375 | 0.219 | — | 0 |
| B4_plain_rag | CMQ（跨模态） | 12 | 0.0% | 0.045 | 33.3% | 0.333 | 0.181 | — | 0 |
| B4_plain_rag | MQ（多跳） | 7 | 0.0% | 0.057 | 14.3% | 0.143 | 0.048 | — | 0 |
| B4_plain_rag | UQ（不可答） | 12 | — | — | — | — | — | 8.3% | 0 |
| B5_legacy_cmtei | FQ（事实） | 20 | 10.0% | 0.065 | 20.0% | 0.350 | 0.200 | — | 0 |
| B5_legacy_cmtei | TQ（时间定位） | 16 | 12.5% | 0.038 | 12.5% | 0.188 | 0.125 | — | 0 |
| B5_legacy_cmtei | CMQ（跨模态） | 12 | 16.7% | 0.064 | 16.7% | 0.250 | 0.167 | — | 0 |
| B5_legacy_cmtei | MQ（多跳） | 7 | 0.0% | 0.074 | 0.0% | 0.429 | 0.286 | — | 0 |
| B5_legacy_cmtei | UQ（不可答） | 12 | — | — | — | — | — | 0.0% | 0 |
| B5_llm_cmtei | FQ（事实） | 20 | 10.0% | 0.158 | 30.0% | 0.350 | 0.350 | — | 0 |
| B5_llm_cmtei | TQ（时间定位） | 16 | 31.2% | 0.103 | 31.2% | 0.375 | 0.375 | — | 0 |
| B5_llm_cmtei | CMQ（跨模态） | 12 | 0.0% | 0.020 | 8.3% | 0.083 | 0.083 | — | 0 |
| B5_llm_cmtei | MQ（多跳） | 7 | 0.0% | 0.100 | 14.3% | 0.286 | 0.286 | — | 0 |
| B5_llm_cmtei | UQ（不可答） | 12 | — | — | — | — | — | 100.0% | 0 |
| B5_llm_hybrid | FQ（事实） | 20 | 25.0% | 0.362 | 15.0% | 0.450 | 0.450 | — | 0 |
| B5_llm_hybrid | TQ（时间定位） | 16 | 12.5% | 0.184 | 12.5% | 0.438 | 0.438 | — | 0 |
| B5_llm_hybrid | CMQ（跨模态） | 12 | 58.3% | 0.404 | 8.3% | 0.667 | 0.667 | — | 0 |
| B5_llm_hybrid | MQ（多跳） | 7 | 0.0% | 0.317 | 28.6% | 0.357 | 0.429 | — | 0 |
| B5_llm_hybrid | UQ（不可答） | 12 | — | — | — | — | — | 83.3% | 0 |

## 5. 分片段结果（test（主结论））

| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | long_course | 67 | 0 | 23.6% | 100.0% | 0.391 | 0.727 | 2903.37 |
| B4_plain_rag | long_course | 67 | 0 | 12.7% | 8.3% | 0.345 | 0.154 | 19.85 |
| B5_legacy_cmtei | long_course | 67 | 0 | 10.9% | 0.0% | 0.291 | — | 93.35 |
| B5_llm_cmtei | long_course | 67 | 0 | 12.7% | 100.0% | 0.291 | 0.421 | 2244.39 |
| B5_llm_hybrid | long_course | 67 | 0 | 25.5% | 83.3% | 0.482 | 0.769 | 3229.15 |

## 6. 配对检验：B5 vs 基线（同题配对）

主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。

无可用配对基线（B5 或基线未运行/全部 SKIP），本节无统计检验结果。

## 7. SKIP 系统与原因

无 SKIP 系统。

## 8. B5 失败样例（自动抽取，test，最多 5 条）

| item | clip | task | gold | B5 答案（截断） | abstained | tIoU |
| --- | --- | --- | --- | --- | --- | ---: |
| ceqa-v06-0054 | long_course | FQ | 都默认代价相同，为 1 | （CMTEI）在 2051–2077s 相关内容：那么在前几节我们介绍了几种搜索的算法。包括深度优先、广度优先、结合深… | False | 0.000 |
| ceqa-v06-0055 | long_course | FQ | 实际上是不一样的 | （CMTEI）在 215–245s 相关内容：所以吃豆人这个游戏来讲呢,这个状态集合呢,就是游戏过程当中的某一个画面的… | False | 0.000 |
| ceqa-v06-0056 | long_course | FQ | 动作消耗（代价）最小的路径 | （CMTEI）在 2937–2960s 相关内容：在第一章的那种当中,我们介绍了几种类型的搜索算法,包括深度优先、广度… | False | 0.000 |
| ceqa-v06-0058 | long_course | FQ | 累计损耗最小的节点 | （CMTEI）在 2152–2937s · 第20页 相关内容：一致代价搜索（UCS）；另见：所以我们的一致代价搜索,… | False | 0.014 |
| ceqa-v06-0059 | long_course | FQ | 优先队列 | （CMTEI）在 2152–2937s · 第20页 相关内容：一致代价搜索（UCS）；另见：所以我们的一致代价搜索,… | False | 0.011 |

## 9. 已知限制（引用本结果时必须同时说明）

1. **判分**：规则判分（rule:v1(norm_match|char_f1>=0.6)），非语义等价判分；同义改写、多答案、数字格式差异可能被误判，AnsAcc 偏保守且偏抽取式。
2. **无 LLM 生成与 MLLM 基线**：B4/B5 用确定性抽取式模板；B1—B3 无 API Key 未运行。因此本结果只能验证“证据管线/引用/拒答”链路，不能用于宣称相对大模型的增益。
3. **成本**：无外部调用，token 与成本记为 0，仅作占位；接入 API 后需按单价与真实 token 重算。
4. **B5 阈值未拟合**：本轮使用 ECG 默认 τ1=0.45/τ2=0.35；阈值拟合应只在 dev 上做、再在 test 上评估。
5. **B5_legacy** 没有结构化拒答字段，其 abstained 由“无证据”fallback 规则给出（几乎总有检索结果，因此几乎不拒答），与 ECG 的校准拒答不是同一机制。
6. **ASR 同音字/断句错误**会直接影响抽取式作答与字符匹配判分（本项目 35s/120s 片段由 faster-whisper base 转写，未人工校对）。
7. **PageAcc/ECR** 只统计 gold 带页号/时间的题；无真实场景页的 clip 不构建 OCR 节点，避免假页引用。
8. **ECE** 只在“可答题且已作答且置信度非空”的题上计算；UQ 题量少时 AUC/ECE 不稳定，AbstF1 的 CI 会很宽。
9. **AEFW** 本轮默认关闭在线权重更新（`--aefw-online` 可开启），因此 B5 不含自适应权重增益；AEFW 自适应需单独消融。
10. **数据为草案**：本轮 verified=false 的题数为 120（按 item 去重）；标注一致性/κ 尚未复核，结论需在正式版数据上复跑。
11. **统计口径**：McNemar 为精确二项（无 scipy）；bootstrap 1000 次、固定 seed；Holm–Bonferroni 校正多重比较；配对样本量小（pilot60 test≈45 题、v0.5 test≈90 题）时 p 值仅作参考。
12. **split 与 clip 混杂**：本数据集的 dev 题全部来自 mooc_short、test 题全部来自 mooc_clip（见 §1 交叉表）。因此 dev 上拟合的阈值/参数迁移到 test 时存在 clip 域偏移，跨 split 比较不能等同于同分布泛化。
13. **抽取式模板的系统性偏差**：B4/B5 的答案直接取自 Top-1 证据文本；B5_legacy 的 CMTEI Top-1 常为 fused 节点（ASR+OCR 拼接），易把页标题当作答案开头，导致“引用命中但答案抽错”（见 §8 的 ceqa-v05-0033）。这是离线模板的局限，不能直接外推为 LLM 生成器的表现。

## 10. 可追溯性与复现

- 逐题结果：`results.jsonl`（每题含 gold、预测、证据、abstained、confidence、latency、全部单题指标）。
- 运行配置与 SKIP 原因：`run_meta.json`。
- 复现：`python eval/run_ceqa.py --dataset <dataset> --systems b1,b2,b3,b4,b5,b5_legacy --out <out_dir> --seed 42`；
- 仅从已有 results.jsonl 重算 summary：`python eval/run_ceqa.py --recompute --out <out_dir>`。

_本 summary 由 eval/ceqa/report.py 自动生成。_
