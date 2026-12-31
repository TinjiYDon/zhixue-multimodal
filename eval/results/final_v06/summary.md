# CEQA 评测 summary（自动生成，勿手改）

> 生成时间：2026-11-12T10:45:09+08:00  
> 数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\ceqa_v0_6.jsonl`  
> 数据 SHA256：`8bc78c66027ccaee…`（完整值见 run_meta.json）  
> 题量：240 ｜ seed=42 ｜ bootstrap=1000 次 ｜ judge=`rule:v1(norm_match|char_f1>=0.6)`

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
| task_type | FQ=72, TQ=60, CMQ=48, MQ=24, UQ=36 |
| split | dev=83, test=157 |
| clip | mooc_short=30, mooc_clip=90, fudan_p1=30, fudan_p6=23, fudan_p7=23, fudan_p8=20, fudan_p10=24 |
| answerable | true=204, false=36 |

| clip | 转写来源 | segments | 场景页来源 | scenes |
| --- | --- | ---: | --- | ---: |
| fudan_p1 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\fudan_p1.json` | 91 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 6 |
| fudan_p10 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\fudan_p10.json` | 88 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 4 |
| fudan_p6 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\fudan_p6.json` | 57 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 4 |
| fudan_p7 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\fudan_p7.json` | 65 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 4 |
| fudan_p8 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\fudan_p8.json` | 74 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 5 |
| mooc_clip | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\mooc_clip.json` | 55 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |
| mooc_short | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\mooc_short.json` | 15 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |

| clip | dev | test |
| --- | ---: | ---: |
| fudan_p1 | 30 | 0 |
| fudan_p10 | 0 | 24 |
| fudan_p6 | 23 | 0 |
| fudan_p7 | 0 | 23 |
| fudan_p8 | 0 | 20 |
| mooc_clip | 0 | 90 |
| mooc_short | 30 | 0 |

> ⚠️ **split 与 clip 混杂**：上面的划分显示 dev/test 分别落在不同 clip 上（参见 §9 限制 12），跨 split 结论需谨慎。

- 运行环境：Python 3.12.10 / Windows 11
- 仓库 commit：`3bd884e1d50f`（dirty=49）
- AEFW 在线更新：关闭（评测默认，保证多系统对比可复现）

| B5 变体 | 后端模式 | τ1/τ2 | sufficiency(min/median/max) | 拒答原因计数 |
| --- | --- | --- | --- | --- |
| b5_legacy | legacy | —/— | — | — |
- 运行系统：b4, b5_legacy, b5_prf, b5_prf_learned

## 2. 系统 × 指标总表

### 2.1 test（主结论）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 157 | 0 | 17.6% [11.5, 23.7] | 0.052 | 38.9%<br><sub>n=131</sub> | 0.0%<br><sub>n=131</sub> | 0.374<br><sub>n=131</sub> | 0.332<br><sub>n=131</sub> |
| B5_legacy_cmtei | 157 | 0 | 15.3% [9.2, 21.4] | 0.065 | 31.3%<br><sub>n=131</sub> | 21.4%<br><sub>n=131</sub> | 0.626<br><sub>n=131</sub> | 0.377<br><sub>n=131</sub> |
| B5_prf_fusion | 157 | 0 | 34.4% [26.7, 42.7] | 0.081 | 75.6%<br><sub>n=131</sub> | 67.2%<br><sub>n=131</sub> | 0.992<br><sub>n=131</sub> | 0.240<br><sub>n=131</sub> |
| B5_prf_learned_page | 157 | 0 | 33.6% [26.0, 42.0] | 0.085 | 75.6%<br><sub>n=131</sub> | 82.4%<br><sub>n=131</sub> | 0.939<br><sub>n=131</sub> | 0.227<br><sub>n=131</sub> |

