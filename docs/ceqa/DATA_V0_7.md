# CEQA 数据集 v0.7 数据卡

> 版本：`v0_7` · 生成：2026-11-13 · 负责人：数据与标注（`data-auditor`）
> 状态：**审计完成、页号口径已定、切分已给防泄漏方案**；**gold 内容一字未改**（原因见 §0）
> 配套：`eval/results/audit_v1/audit_report.md`（审计全文）· `docs/ceqa/ANNOTATION_AGREEMENT.md`（一致性）
> 复现：见 §8，全部命令在仓库根目录执行

---

## 0. 这版改了什么（TL;DR）

| 维度 | v0_6 / 旧长集 | v0_7 | 说明 |
|---|---|---|---|
| 题量 | 短 240 + 长 120 | 短 240 + 长 120 | **题量不变**，没有新增/删除题目 |
| gold 答案 / 时间窗 / 页号 | — | **完全未改** | 见下方“为什么没改” |
| 页号口径 | 长集索引 = 181 节点双写空间 | **122 节点单一空间**（粗页优先去重） | 新增 `scenes_canonical.json` + `page_equivalence.json` |
| 逐题审计 | 无 | 每题 `audit_status` / `audit_flags` / `audit_adjudication` | 自动审计 + 逐条判读 |
| 时间基准 | 长集 TQ 答案用讲内秒、evidence 用合并轴，混着用 | 新增 `time_base` / `answer_time_in_merged_sec` | 派生字段，**不改 gold 答案** |
| 切分 | 只有“按片段” | 保留官方切分 + **新增按内容 group 的防泄漏切分** | 两者不能混用，见 §3 |
| 弱标注扩充 | 459 题直接用 | **47 题**（严格过滤后） | 见 §6，459→47 是负结果 |

**为什么 gold 一字未改**：审计没有找到“可自动判定的错误”——页-时间不一致 **0/204**（短）与 **0/102**（长），
唯一被判为真缺陷的两类（1 题证据窗偏紧、1 题音频与幻灯片数值冲突）**都留给人决定**。
在没有第二份人工标注的前提下擅自改 gold，只会把“数据不可信”换成“改动不透明”。
所以 v0_7 = 原题 + 审计元数据 + 页号口径修正 + 派生时间字段。

---

## 1. 数据来源与规模

### 1.1 来源

| 片段 | 课程 | 语言/字幕 | 题数 | split |
|---|---|---|---:|---|
| `mooc_short` | 慕课《吃豆人·搜索问题四要素》节选 | 简体转写 | 30 | dev |
| `mooc_clip` | 同课程另一段剪切 | 简体转写 | 90 | test |
| `fudan_p1` | 复旦《人工智能导论》第 1 讲 | **繁体**转写 | 30 | dev |
| `fudan_p6` | 第 6 讲（无信息搜索/DFS） | 繁体 | 23 | dev |
| `fudan_p7` | 第 7 讲（代价敏感/UCS） | 繁体 | 23 | test |
| `fudan_p8` | 第 8 讲（启发式） | 繁体 | 20 | test |
| `fudan_p10` | 第 10 讲（A*） | 繁体 | 24 | test |

- 长集：上述 5 个复旦片段按 `long_meta.json` 拼接成 607 段、3897.09s 的 `long_course`，**120 题是短集复旦题的重新计时视图**（同 id、同题干、同答案），因此**长短集不能合并统计**。
- 文本索引：`data/ceqa/transcripts/*.json`（mooc 已简体）、复旦 5 讲繁体经**自动推导**的繁→简映射（172 对字符，拒绝 45 对会污染简体文本的映射，见审计报告 §2 的方法注）、`data/ceqa/long/transcripts/lec_p*.json`。
- 页：`scenes.json` 29 页（短集）、`long/scenes_long.json` 23 页（长集粗页，真实 OCR）、`long_full/scenes_full.json` 158 页（25s/帧）、`long_full/scenes_canonical.json` **122 页（v0_7 口径基准）**。

### 1.2 规模

