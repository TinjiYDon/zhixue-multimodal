# 长课程 B1-full（max-context-chars=60000）结果说明

> `summary.md` 模板 §0 中“不含 LLM 生成 / 成本为占位”是仓库模板固定文案，**不适用于本轮**：
> 本轮 b1 = qwen3-vl-plus，真实调用 API；实际 token/成本见 summary.md §3 与下表。

## 本轮运行

- 系统：仅 `b1`（qwen3-vl-plus）
- prompt：5 讲完整转写（约 1.75 万字符）+ 23 页画面页（titles/OCR/摘要）全部入 prompt；实测 **~24,053 prompt tokens/题**（120 题合计 2,891,481 tokens）
- 设置：`--max-context-chars 60000 --judge rule --seed 42`
- 数据：`data/ceqa/long/ceqa_long.jsonl`（120 题，64.95min）

## 实际成本

- 总 tokens：2,891,481（≈24.1k/题）
- 总成本：**≈¥2.89**（按 `ZHIXUE_EVAL_PRICE_PER_1K_CNY=0.001`，即 ¥1/1M tokens）

## 交叉分析

与 B1-lim（6000 字符）、B1-short（原 5 分钟片段，同一批 120 题）的配对对照见：
`eval/results/long_course_front_back.md`
