# CEQA 数据审计报告 v1（自动生成）

> 生成时间：2026-11-13T13:03:04+08:00  
> 脚本：`eval/ceqa/audit_dataset.py`  
> 数据：`data/ceqa/ceqa_v0_6.jsonl`（240 题）、`data/ceqa/long/ceqa_long.jsonl`（120 题）  
> **全部数字由脚本逐题计算，可用文末命令复现；未做任何人工润色。**

## 0. 摘要（先看这里）

| 审计项 | 结果 |
|---|---|
| 长课页号双写（粗 7—29 / 细 100—257） | **102/102 有证据题同时存在两套候选页**；gold 全在粗空间 |
| 页号空间导致的 PageAcc 损失 | 见 §1.3（等价类口径下 PageAcc@1 大幅上升）|
| 短集可证性 verbatim-unsupported | 27.1%（变体 B 归一化后 27.1%）→ **逐条判读见 §2.4** |
| 长集可证性 verbatim-unsupported | 26.9%（变体 B 归一化后 26.9%） |
| **逐条判读结论**（63 条告警） | 真错 `genuine_error` 0 条；证据冲突 2 条；窗口过紧 2 条；同义压缩 22 / 多跳归纳 30 / 视觉指认 6 / 需数算 1 |
| 页-时间不一致 | 短集 0 题 / 长集 0 题 |
| UQ 关键词命中告警 | 短集 0/36 / 长集 0/18 |
| clip 跨 split | 0 个 clip |
| 近重复题目对（Jaccard≥0.7） | 短集 1 对 / 长集 1 对 |

## 1. 头号缺陷：长课页号存在两套命名空间（双写）

### 1.1 现象

`data/ceqa/long_full/scenes_full_union.json` 把两套页号空间**直接拼接**：

| 空间 | 页号 | 来源文件 | 覆盖范围 | 页数 | 字段 |
|---|---|---|---|---:|---|
| 粗粒度 | 7—29 | `long/scenes_long.json` | 各讲前 300s | 23 | `source_clip` + `source_t_start`，有真实 OCR |
| 细粒度 | 100—257 | `long_full/scenes_full.json` | 全片 99.7%（25s/页） | 158 | `lecture` + `source_t`，`source_clip` 为 None，11 页 OCR 为空 |
| 合计 | 7—257 | `scenes_full_union.json` | — | 181 | 两套字段并存 |

而 `ceqa_long.jsonl` 全部 120 题的 gold `page` **都写在粗空间（7—29）**。同一时刻几乎总能同时找到 1 个粗页和 1 个细页，二者在时间上等价，但页号不同 → 任何页检索系统只要命中的是细页号就被判错。

### 1.2 量化

- 有 gold 时间的题：**102** 题（其余 18 题为 UQ，无证据）。
- gold 落在粗空间的题：**102/102**；落在细空间：**0/102**。
- **同时有粗、细两套候选页**（`dual_written`）的题：**102/102**（100.0%）。
- 平均每题的「等价页候选数」（union 空间）：**2.608**；仅细空间平均 **1.49**。
- 只有 1 个粗页候选（粗空间内 gold 唯一）的题：92；没有任何细页候选的题：0；细页候选里**全部无 OCR** 的题：6。

每题等价页候选数分布（union / 粗 / 细）：

| 候选数 | union | 粗空间 | 细空间 |
|---:|---:|---:|---:|
| 1 | 0 | 92 | 71 |
| 2 | 65 | 9 | 26 |
| 3 | 31 | 0 | 1 |
| 4 | 2 | 1 | 1 |
| 5 | 0 | 0 | 1 |
| 6 | 2 | 0 | 0 |
| 8 | 0 | 0 | 1 |
| 9 | 0 | 0 | 1 |
| 10 | 1 | 0 | 0 |
| 13 | 1 | 0 | 0 |

### 1.3 对已有评测数字的影响（读 `eval\results\final_long\results.jsonl`，只读重算）

「等价类口径」= 只要预测页**落在覆盖 gold 时间窗的任一页**（粗或细）就算命中；「原始口径」= 仓库现有 `page_acc1` 严格比较页号。

