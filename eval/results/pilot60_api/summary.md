# CEQA 评测 summary（自动生成，勿手改）

> 生成时间：2026-10-29T16:38:35+08:00  
> 数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\ceqa_pilot60_v06.jsonl`  
> 数据 SHA256：`83948fd9d2c1ebb3…`（完整值见 run_meta.json）  
> 题量：60 ｜ seed=42 ｜ bootstrap=1000 次 ｜ judge=`rule:v1(norm_match|char_f1>=0.6)`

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
| task_type | FQ=18, TQ=15, CMQ=12, UQ=9, MQ=6 |
| split | dev=21, test=39 |
| clip | mooc_short=12, mooc_clip=23, fudan_p1=2, fudan_p6=7, fudan_p7=4, fudan_p8=6, fudan_p10=6 |
| answerable | true=51, false=9 |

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
| fudan_p1 | 2 | 0 |
| fudan_p10 | 0 | 6 |
| fudan_p6 | 7 | 0 |
| fudan_p7 | 0 | 4 |
| fudan_p8 | 0 | 6 |
| mooc_clip | 0 | 23 |
| mooc_short | 12 | 0 |

> ⚠️ **split 与 clip 混杂**：上面的划分显示 dev/test 分别落在不同 clip 上（参见 §9 限制 12），跨 split 结论需谨慎。

- 运行环境：Python 3.12.10 / Windows 11
- 仓库 commit：`3bd884e1d50f`（dirty=48）
- AEFW 在线更新：关闭（评测默认，保证多系统对比可复现）

| B5 变体 | 后端模式 | τ1/τ2 | sufficiency(min/median/max) | 拒答原因计数 |
| --- | --- | --- | --- | --- |
| b5 | ecg | 0.450/0.350 | 0.101/0.175/0.713 | insufficient_evidence=54 |
- 运行系统：b1, b4, b5

## 2. 系统 × 指标总表

### 2.1 test（主结论）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | 39 | 0 | 45.5% [27.3, 63.6] | 0.419 | 66.7%<br><sub>n=33</sub> | 57.6%<br><sub>n=33</sub> | 0.803<br><sub>n=33</sub> | 0.833<br><sub>n=33</sub> |
| B4_plain_rag | 39 | 0 | 15.2% [3.0, 27.3] | 0.084 | 45.5%<br><sub>n=33</sub> | 0.0%<br><sub>n=33</sub> | 0.424<br><sub>n=33</sub> | 0.404<br><sub>n=33</sub> |
| B5_ecca | 39 | 0 | 0.0% [0.0, 0.0] | 0.008 | 6.1%<br><sub>n=33</sub> | 6.1%<br><sub>n=33</sub> | 0.091<br><sub>n=33</sub> | 0.055<br><sub>n=33</sub> |

### 2.2 dev（拟合/参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | 21 | 0 | 66.7% [44.4, 88.9] | 0.339 | 72.2%<br><sub>n=18</sub> | 50.0%<br><sub>n=18</sub> | 0.889<br><sub>n=18</sub> | 0.889<br><sub>n=18</sub> |
| B4_plain_rag | 21 | 0 | 22.2% [5.6, 44.4] | 0.069 | 50.0%<br><sub>n=18</sub> | 0.0%<br><sub>n=18</sub> | 0.500<br><sub>n=18</sub> | 0.389<br><sub>n=18</sub> |
| B5_ecca | 21 | 0 | 11.1% [0.0, 27.8] | 0.015 | 11.1%<br><sub>n=18</sub> | 5.6%<br><sub>n=18</sub> | 0.167<br><sub>n=18</sub> | 0.122<br><sub>n=18</sub> |

### 2.3 all（合并，仅参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | 60 | 0 | 52.9% [39.2, 66.7] | 0.391 | 68.6%<br><sub>n=51</sub> | 54.9%<br><sub>n=51</sub> | 0.833<br><sub>n=51</sub> | 0.853<br><sub>n=51</sub> |
| B4_plain_rag | 60 | 0 | 17.6% [7.8, 29.4] | 0.079 | 47.1%<br><sub>n=51</sub> | 0.0%<br><sub>n=51</sub> | 0.451<br><sub>n=51</sub> | 0.399<br><sub>n=51</sub> |
| B5_ecca | 60 | 0 | 3.9% [0.0, 9.8] | 0.010 | 7.8%<br><sub>n=51</sub> | 5.9%<br><sub>n=51</sub> | 0.118<br><sub>n=51</sub> | 0.078<br><sub>n=51</sub> |

> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。
>
> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。

## 3. 拒答 / 校准 / 效率（按 split）

| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B1_video_mllm | test | 39 | 100.0% | 3.0% | 92.3% [66.7, 100.0] | —<br><sub>n=0</sub> | 1692.56 | 2995.51 | 0.079949 |
| B1_video_mllm | dev | 21 | 100.0% | 11.1% | 75.0% [0.0, 100.0] | —<br><sub>n=0</sub> | 1432.44 | 2784.10 | 0.029933 |
| B1_video_mllm | all | 60 | 100.0% | 5.9% | 85.7% [66.6, 100.0] | —<br><sub>n=0</sub> | 1542.34 | 2986.77 | 0.109882 |
| B4_plain_rag | test | 39 | 83.3% | 15.2% | 62.5% [28.5, 87.5] | 0.423<br><sub>n=28</sub> | 0.99 | 7.14 | 0.000000 |
| B4_plain_rag | dev | 21 | 33.3% | 11.1% | 33.3% [0.0, 80.0] | 0.376<br><sub>n=16</sub> | 0.36 | 6.67 | 0.000000 |
| B4_plain_rag | all | 60 | 66.7% | 13.7% | 54.5% [22.2, 76.2] | 0.406<br><sub>n=44</sub> | 0.99 | 6.90 | 0.000000 |
| B5_ecca | test | 39 | 100.0% | 90.9% | 28.6% [10.3, 45.8] | 0.635<br><sub>n=3</sub> | 6.16 | 9.94 | 0.000000 |
| B5_ecca | dev | 21 | 100.0% | 83.3% | 28.6% [0.0, 52.2] | 0.569<br><sub>n=3</sub> | 4.07 | 5.53 | 0.000000 |
| B5_ecca | all | 60 | 100.0% | 88.2% | 28.6% [13.3, 43.1] | 0.602<br><sub>n=6</sub> | 5.13 | 9.07 | 0.000000 |

> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。

## 4. 分任务类型结果（test（主结论））

| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | FQ（事实） | 12 | 25.0% | 0.433 | 66.7% | 0.833 | 0.833 | — | 0 |
| B1_video_mllm | TQ（时间定位） | 10 | 80.0% | 0.393 | 80.0% | 0.900 | 0.900 | — | 0 |
| B1_video_mllm | CMQ（跨模态） | 7 | 57.1% | 0.451 | 28.6% | 0.714 | 0.714 | — | 0 |
| B1_video_mllm | MQ（多跳） | 4 | 0.0% | 0.390 | 100.0% | 0.625 | 0.875 | — | 0 |
| B1_video_mllm | UQ（不可答） | 6 | — | — | — | — | — | 100.0% | 0 |
| B4_plain_rag | FQ（事实） | 12 | 0.0% | 0.143 | 41.7% | 0.417 | 0.278 | — | 0 |
| B4_plain_rag | TQ（时间定位） | 10 | 50.0% | 0.000 | 50.0% | 0.500 | 0.500 | — | 0 |
| B4_plain_rag | CMQ（跨模态） | 7 | 0.0% | 0.082 | 42.9% | 0.429 | 0.429 | — | 0 |
| B4_plain_rag | MQ（多跳） | 4 | 0.0% | 0.123 | 50.0% | 0.250 | 0.500 | — | 0 |
| B4_plain_rag | UQ（不可答） | 6 | — | — | — | — | — | 83.3% | 0 |
| B5_ecca | FQ（事实） | 12 | 0.0% | 0.013 | 8.3% | 0.083 | 0.050 | — | 0 |
| B5_ecca | TQ（时间定位） | 10 | 0.0% | 0.000 | 0.0% | 0.000 | 0.000 | — | 0 |
| B5_ecca | CMQ（跨模态） | 7 | 0.0% | 0.014 | 14.3% | 0.286 | 0.171 | — | 0 |
| B5_ecca | MQ（多跳） | 4 | 0.0% | 0.000 | 0.0% | 0.000 | 0.000 | — | 0 |
| B5_ecca | UQ（不可答） | 6 | — | — | — | — | — | 100.0% | 0 |

## 5. 分片段结果（test（主结论））

| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1_video_mllm | fudan_p10 | 6 | 0 | 16.7% | — | 0.750 | — | 2915.83 |
| B1_video_mllm | fudan_p7 | 4 | 0 | 33.3% | 100.0% | 0.667 | 1.000 | 5174.65 |
| B1_video_mllm | fudan_p8 | 6 | 0 | 25.0% | 100.0% | 0.750 | 1.000 | 2138.73 |
| B1_video_mllm | mooc_clip | 23 | 0 | 60.0% | 100.0% | 0.850 | 0.857 | 2548.36 |
| B4_plain_rag | fudan_p10 | 6 | 0 | 0.0% | — | 0.333 | — | 5.29 |
| B4_plain_rag | fudan_p7 | 4 | 0 | 0.0% | 100.0% | 0.333 | 1.000 | 4.76 |
| B4_plain_rag | fudan_p8 | 6 | 0 | 0.0% | 50.0% | 0.250 | 0.500 | 10.63 |
| B4_plain_rag | mooc_clip | 23 | 0 | 25.0% | 100.0% | 0.500 | 0.667 | 1.26 |
| B5_ecca | fudan_p10 | 6 | 0 | 0.0% | — | 0.000 | — | 9.38 |
| B5_ecca | fudan_p7 | 4 | 0 | 0.0% | 100.0% | 0.000 | 0.400 | 8.69 |
| B5_ecca | fudan_p8 | 6 | 0 | 0.0% | 100.0% | 0.500 | 0.667 | 11.48 |
| B5_ecca | mooc_clip | 23 | 0 | 0.0% | 100.0% | 0.050 | 0.240 | 7.89 |

## 6. 配对检验：B5 vs 基线（同题配对）

主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。

| split | 对比 | 配对题数 | B5 对/基线错 | B5 错/基线对 | B5 正确率 | 基线正确率 | 差值 (95% CI) | McNemar p | Holm 校正 p | 显著(α=0.05) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| test | B5 vs B1_video_mllm | 39 | 0 | 15 | 6/39 | 21/39 | -38.5pp [-53.8, -23.1] | 0.0001 | 0.0001 | 是 |
| test | B5 vs B4_plain_rag | 39 | 1 | 5 | 6/39 | 10/39 | -10.3pp [-23.1, +2.6] | 0.2188 | 0.2188 | 否 |
| dev | B5 vs B1_video_mllm | 21 | 0 | 10 | 5/21 | 15/21 | -47.6pp [-71.4, -28.6] | 0.0020 | 0.0039 | 是 |
| dev | B5 vs B4_plain_rag | 21 | 2 | 2 | 5/21 | 5/21 | +0.0pp [-19.0, +19.0] | 1.0000 | 1.0000 | 否 |

> 配对单元为“同题正确性”：可答题按任务口径判对，UQ 题以“是否拒答”作为正确性；错误记录不参与配对。McNemar 为双侧精确二项检验；差值 CI 为配对 bootstrap；Holm 校正在同一 split 的多重比较内进行。

## 7. SKIP 系统与原因

无 SKIP 系统。

## 8. B5 失败样例（自动抽取，test，最多 5 条）

| item | clip | task | gold | B5 答案（截断） | abstained | tIoU |
| --- | --- | --- | --- | --- | --- | ---: |
| ceqa-v05-0031 | mooc_clip | FQ | 下一个状态 | 证据不足：课程中未找到足够支撑，最接近的是 才下智能体采取了一个动作（0–3s） | True | 0.000 |
| ceqa-v05-0041 | mooc_clip | FQ | 小游戏 | 证据不足：课程中未找到足够支撑，最接近的是 吃豆人游戏（46–120s · 第6页） | True | 0.000 |
| ceqa-v05-0045 | mooc_clip | FQ | 后继函数（动作、损耗） | 证据不足：课程中未找到足够支撑，最接近的是 就是吃豆人这样的一个游戏（63–66s · 第6页） | True | 0.000 |
| ceqa-v05-0048 | mooc_clip | FQ | 遵循一定行为模式游荡 | 证据不足：课程中未找到足够支撑，最接近的是 在这个空间里面开始游荡（98–101s） | True | 0.000 |
| ceqa-v05-0057 | mooc_clip | FQ | 18 | 证据不足：课程中未找到足够支撑，最接近的是 刚才讲的是搜索问题（46–48s · 第4页） | True | 0.000 |

## 9. 已知限制（引用本结果时必须同时说明）

1. **判分**：规则判分（rule:v1(norm_match|char_f1>=0.6)），非语义等价判分；同义改写、多答案、数字格式差异可能被误判，AnsAcc 偏保守且偏抽取式。
2. **无 LLM 生成与 MLLM 基线**：B4/B5 用确定性抽取式模板；B1—B3 无 API Key 未运行。因此本结果只能验证“证据管线/引用/拒答”链路，不能用于宣称相对大模型的增益。
3. **成本**：无外部调用，token 与成本记为 0，仅作占位；接入 API 后需按单价与真实 token 重算。
4. **B5（ECG 默认阈值）可答误拒率 = 90.9%**：已超过 30%，说明默认 τ1/τ2 未拟合、偏保守；本轮不改默认阈值，阈值拟合应只在 dev 上做、再在 test 上评估。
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
