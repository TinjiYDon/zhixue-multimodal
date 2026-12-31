# CEQA 评测 summary（自动生成，勿手改）

> ⚠️ 本文件是 **B1V/B3V 真视觉冒烟**（前 5 题，均为 dev/mooc_short）；通用模板 §9 的限制条款以 §11 的说明为准。

> 生成时间：2026-10-31T18:20:38+08:00  
> 数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\ceqa_pilot60_v06.jsonl`  
> 数据 SHA256：`83948fd9d2c1ebb3…`（完整值见 run_meta.json）  
> 题量：5 ｜ seed=42 ｜ bootstrap=1000 次 ｜ judge=`rule:v1(norm_match|char_f1>=0.6)`

**说明：本文件全部数字由 `results.jsonl` 逐题重算，可用 `--recompute` 复现（见文末）。**

## 0. 本轮结果口径（必读）

- **含 MLLM 视觉基线**：`b1v`/`b3v` 使用 `qwen3-vl-plus` 真视觉输入（每题 7 帧，宽 640 JPEG，image_url data URI）。
- **含 LLM 生成**：答案由多模态模型生成；B4/B5 的离线抽取式模板不在本冒烟中。
- **判分**：规则判分 `rule:v1(norm_match|char_f1>=0.6)`，未启用 LLM judge；同义改写/数字格式差异可能误判。
- **成本为真实 API usage**：按 `ZHIXUE_EVAL_PRICE_PER_1K_CNY` 单价累计，见 §11；不是占位 0。
- **冒烟范围**：前 5 题（dev/mooc_short），仅用于验证 API/图片消费/成本量级；正式 39 题为 test（mooc_clip + fudan_*），待 Lead 注册后全量运行。
- AnsAcc 按“可答题”统计（UQ 不计入）；可答题拒答判错；TQ 判对 = 答案匹配 **或** 引用时间 tIoU@0.3。

## 1. 数据与运行配置

| 维度 | 分布 |
| --- | --- |
| task_type | FQ=4, TQ=1 |
| split | dev=5 |
| clip | mooc_short=5 |
| answerable | true=5 |

| clip | 转写来源 | segments | 场景页来源 | scenes |
| --- | --- | ---: | --- | ---: |
| mooc_short | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\transcripts\mooc_short.json` | 15 | `C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\scenes.json` | 3 |

| clip | dev | test |
| --- | ---: | ---: |
| mooc_short | 5 | 0 |

> ⚠️ **split 与 clip 混杂**：上面的划分显示 dev/test 分别落在不同 clip 上（参见 §9 限制 12），跨 split 结论需谨慎。

- 运行环境：Python 3.12.10 / win32
- 仓库 commit：`3bd884e1d50f`（dirty=49）
- AEFW 在线更新：关闭（评测默认，保证多系统对比可复现）
- 运行系统：b1v, b3v

## 2. 系统 × 指标总表

### 2.2 dev（拟合/参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B1_vision_mllm | 5 | 0 | 60.0% [20.0, 100.0] | 0.301 | 100.0%<br><sub>n=5</sub> | 0.0%<br><sub>n=5</sub> | 1.000<br><sub>n=5</sub> | 1.000<br><sub>n=5</sub> |
| B3_vision_only | 5 | 0 | 20.0% [0.0, 60.0] | 0.158 | 20.0%<br><sub>n=5</sub> | 0.0%<br><sub>n=5</sub> | 0.200<br><sub>n=5</sub> | 0.200<br><sub>n=5</sub> |

### 2.3 all（合并，仅参考）

| 系统 | n | 错误 | AnsAcc (95% CI) | charF1 | tIoU@0.3 | PageAcc@1 | ECR | CitP |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B1_vision_mllm | 5 | 0 | 60.0% [20.0, 100.0] | 0.301 | 100.0%<br><sub>n=5</sub> | 0.0%<br><sub>n=5</sub> | 1.000<br><sub>n=5</sub> | 1.000<br><sub>n=5</sub> |
| B3_vision_only | 5 | 0 | 20.0% [0.0, 60.0] | 0.158 | 20.0%<br><sub>n=5</sub> | 0.0%<br><sub>n=5</sub> | 0.200<br><sub>n=5</sub> | 0.200<br><sub>n=5</sub> |

