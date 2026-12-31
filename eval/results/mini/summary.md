# CEQA 评测 summary（自动生成，勿手改）

> 生成时间：2026-10-29T15:53:21+08:00  
> 数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\eval\tests\fixture_mini.jsonl`  
> 数据 SHA256：`936e69055389dc42…`（完整值见 run_meta.json）  
> 题量：6 ｜ seed=42 ｜ bootstrap=1000 次 ｜ judge=`rule:v1(norm_match|char_f1>=0.6)`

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
| task_type | FQ=2, TQ=1, CMQ=1, MQ=1, UQ=1 |
| split | dev=3, test=3 |
| clip | mooc_short=6 |
| answerable | true=5, false=1 |

| clip | 转写来源 | segments | 场景页来源 | scenes |
| --- | --- | ---: | --- | ---: |
| mooc_short | `C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\transcripts\mooc_short.json` | 15 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |

| clip | dev | test |
| --- | ---: | ---: |
| mooc_short | 3 | 3 |

- 运行环境：Python 3.12.10 / Windows 11
- 仓库 commit：`3bd884e1d50f`（dirty=48）
- AEFW 在线更新：关闭（评测默认，保证多系统对比可复现）

| B5 变体 | 后端模式 | τ1/τ2 | sufficiency(min/median/max) | 拒答原因计数 |
| --- | --- | --- | --- | --- |
| b5 | ecg | 0.450/0.350 | 0.164/0.418/0.573 | insufficient_evidence=4 |
| b5_legacy | legacy | —/— | — | — |
- 运行系统：b4, b5, b5_legacy

## 2. 系统 × 指标总表

### 2.1 test（主结论）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 3 | 0 | 0.0% [0.0, 0.0] | 0.000 | 50.0%<br><sub>n=2</sub> | 0.0%<br><sub>n=1</sub> | 0.250<br><sub>n=2</sub> | 0.500<br><sub>n=2</sub> |
| B5_ecca | 3 | 0 | 0.0% [0.0, 0.0] | 0.000 | 0.0%<br><sub>n=2</sub> | 0.0%<br><sub>n=1</sub> | 0.000<br><sub>n=2</sub> | 0.000<br><sub>n=2</sub> |
| B5_legacy_cmtei | 3 | 0 | 0.0% [0.0, 0.0] | 0.049 | 0.0%<br><sub>n=2</sub> | 0.0%<br><sub>n=1</sub> | 0.000<br><sub>n=2</sub> | 0.000<br><sub>n=2</sub> |

### 2.2 dev（拟合/参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 3 | 0 | 33.3% [0.0, 100.0] | 0.083 | 33.3%<br><sub>n=3</sub> | —<br><sub>n=0</sub> | 0.333<br><sub>n=3</sub> | 0.333<br><sub>n=3</sub> |
| B5_ecca | 3 | 0 | 0.0% [0.0, 0.0] | 0.022 | 0.0%<br><sub>n=3</sub> | —<br><sub>n=0</sub> | 0.000<br><sub>n=3</sub> | 0.000<br><sub>n=3</sub> |
| B5_legacy_cmtei | 3 | 0 | 33.3% [0.0, 100.0] | 0.037 | 33.3%<br><sub>n=3</sub> | —<br><sub>n=0</sub> | 0.333<br><sub>n=3</sub> | 0.222<br><sub>n=3</sub> |

### 2.3 all（合并，仅参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 6 | 0 | 20.0% [0.0, 60.0] | 0.050 | 40.0%<br><sub>n=5</sub> | 0.0%<br><sub>n=1</sub> | 0.300<br><sub>n=5</sub> | 0.400<br><sub>n=5</sub> |
| B5_ecca | 6 | 0 | 0.0% [0.0, 0.0] | 0.013 | 0.0%<br><sub>n=5</sub> | 0.0%<br><sub>n=1</sub> | 0.000<br><sub>n=5</sub> | 0.000<br><sub>n=5</sub> |
| B5_legacy_cmtei | 6 | 0 | 20.0% [0.0, 60.0] | 0.042 | 20.0%<br><sub>n=5</sub> | 0.0%<br><sub>n=1</sub> | 0.200<br><sub>n=5</sub> | 0.133<br><sub>n=5</sub> |

> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。
>
> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。

## 3. 拒答 / 校准 / 效率（按 split）

| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B4_plain_rag | test | 3 | 100.0% | 50.0% | 0.667<br><sub>CI n/a（UQ 题数 &lt;2）</sub> | 0.600<br><sub>n=1</sub> | 0.18 | 0.19 | 0.000000 |
| B4_plain_rag | dev | 3 | — | 0.0% | — | 0.579<br><sub>n=3</sub> | 0.15 | 0.83 | 0.000000 |
| B4_plain_rag | all | 6 | 100.0% | 20.0% | 0.667<br><sub>CI n/a（UQ 题数 &lt;2）</sub> | 0.584<br><sub>n=4</sub> | 0.16 | 0.72 | 0.000000 |
| B5_ecca | test | 3 | 100.0% | 100.0% | 0.500<br><sub>CI n/a（UQ 题数 &lt;2）</sub> | —<br><sub>n=0</sub> | 3.01 | 3.36 | 0.000000 |
| B5_ecca | dev | 3 | — | 33.3% | — | 0.492<br><sub>n=2</sub> | 3.04 | 3.89 | 0.000000 |
| B5_ecca | all | 6 | 100.0% | 60.0% | 0.400<br><sub>CI n/a（UQ 题数 &lt;2）</sub> | 0.492<br><sub>n=2</sub> | 3.03 | 3.83 | 0.000000 |
| B5_legacy_cmtei | test | 3 | 0.0% | 0.0% | — | 0.249<br><sub>n=2</sub> | 2.50 | 2.82 | 0.000000 |
| B5_legacy_cmtei | dev | 3 | — | 0.0% | — | 0.596<br><sub>n=3</sub> | 3.00 | 3.02 | 0.000000 |
| B5_legacy_cmtei | all | 6 | 0.0% | 0.0% | — | 0.258<br><sub>n=5</sub> | 2.74 | 3.02 | 0.000000 |

> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。

## 4. 分任务类型结果（test（主结论））

| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | CMQ（跨模态） | 1 | 0.0% | 0.000 | 0.0% | 0.000 | 0.000 | — | 0 |
| B4_plain_rag | MQ（多跳） | 1 | 0.0% | 0.000 | 100.0% | 0.500 | 1.000 | — | 0 |
| B4_plain_rag | UQ（不可答） | 1 | — | — | — | — | — | 100.0% | 0 |
| B5_ecca | CMQ（跨模态） | 1 | 0.0% | 0.000 | 0.0% | 0.000 | 0.000 | — | 0 |
| B5_ecca | MQ（多跳） | 1 | 0.0% | 0.000 | 0.0% | 0.000 | 0.000 | — | 0 |
| B5_ecca | UQ（不可答） | 1 | — | — | — | — | — | 100.0% | 0 |
| B5_legacy_cmtei | CMQ（跨模态） | 1 | 0.0% | 0.073 | 0.0% | 0.000 | 0.000 | — | 0 |
| B5_legacy_cmtei | MQ（多跳） | 1 | 0.0% | 0.024 | 0.0% | 0.000 | 0.000 | — | 0 |
| B5_legacy_cmtei | UQ（不可答） | 1 | — | — | — | — | — | 0.0% | 0 |

## 5. 分片段结果（test（主结论））

| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | mooc_short | 3 | 0 | 0.0% | 100.0% | 0.250 | 0.667 | 0.19 |
| B5_ecca | mooc_short | 3 | 0 | 0.0% | 100.0% | 0.000 | 0.500 | 3.36 |
| B5_legacy_cmtei | mooc_short | 3 | 0 | 0.0% | 0.0% | 0.000 | — | 2.82 |

## 6. 配对检验：B5 vs 基线（同题配对）

主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。

| split | 对比 | 配对题数 | B5 对/基线错 | B5 错/基线对 | B5 正确率 | 基线正确率 | 差值 (95% CI) | McNemar p | Holm 校正 p | 显著(α=0.05) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| test | B5 vs B4_plain_rag | 3 | 0 | 0 | 1/3 | 1/3 | +0.0pp [+0.0, +0.0] | — | — | 否 |
| test | B5 vs B5_legacy_cmtei | 3 | 1 | 0 | 1/3 | 0/3 | +33.3pp [+0.0, +100.0] | 1.0000 | 1.0000 | 否 |
| dev | B5 vs B4_plain_rag | 3 | 0 | 1 | 0/3 | 1/3 | -33.3pp [-100.0, +0.0] | 1.0000 | 1.0000 | 否 |
| dev | B5 vs B5_legacy_cmtei | 3 | 0 | 1 | 0/3 | 1/3 | -33.3pp [-100.0, +0.0] | 1.0000 | 1.0000 | 否 |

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
| mini-003 | mooc_short | CMQ | 第1页 | 证据不足：课程中未找到足够支撑，最接近的是 对于他来说目标就是吃更多的豆子 ‖ 第2页·场景2·目标就是吃更多的豆子（… | True | 0.000 |
| mini-004 | mooc_short | MQ | 变成超级的状态 | 证据不足：课程中未找到足够支撑，最接近的是 对于他来说目标就是吃更多的豆子（16–20s · 第2页） | True | 0.000 |

## 9. 已知限制（引用本结果时必须同时说明）

1. **判分**：规则判分（rule:v1(norm_match|char_f1>=0.6)），非语义等价判分；同义改写、多答案、数字格式差异可能被误判，AnsAcc 偏保守且偏抽取式。
2. **无 LLM 生成与 MLLM 基线**：B4/B5 用确定性抽取式模板；B1—B3 无 API Key 未运行。因此本结果只能验证“证据管线/引用/拒答”链路，不能用于宣称相对大模型的增益。
3. **成本**：无外部调用，token 与成本记为 0，仅作占位；接入 API 后需按单价与真实 token 重算。
4. **B5（ECG 默认阈值）可答误拒率 = 100.0%**：已超过 30%，说明默认 τ1/τ2 未拟合、偏保守；本轮不改默认阈值，阈值拟合应只在 dev 上做、再在 test 上评估。
5. **B5_legacy** 没有结构化拒答字段，其 abstained 由“无证据”fallback 规则给出（几乎总有检索结果，因此几乎不拒答），与 ECG 的校准拒答不是同一机制。
6. **ASR 同音字/断句错误**会直接影响抽取式作答与字符匹配判分（本项目 35s/120s 片段由 faster-whisper base 转写，未人工校对）。
7. **PageAcc/ECR** 只统计 gold 带页号/时间的题；无真实场景页的 clip 不构建 OCR 节点，避免假页引用。
8. **ECE** 只在“可答题且已作答且置信度非空”的题上计算；UQ 题量少时 AUC/ECE 不稳定，AbstF1 的 CI 会很宽。
9. **AEFW** 本轮默认关闭在线权重更新（`--aefw-online` 可开启），因此 B5 不含自适应权重增益；AEFW 自适应需单独消融。
10. **数据为草案**：本轮 verified=false 的题数为 6（按 item 去重）；标注一致性/κ 尚未复核，结论需在正式版数据上复跑。
11. **统计口径**：McNemar 为精确二项（无 scipy）；bootstrap 1000 次、固定 seed；Holm–Bonferroni 校正多重比较；配对样本量小（pilot60 test≈45 题、v0.5 test≈90 题）时 p 值仅作参考。
12. **split 与 clip 混杂**：本数据集的 dev 题全部来自 mooc_short、test 题全部来自 mooc_clip（见 §1 交叉表）。因此 dev 上拟合的阈值/参数迁移到 test 时存在 clip 域偏移，跨 split 比较不能等同于同分布泛化。
13. **抽取式模板的系统性偏差**：B4/B5 的答案直接取自 Top-1 证据文本；B5_legacy 的 CMTEI Top-1 常为 fused 节点（ASR+OCR 拼接），易把页标题当作答案开头，导致“引用命中但答案抽错”（见 §8 的 ceqa-v05-0033）。这是离线模板的局限，不能直接外推为 LLM 生成器的表现。

## 10. 可追溯性与复现

- 逐题结果：`results.jsonl`（每题含 gold、预测、证据、abstained、confidence、latency、全部单题指标）。
- 运行配置与 SKIP 原因：`run_meta.json`。
- 复现：`python eval/run_ceqa.py --dataset <dataset> --systems b1,b2,b3,b4,b5,b5_legacy --out <out_dir> --seed 42`；
- 仅从已有 results.jsonl 重算 summary：`python eval/run_ceqa.py --recompute --out <out_dir>`。

_本 summary 由 eval/ceqa/report.py 自动生成。_