| 指标 | 短集 | 长集 |
|---|---:|---:|
| 题数 | 240 | 120 |
| dev / test | 83 / 157 | 53 / 67 |
| 题型 FQ/TQ/CMQ/MQ/UQ | 72/60/48/24/36 | 36/30/24/12/18 |
| 平均答案长度（字） | 9.7 | 11.1 |
| 有证据窗题数 | 204 | 102 |
| 平均证据窗数 | 0.91 | 1.0 |
| `audit_status`（最终） | ok 192 / verified_ok 40 / warn 6 / needs_human 2 | ok 76 / verified_ok 19 / warn 23 / needs_human 2 |

`audit_status` 的口径：`ok`=无告警；`verified_ok`=自动审计报了 `answer_unsupported`，但逐条判读确认是
同义压缩/多跳归纳/视觉指认/需数算（**不是错**）；`warn`=有非阻断告警（CMQ 缺 OCR 支撑、TQ 时间基准不一致等）；
`needs_human`=需人决定（证据窗偏紧 1 题、音频与幻灯片数值冲突 1 题）。

### 1.3 v0_7 新增字段

短集 `ceqa_v0_7.jsonl`：
`page_space`（`short(1-29)`）、`page_candidates`（覆盖 gold 时间窗的页 + 重叠秒数，供 any-hit 口径）、
`page_derivation`（`inherited_from_v0_6`）、`dataset_version`、`audit_status`、`audit_status_auto`、
`audit_flags`、`audit_adjudication`（若有逐条判读）、`time_base`。

长集 `long/ceqa_long_v0_7.jsonl` 额外：
`page_space`（`coarse(7-29)`）、`page_canonical`、`page_in_canonical_index`、
`page_candidates`（canonical 空间内覆盖窗的页）、`page_equivalent_fine`（该粗页等价细页，供 any-hit 展示）、
`index_scenes`、`page_equivalence_ref`、`answer_time_in_merged_sec` / `answer_time_offset_sec` /
`answer_time_base_note`（仅 TQ，见 §4.4）。

---

## 2. 页号命名空间缺陷与修复（本版最重要）

### 2.1 现象

`data/ceqa/long_full/scenes_full_union.json` 把两套页号空间**直接拼接**：

| 空间 | 页号 | 来源 | 覆盖 | 页数 | 字段 |
|---|---|---|---|---:|---|
| 粗粒度 | 7—29 | `long/scenes_long.json` | 各讲前 300s，~64s/页 | 23 | `source_clip`+`source_t_start`，**真实 OCR** |
| 细粒度 | 100—257 | `long_full/scenes_full.json` | 全片 25s/帧 | 158 | `lecture`+`source_t`，`source_clip=None`，**11 页无 OCR** |
| 合计 | 7—257 | `scenes_full_union.json` | — | 181 | 两套字段并存 |

`ceqa_long.jsonl` 的 gold `page` **全部写在粗空间**（102/102），而同一时刻几乎总能同时找到粗页与细页
（**102/102 题都是双写**，平均每题 2.61 个等价候选页）。于是**任何按严格页号比较的系统，只要返回的是细页号就被判错**。

### 2.2 根因

两条流水线各自生成了页表（粗页=人工/OCR 的真实幻灯片；细页=全片均匀抽帧），拼接时**没有做页号空间归一化**，
只在 JSON 层合并了数组。这不是“标注错了”，是**索引口径没定义**。

### 2.3 修复：变体 A「粗页优先去重」

规则：**细页若与任一粗页时间重叠 > 0，视为同一张幻灯片的重复副本，丢弃细页、保留粗页**（粗页有真实 OCR）；
不重叠的细页保留（覆盖粗页没覆盖的后段）。

产物与自检（`data/ceqa/long_full/scripts/build_scenes_canonical.py --strict`，12 项断言全 PASS）：

| 指标 | 值 |
|---|---:|
| 输入节点 | 181 |
| 粗页保留 | 23 |
| 细页保留（不与粗页重叠） | 99 |
| 细页去重（与粗页重叠） | 59 |
| **canonical 节点** | **122**（−32.6%） |
| 每页平均时长 | 粗 63.88s / 细 24.60s / canonical 31.88s |
| 等价映射最小重叠 | 10.0s（总重叠 1344.14s） |
| 任一时刻节点数 | **≤ 1**（两两时间重叠检查 0 例） |
| 页号唯一 / 无相同时间跨度 | PASS / PASS |
| `probe_late.jsonl` 48 题 gold 页是否仍在索引内 | **48/48 在**，0 丢失 |

### 2.4 四个变体的消融（long test，页指标分母 n=55，全部真实跑出）

