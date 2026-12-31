# 短片段对照组（原 5 分钟 clip，同一批 120 题）结果说明

> 目的：作为“长课拼接掉分”的对照基线——**同一批 120 题、同一模型（qwen3-vl-plus）、同 prompt 结构**，
> 只是把每题放回它原来的 5 分钟片段（`data/ceqa/ceqa_v0_6.jsonl` + `data/ceqa/transcripts/fudan_p*.json` + `data/ceqa/scenes.json`）。
> `summary.md` 模板 §0 的“不含 LLM 生成 / 成本为占位”是仓库模板固定文案，不适用于本轮。

## 运行

```
python eval/run_ceqa.py --dataset data/ceqa/ceqa_v0_6.jsonl \
  --clips fudan_p1,fudan_p6,fudan_p7,fudan_p8,fudan_p10 \
  --systems b1 --max-context-chars 6000 \
  --scenes data/ceqa/scenes.json --transcripts-dirs data/ceqa/transcripts \
  --out eval/results/long_course_short_control --judge rule --seed 42
```

- 每题上下文：~3—5k tokens（5 分钟片段全部可容纳）
- 总 tokens：331,598；总成本：**≈¥0.33**

## 对照结果（test split, 67 题）

| 设置 | AnsAcc | ECR | tIoU@0.3 |
|---|---:|---:|---:|
| 短片段（本目录） | 56.4% | 0.745 | 56.4% |
| 长课全上下文 60000 | 41.8% | 0.664 | 38.2% |
| 长课截断 6000 | 23.6% | 0.391 | 0.0% |

完整对照见 `eval/results/long_course_front_back.md`。