### 2.2 dev（拟合/参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 83 | 0 | 27.4% [17.8, 38.4] | 0.073 | 45.2%<br><sub>n=73</sub> | 0.0%<br><sub>n=73</sub> | 0.445<br><sub>n=73</sub> | 0.361<br><sub>n=73</sub> |
| B5_legacy_cmtei | 83 | 0 | 19.2% [11.0, 28.8] | 0.069 | 32.9%<br><sub>n=73</sub> | 23.3%<br><sub>n=73</sub> | 0.527<br><sub>n=73</sub> | 0.397<br><sub>n=73</sub> |
| B5_prf_fusion | 83 | 0 | 43.8% [32.9, 54.8] | 0.069 | 79.5%<br><sub>n=73</sub> | 78.1%<br><sub>n=73</sub> | 1.000<br><sub>n=73</sub> | 0.265<br><sub>n=73</sub> |
| B5_prf_learned_page | 83 | 0 | 42.5% [31.5, 54.8] | 0.079 | 79.5%<br><sub>n=73</sub> | 79.5%<br><sub>n=73</sub> | 0.989<br><sub>n=73</sub> | 0.257<br><sub>n=73</sub> |

### 2.3 all（合并，仅参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 240 | 0 | 21.1% [15.2, 26.5] | 0.060 | 41.2%<br><sub>n=204</sub> | 0.0%<br><sub>n=204</sub> | 0.400<br><sub>n=204</sub> | 0.342<br><sub>n=204</sub> |
| B5_legacy_cmtei | 240 | 0 | 16.7% [11.8, 22.1] | 0.066 | 31.9%<br><sub>n=204</sub> | 22.1%<br><sub>n=204</sub> | 0.591<br><sub>n=204</sub> | 0.384<br><sub>n=204</sub> |
| B5_prf_fusion | 240 | 0 | 37.7% [30.9, 44.6] | 0.077 | 77.0%<br><sub>n=204</sub> | 71.1%<br><sub>n=204</sub> | 0.995<br><sub>n=204</sub> | 0.249<br><sub>n=204</sub> |
| B5_prf_learned_page | 240 | 0 | 36.8% [30.4, 43.6] | 0.083 | 77.0%<br><sub>n=204</sub> | 81.4%<br><sub>n=204</sub> | 0.957<br><sub>n=204</sub> | 0.238<br><sub>n=204</sub> |

> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。
>
> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。

## 3. 拒答 / 校准 / 效率（按 split）

| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B4_plain_rag | test | 157 | 80.8% | 21.4% | 56.0% [41.8, 68.9] | 0.387<br><sub>n=103</sub> | 0.59 | 1.25 | 0.000000 |
| B4_plain_rag | dev | 83 | 60.0% | 11.0% | 50.0% [24.0, 70.6] | 0.323<br><sub>n=65</sub> | 0.72 | 1.24 | 0.000000 |
| B4_plain_rag | all | 240 | 75.0% | 17.6% | 54.5% [42.1, 65.3] | 0.362<br><sub>n=168</sub> | 0.63 | 1.24 | 0.000000 |
| B5_legacy_cmtei | test | 157 | 0.0% | 0.0% | — | 0.125<br><sub>n=131</sub> | 3.55 | 5.88 | 0.000000 |
| B5_legacy_cmtei | dev | 83 | 0.0% | 0.0% | — | 0.108<br><sub>n=73</sub> | 2.94 | 5.62 | 0.000000 |
| B5_legacy_cmtei | all | 240 | 0.0% | 0.0% | — | 0.111<br><sub>n=204</sub> | 3.52 | 5.83 | 0.000000 |
| B5_prf_fusion | test | 157 | 0.0% | 0.0% | — | —<br><sub>n=0</sub> | 22.15 | 36.93 | 0.000000 |
| B5_prf_fusion | dev | 83 | 0.0% | 0.0% | — | —<br><sub>n=0</sub> | 24.38 | 40.04 | 0.000000 |
| B5_prf_fusion | all | 240 | 0.0% | 0.0% | — | —<br><sub>n=0</sub> | 22.34 | 37.77 | 0.000000 |
| B5_prf_learned_page | test | 157 | 0.0% | 0.0% | — | —<br><sub>n=0</sub> | 15.37 | 25.31 | 0.000000 |
| B5_prf_learned_page | dev | 83 | 0.0% | 0.0% | — | —<br><sub>n=0</sub> | 15.47 | 26.53 | 0.000000 |
| B5_prf_learned_page | all | 240 | 0.0% | 0.0% | — | —<br><sub>n=0</sub> | 15.39 | 26.01 | 0.000000 |

> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。

## 4. 分任务类型结果（test（主结论））

| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | FQ（事实） | 47 | 0.0% | 0.083 | 29.8% | 0.298 | 0.223 | — | 0 |
| B4_plain_rag | TQ（时间定位） | 38 | 57.9% | 0.000 | 57.9% | 0.579 | 0.518 | — | 0 |
| B4_plain_rag | CMQ（跨模态） | 30 | 3.3% | 0.045 | 33.3% | 0.333 | 0.317 | — | 0 |
| B4_plain_rag | MQ（多跳） | 16 | 0.0% | 0.100 | 31.2% | 0.188 | 0.240 | — | 0 |
| B4_plain_rag | UQ（不可答） | 26 | — | — | — | — | — | 80.8% | 0 |
| B5_legacy_cmtei | FQ（事实） | 47 | 2.1% | 0.053 | 34.0% | 0.660 | 0.397 | — | 0 |
| B5_legacy_cmtei | TQ（时间定位） | 38 | 44.7% | 0.068 | 44.7% | 0.711 | 0.412 | — | 0 |
| B5_legacy_cmtei | CMQ（跨模态） | 30 | 6.7% | 0.071 | 20.0% | 0.467 | 0.289 | — | 0 |
| B5_legacy_cmtei | MQ（多跳） | 16 | 0.0% | 0.082 | 12.5% | 0.625 | 0.396 | — | 0 |
| B5_legacy_cmtei | UQ（不可答） | 26 | — | — | — | — | — | 0.0% | 0 |
| B5_prf_fusion | FQ（事实） | 47 | 10.6% | 0.084 | 80.9% | 1.000 | 0.242 | — | 0 |
| B5_prf_fusion | TQ（时间定位） | 38 | 81.6% | 0.025 | 81.6% | 0.974 | 0.237 | — | 0 |
| B5_prf_fusion | CMQ（跨模态） | 30 | 30.0% | 0.113 | 73.3% | 1.000 | 0.237 | — | 0 |
| B5_prf_fusion | MQ（多跳） | 16 | 0.0% | 0.141 | 50.0% | 1.000 | 0.250 | — | 0 |
| B5_prf_fusion | UQ（不可答） | 26 | — | — | — | — | — | 0.0% | 0 |
| B5_prf_learned_page | FQ（事实） | 47 | 10.6% | 0.098 | 80.9% | 0.915 | 0.226 | — | 0 |
| B5_prf_learned_page | TQ（时间定位） | 38 | 81.6% | 0.021 | 81.6% | 0.895 | 0.214 | — | 0 |
| B5_prf_learned_page | CMQ（跨模态） | 30 | 26.7% | 0.109 | 73.3% | 1.000 | 0.233 | — | 0 |
| B5_prf_learned_page | MQ（多跳） | 16 | 0.0% | 0.157 | 50.0% | 1.000 | 0.250 | — | 0 |
| B5_prf_learned_page | UQ（不可答） | 26 | — | — | — | — | — | 0.0% | 0 |

## 5. 分片段结果（test（主结论））

| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | fudan_p10 | 24 | 0 | 10.0% | 100.0% | 0.250 | 0.800 | 1.77 |
| B4_plain_rag | fudan_p7 | 23 | 0 | 21.1% | 75.0% | 0.421 | 0.750 | 1.33 |
| B4_plain_rag | fudan_p8 | 20 | 0 | 6.2% | 50.0% | 0.188 | 0.500 | 1.44 |
| B4_plain_rag | mooc_clip | 90 | 0 | 21.1% | 85.7% | 0.434 | 0.490 | 0.70 |
| B5_legacy_cmtei | fudan_p10 | 24 | 0 | 10.0% | 0.0% | 0.525 | — | 6.47 |
| B5_legacy_cmtei | fudan_p7 | 23 | 0 | 10.5% | 0.0% | 0.421 | — | 5.22 |
| B5_legacy_cmtei | fudan_p8 | 20 | 0 | 6.2% | 0.0% | 0.688 | — | 7.47 |
| B5_legacy_cmtei | mooc_clip | 90 | 0 | 19.7% | 0.0% | 0.691 | — | 4.28 |
| B5_prf_fusion | fudan_p10 | 24 | 0 | 25.0% | 0.0% | 1.000 | — | 39.14 |
| B5_prf_fusion | fudan_p7 | 23 | 0 | 36.8% | 0.0% | 0.947 | — | 32.70 |
| B5_prf_fusion | fudan_p8 | 20 | 0 | 12.5% | 0.0% | 1.000 | — | 34.59 |
| B5_prf_fusion | mooc_clip | 90 | 0 | 40.8% | 0.0% | 1.000 | — | 24.00 |
| B5_prf_learned_page | fudan_p10 | 24 | 0 | 25.0% | 0.0% | 0.950 | — | 45.15 |
| B5_prf_learned_page | fudan_p7 | 23 | 0 | 36.8% | 0.0% | 0.947 | — | 20.59 |
| B5_prf_learned_page | fudan_p8 | 20 | 0 | 12.5% | 0.0% | 0.750 | — | 23.91 |
| B5_prf_learned_page | mooc_clip | 90 | 0 | 39.5% | 0.0% | 0.974 | — | 16.96 |