| 变体 | 索引节点 | b5_prf PageAcc@1 | learned PageAcc@1 | ECR | tIoU@0.3 | 结果目录 |
|---|---:|---:|---:|---:|---:|---|
| 原 union（双写，历史基线） | 181 | 9.1% | 18.2% | 0.636 | **54.5%** | `eval/results/final_long` |
| **A 粗页优先去重（v0_7 采用）** | **122** | **36.4%** | **40.0%** | 0.655 | 50.9% | `eval/results/lead_canon_long` |
| B 细页号别名重映射到粗页 | 181 | 34.5% | 36.4% | **0.673** | 52.7% | `eval/results/lead_alias_long` |
| C 统一到细页 + 合并粗页 OCR | 158 | 14.5% | 16.4% | 0.609 | **56.4%** | `eval/results/lead_cfine_long` |

**选 A 的理由**：PageAcc@1 最高（36.4% / 40.0%），ECR 不降（0.636→0.655），索引从 181 压到 122（−32.6%，
对“省 token / 索引更小”是正面叙事）。**代价必须写明**：tIoU@0.3 从 54.5% 掉到 50.9%（−3.6pp），
因为页粒度退回 ~64s —— 这是一次「页命中 ↔ 时间定位精度」的显式交换，不是免费提升。

**变体 C 的负结果（有价值，别删）**：把 gold 从 64s 的真实幻灯片重派到 25s 抽帧页后，
PageAcc@1 反而掉到 14.5%（比原 union 的 9.1% 只好一点，远低于 A 的 36.4%），
ECR 也从 0.655 掉到 0.609。原因是两件事叠加：① 页粒度越细，“指对页”越难命中；
② 给 17 个细页合并粗页 OCR 后节点文本变长、排序被稀释。
**结论：页粒度越细 ≠ 页命中越高；“统一到更细的空间”是错误方向**，这是本轮最值得写进结题材料的一条反直觉证据。

### 2.5 等价关系是「推导」不是「重标」

`page_equivalence.json`（schema v1.0，含 `fine_to_coarse`、`fine_to_coarse_overlap_sec`、
`coarse_to_fine`、`spaces`、`stats`、`checks`）里的映射**完全由时间重叠计算**，
`build_scenes_canonical.py --validate-only` 会校验 12 项一致性（互逆、正重叠、计数一致、自检全 PASS）。

它只保证「两页覆盖同一段视频时间」，**不保证两页内容一致**。因此：
- 可以在评测里用它做 **any-hit / 等价类口径**；
- **不能**说“粗页 19 的 OCR 等价于细页 184 的 OCR”（11 个细页根本没有 OCR）；
- 也**不是**人工重新标注的页号。

### 2.6 对已有长课数字的影响（只读重算 `final_long/results.jsonl`）

| 系统 | 可判页题数 | PageAcc@1（仓库原口径） | PageAcc@1（等价类） | PageAcc@any（等价类） |
|---|---:|---:|---:|---:|
| b4 | 102 | 0.0% | 0.0% | 0.0% |
| b5_legacy | 102 | 2.9% | 16.7% | 18.6% |
| b5_prf | 102 | 11.8% | 35.3% | **66.7%** |
| b5_prf_learned | 102 | 23.5% | 41.2% | 62.7% |

→ 之前“长课页检索几乎不可用”的结论里，**很大一块是页号空间不匹配造成的度量假象**。
建议今后所有页指标同时报「严格口径」与「等价类/any-hit 口径」。

---

## 3. 切分与泄漏

### 3.1 官方切分（保留，用于历史数字可比）

按片段切：dev = `mooc_short` + `fudan_p1` + `fudan_p6`（83 题）；test = `mooc_clip` + `fudan_p7` + `fudan_p8` + `fudan_p10`（157 题）。
**v0_7 未改动任何题目的 split 字段**。

### 3.2 实测泄漏（这是官方切分的真问题）

用字符 2-gram 算片段内容重合（`overlap_of_smaller` = 较小片段的重合比例）：

| 片段对 | Jaccard | overlap_of_smaller |
|---|---:|---:|
| `mooc_clip`（test）– `fudan_p1`（dev） | 0.465 | **0.928** |
| `mooc_short`（dev）– `mooc_clip`（test） | 0.289 | **0.956** |
| `mooc_short`（dev）– `fudan_p1`（dev） | 0.149 | **0.942** |

