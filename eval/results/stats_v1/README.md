# stats_v1 产物索引

split=`test`，seed=42，bootstrap B=2000（稳定性表 B=1000）。
由 `eval/run_stats.py` 生成，所有数字可从 `eval/results/*/results.jsonl` 复算。

| 文件 | 内容 |
| --- | --- |
| `table_main.md` | 各系统 × 各指标点估计、n、95%CI（百分位 + BCa）、分层、判对来源分解 |
| `table_paired.md` | 系统两两配对 Δ、双 95%CI、McNemar / 置换检验 p、Holm、判定 |
| `table_power.md` | **MDE（当前 n 能检测多大的效应）与所需样本量** |
| `table_calibration.md` | ECE / Brier / AUROC / AURC / 风险-覆盖（含"未校准分数"声明） |
| `table_page_scope.md` | 长课页号口径缺陷、敏感性阶梯、A/B 变体配对检验 |
| `table_judge.md` | 规则判分 vs 严格判分的 κ 与对 AnsAcc 的影响 |
| `table_stability.md` | 多 seed 下 CI 的波动 |
| `judge_disagreement.json` | 逐题分歧清单（全量） |
| `stability.json` | 多 seed 原始数据 |
| `stats_raw.json` | 本文所有数字的机器可读版本 |

协议与证据强度分级见 `docs/ceqa/STATS_PROTOCOL.md`。

## 口径警告（引用前必读）

1. 长课 PageAcc@1 在 `final_long`（旧 union scenes）上是缺陷口径，见 `table_page_scope.md`。
2. 所有系统的置信度都是**未校准分数**，ECE/Brier 不可解读为概率误差。
3. n 不可混读：v0.6 可答 131 题，长课可答 55 题。