> tIoU@0.3/PageAcc@1 分母为“有 gold 时间证据 / gold 页号”的可答题；ECR/CitP 分母为有 gold 证据的可答题。
>
> **解读注意**：B4 只检索字幕、不产出页号，其 PageAcc@1=0 属设计使然（不代表跨模态定位能力为 0）；B5_legacy 引用 CMTEI 证据节点（可能为 OCR/页面节点），因此有页号。B5（ECG）拒答时按“未作答”处理，引用指标记 0。

## 3. 拒答 / 校准 / 效率（按 split）

| 系统 | split | n | UQ 拒答率 | 可答误拒率 | AbstF1 (95% CI) | ECE | P50(ms) | P95(ms) | 成本(元) |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B1_vision_mllm | dev | 5 | — | 0.0% | — | —<br><sub>n=0</sub> | 10011.15 | 13031.97 | 0.010306 |
| B1_vision_mllm | all | 5 | — | 0.0% | — | —<br><sub>n=0</sub> | 10011.15 | 13031.97 | 0.010306 |
| B3_vision_only | dev | 5 | — | 60.0% | — | —<br><sub>n=0</sub> | 4977.35 | 10829.80 | 0.008749 |
| B3_vision_only | all | 5 | — | 60.0% | — | —<br><sub>n=0</sub> | 4977.35 | 10829.80 | 0.008749 |

> ECE 只在“可答题 + 已作答 + 置信度非空”的题上计算；无 API 调用时成本为 0。

## 4. 分任务类型结果（dev（拟合/参考））

| 系统 | 任务类型 | n | AnsAcc | charF1 | tIoU@0.3 | ECR | CitP | UQ 拒答率 | 错误 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1_vision_mllm | FQ（事实） | 4 | 50.0% | 0.334 | 100.0% | 1.000 | 1.000 | — | 0 |
| B1_vision_mllm | TQ（时间定位） | 1 | 100.0% | 0.167 | 100.0% | 1.000 | 1.000 | — | 0 |
| B3_vision_only | FQ（事实） | 4 | 25.0% | 0.197 | 25.0% | 0.250 | 0.250 | — | 0 |
| B3_vision_only | TQ（时间定位） | 1 | 0.0% | 0.000 | 0.0% | 0.000 | 0.000 | — | 0 |

## 5. 分片段结果（dev（拟合/参考））

| 系统 | clip | n | 错误 | AnsAcc | UQ 拒答率 | ECR | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1_vision_mllm | mooc_short | 5 | 0 | 60.0% | — | 1.000 | — | 13031.97 |
| B3_vision_only | mooc_short | 5 | 0 | 20.0% | — | 0.200 | — | 10829.80 |

## 6. 配对检验：B5 vs 基线（同题配对）

主检验在 test split；dev 单列仅供观察（样本量小，不作结论）。

无可用配对基线（B5 或基线未运行/全部 SKIP），本节无统计检验结果。

## 7. SKIP 系统与原因

无 SKIP 系统。

## 8. B5 失败样例（自动抽取，dev，最多 5 条）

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
10. **数据为草案**：本轮 verified=false 的题数为 5（按 item 去重）；标注一致性/κ 尚未复核，结论需在正式版数据上复跑。
11. **统计口径**：McNemar 为精确二项（无 scipy）；bootstrap 1000 次、固定 seed；Holm–Bonferroni 校正多重比较；配对样本量小（pilot60 test≈45 题、v0.5 test≈90 题）时 p 值仅作参考。
12. **split 与 clip 混杂**：本数据集的 dev 题全部来自 mooc_short、test 题全部来自 mooc_clip（见 §1 交叉表）。因此 dev 上拟合的阈值/参数迁移到 test 时存在 clip 域偏移，跨 split 比较不能等同于同分布泛化。
13. **抽取式模板的系统性偏差**：B4/B5 的答案直接取自 Top-1 证据文本；B5_legacy 的 CMTEI Top-1 常为 fused 节点（ASR+OCR 拼接），易把页标题当作答案开头，导致“引用命中但答案抽错”（见 §8 的 ceqa-v05-0033）。这是离线模板的局限，不能直接外推为 LLM 生成器的表现。