→ `mooc_clip` 的 test 题，其**讲稿内容有 92.8% 出现在 dev 的 `fudan_p1` 里**（慕课片段就是复旦课的剪切版）。
也就是说官方 test **不是干净 holdout**，dev 上拟合的检索器几乎见过 test 的原文。
- clip 级别跨 split：**0 个**（按片段切，天然没有）；
- 题目近重复（Jaccard≥0.7）：短集 1 对 / 长集 1 对，均为 `ceqa-v06-0001` vs `ceqa-v06-0004`
  （「第一个/第二个基本元素」同一句式不同事实，**不是重复题**，无需处理）。

### 3.3 防泄漏 group 切分（推荐用于“泛化”结论）

`data/ceqa/splits_v0_7.json` 的 `group_split`：同一内容 group 只出现在一个 split。

| group | 片段 | split | 依据 |
|---|---|---|---|
| G1 `search_problem_and_dfs` | mooc_short, mooc_clip, fudan_p1, fudan_p6 | **dev**（173 题） | 慕课两段是 p1 的剪切；p1/p6 同属“四要素 + 无信息搜索” |
| G2 `cost_and_heuristics` | fudan_p7, fudan_p8, fudan_p10 | **test**（67 题） | 代价敏感/启发式/A*，与 G1 内容 Jaccard 仅 0.15—0.28 |

与官方切分的差异：**90 题换边**（`mooc_clip` 90 题 test→dev）。两条切分**不能混用**：
历史数字来自官方切分；要讲“跨讲泛化”，必须用 group 切分并重跑。
**诚实说明**：本数据只有一门课，group 切分只能消除“片段剪切/重复”，**无法消除课程级先验**；跨课程泛化仍未验证。

### 3.4 弱标注集的使用规则

`data/ceqa/expanded/ceqa_expanded_v2.jsonl`（`weak_label=true`, `annotator=auto_weak`, `split="train"`）
**只能用于训练/索引，禁止进入任何 test 评测**。`group_split` 里 dev 包含全部弱标注片段，test 一条也不含。

---

## 4. 审计发现（全部可复现）

### 4.1 自动审计（`eval/ceqa/audit_dataset.py`）

| 审计项 | 短集 | 长集 |
|---|---|---|
| 页-时间不一致 | **0/204** | **0/102** |
| 答案字面可读：strict / lenient | 47.7% / 25.2% | 46.2% / 26.9% |
| 答案字面不可读：unsupported | **27.1%**（n=155） | **26.9%**（n=78） |
| 纯时间型 TQ（无引句，记 n/a 不计入） | 49 | 24 |
| 变体 B（套标注规范 §4 的 ASR 归一化表）后 unsupported | 27.1%（**0 题判定变化**） | 26.9%（**0 题变化**） |
| UQ：最稀有题干 2-gram 仍能命中（应为 0） | **0/36** | **0/18** |
| CMQ 缺 OCR 支撑（答案只从语音读出） | 13 | 2 |
| 与别的题近重复（Jaccard≥0.7） | 1 对（非重复） | 1 对（同一对） |

关键点：**变体 B 归一化对判定结果零影响**，说明这 27% 不是 ASR 同音字造成的，而是**答案表述类型**造成的（见 4.2）。

### 4.2 那 27% unsupported 到底是什么（逐条判读，不是错误率）

我把 63 条 unsupported（短 42 + 长 21）**逐条**读了 gold 时间窗转写 + 页 OCR（判读文件：
`eval/results/audit_v1/manual_verdicts.json`，`checker=agent:data-auditor`，**LLM 判读，非人工、未听音频**）：