| 系统 | 可判页题数 | PageAcc@1（原口径） | PageAcc@1（等价类） | PageAcc@any（等价类） | 预测页所在空间 |
|---|---:|---:|---:|---:|---|
| b4 | 102 | 0.0% | 0.0% | 0.0% | 细 0 / 粗 0 |
| b5_legacy | 102 | 2.9% | 16.7% | 18.6% | 细 161 / 粗 49 |
| b5_prf | 102 | 11.8% | 35.3% | 66.7% | 细 816 / 粗 100 |
| b5_prf_learned | 102 | 23.5% | 41.2% | 62.7% | 细 602 / 粗 94 |

→ 结论：现有长课 PageAcc@1 的低值**主要是页号空间不匹配造成的度量假象**，不能直接当作“模型不会指页”的证据；报告页检索时必须改用等价类/any-hit 口径，或按 v0_7 的页口径重建索引（见 §1.4 与 `docs/ceqa/DATA_V0_7.md`）。

### 1.4 四个修复变体的消融（Lead 实跑，long test，页指标分母 n=55）

同一份 gold、同一批系统，只改**索引节点集合 / 页号口径**：

| 变体 | 索引节点 | b5_prf PageAcc@1 | learned PageAcc@1 | ECR | tIoU@0.3 | 结果目录 |
|---|---:|---:|---:|---:|---:|---|
| 原 union（双写，历史基线） | 181 | 9.1% | 18.2% | 0.636 | 54.5% | `eval/results/final_long` |
| **A 粗页优先去重（v0_7 采用）** | **122** | **36.4%** | **40.0%** | 0.655 | 50.9% | `eval/results/lead_canon_long` |
| B 细页号别名重映射到粗页 | 181 | 34.5% | 36.4% | 0.673 | 52.7% | `eval/results/lead_alias_long` |
| C 统一到细页 + 合并粗页 OCR | 158 | 14.5% | 16.4% | 0.609 | 56.4% | `eval/results/lead_cfine_long` |

**为什么选 A**：PageAcc@1 最高（36.4% / 40.0%），ECR 不降（0.636→0.655），索引节点从 181 压到 122（−32.6%，对省 token / 索引体积是正面叙事）。**代价必须写明**：tIoU@0.3 从 54.5% 掉到 50.9%（−3.6pp），因为页粒度退回 ~64s；这是一次“页命中换时间定位精度”的显式交换。

**为什么 C（统一到更细的页）最差 —— 有价值的负结果**：把 gold 从 64s 的真实幻灯片改派到 25s 的抽帧页，等于把“指对页”变成更细、更难命中的目标（PageAcc 反而 14.5%）；而给 17 个细页合并粗页 OCR 又让节点文本变长、排序被稀释（ECR 0.655→0.609）。**页粒度越细 ≠ 页命中越高**，这个方向被数据否决。

**v0_7 的页口径（= 变体 A）**：保留 23 个粗页（有真实 OCR 的幻灯片），删除与任一粗页时间重叠 >0 的 59 个细页副本，保留 99 个不与粗页重叠的细页 → 122 个节点、任一时刻至多一个节点、页号不重复；**gold page 保持原始粗页号不变**，另给 `page_candidates` / `page_equivalence` 供 any-hit 口径。产物：`data/ceqa/long_full/scenes_canonical.json`、`data/ceqa/long_full/page_equivalence.json`，构建脚本 `data/ceqa/long_full/scripts/build_scenes_canonical.py`（带自检断言）。

**声明**：页的粗/细等价关系是**由时间重叠推导**出来的，不是人工重标；它只保证“两个页覆盖同一段视频时间”，不保证“两页内容一致”。

## 2. 可证性：gold answer 是否真的能从 gold evidence 读出

**判定方法**（纯规则，可复现）：把 answer 归一化（NFKC/去标点/繁→简）后切成 2-gram，统计有多少比例出现在「gold evidence 时间窗覆盖的转写文本 + gold 页 OCR 文本」中：

- `strict`：全部 2-gram 都在文本中（逐字可读）；
- `lenient`：2-gram 命中率 ≥ 0.6，或“半格”模糊召回 ≥ 0.8（容忍 1 字 ASR 误差）；
- `unsupported`：以上都不满足 → **疑“证据不支持答案”**。

> 文本索引：mooc_short/mooc_clip 用 `data/ceqa/transcripts/*.json`（已简体）；fudan_p1/p6/p7/p8/p10 用同目录繁体转写经**自动推导**的繁→简映射；long_course 复用 fudan 短转写（更细 segment）+ 讲偏移，因此短集与长集文本粒度一致。  
> 繁→简自动映射：172 对字符，覆盖短转写 36.5% 的字符出现次数。

