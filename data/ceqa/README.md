# CEQA v0.6：真实课堂片段证据问答数据集（中文）

本目录是“智学多模态 Agent”项目的 CEQA（Classroom Evidence-grounded QA）数据。

- **v0.6（当前）**：在 v0.5 的 2 段课堂片段（155s）基础上，新增 **5 段复旦大学《人工智能导论》公开课** 5 分钟片段（合计约 24.5 分钟），
  主集扩到 **240 题**（v0.5 120 题 + 新增 120 题），pilot 60 题另行抽。
- 全部题目来自真实课堂视频，答案必须能在给定 `evidence`（时间区间 + 场景页）内找到依据，不编造课程未讲的知识。
- 状态：**draft**（`annotator=draft, verified=false`，尚未双人复核）
- 语言：简体中文；编码 UTF-8；JSONL 一行一题；`evidence` 时间为**片段内相对时间（秒）**

## 文件清单

| 文件 | 说明 |
|---|---|
| `ceqa_v0_6.jsonl` | **v0.6 主集 240 题**（v0.5 的 120 题原样保留，id `ceqa-v05-*`；新增 120 题 id `ceqa-v06-*`） |
| `ceqa_pilot60_v06.jsonl` | v0.6 分层抽样 60 题（seed=42，五类任务 + dev/test 比例与主集一致） |
| `ceqa_v0_5.jsonl` | v0.5 主集 120 题（**未修改**，保留可复现） |
| `ceqa_pilot60.jsonl` | v0.5 的 pilot 60 题（**未修改**） |
| `scenes.json` | 全部场景页，共 **29 页**：v0.5 页 1—6，v0.6 追加页 7—29；字段 `page/clip/t_start/t_end/title/ocr_text`（附 `summary/bullets`） |
| `annotation_guide.md` | 标注规范：字段、五类任务判定、gold evidence 规则、κ 与仲裁、UQ 构造、转写归一化 |
| `validate_draft.py` | 自检脚本（只读）：默认校验 v0.6；`--main/--pilot` 可切回 v0.5 |
| `README.md` | 本文件 |

## 数据来源（真实素材）

### v0.5：同一门课的两段短片段

| 片段 | 来源文件 | 时长 | 内容 | split |
|---|---|---|---|---|
| `mooc_short` | `backend/tests/fixtures/realtime/mooc_short.mp4` | 35.08s | 吃豆人引入、主角、格子世界、目标、豆子种类、超级状态、敌人 | dev |
| `mooc_clip` | `backend/tests/fixtures/realtime/mooc_clip.mp4` | 120.0s | 搜索问题四要素（幻灯片）＋ 吃豆人规则演示 | test |

### v0.6：复旦大学《人工智能导论》公开课 5 个 5 分钟片段

来源：B站 **BV1M24y1x7mM**（上传者“复旦DISC魏忠钰”），与 v0.5 两段为同一门课、同一讲师体系；
画面章节页可核对：魏忠钰 副教授 / 复旦大学；章节号与标题见下表（OCR 目检）。

| 片段 (clip) | 视频文件 | 时长 | 章节（画面 OCR） | 内容 | split | 题量 |
|---|---|---|---:|---|---|---:|
| `fudan_p1` | `guochuang/exec/ceqa_src/lec_p1_5min.mp4` | 300.01s | 无信息搜索 / 1.1 问题定义 | 搜索问题四要素；吃豆人 3×3 建模（状态=画面截图、动作上下左右、损耗 1.0、左下角碰墙） | dev | 30 |
| `fudan_p6` | `.../lec_p6_5min.mp4` | 300.01s | 无信息搜索 / 1.6 深度优先算法+广度优先算法+迭代加深算法 | Fringe（搜索边缘）、扩展/生成、DFS 策略、后进先出堆栈、演示页（set/stack） | dev | 23 |
| `fudan_p7` | `.../lec_p7_5min.mp4` | 300.01s | 无信息搜索 / 1.7 代价一致搜索算法 | 代价敏感、UCS 策略与优先队列、累计代价演示（16/11/13） | test | 23 |
| `fudan_p8` | `.../lec_p8_5min.mp4` | 269.14s | 有信息搜索 / 2.1 启发式函数 | 无信息 vs 有信息搜索、启发式函数、曼哈顿/欧氏距离公式、罗马尼亚旅游例子 | test | 20 |
| `fudan_p10` | `.../lec_p10_5min.mp4` | 300.01s | 有信息搜索 / 2.3 A*算法和最优性 | 贪心搜索局部最优、A* f=g+h、三算法对比示例（S→A→D→G 总损耗 6） | test | 24 |

