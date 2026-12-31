# CEQA 评测 summary（自动生成，勿手改）

> 生成时间：2026-10-29T15:50:00+08:00  
> 数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\ceqa_v0_5.jsonl`  
> 数据 SHA256：`dd7e5bbb3bf0914c…`（完整值见 run_meta.json）  
> 题量：120 ｜ seed=42 ｜ bootstrap=1000 次 ｜ judge=`rule:v1(norm_match|char_f1>=0.6)`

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
| task_type | FQ=36, TQ=30, CMQ=24, MQ=12, UQ=18 |
| split | dev=30, test=90 |
| clip | mooc_short=30, mooc_clip=90 |
| answerable | true=102, false=18 |

| clip | 转写来源 | segments | 场景页来源 | scenes |
| --- | --- | ---: | --- | ---: |
| mooc_clip | `C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\transcripts\mooc_clip.json` | 55 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |
| mooc_short | `C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\transcripts\mooc_short.json` | 15 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |

| clip | dev | test |
| --- | ---: | ---: |
| mooc_clip | 0 | 90 |
| mooc_short | 30 | 0 |

> ⚠️ **split 与 clip 混杂**：上面的划分显示 dev/test 分别落在不同 clip 上（参见 §9 限制 12），跨 split 结论需谨慎。

- 运行环境：Python 3.12.10 / Windows 11
- 仓库 commit：`3bd884e1d50f`（dirty=45）
- AEFW 在线更新：关闭（评测默认，保证多系统对比可复现）

| B5 变体 | 后端模式 | τ1/τ2 | sufficiency(min/median/max) | 拒答原因计数 |
| --- | --- | --- | --- | --- |
| b5 | ecg | 0.450/0.350 | 0.095/0.170/0.725 | insufficient_evidence=106 |
| b5_legacy | legacy | —/— | — | — |
- 运行系统：b4, b5, b5_legacy

## 2. 系统 × 指标总表

### 2.1 test（主结论）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 90 | 0 | 21.1% [13.2, 30.3] | 0.043 | 46.1%<br><sub>n=76</sub> | 0.0%<br><sub>n=76</sub> | 0.434<br><sub>n=76</sub> | 0.436<br><sub>n=76</sub> |
| B5_ecca | 90 | 0 | 5.3% [1.3, 10.5] | 0.008 | 11.8%<br><sub>n=76</sub> | 6.6%<br><sub>n=76</sub> | 0.132<br><sub>n=76</sub> | 0.092<br><sub>n=76</sub> |
| B5_legacy_cmtei | 90 | 0 | 19.7% [10.5, 28.9] | 0.067 | 44.7%<br><sub>n=76</sub> | 22.4%<br><sub>n=76</sub> | 0.691<br><sub>n=76</sub> | 0.412<br><sub>n=76</sub> |

### 2.2 dev（拟合/参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 30 | 0 | 26.9% [11.5, 46.2] | 0.051 | 53.8%<br><sub>n=26</sub> | 0.0%<br><sub>n=26</sub> | 0.519<br><sub>n=26</sub> | 0.538<br><sub>n=26</sub> |
| B5_ecca | 30 | 0 | 15.4% [3.8, 30.8] | 0.016 | 15.4%<br><sub>n=26</sub> | 3.8%<br><sub>n=26</sub> | 0.154<br><sub>n=26</sub> | 0.131<br><sub>n=26</sub> |
| B5_legacy_cmtei | 30 | 0 | 26.9% [11.5, 42.3] | 0.083 | 53.8%<br><sub>n=26</sub> | 34.6%<br><sub>n=26</sub> | 0.737<br><sub>n=26</sub> | 0.628<br><sub>n=26</sub> |

### 2.3 all（合并，仅参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 120 | 0 | 22.5% [14.7, 30.4] | 0.045 | 48.0%<br><sub>n=102</sub> | 0.0%<br><sub>n=102</sub> | 0.456<br><sub>n=102</sub> | 0.462<br><sub>n=102</sub> |
| B5_ecca | 120 | 0 | 7.8% [3.9, 14.7] | 0.010 | 12.7%<br><sub>n=102</sub> | 5.9%<br><sub>n=102</sub> | 0.137<br><sub>n=102</sub> | 0.102<br><sub>n=102</sub> |
| B5_legacy_cmtei | 120 | 0 | 21.6% [14.7, 29.4] | 0.071 | 47.1%<br><sub>n=102</sub> | 25.5%<br><sub>n=102</sub> | 0.703<br><sub>n=102</sub> | 0.467<br><sub>n=102</sub> |

> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。
>
> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。

## 3. 拒答 / 校准 / 效率（按 split）

| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B4_plain_rag | test | 90 | 85.7% | 30.3% | 49.0% [31.4, 65.6] | 0.317<br><sub>n=53</sub> | 0.40 | 0.67 | 0.000000 |
| B4_plain_rag | dev | 30 | 75.0% | 15.4% | 54.5% [0.0, 85.7] | 0.302<br><sub>n=22</sub> | 0.18 | 0.32 | 0.000000 |
| B4_plain_rag | all | 120 | 83.3% | 26.5% | 50.0% [33.3, 65.4] | 0.313<br><sub>n=75</sub> | 0.38 | 0.66 | 0.000000 |
| B5_ecca | test | 90 | 100.0% | 86.8% | 29.8% [18.2, 41.5] | 0.301<br><sub>n=10</sub> | 3.51 | 4.65 | 0.000000 |
| B5_ecca | dev | 30 | 100.0% | 84.6% | 26.7% [7.1, 45.7] | 0.439<br><sub>n=4</sub> | 2.24 | 3.42 | 0.000000 |
| B5_ecca | all | 120 | 100.0% | 86.3% | 29.0% [17.5, 38.8] | 0.210<br><sub>n=14</sub> | 3.38 | 4.63 | 0.000000 |
| B5_legacy_cmtei | test | 90 | 0.0% | 0.0% | — | 0.141<br><sub>n=76</sub> | 3.33 | 4.36 | 0.000000 |
| B5_legacy_cmtei | dev | 30 | 0.0% | 0.0% | — | 0.166<br><sub>n=26</sub> | 2.08 | 2.58 | 0.000000 |
| B5_legacy_cmtei | all | 120 | 0.0% | 0.0% | — | 0.099<br><sub>n=102</sub> | 3.17 | 4.18 | 0.000000 |

> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。

## 4. 分任务类型结果（test（主结论））

| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | FQ（事实） | 27 | 0.0% | 0.048 | 25.9% | 0.259 | 0.235 | — | 0 |
| B4_plain_rag | TQ（时间定位） | 22 | 72.7% | 0.000 | 72.7% | 0.727 | 0.727 | — | 0 |
| B4_plain_rag | CMQ（跨模态） | 18 | 0.0% | 0.050 | 38.9% | 0.389 | 0.389 | — | 0 |
| B4_plain_rag | MQ（多跳） | 9 | 0.0% | 0.121 | 55.6% | 0.333 | 0.426 | — | 0 |
| B4_plain_rag | UQ（不可答） | 14 | — | — | — | — | — | 85.7% | 0 |
| B5_ecca | FQ（事实） | 27 | 0.0% | 0.003 | 7.4% | 0.111 | 0.096 | — | 0 |
| B5_ecca | TQ（时间定位） | 22 | 18.2% | 0.016 | 18.2% | 0.182 | 0.109 | — | 0 |
| B5_ecca | CMQ（跨模态） | 18 | 0.0% | 0.008 | 16.7% | 0.167 | 0.111 | — | 0 |
| B5_ecca | MQ（多跳） | 9 | 0.0% | 0.000 | 0.0% | 0.000 | 0.000 | — | 0 |
| B5_ecca | UQ（不可答） | 14 | — | — | — | — | — | 100.0% | 0 |
| B5_legacy_cmtei | FQ（事实） | 27 | 3.7% | 0.056 | 48.1% | 0.630 | 0.395 | — | 0 |
| B5_legacy_cmtei | TQ（时间定位） | 22 | 59.1% | 0.076 | 59.1% | 0.818 | 0.485 | — | 0 |
| B5_legacy_cmtei | CMQ（跨模态） | 18 | 5.6% | 0.069 | 33.3% | 0.611 | 0.370 | — | 0 |
| B5_legacy_cmtei | MQ（多跳） | 9 | 0.0% | 0.073 | 22.2% | 0.722 | 0.370 | — | 0 |
| B5_legacy_cmtei | UQ（不可答） | 14 | — | — | — | — | — | 0.0% | 0 |

## 5. 分片段结果（test（主结论））

| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | mooc_clip | 90 | 0 | 21.1% | 85.7% | 0.434 | 0.490 | 0.67 |
| B5_ecca | mooc_clip | 90 | 0 | 5.3% | 100.0% | 0.132 | 0.298 | 4.65 |
| B5_legacy_cmtei | mooc_clip | 90 | 0 | 19.7% | 0.0% | 0.691 | — | 4.36 |

## 6. 配对检验：B5 vs 基线（同题配对）

主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。

| split | 对比 | 配对题数 | B5 对/基线错 | B5 错/基线对 | B5 正确率 | 基线正确率 | 差值 (95% CI) | McNemar p | Holm 校正 p | 显著(α=0.05) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| test | B5 vs B4_plain_rag | 90 | 2 | 12 | 18/90 | 28/90 | -11.1pp [-18.9, -3.3] | 0.0129 | 0.0259 | 是 |
| test | B5 vs B5_legacy_cmtei | 90 | 14 | 11 | 18/90 | 15/90 | +3.3pp [-6.7, +14.4] | 0.6900 | 0.6900 | 否 |
| dev | B5 vs B4_plain_rag | 30 | 2 | 4 | 8/30 | 10/30 | -6.7pp [-23.3, +10.0] | 0.6875 | 1.0000 | 否 |
| dev | B5 vs B5_legacy_cmtei | 30 | 4 | 3 | 8/30 | 7/30 | +3.3pp [-13.3, +20.0] | 1.0000 | 1.0000 | 否 |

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
| ceqa-v05-0032 | mooc_clip | FQ | 损耗 | 证据不足：课程中未找到足够支撑，最接近的是 智能体所采取的动作（8–11s） | True | 0.000 |
| ceqa-v05-0033 | mooc_clip | FQ | 开始状态 | 结论：第四个基本元素是目标检测 ‖ 第4页·搜索问题四要素（时间 29–32s · 第4页）引用：第四个基本元素是目标… | False | 1.000 |
| ceqa-v05-0034 | mooc_clip | FQ | 游戏或问题是从哪一个状态开始的 | 证据不足：课程中未找到足够支撑，最接近的是 它告诉我们这个游戏（18–20s · 第6页） | True | 0.000 |
| ceqa-v05-0035 | mooc_clip | FQ | 从开始状态开始 | 结论：那么每个问题的解决 ‖ 第4页·搜索问题四要素（时间 23–25s · 第4页）引用：那么每个问题的解决 ‖ 第… | False | 0.355 |

## 9. 已知限制（引用本结果时必须同时说明）

1. **判分**：规则判分（rule:v1(norm_match|char_f1>=0.6)），非语义等价判分；同义改写、多答案、数字格式差异可能被误判，AnsAcc 偏保守且偏抽取式。
2. **无 LLM 生成与 MLLM 基线**：B4/B5 用确定性抽取式模板；B1—B3 无 API Key 未运行。因此本结果只能验证“证据管线/引用/拒答”链路，不能用于宣称相对大模型的增益。
3. **成本**：无外部调用，token 与成本记为 0，仅作占位；接入 API 后需按单价与真实 token 重算。
4. **B5（ECG 默认阈值）可答误拒率 = 86.8%**：已超过 30%，说明默认 τ1/τ2 未拟合、偏保守；本轮不改默认阈值，阈值拟合应只在 dev 上做、再在 test 上评估。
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
