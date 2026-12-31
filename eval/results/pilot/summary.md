# CEQA 评测 summary（自动生成，勿手改）

> 生成时间：2026-10-29T15:49:34+08:00  
> 数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\ceqa_pilot60.jsonl`  
> 数据 SHA256：`5c746100e38042a3…`（完整值见 run_meta.json）  
> 题量：60 ｜ seed=42 ｜ bootstrap=1000 次 ｜ judge=`rule:v1(norm_match|char_f1>=0.6)`

**说明：本文件全部数字由 `results.jsonl` 逐题重算，可用 `--recompute` 复现（见文末）。**

## 0. 本轮结果口径（必读）

- **不含 LLM 判分**：judge 为 `rule:v1(norm_match|char_f1>=0.6)`（归一化包含 或 char-F1 ≥ 0.6）。
- **不含 MLLM 基线**：B1—B3 因未配置 API Key 全部 SKIP，本轮没有通用多模态大模型基线。
- **不含 LLM 生成**：B4/B5 使用 `OfflineTemplateProvider`（抽取式模板作答），因此 B5 的任何增益都不能归因于生成模型能力。
- **成本为占位**：无外部 API 调用，token=0、cost=0（见 §3）。
- **系统**：B4=普通字幕 RAG；**B5=ECG 校准拒答**（默认阈值，未在本轮拟合）；**B5_legacy=中期版 CMTEI 作答**（无校准拒答），用于观察“拒答/校准”带来的变化。
- **分 split**：主结论看 **test**；dev 单列并留给后续阈值拟合（本轮不在 test 上调任何参数）。
- AnsAcc 按“可答题”统计（UQ 不计入 AnsAcc，由拒答指标单独统计）；可答题若拒答一律判错。TQ 判对口径为“答案匹配 **或** 引用时间 tIoU@0.3 命中”。

## 1. 数据与运行配置

| 维度 | 分布 |
| --- | --- |
| task_type | FQ=18, TQ=15, CMQ=12, MQ=6, UQ=9 |
| split | dev=15, test=45 |
| clip | mooc_short=15, mooc_clip=45 |
| answerable | true=51, false=9 |

| clip | 转写来源 | segments | 场景页来源 | scenes |
| --- | --- | ---: | --- | ---: |
| mooc_clip | `C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\transcripts\mooc_clip.json` | 55 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |
| mooc_short | `C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\transcripts\mooc_short.json` | 15 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |

| clip | dev | test |
| --- | ---: | ---: |
| mooc_clip | 0 | 45 |
| mooc_short | 15 | 0 |

> ⚠️ **split 与 clip 混杂**：上面的划分显示 dev/test 分别落在不同 clip 上（参见 §9 限制 12），跨 split 结论需谨慎。

- 运行环境：Python 3.12.10 / Windows 11
- 仓库 commit：`3bd884e1d50f`（dirty=45）
- AEFW 在线更新：关闭（评测默认，保证多系统对比可复现）

| B5 变体 | 后端模式 | τ1/τ2 | sufficiency(min/median/max) | 拒答原因计数 |
| --- | --- | --- | --- | --- |
| b5 | ecg | 0.450/0.350 | 0.104/0.175/0.725 | insufficient_evidence=53 |
| b5_legacy | legacy | —/— | — | — |
- 运行系统：b4, b5, b5_legacy

## 2. 系统 × 指标总表

### 2.1 test（主结论）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 45 | 0 | 18.4% [7.9, 31.6] | 0.055 | 47.4%<br><sub>n=38</sub> | 0.0%<br><sub>n=38</sub> | 0.434<br><sub>n=38</sub> | 0.425<br><sub>n=38</sub> |
| B5_ecca | 45 | 0 | 2.6% [0.0, 7.9] | 0.007 | 7.9%<br><sub>n=38</sub> | 5.3%<br><sub>n=38</sub> | 0.105<br><sub>n=38</sub> | 0.079<br><sub>n=38</sub> |
| B5_legacy_cmtei | 45 | 0 | 13.2% [2.6, 23.7] | 0.061 | 42.1%<br><sub>n=38</sub> | 18.4%<br><sub>n=38</sub> | 0.697<br><sub>n=38</sub> | 0.386<br><sub>n=38</sub> |

### 2.2 dev（拟合/参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 15 | 0 | 38.5% [7.7, 61.5] | 0.087 | 76.9%<br><sub>n=13</sub> | 0.0%<br><sub>n=13</sub> | 0.769<br><sub>n=13</sub> | 0.769<br><sub>n=13</sub> |
| B5_ecca | 15 | 0 | 23.1% [0.0, 46.2] | 0.022 | 23.1%<br><sub>n=13</sub> | 7.7%<br><sub>n=13</sub> | 0.231<br><sub>n=13</sub> | 0.185<br><sub>n=13</sub> |
| B5_legacy_cmtei | 15 | 0 | 30.8% [7.7, 53.8] | 0.092 | 61.5%<br><sub>n=13</sub> | 23.1%<br><sub>n=13</sub> | 0.667<br><sub>n=13</sub> | 0.615<br><sub>n=13</sub> |

### 2.3 all（合并，仅参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 60 | 0 | 23.5% [11.8, 35.3] | 0.063 | 54.9%<br><sub>n=51</sub> | 0.0%<br><sub>n=51</sub> | 0.520<br><sub>n=51</sub> | 0.513<br><sub>n=51</sub> |
| B5_ecca | 60 | 0 | 7.8% [2.0, 15.7] | 0.011 | 11.8%<br><sub>n=51</sub> | 5.9%<br><sub>n=51</sub> | 0.137<br><sub>n=51</sub> | 0.106<br><sub>n=51</sub> |
| B5_legacy_cmtei | 60 | 0 | 17.6% [7.8, 27.5] | 0.069 | 47.1%<br><sub>n=51</sub> | 19.6%<br><sub>n=51</sub> | 0.690<br><sub>n=51</sub> | 0.444<br><sub>n=51</sub> |

> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。
>
> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。

## 3. 拒答 / 校准 / 效率（按 split）

| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B4_plain_rag | test | 45 | 100.0% | 28.9% | 56.0% [27.3, 78.3] | 0.348<br><sub>n=27</sub> | 0.49 | 0.82 | 0.000000 |
| B4_plain_rag | dev | 15 | 50.0% | 7.7% | 50.0% [0.0, 100.0] | 0.208<br><sub>n=12</sub> | 0.14 | 0.49 | 0.000000 |
| B4_plain_rag | all | 60 | 88.9% | 23.5% | 55.2% [28.5, 74.3] | 0.305<br><sub>n=39</sub> | 0.46 | 0.84 | 0.000000 |
| B5_ecca | test | 45 | 100.0% | 89.5% | 29.2% [12.8, 46.4] | 0.381<br><sub>n=4</sub> | 3.81 | 4.89 | 0.000000 |
| B5_ecca | dev | 15 | 100.0% | 76.9% | 28.6% [0.0, 55.6] | 0.371<br><sub>n=3</sub> | 2.91 | 3.61 | 0.000000 |
| B5_ecca | all | 60 | 100.0% | 86.3% | 29.0% [13.8, 42.4] | 0.098<br><sub>n=7</sub> | 3.59 | 4.75 | 0.000000 |
| B5_legacy_cmtei | test | 45 | 0.0% | 0.0% | — | 0.171<br><sub>n=38</sub> | 3.55 | 5.07 | 0.000000 |
| B5_legacy_cmtei | dev | 15 | 0.0% | 0.0% | — | 0.229<br><sub>n=13</sub> | 2.00 | 2.86 | 0.000000 |
| B5_legacy_cmtei | all | 60 | 0.0% | 0.0% | — | 0.153<br><sub>n=51</sub> | 3.40 | 5.04 | 0.000000 |

> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。

## 4. 分任务类型结果（test（主结论））

| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | FQ（事实） | 13 | 0.0% | 0.044 | 30.8% | 0.308 | 0.256 | — | 0 |
| B4_plain_rag | TQ（时间定位） | 11 | 63.6% | 0.000 | 63.6% | 0.636 | 0.636 | — | 0 |
| B4_plain_rag | CMQ（跨模态） | 9 | 0.0% | 0.092 | 33.3% | 0.333 | 0.333 | — | 0 |
| B4_plain_rag | MQ（多跳） | 5 | 0.0% | 0.134 | 80.0% | 0.500 | 0.567 | — | 0 |
| B4_plain_rag | UQ（不可答） | 7 | — | — | — | — | — | 100.0% | 0 |
| B5_ecca | FQ（事实） | 13 | 0.0% | 0.006 | 7.7% | 0.154 | 0.138 | — | 0 |
| B5_ecca | TQ（时间定位） | 11 | 9.1% | 0.010 | 9.1% | 0.091 | 0.036 | — | 0 |
| B5_ecca | CMQ（跨模态） | 9 | 0.0% | 0.010 | 11.1% | 0.111 | 0.089 | — | 0 |
| B5_ecca | MQ（多跳） | 5 | 0.0% | 0.000 | 0.0% | 0.000 | 0.000 | — | 0 |
| B5_ecca | UQ（不可答） | 7 | — | — | — | — | — | 100.0% | 0 |
| B5_legacy_cmtei | FQ（事实） | 13 | 7.7% | 0.060 | 53.8% | 0.692 | 0.385 | — | 0 |
| B5_legacy_cmtei | TQ（时间定位） | 11 | 36.4% | 0.064 | 36.4% | 0.727 | 0.364 | — | 0 |
| B5_legacy_cmtei | CMQ（跨模态） | 9 | 0.0% | 0.052 | 33.3% | 0.556 | 0.370 | — | 0 |
| B5_legacy_cmtei | MQ（多跳） | 5 | 0.0% | 0.070 | 40.0% | 0.900 | 0.467 | — | 0 |
| B5_legacy_cmtei | UQ（不可答） | 7 | — | — | — | — | — | 0.0% | 0 |

## 5. 分片段结果（test（主结论））

| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | mooc_clip | 45 | 0 | 18.4% | 100.0% | 0.434 | 0.560 | 0.82 |
| B5_ecca | mooc_clip | 45 | 0 | 2.6% | 100.0% | 0.105 | 0.292 | 4.89 |
| B5_legacy_cmtei | mooc_clip | 45 | 0 | 13.2% | 0.0% | 0.697 | — | 5.07 |

## 6. 配对检验：B5 vs 基线（同题配对）

主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。

| split | 对比 | 配对题数 | B5 对/基线错 | B5 错/基线对 | B5 正确率 | 基线正确率 | 差值 (95% CI) | McNemar p | Holm 校正 p | 显著(α=0.05) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| test | B5 vs B4_plain_rag | 45 | 0 | 6 | 8/45 | 14/45 | -13.3pp [-24.4, -4.4] | 0.0312 | 0.0625 | 否 |
| test | B5 vs B5_legacy_cmtei | 45 | 7 | 4 | 8/45 | 5/45 | +6.7pp [-6.7, +22.2] | 0.5488 | 0.5488 | 否 |
| dev | B5 vs B4_plain_rag | 15 | 2 | 3 | 5/15 | 6/15 | -6.7pp [-33.3, +20.0] | 1.0000 | 1.0000 | 否 |
| dev | B5 vs B5_legacy_cmtei | 15 | 2 | 1 | 5/15 | 4/15 | +6.7pp [-13.3, +26.7] | 1.0000 | 1.0000 | 否 |

> 配对单元为“同题正确性”：可答题按任务口径判对，UQ 题以“是否拒答”作为正确性；错误记录不参与配对。McNemar 为双侧精确二项检验；差值 CI 为配对 bootstrap；Holm 校正在同一 split 的多重比较内进行。

## 7. SKIP 系统与原因

| 系统 | 名称 | 状态 | 原因 |
| --- | --- | --- | --- |
| b1 | B1_video_mllm | SKIP（未运行） | 未配置 ZHIXUE_EVAL_BASE_URL, ZHIXUE_EVAL_API_KEY, ZHIXUE_EVAL_MODEL（本轮无 API Key，按约定 SKIP） |
| b2 | B2_subtitle_llm | SKIP（未运行） | 未配置 ZHIXUE_EVAL_BASE_URL, ZHIXUE_EVAL_API_KEY, ZHIXUE_EVAL_MODEL（本轮无 API Key，按约定 SKIP） |
| b3 | B3_ocr_llm | SKIP（未运行） | 未配置 ZHIXUE_EVAL_BASE_URL, ZHIXUE_EVAL_API_KEY, ZHIXUE_EVAL_MODEL（本轮无 API Key，按约定 SKIP） |

## 8. B5 失败样例（自动抽取，test，最多 5 条）

| item | clip | task | gold | B5 答案（截断） | abstained | tIoU |
| --- | --- | --- | --- | --- | --- | ---: |
| ceqa-v05-0031 | mooc_clip | FQ | 下一个状态 | 证据不足：课程中未找到足够支撑，最接近的是 才下智能体采取了一个动作（0–3s） | True | 0.000 |
| ceqa-v05-0033 | mooc_clip | FQ | 开始状态 | 结论：第四个基本元素是目标检测 ‖ 第4页·搜索问题四要素（时间 29–32s · 第4页）引用：第四个基本元素是目标… | False | 1.000 |
| ceqa-v05-0037 | mooc_clip | FQ | 问题或游戏过程就终止了 | 证据不足：课程中未找到足够支撑，最接近的是 或者说这个游戏过程就终止了 ‖ 第5页·人工智能·ARTIFICIAL I… | True | 0.000 |
| ceqa-v05-0038 | mooc_clip | FQ | 从实际问题（任务）出发，看如何建模 | 证据不足：课程中未找到足够支撑，最接近的是 第四个基本元素是目标检测（29–32s · 第4页） | True | 0.000 |
| ceqa-v05-0044 | mooc_clip | FQ | 碰到鬼怪时 | 证据不足：课程中未找到足够支撑，最接近的是 它就会马上死亡（104–107s） | True | 0.000 |

## 9. 已知限制（引用本结果时必须同时说明）

1. **判分**：规则判分（rule:v1(norm_match|char_f1>=0.6)），非语义等价判分；同义改写、多答案、数字格式差异可能被误判，AnsAcc 偏保守且偏抽取式。
2. **无 LLM 生成与 MLLM 基线**：B4/B5 用确定性抽取式模板；B1—B3 无 API Key 未运行。因此本结果只能验证“证据管线/引用/拒答”链路，不能用于宣称相对大模型的增益。
3. **成本**：无外部调用，token 与成本记为 0，仅作占位；接入 API 后需按单价与真实 token 重算。
4. **B5（ECG 默认阈值）可答误拒率 = 89.5%**：已超过 30%，说明默认 τ1/τ2 未拟合、偏保守；本轮不改默认阈值，阈值拟合应只在 dev 上做、再在 test 上评估。
5. **B5_legacy** 没有结构化拒答字段，其 abstained 由“无证据”fallback 规则给出（几乎总有检索结果，因此几乎不拒答），与 ECG 的校准拒答不是同一机制。
6. **ASR 同音字/断句错误**会直接影响抽取式作答与字符匹配判分（本项目 35s/120s 片段由 faster-whisper base 转写，未人工校对）。
7. **PageAcc/ECR** 只统计 gold 带页号/时间的题；无真实场景页的 clip 不构建 OCR 节点，避免假页引用。
8. **ECE** 只在“可答题且已作答且置信度非空”的题上计算；UQ 题量少时 AUC/ECE 不稳定，AbstF1 的 CI 会很宽。
9. **AEFW** 本轮默认关闭在线权重更新（`--aefw-online` 可开启），因此 B5 不含自适应权重增益；AEFW 自适应需单独消融。
10. **数据为草案**：本轮 verified=false 的题数为 60（按 item 去重）；标注一致性/κ 尚未复核，结论需在正式版数据上复跑。
11. **统计口径**：McNemar 为精确二项（无 scipy）；bootstrap 1000 次、固定 seed；Holm–Bonferroni 校正多重比较；配对样本量小（pilot60 test≈45 题、v0.5 test≈90 题）时 p 值仅作参考。
12. **split 与 clip 混杂**：本数据集的 dev 题全部来自 mooc_short、test 题全部来自 mooc_clip（见 §1 交叉表）。因此 dev 上拟合的阈值/参数迁移到 test 时存在 clip 域偏移，跨 split 比较不能等同于同分布泛化。
13. **抽取式模板的系统性偏差**：B4/B5 的答案直接取自 Top-1 证据文本；B5_legacy 的 CMTEI Top-1 常为 fused 节点（ASR+OCR 拼接），易把页标题当作答案开头，导致“引用命中但答案抽错”（见 §8 的 ceqa-v05-0033）。这是离线模板的局限，不能直接外推为 LLM 生成器的表现。

## 10. 可追溯性与复现

- 逐题结果：`results.jsonl`（每题含 gold、预测、证据、abstained、confidence、latency、全部单题指标）。
- 运行配置与 SKIP 原因：`run_meta.json`。
- 复现：`python eval/run_ceqa.py --dataset <dataset> --systems b1,b2,b3,b4,b5,b5_legacy --out <out_dir> --seed 42`；
- 仅从已有 results.jsonl 重算 summary：`python eval/run_ceqa.py --recompute --out <out_dir>`。

_本 summary 由 eval/ceqa/report.py 自动生成。_