| 判读结论 | 题数 | 含义 |
|---|---:|---|
| `summary` 多跳归纳 | 30 | MQ 答案是**合成的归纳句**（“主角、格子世界、目标、豆子种类与敌人”），定义上不可能逐字出现在单条证据里 |
| `paraphrase` 同义压缩 | 22 | 答案是对原句的改写（“普通豆子和大豆子” vs “一种是普通的豆子一种是大豆子”），插入虚词就断 2-gram |
| `visual` 视觉指认 | 6 | 答案需看画面（“画面中黄色的吃豆人形象”“橙色和蓝色”），OCR 里只有 `SCORE:18` |
| `derived` 需数算 | 1 | “两条”必须从该页 OCR 数子项 |
| `truncated_window` 证据窗偏紧 | 2（同一题长短视图） | `ceqa-v06-0055`：窗口 [39.38,45.18] 只到“动作损耗”，关键句落在窗外 → **真缺陷**，加宽 8s 后可读出 |
| `evidence_conflict` 数值冲突 | 2（同一题） | `ceqa-v06-0092`：答案“C 城 166”来自转写，同页幻灯片 OCR 地图标注 `Craiova 160` → **真冲突**，需听音确认是 ASR 错还是讲师口误 |
| `genuine_error` 真错 | **0** | — |

**结论（本轮最重要的负结果）**：27% 这个数字**不是**数据错误率，也**主要不是**“证据窗太窄”
（把窗两侧各放宽 8s 后只有 3 题/2 题变得可读）。它的主因是**词面可证性这把尺子不适合同义压缩、
多跳归纳与视觉指认型答案**——而这三种恰好是 CMQ/MQ 题型的正常形态。
按题型看更清楚：**MQ 的 unsupported 是 87.5%（短）/91.7%（长）**，因为 MQ 答案天生是合成句；
而 FQ 只有 18.1%/22.2%，CMQ 16.7%/8.3%，TQ 0%。

**所以：如果下一步要重标，该重标的是“让 MQ 的答案落回可逐字核验的形式”（或给 MQ 单独的评测口径），
而不是全量重写 360 题。** 修 1 个证据窗（`ceqa-v06-0055`）+ 听 1 条音（`ceqa-v06-0092`）就够清掉已知的真缺陷。

### 4.3 UQ 真不可答性：54 题全部通过

短 36 + 长 18 道 UQ：答案模板 `课程未讲授`、`evidence` 为空。检查方式：剥掉“本片段是否说明了…”模板后，
取题干里**最稀有**（单 clip 内文档频次最小）的 2-gram，看它在**整讲转写 + 全部页 OCR** 里是否出现。
结果 **0/54 命中**，即最具体的那个概念在该课里确实没出现 → **UQ 判定站得住**。
（这是本轮唯一的“纯正面”审计结论。）

### 4.4 长集 TQ 的时间基准不一致（22 题）

长集 TQ 答案写的是**该讲内**的秒数（与该讲的 `source_t_start` 完全对齐），而 `evidence.t_start/t_end`
用的是 5 讲拼接后的**合并时间轴**。例：`ceqa-v06-0062` 答案「约 27—39 秒」，evidence 是 2077.3—2089.8s
（该讲起点 2050.78s）。短集不存在这个问题（单片段坐标系一致）。

- 影响：把答案原样返回给用户是**误导**（观众在 3897s 的长视频里找 27—39 秒会找错）；
  用“答案秒数 vs evidence 秒数”做自动一致性检查也会全错。
- v0_7 处理：**不改 gold 答案**（它是真实的口语口径），加派生字段
  `time_base` / `answer_time_offset_sec` / `answer_time_in_merged_sec`（30 道长集 TQ 全部已换算），
  并在 `audit_flags` 里标 `tq_answer_time_mismatch`（22 题）。
- 待人工决定：是否把 gold 答案统一改写为合并时间（会动 30 条 gold，需负责人拍板）。

### 4.5 其他

- CMQ 有 13（短）/2（长）题的答案**只能从语音读出、OCR 里没有**，与“跨模态必答”的定义相悖；
  已在 `audit_flags` 标 `cmq_missing_ocr_support`。这类题若进 CMQ 评测，应改成“语音+画面都需”的形态或降级为 FQ。
- 短集场景表 29 页，页-时间一致性 0 错（204 道有页的题全部通过）；短集页表与长集页表**不可比**，不要混用。

---

## 5. 标注一致性（κ）

**先说边界**：仓库**没有第二份人类标注**（`docs/ceqa/HUMAN_REVIEW_GUIDE.md` 的 review40 人工导出从未产出），
所以**算不出人类间 κ**。本节 κ = `draft vs agent_v2（规则检索盲标器）`，第二标注者**是 AI 不是人**，
且它自己的错误率未知。详细口径与免责声明见 `docs/ceqa/ANNOTATION_AGREEMENT.md`。