## 10. 可追溯性与复现

- 逐题结果：`results.jsonl`（每题含 gold、预测、证据、abstained、confidence、latency、全部单题指标）。
- 运行配置与 SKIP 原因：`run_meta.json`。
- 复现：`python eval/run_ceqa.py --dataset <dataset> --systems b1,b2,b3,b4,b5,b5_legacy --out <out_dir> --seed 42`；
- 仅从已有 results.jsonl 重算 summary：`python eval/run_ceqa.py --recompute --out <out_dir>`。

_本 summary 由 eval/ceqa/report.py 自动生成。_

## 11. 视觉冒烟与 39 题成本估算（B1V/B3V）

- 冒烟数据：`C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\data\ceqa\ceqa_pilot60_v06.jsonl` 前 5 题；模型 `qwen3-vl-plus`；7 帧/题（宽 640，JPEG q=3）。
- 单价：¥0.001/1k tokens（`ZHIXUE_EVAL_PRICE_PER_1K_CNY`）；成本 =（prompt+completion）tokens × 单价。

| 系统 | calls | errors | 平均 prompt tok | 平均 completion tok | 平均 tokens/题 | 平均成本/题(元) | P50(ms) | P95(ms) | max(ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1_vision_mllm | 5 | 0 | 2039 | 22 | 2061 | 0.00206 | 10011.15 | 13031.97 | 13596.81 |
| B3_vision_only | 5 | 0 | 1734 | 16 | 1750 | 0.00175 | 4977.35 | 10829.80 | 12162.88 |

### 39 题（test split）预计

| 系统 | 题数 | 预计成本(元) | 预计 P95(ms) | 说明 |
| --- | ---: | ---: | ---: | --- |
| B1_vision_mllm | 39 | 0.0804 | 13031.97 | P95 取冒烟样本最大值（样本少，仅量级参考） |
| B3_vision_only | 39 | 0.0682 | 10829.80 | P95 取冒烟样本最大值（样本少，仅量级参考） |
| **合计（两系统）** | 78 | **0.1486** | — | 按冒烟均值线性外推 |

### 单题记录（冒烟实际调用）

| 系统 | item | task | prompt tok | completion tok | cost(元) | latency(ms) | abstained |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| B1_vision_mllm | ceqa-v05-0001 | FQ | 2038 | 29 | 0.002067 | 10011.1 | False |
| B1_vision_mllm | ceqa-v05-0004 | FQ | 2037 | 21 | 0.002058 | 6887.6 | False |
| B1_vision_mllm | ceqa-v05-0008 | FQ | 2036 | 32 | 0.002068 | 10772.6 | False |
| B1_vision_mllm | ceqa-v05-0009 | FQ | 2037 | 19 | 0.002056 | 13596.8 | False |
| B1_vision_mllm | ceqa-v05-0012 | TQ | 2046 | 11 | 0.002057 | 9690.1 | False |
| B3_vision_only | ceqa-v05-0001 | FQ | 1733 | 31 | 0.001764 | 12162.9 | False |
| B3_vision_only | ceqa-v05-0004 | FQ | 1732 | 4 | 0.001736 | 4977.3 | True |
| B3_vision_only | ceqa-v05-0008 | FQ | 1731 | 23 | 0.001754 | 5497.5 | True |
| B3_vision_only | ceqa-v05-0009 | FQ | 1732 | 19 | 0.001751 | 4483.6 | False |
| B3_vision_only | ceqa-v05-0012 | TQ | 1741 | 3 | 0.001744 | 4908.7 | True |

> 说明：冒烟样本来自 mooc_short（dev），39 题为 test（mooc_clip + fudan_*），转写长度与画面复杂度不同，成本/P95 仅为量级估算；正式值以 Lead 注册后全量运行结果为准。