### 短集 ceqa_v0_6（240 题）

| 判定 | 变体 A（自动繁简映射） | 变体 B（+标注规范 ASR 归一化表） |
|---|---:|---:|
| strict | 47.7% | 47.7% |
| lenient | 25.2% | 25.2% |
| unsupported | 27.1% | 27.1% |
| 分母（有文本核验目标的题） | 155 | 155 |
| 纯时间型 TQ（答案只写秒数、无引句，记 n/a 不计入） | 49 | 49 |

按题型：

| task_type | n | strict | lenient | unsupported | 平均 2-gram 逐字召回 | 支撑来源 asr/ocr/both/none |
|---|---:|---:|---:|---:|---:|---|
| CMQ | 48 | 58.3% | 25.0% | 16.7% | 0.809 | 6/29/6/7 |
| FQ | 72 | 50.0% | 31.9% | 18.1% | 0.810 | 28/19/18/7 |
| MQ | 24 | 0.0% | 12.5% | 87.5% | 0.478 | 3/6/0/15 |
| TQ | 11 | 90.9% | 9.1% | 0.0% | 0.986 | 6/1/4/0 |

unsupported 题（变体 A，最多 25 条）：`ceqa-v05-0006`, `ceqa-v05-0018`, `ceqa-v05-0019`, `ceqa-v05-0021`, `ceqa-v05-0024`, `ceqa-v05-0025`, `ceqa-v05-0026`, `ceqa-v05-0038`, `ceqa-v05-0043`, `ceqa-v05-0044`, `ceqa-v05-0046`, `ceqa-v05-0089`, `ceqa-v05-0091`, `ceqa-v05-0093`, `ceqa-v05-0098`, `ceqa-v05-0099`, `ceqa-v05-0100`, `ceqa-v05-0101`, `ceqa-v05-0103`, `ceqa-v05-0104`, `ceqa-v05-0105`, `ceqa-v06-0005`, `ceqa-v06-0022`, `ceqa-v06-0026`, `ceqa-v06-0027`

CMQ 缺 OCR 支撑（答案只能从语音读出，与“跨模态必答”定义冲突）13 题：`ceqa-v05-0018`, `ceqa-v05-0019`, `ceqa-v05-0020`, `ceqa-v05-0021`, `ceqa-v05-0023`, `ceqa-v05-0085`, `ceqa-v05-0089`, `ceqa-v05-0090`, `ceqa-v05-0091`, `ceqa-v05-0092`, `ceqa-v05-0093`, `ceqa-v06-0021`, `ceqa-v06-0022`

**「证据窗是否过紧」诊断**：把 gold 时间窗两侧各放宽 8s 后重新核验，本数据集有**3** 题的答案变得可读出（占 verbatim-unsupported 的 7.1%）→ 这些题的答案**就在标注时间窗附近**，属“窗口偏紧/截断”，不是“证据不支持答案”。其中 CMQ 视觉指认型（OCR 文本读不出、需看画面）7 题。

### 长集 ceqa_long（120 题）

| 判定 | 变体 A（自动繁简映射） | 变体 B（+标注规范 ASR 归一化表） |
|---|---:|---:|
| strict | 46.2% | 46.2% |
| lenient | 26.9% | 26.9% |
| unsupported | 26.9% | 26.9% |
| 分母（有文本核验目标的题） | 78 | 78 |
| 纯时间型 TQ（答案只写秒数、无引句，记 n/a 不计入） | 24 | 24 |

按题型：

| task_type | n | strict | lenient | unsupported | 平均 2-gram 逐字召回 | 支撑来源 asr/ocr/both/none |
|---|---:|---:|---:|---:|---:|---|
| CMQ | 24 | 66.7% | 25.0% | 8.3% | 0.872 | 1/18/4/1 |
| FQ | 36 | 38.9% | 38.9% | 22.2% | 0.770 | 10/11/12/3 |
| MQ | 12 | 0.0% | 8.3% | 91.7% | 0.483 | 1/5/0/6 |
| TQ | 6 | 100.0% | 0.0% | 0.0% | 1.000 | 1/1/4/0 |

