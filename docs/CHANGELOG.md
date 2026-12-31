# Changelog · zhixue-multimodal

> 更新：2026-08-14  
> 人读：本仓 PR / Release。  
> AI：仅本仓；upload 默认样例 `video/mp4`；无登录体系。

## Agent 上下文

```text
repo: zhixue-multimodal
release: zhixue-mile2
open_issues: #6 #7
open_pr: #13 multimedia_new
upload_default: video/mp4 (no MIME whitelist in API)
auth: none
```

## [Unreleased]

- **ECG 模式（式 18—20）**：`/ask` 新增 `answer_mode="ecg"`；`abstention.py`（sufficiency/温度缩放/双阈值拒答）+ `conflict.py`（数字/正负号/否定/术语冲突）+ 响应新增 `abstained/confidence/sufficiency/conflicts`；legacy 行为不变。pytest 63 passed。
- **混合检索（v0.7 候选）**：`eval/ceqa/retrieval.py`（词法 IDF 2-4gram + text-embedding-v3 向量，0.5/0.5 融合，top-8 + 邻居扩展，缓存 `eval/cache/emb/`）；新增 `b5_llm_hybrid`。短片段 ECR 0.333→0.833、AnsAcc 18.2%→48.5%；全量 157 题 ECR 0.416→0.824、AnsAcc 22.9%→58.0%。
- **长课程实验**：`eval/build_long.py` + `data/ceqa/long/`（5 讲 64.95 分钟、120 题）；B1 受限 23.6% / B1 全上下文 41.8% / 混合检索 25.5%（成本约 1/25）。
- **B1—B3 API 基线**：qwen3-vl-plus 文本化输入；60 题成本 ¥0.18（后续全量与长课合计约 ¥5.5）。
- **CEQA v0.5 / v0.6**：`data/ceqa/` 120 → 240 题真实课堂证据问答（7 个片段、约 27.6 分钟；FQ/TQ/CMQ/MQ/UQ；draft、verified=false），`scenes.json` 29 页含真实幻灯片 OCR，`transcripts/` 7 份转写；标注规范、自检脚本与 40 题人工复核包。
- **CEQA 评测链路**：`eval/`（metrics/stats/providers/systems/runner，支持 B1—B5、SKIP、McNemar/bootstrap、逐题 results.jsonl）；首轮 pilot 报告 `docs/ceqa/PILOT_REPORT.md`（240 题：ECR +25.2pp、PageAcc +21.4pp 显著；端到端正确率尚无优势）。
- **B1—B3 接入说明**：`docs/ceqa/MLLM_BASELINE_SETUP.md`（视觉 API Key、费用估算、env 变量）。
- **鉴权骨架（Z0）**：`/api/v1/auth/login|logout|me` · Bearer 保护 upload/ask/写接口；`DELETE /auth/me` 注销。
- **上传限制（B6）**：content_type 白名单 + `size_bytes` / `UPLOAD_MAX_BYTES`。
- 小程序：统一超时/错误、token、设置页（登录/注销/飞轮开关）、`VITE_API_BASE`。
- 微信上架合规文档更新 Blocker 状态；健全性见 `ACCEPTANCE_MINIAPP.md`。
- Open PR [#13](https://github.com/TinjiYDon/zhixue-multimodal/pull/13)（`multimedia_new`）。
- Open Issues [#6](https://github.com/TinjiYDon/zhixue-multimodal/issues/6)、[#7](https://github.com/TinjiYDon/zhixue-multimodal/issues/7)。

## 2026-07 / 08

- **Merged** [#12](https://github.com/TinjiYDon/zhixue-multimodal/pull/12)：ASR/OCR schema + fixture。
- **Merged** [#11](https://github.com/TinjiYDon/zhixue-multimodal/pull/11)：UniApp miniapp P0。
- **Merged** [#9](https://github.com/TinjiYDon/zhixue-multimodal/pull/9)：Web 课程页 timeline/PPT/QA。
- main：Course/Job PostgreSQL（MILE-1）；Web 接 timeline/ask（MILE-2 骨架）。
- Release：[zhixue-mile2](https://github.com/TinjiYDon/zhixue-multimodal/releases/tag/zhixue-mile2)。

## 相关

| 文档 | 用途 |
|------|------|
| [PROGRESS.md](PROGRESS.md) | 里程碑 |
| [ROADMAP.md](ROADMAP.md) | 下一版本 |
| [ACCEPTANCE_ZHIXUE.md](ACCEPTANCE_ZHIXUE.md) | 人工验收 |
| [ROADMAP_EXEC.md](ROADMAP_EXEC.md) | MILE 执行记录 |
