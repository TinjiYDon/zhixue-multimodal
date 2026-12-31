# Progress · zhixue-multimodal

> 更新：2026-10-29  
> 人读：MILE 完成度与开放 Issue。  
> AI：以 [ROADMAP_EXEC.md](ROADMAP_EXEC.md) 与本文件为准；BACKLOG 勾选已对齐。

## Agent 上下文

```text
repo: zhixue-multimodal
product: classroom multimodal realtime Agent (timeline + ask)
stack: FastAPI + Vue3 + UniApp + PG/Redis/MinIO
mile1: done (Course/Job PG)
mile2: skeleton done (Web real API)
ecg: done (calibrated abstention + conflict hint, /ask answer_mode=ecg)
ceqa: v0.6 done (240 items, 7 clips ~27.6min, draft, verified=false)
pilot: done (240 items; B4 vs B5_legacy vs B5; no MLLM baseline yet)
mile4: pending
acceptance: conditional_pass 2026-08-14
```

## 里程碑

| 里程碑 | 状态 | 证据 |
|--------|------|------|
| P0 多媒体 fixture | 完成 | PR #12 |
| MILE-1 Course/Job PG | 完成 | main · ROADMAP_EXEC |
| MILE-2 Web 真 API 骨架 | 完成（骨架） | main；Issue #7 未关 |
| MILE-3 miniapp 骨架 | 完成 | PR #11 |
| ECG 校准拒答 + 冲突提示 | 完成 | `backend/app/services/abstention.py` · `conflict.py`；pytest 63 passed |
| CEQA v0.5 数据 | 完成（120 题，draft） | `data/ceqa/` · `annotation_guide.md` |
| CEQA v0.6 数据 | 完成（240 题，7 片段约 27.6 分钟，draft） | `data/ceqa/ceqa_v0_6.jsonl` · 29 场景页 |
| 混合检索 + API 基线 | 完成 | `eval/ceqa/retrieval.py` · `eval/results/pilot60_hybrid/` · `v06_test_hybrid/` |
| 长课程实验 | 完成（64.95 分钟） | `data/ceqa/long/` · `eval/results/long_course_*/` |
| CEQA 评测链路 + 首轮 pilot | 完成 | `eval/` · [ceqa/PILOT_REPORT.md](ceqa/PILOT_REPORT.md) |
| 正式 pgvector RAG | 未做 | Issue #6 |
| MILE-4 答辩彩排 | 未做 | BACKLOG |
| 人工验收 Step 3 | 有条件通过 | [ACCEPTANCE_ZHIXUE.md](ACCEPTANCE_ZHIXUE.md) |

## 首轮 pilot 结论（详见 ceqa/PILOT_REPORT.md）

- **混合检索有效**：短片段 ECR 0.333→0.833、AnsAcc 18.2%→48.5%；全量 157 题 ECR 0.416→0.824、AnsAcc 22.9%→58.0%，基本追平全上下文 B1（61.8%）。
- **短片段**：结构化检索+LLM 与全上下文大模型持平（48.5% vs 48.5%），成本约 1/3。
- **长课程（64.95 min）**：B1 受限 23.6%、B1 全上下文 41.8%、混合检索 25.5%；全上下文仍最强，检索价值在成本（≈1/25）与引用/拒答。
- 下一步：交叉重排 + 页证据扩到全片 + 真视觉帧 + 2 小时以上课程；不得宣称“已超过通用多模态大模型”。

## Issue / PR

- Open Issues：**#6**（alignment + RAG + ask）、**#7**（Web timeline + Q&A）。
- Open PR：**#13** `multimedia_new`。
- 上传格式：API **无白名单**；联调默认 **`mp4` / `video/mp4`**；下游依赖本机 ffmpeg。

## 下一冲刺

见 [ROADMAP.md](ROADMAP.md)。