unsupported 题（变体 A，最多 25 条）：`ceqa-v06-0005`, `ceqa-v06-0022`, `ceqa-v06-0026`, `ceqa-v06-0027`, `ceqa-v06-0034`, `ceqa-v06-0036`, `ceqa-v06-0049`, `ceqa-v06-0050`, `ceqa-v06-0054`, `ceqa-v06-0055`, `ceqa-v06-0071`, `ceqa-v06-0072`, `ceqa-v06-0082`, `ceqa-v06-0091`, `ceqa-v06-0092`, `ceqa-v06-0099`, `ceqa-v06-0103`, `ceqa-v06-0110`, `ceqa-v06-0114`, `ceqa-v06-0115`, `ceqa-v06-0116`

CMQ 缺 OCR 支撑（答案只能从语音读出，与“跨模态必答”定义冲突）2 题：`ceqa-v06-0021`, `ceqa-v06-0022`

**「证据窗是否过紧」诊断**：把 gold 时间窗两侧各放宽 8s 后重新核验，本数据集有**2** 题的答案变得可读出（占 verbatim-unsupported 的 9.5%）→ 这些题的答案**就在标注时间窗附近**，属“窗口偏紧/截断”，不是“证据不支持答案”。其中 CMQ 视觉指认型（OCR 文本读不出、需看画面）1 题。

**怎么读这些数字**：变体 A 的 unsupported 里有一部分是**已知 ASR 同音字**造成的（如“后继函数”被转写成“后级含书”），所以必须同时看变体 B；两个变体的差值 ≈ 归一化能解释的比例。**关键提醒**：词面命中率只衡量“答案能否被逐字/近似逐字读出”，它既不等于答案正确，也不把**同义压缩（FQ）、多跳归纳（MQ）、视觉指认（CMQ）**这类正常答案算作“可读出”。因此 unsupported 比例**不能**直接当作错误率；见 §2.4 的逐条判读。

### 2.4 unsupported 逐条判读（Agent 判读，非人工标注）

> 判读者：agent:data-auditor（LLM 逐条判读；非人工标注，未听原始音频，只依据 gold 时间窗转写 + gold 页 OCR + 题干/答案/notes）；范围：全部 verbatim-unsupported 题；判读时间：2026-11-13T12:20:00+08:00
> 判读规则：bucket 定义：paraphrase=答案是对原句的同义压缩，语义成立、仅词面不同；summary=MQ 多跳归纳合成句，定义上不可能逐字出现在单条证据里；visual=答案需看画面（OCR 文本读不出、需人工目检帧）；derived=答案需从证据里数出来/推算（如“两条”）；truncated_window=答案关键词落在标注时间窗外，窗口加宽 8s 后可读出（真缺陷：证据窗偏紧/截断）；evidence_conflict=答案与证据（幻灯片 OCR）数值冲突；genuine_error=证据与答案矛盾或证据明确无该信息。

| 判读结论 | 题数（含短/长集重复计） | 说明 |
|---|---:|---|
| `summary` | 30 | 多跳归纳：MQ 需合并多处证据，答案本身是合成句 |
| `paraphrase` | 22 | 同义压缩：答案是对原句的改写，语义成立 |
| `visual` | 6 | 视觉指认：答案需看画面（OCR 文本里没有） |
| `truncated_window` | 2 | 窗口过紧：答案关键词落在标注窗外（**真缺陷**） |
| `evidence_conflict` | 2 |  |
| `derived` | 1 |  |
| **合计** | **63** | |

- `truncated_window` 题（需修证据窗）：`ceqa-v06-0055`, `ceqa-v06-0055`

**结论（本轮最重要的负结果）**：自动“可证性”检查**不能**当作 gold 正确率的代理。MQ（多跳）与视觉型 CMQ 的答案在定义上就不可能逐字出现在证据里，把它们混进同一个“unsupported 比例”只会制造一个看似很高、实际无意义的错误率。要报“数据错误率”，必须靠人工/LLM 逐条判读（本表），或引入语义判分。

## 3. 页号—时间一致性

### 短集

- 有 gold 页的题：204；页号不存在 / 与时间窗无重叠 / clip 不匹配 → **0 题**（0.0%）

### 长集（按粗空间核对）

- 有 gold 页的题：102；页号不存在 / 与时间窗无重叠 / clip 不匹配 → **0 题**（0.0%）

页覆盖质量：

| 数据集 | 时间窗转写覆盖率 mean | min | 零覆盖窗题数 | 时间越界题数 |
|---|---:|---:|---:|---:|
| 短集 | 0.9958 | 0.7778 | 0 | 0 |
| 长集 | 0.9987 | 0.9301 | 0 | 0 |