| 维度 | 短集 test（157） | 长集（120） | 合计（277） |
|---|---:|---:|---:|
| 可答性 κ（Po / PABAK） | **0.866**（0.962 / 0.924） | **0.932**（0.983 / 0.967） | 0.892（0.971 / 0.942） |
| 题型 κ | 0.785 | 0.893 | 0.832 |
| 页号 κ（n=131/102/233） | 0.757（严格同页 80.9%） | 0.667（69.6%） | 0.731（76.0%） |
| 时间窗 IoU≥0.3 一致率 | **46.6%**（平均 IoU 0.358） | **45.1%**（0.376） | 45.9%（0.366） |
| 答案可核验 κ（n=93/72/165） | 0.411 | 0.396 | 0.404 |

怎么读：
1. **可答性与题型一致性较高**（κ 0.79—0.93），说明“这题能不能答、是什么题型”两个标注者基本同意；
2. **时间窗一致性只有 ~46%**（IoU≥0.3）：两个标注者的**选题策略不同**（人按讲解段落标，规则按题干词覆盖选），
   这解释了为什么“答案可核验”只有 0.40——规则选的窗里常常读不出 gold 答案。
   **这不是“draft 标错了”的证据**，而是“自动第二标注器不够强”的证据；
3. **透明度说明**：第二标注器的题型规则改过一版（补齐 TQ/判断题模板）。改前 κ_题型 = 0.476/0.470，
   改后 0.785/0.893；κ_可答性 0.675/0.630 → 0.866/0.932。**差额里有一部分是规则工程，不是标注质量**，
   两个数都写在这里，避免把“我调了规则”读成“数据变可靠了”。
4. 要拿到可信 κ：40—60 题人工双标（两人独立盲标），`eval/ceqa/agreement.py` 可直接复用。

---

## 6. 弱标注扩充集 v2（459 → 47）

`data/ceqa/expanded/ceqa_expanded_auto.jsonl` 459 题送审，严格过滤后 **47 题**存活
（`ceqa_expanded_v2.jsonl` + `ceqa_expanded_v2_report.json`）：

| 过滤规则 | 淘汰数 |
|---|---:|
| 删全部 TQ（模板自指：答案“约 X—Y 秒”直接取自生成时那个 segment 的起点，答案=证据） | 316 |
| 答案无法逐字可读（unsupported） | 380（与 TQ 有重叠） |
| 证据窗 < 3s | 85（多为 TQ） |
| 答案只是“大致能对上”（lenient） | 30 |
| 与评测集题干近重复（Jaccard≥0.7） | 0 |
| 页不在 canonical 索引内 | 0 淘汰（3 题经 `page_equivalence` 从细页改写到粗页后保留） |

按题型：FQ 143 → **47（32.9%）**；TQ 316 → **0**。
**结论**：上一轮把这 459 条当训练数据（曾导致 LTR 排序退化）是有原因的——
**90% 的自动扩充题根本不该用**。v2 只保留“答案能逐字读出、窗宽 3—60s、与评测集不重复”的 47 题，
并且永远只进 train。

---

## 7. 已知限制（含未完成，别当已完成）

1. **没有人类 κ**：第二标注者是规则盲标器；κ 只能当“分歧探测器”，不能当质量证明。要可信数字必须做人工双标。
2. **gold 内容仍有一处真缺陷未修**：`ceqa-v06-0055`（长短各一条）证据窗偏紧，答案关键词在窗外；按纪律留给人改。
3. **`ceqa-v06-0092` 音频（166）与幻灯片（160）数值冲突未裁决**：需听 1 条原始音频。
4. **长集 TQ 时间基准**：已给派生字段，但 gold 答案文本仍是讲内秒；是否改写待负责人决定（动 30 条 gold）。
5. **官方 test 不干净**：`mooc_clip` 与 dev 的 `fudan_p1` 内容重合 92.8%；已给 group 切分，但历史数字仍用官方切分。
6. **只有一门课**：跨课程泛化、跨语言（繁体转写）泛化都未验证。
7. **页 OCR 覆盖不全**：11 个细页无 OCR；canonical 空间保留的 99 个细页里仍有部分 OCR 为空，CMQ 页可证性受限。
8. **短集场景页 29 页是 Mooc 自制幻灯片**，与复旦课件的页号不可比，两套页表不要混用。
9. **未做**：跨模态“画面必需性”的人工核验（CMQ 13 题缺 OCR 支撑只是自动标记）；术语一致性/错别字审校。

