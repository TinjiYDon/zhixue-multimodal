# CEQA 评测设计说明（v0.5 首轮 pilot）

> 配套代码：`eval/`；配套结果：`eval/results/{mini,pilot,v05}/summary.md`。
> 本文只解释设计与口径；**所有数字以 `summary.md` / `results.jsonl` 为准**（由 `results.jsonl` 逐题重算，`eval/run_ceqa.py --recompute` 可复现）。

## 1. 目标与边界

- 目标：在中文课堂长视频证据问答上，比较**普通字幕 RAG**（B4）、**ECG 校准拒答版**（B5）、**中期版 CMTEI 作答**（B5_legacy）的答案正确性、证据可追溯性与拒答行为。
- 本轮**不含**：LLM 生成（B4/B5 均为确定性抽取式模板）、MLLM 基线（B1—B3 无 API Key，SKIP）、LLM 判分（规则字符判分）。
- 因此本轮结果验证的是**证据管线 + 引用 + 拒答链路**，不能用于对外宣称“相对大模型的增益”。

## 2. 数据与划分

| 数据集 | 题量 | 分布 | 说明 |
| --- | ---: | --- | --- |
| `data/ceqa/ceqa_pilot60.jsonl` | 60 | FQ18/TQ15/CMQ12/MQ6/UQ9；dev15/test45；mooc_short15/mooc_clip45 | 首轮 pilot |
| `data/ceqa/ceqa_v0_5.jsonl` | 120 | FQ36/TQ30/CMQ24/MQ12/UQ18；dev30/test90 | 全量（实际 120 题） |

- 每题字段：`id/clip/task_type/question/answer/evidence[{t_start,t_end,page}]/answerable/split/...`。
- **主结论只用 test split**；dev 只用于后续阈值/参数拟合，不用 test 调参。
- ⚠️ 当前数据 **split 与 clip 混杂**（pilot60：dev 全为 mooc_short、test 全为 mooc_clip），跨 split 结论存在 clip 域偏移，不能等同同分布泛化。

## 3. 系统

| key | 说明 | 生成器 |
| --- | --- | --- |
| B4_plain_rag | 仅字幕块 `baseline_substring_search`（top-8，引用 top-3）；无 OCR/页面证据 | 抽取式模板 |
| B5_ecca | timeline（转写 cues + `scenes.json`）→ CMTEI 索引 → `answer_mode="ecg"`（充分性 + 置信度 + 拒答 + 冲突提示） | 抽取式模板（直接引用 Top-1 证据） |
| B5_legacy_cmtei | 同 B5，但 `answer_mode="legacy"`（中期版 CMTEI 作答，无校准拒答） | 抽取式模板 |
| B1/B2/B3 | 通用模型基线（视频/字幕/OCR），需 API Key | SKIP |

公平性控制：B4 与 B5 使用**同一份 ASR 转写**、同一 top-k 量级（引用均 3 条）；B5 额外使用 CMTEI 跨模态检索与校准拒答；AEFW 在线权重更新默认关闭（`ZHIXUE_AEFW_ONLINE=0`），避免系统间提问顺序影响检索权重。

## 4. 指标口径

| 指标 | 定义 |
| --- | --- |
| AnsAcc | 可答题正确率；可答题拒答一律判错；TQ 判对 = 答案匹配 **或** 引用时间 tIoU≥0.3 |
| charF1 | 繁简/标点/空白归一后字符多重集 F1 |
| tIoU@0.3 | 预测证据与 gold 时间最大 IoU≥0.3 的比例（分母：有 gold 时间的可答题） |
| PageAcc@1 | Top-1 引用页命中任一 gold 页（分母：gold 带页号的可答题） |
| ECR | gold 证据被引用证据覆盖的比例（时间 IoU≥0.3 或页号相同） |
| CitP | 引用证据中与 gold 匹配的比例；无引用记 0 |
| UQ 拒答率 / 可答误拒率 | 不可答题中明确拒答的比例 / 可答题中被拒答的比例 |
| AbstF1 | 以“拒答”为正类的 F1 |
| ECE | 10 箱期望校准误差（可答+已作答+有置信度） |
| P50/P95 | 单问延迟（毫秒） |

判分：`rule:v1(norm_match|char_f1>=0.6)`；LLM 判分（需 API）会记录 judge 名称，本轮未启用。

## 5. 统计

- McNemar 精确二项检验（双侧，配对单元 = 同题正确性，UQ 以是否拒答判对）；
- bootstrap 95% CI（1000 次、固定 seed=42，百分位法）；
- Holm–Bonferroni 校正同一 split 内 B5 与各基线的多重比较；
- pilot60 / v05 的样本量下 p 值仅作参考（见 summary §9）。

## 6. 首轮结果（test split）

### pilot60（test n=45）

| 系统 | AnsAcc (95%CI) | ECR | tIoU@0.3 | PageAcc@1 | CitP | 可答误拒率 | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 18.4% [7.9, 31.6] | 0.434 | 47.4% | 0.0% | 0.425 | 28.9% | 0.560 | 0.82 |
| B5_ecca | 2.6% [0.0, 7.9] | 0.105 | 7.9% | 5.3% | 0.079 | 89.5% | 0.292 | 4.89 |
| B5_legacy_cmtei | 13.2% [2.6, 23.7] | 0.697 | 42.1% | 18.4% | 0.386 | 0.0% | — | 5.07 |