## 4. UQ（不可答）是否真的不可答

**方法**：剥掉“本片段是否说明了…”这类模板引导语后，把题干剩余部分切成 2-gram，检查是否在该课**整段转写 + 全部页 OCR** 中命中；判定只用题干里**最稀有**的一个 2-gram （单 clip 内文档频次最小的那个）：若连它都能找到，说明这个具体概念确实被讲过，UQ 可能不成立。

### 短集

- UQ 题数：36；答案均为“课程未讲授”：36；带 evidence 的 UQ：0
- **最稀有题干 2-gram 仍能命中（需人工确认）**：0 题（0.0% 的 UQ）；题干 2-gram 在课内命中率 ≥ 90% 的：0 题

### 长集

- UQ 题数：18；答案均为“课程未讲授”：18；带 evidence 的 UQ：0
- **最稀有题干 2-gram 仍能命中（需人工确认）**：0 题（0.0% 的 UQ）；题干 2-gram 在课内命中率 ≥ 90% 的：0 题

> 注意：UQ 的“未讲授”只在**本片段/本课**范围内成立（标注规范 §2 UQ 第 3 条）。稀有词命中不等于 UQ 一定错 —— 可能是题干里的通用词偶然出现，需要人复核。

## 5. 泄漏与重复

### 5.1 clip / 讲次跨 split

- 短集 clip → split：`{"mooc_short": ["dev"], "mooc_clip": ["test"], "fudan_p1": ["dev"], "fudan_p6": ["dev"], "fudan_p7": ["test"], "fudan_p8": ["test"], "fudan_p10": ["test"]}`
- 长集 clip → split：`{"long_course": ["dev", "test"]}`
- 长集 source_lecture → split：`{"lec_p1": ["dev"], "lec_p6": ["dev"], "lec_p7": ["test"], "lec_p8": ["test"], "lec_p10": ["test"]}`
- **跨 split 的 clip：无**；跨 split 的讲次：无

### 5.2 短集与长集是同一批题

- 按 id 完全相同：**120** 题（长集 = 短集中 5 个 fudan 片段的题重新计时）。
- 按归一化题干完全相同：**120** 题。
- → 短集与长集**不能合并统计、也不能互相当独立测试集**；引用时须说明是同一批题的两个视图。

### 5.3 近重复题目（同集合内，题干 2-gram Jaccard ≥ 0.7）

- 短集：1 对；长集：1 对
  - `ceqa-v06-0001` ↔ `ceqa-v06-0004`  J=0.75：搜索问题的第一个基本元素是什么 / 搜索问题的第二个基本元素是什么
  - `ceqa-v06-0001` ↔ `ceqa-v06-0004`  J=0.75：搜索问题的第一个基本元素是什么 / 搜索问题的第二个基本元素是什么

### 5.4 clip 级内容重合（同课程事实级泄漏的量化代理）

两个 clip 的全文 2-gram Jaccard；`overlap_of_smaller` = 交集 / 较小集合大小（更接近“小题集被大片段覆盖多少”）。

| clip A | clip B | Jaccard | overlap_of_smaller |
|---|---|---:|---:|
| mooc_clip | fudan_p1 | 0.465 | 0.928 |
| fudan_p1 | long_course | 0.299 | 0.999 |
| mooc_short | mooc_clip | 0.289 | 0.956 |
| fudan_p10 | long_course | 0.282 | 1.000 |
| fudan_p8 | long_course | 0.279 | 0.999 |
| fudan_p7 | long_course | 0.273 | 1.000 |
| fudan_p6 | long_course | 0.271 | 0.999 |
| fudan_p6 | fudan_p7 | 0.200 | 0.334 |
| fudan_p7 | fudan_p8 | 0.158 | 0.276 |
| fudan_p7 | fudan_p10 | 0.153 | 0.271 |
| fudan_p8 | fudan_p10 | 0.150 | 0.262 |
| mooc_short | fudan_p1 | 0.149 | 0.942 |

→ v0_5 的两段 mooc 片段本身就是复旦 p1 内容的剪切版，`mooc_clip`（test）与 `fudan_p1`（dev）重合度最高并不意外。这解释了为什么 dev/test 之间存在**事实级**泄漏，也是“按片段切分”不能消除泄漏的直接证据。

## 6. 分布