## 6. 配对检验：B5 vs 基线（同题配对）

主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。

无可用配对基线（B5 或基线未运行/全部 SKIP），本节无统计检验结果。

## 7. SKIP 系统与原因

无 SKIP 系统。

## 8. B5 失败样例（自动抽取，test，最多 5 条）

| item | clip | task | gold | B5 答案（截断） | abstained | tIoU |
| --- | --- | --- | --- | --- | --- | ---: |
| ceqa-v05-0031 | mooc_clip | FQ | 下一个状态 | （CMTEI）在 0–3s 相关内容：才下智能体采取了一个动作；另见：或者说这个游戏过程就终止了 ‖ 第5页·人工智能… | False | 0.543 |
| ceqa-v05-0032 | mooc_clip | FQ | 损耗 | （CMTEI）在 8–11s 相关内容：智能体所采取的动作；另见：或者说这个游戏过程就终止了 ‖ 第5页·人工智能·A… | False | 0.429 |
| ceqa-v05-0034 | mooc_clip | FQ | 游戏或问题是从哪一个状态开始的 | （CMTEI）在 18–20s 相关内容：它告诉我们这个游戏；另见：它告诉我们这个游戏 ‖ 第6页·吃豆人游戏 / 第… | False | 0.346 |
| ceqa-v05-0035 | mooc_clip | FQ | 从开始状态开始 | （CMTEI）在 23–25s · 第4页 相关内容：那么每个问题的解决 ‖ 第4页·搜索问题四要素；另见：那么每个问… | False | 0.355 |
| ceqa-v05-0036 | mooc_clip | FQ | 智能体到达的状态是否为结束状态 | （CMTEI）在 29–32s · 第4页 相关内容：第四个基本元素是目标检测 ‖ 第4页·搜索问题四要素；另见：第四… | False | 0.310 |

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
10. **数据为草案**：本轮 verified=false 的题数为 240（按 item 去重）；标注一致性/κ 尚未复核，结论需在正式版数据上复跑。
11. **统计口径**：McNemar 为精确二项（无 scipy）；bootstrap 1000 次、固定 seed；Holm–Bonferroni 校正多重比较；配对样本量小（pilot60 test≈45 题、v0.5 test≈90 题）时 p 值仅作参考。
12. **split 与 clip 混杂**：本数据集的 dev 题全部来自 mooc_short、test 题全部来自 mooc_clip（见 §1 交叉表）。因此 dev 上拟合的阈值/参数迁移到 test 时存在 clip 域偏移，跨 split 比较不能等同于同分布泛化。
13. **抽取式模板的系统性偏差**：B4/B5 的答案直接取自 Top-1 证据文本；B5_legacy 的 CMTEI Top-1 常为 fused 节点（ASR+OCR 拼接），易把页标题当作答案开头，导致“引用命中但答案抽错”（见 §8 的 ceqa-v05-0033）。这是离线模板的局限，不能直接外推为 LLM 生成器的表现。

## 10. 可追溯性与复现

- 逐题结果：`results.jsonl`（每题含 gold、预测、证据、abstained、confidence、latency、全部单题指标）。
- 运行配置与 SKIP 原因：`run_meta.json`。
- 复现：`python eval/run_ceqa.py --dataset <dataset> --systems b1,b2,b3,b4,b5,b5_legacy --out <out_dir> --seed 42`；
- 仅从已有 results.jsonl 重算 summary：`python eval/run_ceqa.py --recompute --out <out_dir>`。

_本 summary 由 eval/ceqa/report.py 自动生成。_
