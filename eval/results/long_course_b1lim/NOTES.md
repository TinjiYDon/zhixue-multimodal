# 长课程 B1-lim（max-context-chars=6000）结果说明

> 本目录 `summary.md` 由 `eval/run_ceqa.py --recompute` 自动生成。模板 §0 中
> “不含 LLM 生成 / 成本为占位”两句是仓库模板的**固定文案，不适用于本轮**：
> 本轮 b1（qwen3-vl-plus）与 b5_llm/b5_llm_hybrid 都真实调用了 API，实际 token/成本见 summary.md §3 表格与下表。

## 本轮运行

| 系统 | 说明 |
|---|---|
| b1 | qwen3-vl-plus，prompt = 转写 + 画面页，各截断到 6000 字符（长课程只塞得进前 ~6000 字符转写，约前 22 分钟） |
| b4 | 字幕子串检索（离线抽取式） |
| b5_legacy | 后端 CMTEI 图检索（离线抽取式，无校准拒答） |
| b5_llm | CMTEI Top-12 + qwen3-vl-plus 作答（同 B1 生成模型） |
| b5_llm_hybrid | 混合检索（词法+向量，top-8+邻居扩展）+ qwen3-vl-plus 作答 |

- 数据集：`data/ceqa/long/ceqa_long.jsonl`（120 题，clip=long_course，总时长 3897.09s ≈ 64.95min）
- 场景页：`data/ceqa/long/scenes_long.json`（23 页，page 7—29）
- 转写：`data/ceqa/long/transcripts/long_course.json`（607 段）
- 运行设置：`--max-context-chars 6000 --judge rule --seed 42`
- b5_llm / b5_llm_hybrid 由 `eval/results/long_course_hybrid/` 以**同数据集、同设置、同 seed** 追加运行后合并进本目录（见 `run_meta.json` 的 `appended_from`）。

## 实际成本（本轮 5 系统合计）

| 系统 | tokens | cost (¥) |
|---|---:|---:|
| b1 | 872,824 | 0.8728 |
| b5_llm | 94,115 | 0.0941 |
| b5_llm_hybrid | 116,172 | 0.1162 |
| b4 / b5_legacy | 0（离线） | 0 |
| **合计** | **1,083,111** | **≈1.083** |

## 交叉分析

完整对照（前 25 分钟 vs 后 40 分钟、按讲、B1 短/截断/全上下文配对检验）见：
`eval/results/long_course_front_back.md`