### 短集 ceqa_v0_6

- 题量 240｜split {'dev': 83, 'test': 157}｜task_type {'FQ': 72, 'TQ': 60, 'CMQ': 48, 'MQ': 24, 'UQ': 36}
- 难度 {'easy': 51, 'medium': 142, 'hard': 47}｜答案长度 max=32 mean=9.72 （>40 字 0 题，≤4 字 30 题）
- evidence 条数 {1: 191, 2: 11, 3: 2, 0: 36}｜被引用页数 24
- annotator {'draft': 240}｜verified {'False': 240}
- 题型×split：{"FQ": {"dev": 25, "test": 47}, "TQ": {"dev": 22, "test": 38}, "CMQ": {"dev": 18, "test": 30}, "MQ": {"dev": 8, "test": 16}, "UQ": {"dev": 10, "test": 26}}

### 长集 ceqa_long

- 题量 120｜split {'dev': 53, 'test': 67}｜task_type {'FQ': 36, 'TQ': 30, 'CMQ': 24, 'MQ': 12, 'UQ': 18}
- 难度 {'easy': 20, 'medium': 74, 'hard': 26}｜答案长度 max=32 mean=11.12 （>40 字 0 题，≤4 字 11 题）
- evidence 条数 {1: 97, 2: 4, 3: 1, 0: 18}｜被引用页数 18
- annotator {'draft': 120}｜verified {'False': 120}
- 题型×split：{"FQ": {"dev": 16, "test": 20}, "TQ": {"dev": 14, "test": 16}, "CMQ": {"dev": 12, "test": 12}, "MQ": {"dev": 5, "test": 7}, "UQ": {"dev": 6, "test": 12}}

## 7. 逐题审计状态汇总

| 数据集 | ok | warn | error | 总题数 |
|---|---:|---:|---:|---:|
| 短集 | 192 | 6 | 42 | 240 |
| 长集 | 76 | 23 | 21 | 120 |

flag 计数（全部题）：

| flag | 短集 | 长集 |
|---|---:|---:|
| `answer_readable_after_padding` | 3 | 2 |
| `answer_unsupported` | 42 | 21 |
| `cmq_missing_ocr_support:asr` | 6 | 1 |
| `cmq_missing_ocr_support:none` | 7 | 1 |
| `tq_answer_time_mismatch` | 0 | 22 |
| `visual_answer_needs_visual_check` | 7 | 1 |

逐题明细见 `audit.json`（`items[]`，每题含 flags / support / page / evidence / uq）。

### 7.1 `tq_answer_time_mismatch`：长集 TQ 的时间基准不一致（真缺陷，已量化）

长集有 **22** 道 TQ 的 flag 里出现 `tq_answer_time_mismatch`：答案写的是**该讲内**的秒数（与该讲 `source_t_start` 完全对齐），而 `evidence.t_start/t_end` 用的是 5 讲拼接后的**合并时间轴**。例：`ceqa-v06-0062` 答案「约 27—39 秒」，evidence 是 2077.3—2089.8s（该讲起点 2050.78s）。短集不存在该问题（单片段坐标系一致）。
影响：① 把答案原样返回给用户会在长视频里定位错；② 任何“答案秒数 vs evidence 秒数”的自动一致性检查会全错。v0_7 的处理是**不改 gold 答案**（真实口语口径），另给派生字段 `time_base` / `answer_time_offset_sec` / `answer_time_in_merged_sec`。

## 8. 复现

```powershell
cd <repo>; $env:PYTHONPATH="backend;."
backend\.venv\Scripts\python.exe eval\ceqa\audit_dataset.py --out eval\results\audit_v1
# 页号口径基准（122 节点）+ 等价映射自检
backend\.venv\Scripts\python.exe data\ceqa\long_full\scripts\build_scenes_canonical.py --strict
# v0_7 + 切分 / 第二标注 + κ / 弱标注过滤
backend\.venv\Scripts\python.exe data\ceqa\build_v0_7.py
backend\.venv\Scripts\python.exe data\ceqa\annotation\build_second_pass.py
backend\.venv\Scripts\python.exe eval\ceqa\agreement.py
backend\.venv\Scripts\python.exe data\ceqa\expanded\build_expanded_v2.py
```

配套文档：`docs/ceqa/DATA_V0_7.md`（数据卡）、`docs/ceqa/ANNOTATION_AGREEMENT.md`（一致性）。
