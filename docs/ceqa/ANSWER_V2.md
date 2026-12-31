# ANSWER_V2 —— 抽取式短答案 + 公平判分口径

> 解决的问题：**答案正确率低，究竟是检索烂，还是根本没在答题？**
> 结论：`b5_prf` 的 ECR=99.2%，证据几乎总在对的地方；低分来自
> ①答案生成只是"证据截断拼接"，②判分器对"长答案倾倒"有系统性偏袒。

## 1. 两个缺陷（都可复算）

### 1.1 答案从来没有被抽取过

`eval/ceqa/systems.py` 的 `B5PRF.run()` 原文：

```python
text = "；".join(str(e.get("text") or "")[:80] for e in evidence[:2]).strip()
```

取 top-2 证据各截 80 字拼接。实测（v0.6 / 长课）：预测答案长度中位数 **160–161 字符**，
而 gold 答案中位长度 **7–19 字符**。

### 1.2 判分器对长答案无约束

`eval/ceqa/metrics.py`：

```python
def normalized_match(pred, gold):
    return gold_normalized in pred_normalized      # 只要包含就算对
```

长度不受约束 ⇒ 160 字的倾销只要恰好含 3 字的 gold 就算答对。
实测：旧口径下 `b5_prf` 的答案匹配率 8.9%（v0.6），加长度约束后 **0.0%**。

统计侧用另一条独立路径（`eval/results/stats_v1/table_judge.md` 的"长度比曲线"）得到同一结论：
把长度比门槛从 0 提到 0.05，`b5_prf` 的判对数从 14 塌到 7；提到 0.3 则归零。
全系统合计：rule 判对 62 条 / strict 判对 14 条，**分歧 48 条全部是 rule 假阳性**。

## 2. `answer_v2.py`：抽取器

```
evidence(top-N) → 切候选片段 → 打分 → 取 top-1
```

- **切分**：先按结构标记（`第N页｜标题：｜摘要：｜要点：｜OCR：`）切，再按标点切；
- **打分**：
  `score = 1.0×问题 bigram 覆盖(语料 IDF 加权) + 0.35×证据位置先验 + 0.45×长度先验 − 1.2×噪声惩罚`
  - 长度先验用高斯核贴近 gold 答案长度分布（目标 10 字、σ=9），避免"太长"和"太短"；
  - 噪声惩罚：纯数字符号串、过短片段、页眉类（"课程/片段/小结/谢谢"）、疑问句；
- **题型分流**：TQ 直接输出 `约 a—b 秒`；UQ 不特殊处理（拒答归 abstention 路径）；
- **无标签泄漏**：IDF 语料只由本 clip 的转写 + 场景文本构成，不使用任何 gold。

已接入 `systems.py`：

| 系统 key | 说明 |
|---|---|
| `b5_prf` | 历史行为，答案仍是截断拼接（**保持不变，保证历史可比**） |
| `b5_prf_ans` | 检索同 `b5_prf`，答案换成 `answer_v2` 抽取 |
| `b5_prf_ans_learned` | 同上 + full learned page selection |

实现方式：`B5PRF` 新增 `_make_answer()` 钩子，基类保持旧行为，子类覆写。

## 3. `judge_fair.py`：公平判分口径

```
answer_match_capped = charF1 ≥ 0.6
                      或 (gold in pred 且 len(pred) ≤ max(2×len(gold), len(gold)+8))
```

- `ratio=2.0, slack=8`：允许"带量词/前后缀"的合理表述（如 gold="损耗"，pred="是损耗"），
  但不允许靠堆长度换命中。
- `task_correct_capped` 额外提供 `tq_allow_tiou` 开关：关掉后 TQ 不再用"证据时间命中"兜底，
  用于检验"时间题的正确率是否其实是检索指标"。
- **不改动 `metrics.py`**：旧口径原样保留，两套口径并列报告。

## 4. 结果（配对，dev 选参、test 只报一次）

**v0.6 test（n=157）**

| 判分口径 | b5_prf | b5_prf_ans | Δ | 95%CI | 变对/变错 | p |
|---|---:|---:|---:|---|---:|---:|
| 旧 · 仅答案匹配 | 8.9% | 19.1% | +10.2pp | [+2.5, +17.9] | 27/11 | 0.014 |
| **公平 · 仅答案匹配** | **0.0%** | **19.1%** | **+19.1pp** | **[+13.4, +25.5]** | **30/0** | **1.9e-09** |
| 旧 · task_correct | 28.7% | 23.6% | −5.1pp | [−10.2, −0.6] | 3/11 | 0.057 |
| **公平 · task_correct** | 19.7% | **23.6%** | **+3.8pp** | **[+1.3, +7.0]** | 6/0 | **0.031** |

charF1 0.070 → **0.256**（3.7×）；答案长度中位 160 → **9** 字符。

**长课 test（n=67）**：公平口径答案匹配 0.0% → **10.4%**（+10.4pp，[+4.5, +17.9]，p=0.016）；
公平口径 task_correct 11.9% → 17.9%（+6.0pp，p=0.125，n 太小不显著）；charF1 0.058 → 0.182（同题配对，n=67）。

### 4.1 阈值敏感性（结论不靠单一门槛）

| ratio | b5_prf (v0.6) | b5_prf_ans | Δ |
|---:|---:|---:|---:|
| 1.5 / 2.0 / 3.0 | 0.000 | 0.191 | +19.1pp |
| 5.0 | 0.006 | 0.191 | +18.5pp |
| 10.0 | 0.025 | 0.191 | +16.6pp |
| 999（≈旧口径） | 0.089 | 0.191 | +10.2pp |

基线分数随门槛放宽一路上涨，抽取器几乎不动 —— 涨的部分全是长度倾倒。

## 5. 未解决 / 天花板

- **FQ 仅 6.4%、MQ 仍 0%**（公平口径，v0.6 test）。
- 硬天花板：gold 答案原样出现在 gold 时间窗转写中的比例只有 **9.6%（v0.6）/ 8.3%（长课）**；
  出现在场景 OCR 中 19.6% / 21.7%。**gold 多为人工改写，纯抽取式天花板约 20%**。
- 要突破必须换生成式（需 API，当前无预算）或重标答案（见 `DATA_V0_7.md` §4 的 27% unsupported）。

## 6. 复算

```powershell
$env:PYTHONPATH="backend;."

# 端到端（会重跑检索）
backend\.venv\Scripts\python.exe eval\run_ceqa.py --dataset data\ceqa\ceqa_v0_6.jsonl `
  --systems b5_prf,b5_prf_ans --out eval\results\ans_e2e_v06 --judge rule --seed 42

# 双口径对照 + 显著性
backend\.venv\Scripts\python.exe eval\run_judge_audit.py `
  --results eval\results\ans_e2e_v06\results.jsonl --base b5_prf --new b5_prf_ans `
  --out eval\results\judge_audit_v06

# 离线重算（含 dev 选参网格）
backend\.venv\Scripts\python.exe eval\run_answer_dev.py --tune
```

产物：`eval/results/ans_e2e_v06/`、`ans_e2e_long/`、`judge_audit_v06/`、`judge_audit_long/`、
`answer_v2/`、`answer_v2_long/`。
