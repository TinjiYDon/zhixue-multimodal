# CEQA 评测要花多少钱（省钱指南）

## 实测：一轮 60 题 × 6 系统只花了 ¥0.18

> 2026-10-29 实测：B1/B2/B3/B5_LLM 共 181,073 tokens，按 qwen3-vl-plus ¥1/百万 tokens 计 **¥0.18**。
> 240 题 × 3 系统约 ¥1.5—3，完全不需要担心烧钱。

## 先澄清：题多 ≠ 烧钱

- **240 题是本地文件**，出题、存题、规则判分都不花钱；只有“把题发给云端多模态大模型”才按 token 计费。
- 数据集做大是为了**答辩/结题的可信度**（更多片段、更多题型、可复现）；**不需要每道题都跑 API**。
- 实验设计本来就是“pilot 60 → test 157 → 全量 240”分阶段，**当前阶段只跑 60 题完全够**。

## 三档预算

| 档位 | 题量 × 系统 | 大致调用 | 估计费用 | 适用 |
| --- | --- | ---: | ---: | --- |
| **零成本** | 60 × 3（B1/B4/B5） | 180 次 | **¥0** | 用智谱 `glm-4v-flash`（免费）/ 各家新用户免费额度 |
| **最小** | 60 × 3 | 180 次 | **¥10—30** | 中期报告/答辩前拿到第一版 MLLM 对比 |
| **标准** | 157（test）× 3 | 471 次 | **¥30—80** | 论文/结题 |
| 全量 | 240 × 5（B1—B5） | 1200 次 | ¥100—250 | 只在需要完整消融时跑 |

> 估算口径：每题约 2k—4k input tokens（6—8 帧 + 字幕/OCR 摘要）+ 200 output；实际以 `run_meta` 的 token 统计为准。

## 现在建议怎么跑（最省）

只跑 **`ceqa_pilot60_v06.jsonl`（60 题，dev21/test39）**，系统只选 **B1 + B4 + B5**：

```powershell
cd "C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal"
$env:PYTHONPATH="$PWD\backend"
# 智谱免费视觉模型（示例）
$env:ZHIXUE_EVAL_BASE_URL="https://open.bigmodel.cn/api/paas/v4"
$env:ZHIXUE_EVAL_API_KEY="<key>"
$env:ZHIXUE_EVAL_MODEL="glm-4v-flash"
$env:ZHIXUE_EVAL_PRICE_PER_1K_CNY="0"
& .\backend\.venv\Scripts\python.exe eval\run_ceqa.py `
  --dataset data\ceqa\ceqa_pilot60_v06.jsonl --systems b1,b4,b5 `
  --judge rule --out eval\results\pilot60_api --seed 42
```

## 进一步省 token 的开关

| 做法 | 省多少 | 怎么做 |
| --- | ---: | --- |
| 只用 60 题 | 省 75% | 用 `ceqa_pilot60_v06.jsonl` |
| 只跑 test 39 题 | 再省 35% | `--split test` |
| 只留 1 个 MLLM（B1） | 省 1/3 | `--systems b1,b4,b5`（B2/B3 后补） |
| 6 帧/题 + 480p | 省 40%—60% | 改 `systems.py` 的 `frame_budget`（默认已偏小） |
| 字幕截断 1500 字 | 省 20% | `--max-context-chars 1500` |
| 判分先用规则 | 省判分费 | `--judge rule`；只对 20% 抽检用 LLM |
| 复用结果 | 不重复花钱 | 同一 `--out` 可 `--recompute` 重算，不重新调用 |

## 免费额度怎么拿

- **智谱 GLM-4V-Flash**：免费模型，注册即可（适合零成本先跑通）；
- **阿里云百炼**：新用户有免费 token 额度，`qwen-vl-plus` 单价低；
- **火山方舟**：新用户赠送额度；
- 学校/导师如有企业账号，优先用。

## 如果暂时不花钱

完全可以先不跑 MLLM：
- 已有结果（规则判分 + 本地抽取式）足以证明**证据检索链路**；
- MLLM 对比放到答辩前 1—2 周，用 60 题 + 免费额度跑一版即可；
- 报告里如实写“MLLM 基线待跑”，比硬凑数字更稳。

## 相关

- [MLLM_BASELINE_SETUP.md](MLLM_BASELINE_SETUP.md)：Key 配置与模型选择
- [PILOT_REPORT.md](PILOT_REPORT.md)：当前无 API 的结果与限制

