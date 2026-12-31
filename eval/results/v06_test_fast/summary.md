# CEQA 评测 summary（自动生成，勿手改）

> 生成时间：2026-10-31T19:19:20+08:00  
> 数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\ceqa_v0_6.jsonl`  
> 数据 SHA256：`8bc78c66027ccaee…`（完整值见 run_meta.json）  
> 题量：157 ｜ seed=42 ｜ bootstrap=1000 次 ｜ judge=`rule:v1(norm_match|char_f1>=0.6)`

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
| task_type | FQ=47, TQ=38, CMQ=30, MQ=16, UQ=26 |
| split | test=157 |
| clip | mooc_clip=90, fudan_p7=23, fudan_p8=20, fudan_p10=24 |
| answerable | true=131, false=26 |

| clip | 转写来源 | segments | 场景页来源 | scenes |
| --- | --- | ---: | --- | ---: |
| fudan_p10 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\fudan_p10.json` | 88 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 4 |
| fudan_p7 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\fudan_p7.json` | 65 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 4 |
| fudan_p8 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\fudan_p8.json` | 74 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 5 |
| mooc_clip | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\mooc_clip.json` | 55 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |

| clip | dev | test |
| --- | ---: | ---: |
| fudan_p10 | 0 | 24 |
| fudan_p7 | 0 | 23 |
| fudan_p8 | 0 | 20 |
| mooc_clip | 0 | 90 |

> ⚠️ **split 与 clip 混杂**：上面的划分显示 dev/test 分别落在不同 clip 上（参见 §9 限制 12），跨 split 结论需谨慎。

- 运行环境：Python 3.12.10 / Windows 11
- 仓库 commit：`3bd884e1d50f`（dirty=49）
- AEFW 在线更新：关闭（评测默认，保证多系统对比可复现）
- 运行系统：b5_llm_hybrid, b5_llm_hybrid_frr

## 2. 系统 × 指标总表

### 2.1 test（主结论）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B5_llm_hybrid | 157 | 0 | 59.5% [51.1, 67.9] | 0.353 | 59.5%<br><sub>n=131</sub> | 39.7%<br><sub>n=131</sub> | 0.821<br><sub>n=131</sub> | 0.803<br><sub>n=131</sub> |
| B5_llm_hybrid_frr | 157 | 0 | 60.3% [51.9, 68.0] | 0.346 | 58.8%<br><sub>n=131</sub> | 48.9%<br><sub>n=131</sub> | 0.828<br><sub>n=131</sub> | 0.807<br><sub>n=131</sub> |

### 2.3 all（合并，仅参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B5_llm_hybrid | 157 | 0 | 59.5% [51.1, 67.9] | 0.353 | 59.5%<br><sub>n=131</sub> | 39.7%<br><sub>n=131</sub> | 0.821<br><sub>n=131</sub> | 0.803<br><sub>n=131</sub> |
| B5_llm_hybrid_frr | 157 | 0 | 60.3% [51.9, 68.0] | 0.346 | 58.8%<br><sub>n=131</sub> | 48.9%<br><sub>n=131</sub> | 0.828<br><sub>n=131</sub> | 0.807<br><sub>n=131</sub> |

> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。
>
> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。

## 3. 拒答 / 校准 / 效率（按 split）

| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B5_llm_hybrid | test | 157 | 100.0% | 3.1% | 92.9% [84.2, 98.7] | —<br><sub>n=0</sub> | 5277.85 | 8446.55 | 0.104834 |
| B5_llm_hybrid | all | 157 | 100.0% | 3.1% | 92.9% [84.2, 98.7] | —<br><sub>n=0</sub> | 5277.85 | 8446.55 | 0.104834 |
| B5_llm_hybrid_frr | test | 157 | 100.0% | 2.3% | 94.5% [86.8, 100.0] | —<br><sub>n=0</sub> | 6804.44 | 16638.74 | 0.097990 |
| B5_llm_hybrid_frr | all | 157 | 100.0% | 2.3% | 94.5% [86.8, 100.0] | —<br><sub>n=0</sub> | 6804.44 | 16638.74 | 0.097990 |

> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。

## 4. 分任务类型结果（test（主结论））

| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B5_llm_hybrid | FQ（事实） | 47 | 53.2% | 0.372 | 59.6% | 0.809 | 0.777 | — | 0 |
| B5_llm_hybrid | TQ（时间定位） | 38 | 81.6% | 0.279 | 81.6% | 0.868 | 0.833 | — | 0 |
| B5_llm_hybrid | CMQ（跨模态） | 30 | 70.0% | 0.404 | 33.3% | 0.867 | 0.833 | — | 0 |
| B5_llm_hybrid | MQ（多跳） | 16 | 6.2% | 0.373 | 56.2% | 0.656 | 0.750 | — | 0 |
| B5_llm_hybrid | UQ（不可答） | 26 | — | — | — | — | — | 100.0% | 0 |
| B5_llm_hybrid_frr | FQ（事实） | 47 | 53.2% | 0.372 | 57.4% | 0.830 | 0.812 | — | 0 |
| B5_llm_hybrid_frr | TQ（时间定位） | 38 | 84.2% | 0.276 | 84.2% | 0.895 | 0.849 | — | 0 |
| B5_llm_hybrid_frr | CMQ（跨模态） | 30 | 66.7% | 0.383 | 30.0% | 0.833 | 0.794 | — | 0 |
| B5_llm_hybrid_frr | MQ（多跳） | 16 | 12.5% | 0.368 | 56.2% | 0.656 | 0.719 | — | 0 |
| B5_llm_hybrid_frr | UQ（不可答） | 26 | — | — | — | — | — | 100.0% | 0 |

## 5. 分片段结果（test（主结论））

| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B5_llm_hybrid | fudan_p10 | 24 | 0 | 45.0% | 100.0% | 0.700 | 0.889 | 6403.37 |
| B5_llm_hybrid | fudan_p7 | 23 | 0 | 63.2% | 100.0% | 0.789 | 1.000 | 6731.23 |
| B5_llm_hybrid | fudan_p8 | 20 | 0 | 37.5% | 100.0% | 0.812 | 1.000 | 8753.24 |
| B5_llm_hybrid | mooc_clip | 90 | 0 | 67.1% | 100.0% | 0.862 | 0.903 | 8785.37 |
| B5_llm_hybrid_frr | fudan_p10 | 24 | 0 | 55.0% | 100.0% | 0.750 | 1.000 | 16984.62 |
| B5_llm_hybrid_frr | fudan_p7 | 23 | 0 | 57.9% | 100.0% | 0.737 | 1.000 | 16737.17 |
| B5_llm_hybrid_frr | fudan_p8 | 20 | 0 | 37.5% | 100.0% | 0.719 | 1.000 | 16283.16 |
| B5_llm_hybrid_frr | mooc_clip | 90 | 0 | 67.1% | 100.0% | 0.895 | 0.903 | 15583.74 |

## 6. 配对检验：B5 vs 基线（同题配对）

主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。

无可用配对基线（B5 或基线未运行/全部 SKIP），本节无统计检验结果。

## 7. SKIP 系统与原因

无 SKIP 系统。

## 8. B5 失败样例（自动抽取，test，最多 5 条）

（B5 未运行。）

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
10. **数据为草案**：本轮 verified=false 的题数为 157（按 item 去重）；标注一致性/κ 尚未复核，结论需在正式版数据上复跑。
11. **统计口径**：McNemar 为精确二项（无 scipy）；bootstrap 1000 次、固定 seed；Holm–Bonferroni 校正多重比较；配对样本量小（pilot60 test≈45 题、v0.5 test≈90 题）时 p 值仅作参考。
12. **split 与 clip 混杂**：本数据集的 dev 题全部来自 mooc_short、test 题全部来自 mooc_clip（见 §1 交叉表）。因此 dev 上拟合的阈值/参数迁移到 test 时存在 clip 域偏移，跨 split 比较不能等同于同分布泛化。
13. **抽取式模板的系统性偏差**：B4/B5 的答案直接取自 Top-1 证据文本；B5_legacy 的 CMTEI Top-1 常为 fused 节点（ASR+OCR 拼接），易把页标题当作答案开头，导致“引用命中但答案抽错”（见 §8 的 ceqa-v05-0033）。这是离线模板的局限，不能直接外推为 LLM 生成器的表现。

## 10. 可追溯性与复现

- 逐题结果：`results.jsonl`（每题含 gold、预测、证据、abstained、confidence、latency、全部单题指标）。
- 运行配置与 SKIP 原因：`run_meta.json`。
- 复现：`python eval/run_ceqa.py --dataset <dataset> --systems b1,b2,b3,b4,b5,b5_legacy --out <out_dir> --seed 42`；
- 仅从已有 results.jsonl 重算 summary：`python eval/run_ceqa.py --recompute --out <out_dir>`。

_本 summary 由 eval/ceqa/report.py 自动生成。_
