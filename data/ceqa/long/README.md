# 长课程（long_course）实验数据

由 `eval/build_long.py` 自动生成。把复旦《人工智能导论》（B 站 BV1M24y1x7mM）的 5 讲按 **p1 → p6 → p7 → p8 → p10** 顺序拼接成一条 **3897.1 秒（65.0 分钟）** 的长课程，用于对比「全上下文通用模型」与「检索型 Agent」。

## 基本统计

- 总时长：**3897.09s ≈ 64.95 min**（5 讲拼接）
- 题目：**120 题**（split: {'dev': 53, 'test': 67}；task_type: {'FQ': 36, 'TQ': 30, 'CMQ': 24, 'MQ': 12, 'UQ': 18}；answerable: {'true': 102, 'false': 18}）
- 转写 segment：607 条；场景页：23 页（page 7—29，编号沿用原值）
- 生成时间：2026-10-29T17:26:41+08:00

## 讲偏移表（拼接顺序）

| # | 原 clip | 来源 | 时长 (s) | 开始偏移 (s) | 结束 (s) | 起始 mm:ss | 题数 |
|---|---------|------|---------:|-------------:|---------:|-----------:|-----:|
| 1 | `fudan_p1` | lec_p1.mp4 | 789.2 | 0.0 | 789.2 | 0:00.0 | 30 |
| 2 | `fudan_p6` | lec_p6.mp4 | 1261.5 | 789.2 | 2050.8 | 13:09.2 | 23 |
| 3 | `fudan_p7` | lec_p7.mp4 | 886.3 | 2050.8 | 2937.1 | 34:10.8 | 23 |
| 4 | `fudan_p8` | lec_p8.mp4 | 269.1 | 2937.1 | 3206.2 | 48:57.1 | 20 |
| 5 | `fudan_p10` | lec_p10.mp4 | 690.9 | 3206.2 | 3897.1 | 53:26.2 | 24 |

> 说明：`source_lecture` 字段是**原始讲文件名**（如 `lec_p6`），`source_clip` 是原 CEQA 片段 clip（如 `fudan_p6`）。

## 文件说明

| 文件 | 内容 |
|------|------|
| `ceqa_long.jsonl` | 120 题；`clip=long_course`，`evidence` 时间 = 讲偏移 + 原时间，`page` 不变，`split/id/task_type` 沿用原值；额外字段 `source_clip/source_lecture/source_t_start/source_t_end` 用于溯源 |
| `transcripts/long_course.json` | 合并转写（607 段，start/end 已加偏移）；`lectures` 字段记录各讲时长与偏移 |
| `scenes_long.json` | 合并场景页（23 页，t_start/t_end 已加偏移，page 保持 7—29） |
| `long_meta.json` | 机器可读的偏移表 / 统计 / 校验边界（前 25 分钟后 40 分钟 = 1500s 分界） |

## 数据来源

- 视频：B 站 **BV1M24y1x7mM**《人工智能导论》（复旦）分 P：p1/p6/p7/p8/p10，360p（`30016+30216`），ffmpeg 合流。
- 转写：`faster-whisper base`（CPU int8，zh，VAD），再用 `zhconv` 统一为**简体中文**；输出 `transcripts/lec_pN.json`。
- 题目：`data/ceqa/ceqa_v0_6.jsonl` 中 `clip` 为 `fudan_p{1,6,7,8,10}` 的全部题目（原证据时间均在各讲前 300 秒内）。
- 场景页：`data/ceqa/scenes.json` 中属于上述 5 讲的页（page 7—29），t 加偏移、page 不变。

## 限制与注意事项

1. **场景页只覆盖各讲前 300 秒**：原始 scenes 由 5 分钟片段生成，拼接后 page 7—29 在每讲 300s 之后没有页面证据；t 在 300s 之后的题主要靠语音证据（B5 的 OCR/页节点在该区间稀疏）。
2. **mooc 片段未纳入**：原 scenes 的 page 1—6 属于 `mooc_short`/`mooc_clip`（非本长课程），已剔除；因此 `scenes_long.json` 的 page 从 7 开始，编号不变、无重排。
3. **拼接边界不是真实课堂连续片段**：5 讲之间无过渡；场景页窗口算法按「本页 t_start → 下一页 t_start」计算，跨讲边界处最后一页窗口会被拉长（后端 CMTEI `_slide_window` 行为），仅影响页级证据时间粒度。
4. **转写为 base 模型**：存在少量识别错误（专有名词/数字），题目 gold 答案以原始标注为准；评测判分为规则判分（归一匹配或 char-F1 ≥ 0.6）。
5. **单课程（single course）实验**：只有一条长课程，跨课程泛化未验证；题目 split 沿用原 `ceqa_v0_6` 划分。
6. p8 原始视频仅 269 秒（4.5 分钟），故该讲较短；其余 4 讲为完整讲。

## 复现

```powershell
cd <repo>
backend\.venv\Scripts\python.exe eval\build_long.py
```