- **转写**：`faster-whisper / base / cpu-int8`，`language=zh, vad_filter=True`，产物在
  `C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\transcripts\`：
  v0.5 为 `mooc_short.json`、`mooc_clip.json`（简体）；v0.6 为 `fudan_p{1,6,7,8,10}_5min.json`（**繁体输出**，同音字较多，出题前已人工归一，见 annotation_guide 第 4 节）。
- **场景页**：v0.6 对 5 个新 mp4 用 ffmpeg 抽帧（每 10s 一帧 + 章节切换处）+ RapidOCR（`backend/.venv`，rapidocr-onnxruntime 1.4.4），
  按 OCR 变化点与转写内容划分为 **23 个新场景页**（页 7—29），标题与 OCR 均经逐帧目检校对；OCR 噪声（迷宫墙段识别成 `L`、`00` 等）已剔除。
- **课程名**：v0.5 页面左上角课程标识为“人工智能 / ARTIFICIAL INTELLIGENCE”；v0.6 新片段章节页显示“魏忠钰 副教授 / 复旦大学”，
  据来源标注为“人工智能导论（复旦大学公开课）”。`course_title` 在 v0.6 新题中统一为该值，v0.5 旧题保留原值（“人工智能（MOOC 课堂片段）”）。

## 明确排除的片段（非课堂内容）

| 片段 | 时长 | 判定 | 处理 |
|---|---|---|---|
| `sample_90s` | 90.0s | 电视剧《人民的名义》片段（台词为剧情对白，如“她为什么迷恋你这么多年呢…”） | **排除**，不出题 |
| `sample_215s` | 215.37s | 同一段电视剧的更长版本（首句与 sample_90s 相同） | **排除**，不出题 |
| `mooc_raw.mp4` | 789.16s | 未纳入本批（超出两段素材范围） | 不出题 |

转写文件仍在 `guochuang/exec/transcripts/sample_*.json` 备查，但 `data/ceqa` 中无任何题目引用。

## 场景页（`scenes.json`，29 页）

| 页号 | clip | 区间 | 标题 / 画面要点 |
|---:|---|---|---|
| 1—3 | mooc_short | 1.75—35.0 | 吃豆人游戏画面（`吃豆人游戏`、`SCORE:18`） |
| 4 | mooc_clip | 0—41.5 | 搜索问题四要素幻灯片（11 行完整 OCR） |
| 5 | mooc_clip | 41.5—46.0 | 课程标识 `人工智能 / ARTIFICIAL INTELLIGENCE` |
| 6 | mooc_clip | 46.0—120.0 | 吃豆人游戏演示（`吃豆人游戏`、`SCORE:18`） |
| 7—12 | fudan_p1 | 0—300 | 章节封面；1.1 问题定义标题页；搜索问题四要素；吃豆人游戏；搜索问题建模-状态空间（3×3 格）；搜索问题建模-后继函数（`“上”,1.0`、`“右”,1.0`、动作空间、单步损耗1） |
| 13—16 | fudan_p6 | 0—300 | 章节封面；1.6 标题页；DFS 幻灯片（搜索边缘/扩展/生成/策略/实现）；DFS 演示页（`stack`、`set`、入栈/出栈/栈顶） |
| 17—20 | fudan_p7 | 0—300 | 章节封面；1.7 标题页；代价敏感的搜索幻灯片；UCS 幻灯片 + 演示数值（16/11/13） |
| 21—25 | fudan_p8 | 0—269.14 | 章节封面；2.1 标题页；有信息搜索幻灯片；启发式函数（曼哈顿/欧氏公式）；罗马尼亚旅游例子 |
| 26—29 | fudan_p10 | 0—300 | 章节封面；2.3 标题页；A* 搜索幻灯片（f(n)=g(n)+h(n)）；三算法对比示例（h=6/5/0/2/7、F(S)=0+6、扩展节点 S、a、d、G） |

## 题量与分布

### 主集 v0.6（240 题）

| task_type | 含义 | dev | test | 合计 | 占比（目标） |
|---|---|---:|---:|---:|---|
| FQ | 事实问答 | 25 | 47 | 72 | 30.0%（30%） |
| TQ | 时序定位 | 22 | 38 | 60 | 25.0%（25%） |
| CMQ | 跨模态（语音+画面） | 18 | 30 | 48 | 20.0%（20%） |
| MQ | 多跳推理 | 8 | 16 | 24 | 10.0%（10%） |
| UQ | 不可答（课程未讲授） | 10 | 26 | 36 | 15.0%（15%） |
| **合计** | | **83** | **157** | **240** | |

- 新增 120 题单独看：FQ 36 / TQ 30 / CMQ 24 / MQ 12 / UQ 18；dev 53 / test 67。
- 答案长度：全部 ≤ 40 字（实际最长 32 字）；平均每题 0.91 条 evidence（UQ 为 0 条，MQ 多为 2—3 条）。
- 难度：easy 51 / medium 142 / hard 47。

### 按片段

| 片段 | split | 题量 | 类型分布（FQ/TQ/CMQ/MQ/UQ） |
|---|---|---:|---|
| mooc_short | dev | 30 | 9/8/6/3/4 |
| mooc_clip | test | 90 | 27/22/18/9/14 |
| fudan_p1 | dev | 30 | 9/8/7/3/3 |
| fudan_p6 | dev | 23 | 7/6/5/2/3 |
| fudan_p7 | test | 23 | 7/5/5/2/4 |
| fudan_p8 | test | 20 | 6/5/3/2/4 |
| fudan_p10 | test | 24 | 7/6/4/3/4 |

### 新增 CMQ 用了哪些场景页

新增 24 道 CMQ 覆盖页 9、10、11、12（fudan_p1）、15、16（fudan_p6）、19、20（fudan_p7）、24、25（fudan_p8）、28、29（fudan_p10）。
每个新片段都有可读画面文字：p1 为四要素幻灯片 + 吃豆人游戏画面 + 建模幻灯片；p6 有 DFS 幻灯片与演示页（stack/set）；
p7 有 UCS 幻灯片与累计代价数值；p8 有距离公式与罗马尼亚地图；p10 有 f=g+h 公式与三算法对比表。**未出现“整段无有效文字”而需要降 CMQ 比例的片段**。

### pilot（v0.6）

- 采用方案二：**新增 `ceqa_pilot60_v06.jsonl`，保留旧 `ceqa_pilot60.jsonl`**（两者内容不同，旧文件对应 v0.5）。
- 60 题 = FQ 18 / TQ 15 / CMQ 12 / MQ 6 / UQ 9；dev 21 / test 39；按 `(split, task_type)` 分层抽样，`random.Random(42)` 固定，可复现。

## 数据切分与泄漏说明

- **split 按片段划分**（同一片段不跨 split）：
  - **dev** = `mooc_short`（v0.5）+ `fudan_p1` + `fudan_p6`，共 30+30+23 = **83 题**；
  - **test** = `mooc_clip`（v0.5）+ `fudan_p7` + `fudan_p8` + `fudan_p10`，共 90+23+20+24 = **157 题**。
- dev 现在包含**多讲/多片段**（1.1、1.6），不再只有 35s 单片段，dev 指标更稳。
- 仍然存在的泄漏：这些片段是**同一门课同一位讲师**的连续章节，`mooc_short`/`mooc_clip` 本身就是复旦大学 p1 附近内容的剪切版
  （v0.5 两段与 `fudan_p1` 讲授同一套“搜索问题四要素 + 吃豆人”内容）。因此：
  - 跨 split 的**事实级重合仍然存在**（例如“搜索问题四要素”“吃豆人规则”在 dev 与 test 两个片段里都讲到）；
  - 已通过“同一事实在不同 split 用不同考点/不同措辞、并尽量把新细节（3×3 建模、Fringe、UCS、A*）放在各自片段”来降低影响；
  - **但无法完全消除**。正式对比实验（B1—B5）建议以 test 片段为主报告，并在论文/报告中如实说明该限制。
- v0.5 的 `ceqa_v0_5.jsonl` 与 `ceqa_pilot60.jsonl` 未被修改，旧 split 仍可复现（`mooc_short`=dev、`mooc_clip`=test）。

## 使用方法

```powershell
# 自检（仓库根目录；默认校验 v0.6 主集 + v0.6 pilot，并校验 TQ 时间边界）
python data/ceqa/validate_draft.py --transcripts C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\transcripts