- McNemar（B5 vs B4）：0 对 6，p=0.0312，Holm 校正后 p=0.0625（不显著，方向为 B5 更差）；
- McNemar（B5 vs B5_legacy）：7 对 4，p=0.5488（不显著）。

### v0.5 全量（test n=90）

| 系统 | AnsAcc (95%CI) | ECR | tIoU@0.3 | PageAcc@1 | CitP | 可答误拒率 | AbstF1 | P95(ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B4_plain_rag | 21.1% [13.2, 30.3] | 0.434 | 46.1% | 0.0% | 0.436 | 30.3% | 0.490 | 0.67 |
| B5_ecca | 5.3% [1.3, 10.5] | 0.132 | 11.8% | 6.6% | 0.092 | 86.8% | 0.298 | 4.65 |
| B5_legacy_cmtei | 19.7% [10.5, 28.9] | 0.691 | 44.7% | 22.4% | 0.412 | 0.0% | — | 4.36 |

- McNemar（B5 vs B4）：2 对 12，p=0.0129，Holm 校正后 p=0.0259（显著，方向为 B5 更差）；
- McNemar（B5 vs B5_legacy）：14 对 11，p=0.6900（不显著）。

## 7. 本轮暴露的问题（按优先级）

1. **ECG 默认阈值过度拒答**：默认 τ1=0.45/τ2=0.35 下，B5 在 pilot60 test 可答误拒率 **89.5%**（v05 test 86.8%），B5 的 AnsAcc/ECR/tIoU 因此被压到接近 0。根因是 CMTEI 融合分与充分性分（pilot60 的 suff 中位数约 0.175）尺度远低于默认阈值，阈值未拟合。处理：**不改默认阈值**，用 `eval/ceqa/calibrate.py` 在 dev 上网格拟合并到 test 复核。
2. **dev 拟合仍受限**：pilot60 dev（15 题）上拟合得到 τ1=0.05、τ2=0.25，dev 可答误拒率降至约 46%，但迁移到 test 后 B5 可答误拒率仍为 86.8%（见 `eval/results/pilot_taudfit/summary.md`）；说明仅靠阈值迁移不足以解决，需更大的 dev、分数归一化或让生成器基于证据文本作答（而非直接引用 Top-1 节点）。
3. **B5_legacy“引用对、答案抽错”**：ECR 0.691（v05 test）显著高于 B4 的 0.434，但 AnsAcc 19.7% 低于 B4 的 21.1%。原因是 CMTEI Top-1 常为 fused 节点（ASR+OCR 拼接），抽取式模板把页标题当作答案开头（例：ceqa-v05-0033，tIoU=1.0 但答案错）。
4. **B4 在 FQ 上为 0%、在 TQ 上 72.7%（v05 test）**：B4 只做字幕子串检索，返回块常不含答案；TQ 的高分主要来自引用时间 tIoU 判对口径，不代表答案文本正确。
5. **PageAcc@1 天然不公平**：B4 不产出页号（恒 0），B5_legacy 有 CMTEI 页面节点（v05 22.4%），B5 ECG 因拒答更低；比较跨模态定位时应分系统说明。
6. **无真 MLLM 基线**：B1—B3 SKIP，B4/B5 也是无 LLM 的抽取式模板；本轮不能回答“相对 GPT-4o/Qwen-VL 的增益”。
7. **split/clip 混杂**：见 §2；dev→test 的阈值迁移会受到 clip 域偏移影响。

## 8. 下一步

1. 用 `eval/ceqa/calibrate.py` 在 dev 上拟合 τ（或规模更大的 dev），再用 `--b5-calibration` 在 test 上复跑，报告“阈值在 dev 拟合、test 评估”的 B5。
2. 配置 `ZHIXUE_EVAL_BASE_URL/API_KEY/MODEL`，跑通 B1—B3（需先补真实视频帧输入）并做 LLM judge + 人工 κ 复核。
3. 修 B5 答案抽取：优先选 ASR 文本作答案主证据（而非 fused/OCR 标题），或让生成器基于证据作答；这属于 backend/生成策略改动，需 Issue 批准。
4. 扩充数据到多课程、多学科，解除 split/clip 混杂；补不可答（课程外）题。
5. 在 `results.jsonl` 上补 AUROC/HalRate 等指标（本轮未实现，summary 未报告）。

## 9. 复现

```powershell
$PY = ".\backend\.venv\Scripts\python.exe"
& $PY eval/run_ceqa.py --dataset data/ceqa/ceqa_pilot60.jsonl `
  --systems b1,b2,b3,b4,b5,b5_legacy --out eval/results/pilot --seed 42
& $PY eval/run_ceqa.py --recompute --out eval/results/pilot
& $PY eval/ceqa/calibrate.py --dataset data/ceqa/ceqa_pilot60.jsonl --out eval/results/calib/b5_tau.json
```

结果文件：`eval/results/pilot/{results.jsonl,summary.md,run_meta.json}`；summary 内含系统×指标（test/dev/all）、分任务、分片段、McNemar/bootstrap/Holm、SKIP 原因、失败样例与完整限制清单。