---

## 8. 复现

```powershell
cd "C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal"
$env:PYTHONPATH="backend;."

# 1) 审计（生成 eval/results/audit_v1/audit_report.md + audit.json）
backend\.venv\Scripts\python.exe eval\ceqa\audit_dataset.py

# 2) 页号口径基准（122 节点 + 等价映射 + 12 项自检）
backend\.venv\Scripts\python.exe data\ceqa\long_full\scripts\build_scenes_canonical.py --strict

# 3) v0_7 数据集 + 切分
backend\.venv\Scripts\python.exe data\ceqa\build_v0_7.py

# 4) 第二标注（盲标）+ κ
backend\.venv\Scripts\python.exe data\ceqa\annotation\build_second_pass.py
backend\.venv\Scripts\python.exe eval\ceqa\agreement.py

# 5) 弱标注扩充集过滤
backend\.venv\Scripts\python.exe data\ceqa\expanded\build_expanded_v2.py

# 6) 交付自检（40 项：文件齐全/行数/JSON 可解析/关键计数/自检全 PASS）
backend\.venv\Scripts\python.exe eval\results\audit_v1\verify_deliverables.py
```

依赖：Python 3.12 + numpy（仅 `agreement.py` 用），**无 sklearn/scipy/网络/付费 API**。

---

## 9. 文件清单

| 文件 | 说明 |
|---|---|
| `data/ceqa/ceqa_v0_7.jsonl` | 短集 240 题 + 审计元数据（**gold 未改**） |
| `data/ceqa/long/ceqa_long_v0_7.jsonl` | 长集 120 题 + 页候选/等价引用/时间基准 |
| `data/ceqa/splits_v0_7.json` | 官方切分快照 + 防泄漏 group 切分 + 泄漏实测 + 弱标注规则 |
| `data/ceqa/long_full/scenes_canonical.json` | **页号口径基准**：122 节点（23 粗 + 99 细） |
| `data/ceqa/long_full/page_equivalence.json` | 细↔粗等价映射（含重叠秒数、统计、自检、probe 核对） |
| `data/ceqa/long_full/scripts/build_scenes_canonical.py` | 上述两文件的构建脚本（`--validate-only` 可校验 schema） |
| `data/ceqa/build_v0_7.py` | v0_7 生成脚本（审计状态合成 + 时间基准派生） |
| `data/ceqa/annotation/second_pass.jsonl` | 第二标注（277 题，`annotator=agent_v2`，`verified=false`，AI 盲标） |
| `data/ceqa/annotation/build_second_pass.py` | 第二标注器（gold-blind 规则检索） |
| `data/ceqa/expanded/ceqa_expanded_v2.jsonl` | 弱标注扩充集 v2（47 题，仅 train） |
| `data/ceqa/expanded/ceqa_expanded_v2_report.json` | 459→47 的逐条淘汰记账 |
| `data/ceqa/expanded/build_expanded_v2.py` | 弱标注过滤脚本 |
| `eval/ceqa/audit_dataset.py` | 审计主脚本 |
| `eval/ceqa/agreement.py` | κ 计算（Po/Pe/κ/PABAK/CI） |
| `eval/results/audit_v1/audit_report.md` / `audit.json` | 审计报告 + 逐题机器可读结果 |
| `eval/results/audit_v1/manual_verdicts.json` | 63 条 unsupported 的逐条判读 |
| `eval/results/audit_v1/agreement.json` | κ 明细 |
| `eval/results/audit_v1/verify_deliverables.py` | 交付自检脚本（40 项断言，全 PASS） |
| `docs/ceqa/DATA_V0_7.md` | 本文件 |
| `docs/ceqa/ANNOTATION_AGREEMENT.md` | 一致性口径与结论 |

---

## 10. 变更记录

- **v0.7**（2026-11-13）：审计 360 题；发现并修复页号双写（181→122，变体 A）；
  逐条判读 63 条 unsupported（真错 0）；给出防泄漏 group 切分；第二标注 + κ；
  弱标注扩充 459→47；**gold 未改**。
- v0.6：新增 120 道长课题（fudan 5 讲拼接），题目与短集复旦部分一一对应。
- v0.5：短集 240 题（mooc + fudan 5 讲），split 按片段划分。