# 回看 v0.5（旧文件仍在）
python data/ceqa/validate_draft.py --main ceqa_v0_5.jsonl --pilot ceqa_pilot60.jsonl
```

评测接入约定（供 `eval/` 使用）：

- evidence 时间以 `clip` 为坐标系；构建 timeline 时同一 `clip` 内对齐；`page` 直接查 `scenes.json`（全局页号 1—29）。
- TQ 的 gold 区间来自转写 segment `start/end`，建议按 `tIoU@0.3` 判分；UQ 以 `answerable=false` 判拒答。
- 答案判分建议“归一化（去标点/繁转简/去空白）完全匹配 + char-F1 ≥ 0.8”双口径，并保留人工复核样本。
- v0.6 未双人复核（`verified=false`），pilot 结果请标注为“draft 数据上的初步结果”。

## 已知风险与限制

1. **同一门课、同一讲师体系的素材**：v0.5 两段与 v0.6 五段均来自复旦《人工智能导论》同一课程（v0.5 两段是该课内容的剪切版），
   知识范围集中在“无信息搜索 / 有信息搜索”两章；扩展到其他章节（博弈、机器学习等）需补相应片段。
2. **跨 split 事实级重合无法消除**：见上节；dev 指标可能因 test 讲过同类知识而偏乐观，正式实验以 test 为主。
3. **v0.6 转写为繁体输出**：`fudan_p1` 等转写为繁体且同音字较多（如“後期韓數→后继函数”“能體→智能体”“隔子→格子”“無地→无敌”“站→栈”“凌距→邻居”“跌代加深→迭代加深”“啟發韓數→启发式函数”“局部罪由→局部最优”等），
   已按 annotation_guide 第 4 节归一；无法确认的词改用语义转述，不逐字引用。
4. **CMQ 依赖 OCR 质量**：新片段画面文字来自幻灯片/演示页，已逐帧目检校对；若更换 OCR 版本或抽帧点，需重跑 `scenes.json` 并复核。
   视觉题（如“鬼怪 2 只/颜色”“白色大圆点=大豆子”“A* 扩展节点 S、a、d、G”）依赖人工目检，换标注人需重核。
5. **时间戳精度**：faster-whisper 的 VAD 分段有约 ±0.3s 偏差；TQ 答案按 segment 边界取整（约 X—Y 秒），评测建议 tIoU 容差。
6. **单标未复核**：全量 `annotator=draft, verified=false`，尚未计算 Cohen's κ；annotation_guide 第 6 节给出双标/κ/仲裁流程。
7. **UQ 的“未讲授”限定在本片段**：不代表整个课程没讲（如 A* 在 p10 讲、p8 不讲）；题面均为“本片段是否……”，answer 统一“课程未讲授”，notes 写明依据。
8. **画面数值的 OCR/ASR 一致性**：如 p10 表示例中部分数值（F(d)、F(e)）OCR 有歧义，出题只采用可交叉确认的
   （f(n)=g(n)+h(n)、F(S)=0+6、h(G)=0、扩展节点 S/a/d/G、最优路径 S→A→D→G 总损耗 6）。
9. **答案较短、同义表达多**：如“损耗/代价”“超级状态/无敌状态”“搜索边缘/Fringe”，自动判分需归一化 + 人工抽检。

## 版本记录

- **v0.6（2026-10-29）**：新增复旦大学《人工智能导论》公开课 5 个 5 分钟片段（p1/p6/p7/p8/p10），新增 120 题，主集 240 题；
  场景页扩到 29 页（新增 23 页）；新增 `ceqa_pilot60_v06.jsonl`；`validate_draft.py` 支持 v0.6（默认）与 v0.5（`--main/--pilot`）。
- **v0.5（2026-10-29）**：基于两段真实课堂片段（35s + 120s）构建 120 题 + pilot60 + scenes + 规范 + 自检；排除两段电视剧素材。
