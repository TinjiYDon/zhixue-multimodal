# long_full：页证据扩全片 + 后段检索探针

把长课程（`data/ceqa/long/`，p1→p6→p7→p8→p10 拼接，总长 **3897.09s ≈ 64.95 min**）的场景页证据
从「各讲前 300 秒」扩展到**全片**，并构造一个只评估检索/定位的**后段探针**。

> **限制先说**：`probe_late.jsonl` 是**自动构造的检索探针**——query 模板里嵌入了源 segment 的原话分句，
> 只用于评估检索召回（ECR）、时间定位（tIoU@0.3）与页定位（PageAcc@1），**不能用于答案质量/模型能力结论**。
> 所有数字以 `eval/results/long_probe/summary.md` 为准。

## 1. 目录与文件

| 路径 | 内容 |
|---|---|
| `media/lec_p{1,6,7,8,10}.mp4` | 5 讲完整视频（B 站 `BV1M24y1x7mM`，`-f 30016+30216`，360p，共 3897.1s） |
| `media_meta.json` | 每讲文件大小、ffprobe 时长、来源（含 2026-10-31 B 站 412 反爬回退说明） |
| `scenes_full.json` | **新增全片场景页 158 页**（page 100—257，每 25s 抽 1 帧，覆盖 3887s / 99.7%） |
| `scenes_full_union.json` | 原 23 页（page 7—29，各讲前 300s）+ 全片页（100—257），供原 120 题评测保持 page 可比 |
| `scenes_full_meta.json` | 页数 / 覆盖时长 / 覆盖率 / 每页秒数 / OCR 命中统计 |
| `probe_late.jsonl` | **后段检索探针 48 题**（FQ 16 / TQ 32；全部来自各讲 300s 之后） |
| `probe_meta.json` | 探针题量、分布、模板与限制说明 |
| `scripts/download_media.py` | 下载 5 讲完整视频（含本地 fallback，记录来源） |
| `scripts/build_scenes_full.py` | 每 25s 抽帧 + RapidOCR → scenes_full / union / meta |
| `scripts/build_probe_late.py` | 从 300s 之后的转写构造 probe_late.jsonl |

转写复用 `data/ceqa/long/transcripts/lec_pN.json` 与合并后的 `long_course.json`（607 段，完整 5 讲）。
评测时用 `--transcripts-dirs data/ceqa/long/transcripts` + 本目录的 `scenes_*.json`（不必复制转写）。

## 2. 页证据覆盖率（前 300s → 全片）

| 版本 | 页数 | page 范围 | 覆盖时长 | 覆盖率 | 平均每页 |
|---|---:|---|---:|---:|---:|
| 旧：`data/ceqa/long/scenes_long.json`（各讲前 300s） | 23 | 7—29 | 1469s | 37.7% | 63.9s |
| 新：`scenes_full.json`（全片每 25s 抽帧） | 158 | 100—257 | 3887s | 99.7% | 24.6s |
| 合计（union） | 181 | 7—29 + 100—257 | — | — | — |

- 每讲页数：lec_p1 32、lec_p6 51、lec_p7 36、lec_p8 11、lec_p10 28。
- OCR：**147/158 帧检出文字**（11 帧画面无可识别文字，页内要点回退为 ASR 抽取式概括）。
- 覆盖率非 100% 的原因：每讲首帧从 t≈2s 起（原片开头 0—2s 未覆盖，5 讲共约 10s）。
- 页内 `title/summary/bullets` 复用 `backend/app/services/scene_digest.py` 的
  `filter_content_ocr / make_title / make_summary / extractive_bullets`（OCR 噪声过滤 + ASR/OCR 抽取式概括），
  与原 `scenes.json` 的生成方式一致。

## 3. 后段检索探针（probe_late）

- **48 题**（FQ 16 / TQ 32），`split=test`，`clip=long_course`。
- 来源：每讲把 **[300s, 讲结尾]** 均分为 12 个 bin，每 bin 选信息量最高（去填充词后汉字多样性/长度最大）的一条转写 segment。
- lec_p8 只选到 **0 条**：p8 原始讲只有 269s（<300s），没有「300s 之后」的内容；因此探针覆盖 4 讲 ×12 = 48 题。
- 模板：
  - FQ：`课程在讲解「{X}」时，还说了什么？`，gold = 同 segment 的另一分句；
  - TQ：`课程在什么时候讲到「{X}」？`，gold = 该 segment 的绝对时间区间（讲偏移 + 局部时间，形如 `约 2072—2152 秒`）。
- evidence 时间 = 绝对时间（long_course 时间轴）；page = 覆盖该时间窗的 `scenes_full` 页（page ≥ 100）。
- 校验（`build_probe_late.py` 内置，构建时全部通过）：题量 40—60、id 唯一、证据时间落在对应讲的偏移区间内、
  page 存在于 scenes_full 且覆盖 evidence `t_start`、源 segment 不早于 300s。

## 4. 实际评测结果（2026-10-31）

数据：`eval/results/long_probe/`（逐题 results.jsonl；汇总 `summary.md`）。

### 4.1 页证据覆盖率

- 旧 `scenes_long.json`：**23 页 / page 7—29 / 覆盖 1469s = 37.7%**（仅各讲前 300s）
- 新 `scenes_full.json`：**158 页 / page 100—257 / 覆盖 3887s = 99.7% / 平均 24.6s 一页**
- 合计 union：181 页；158 帧中 147 帧 OCR 检出文字。

### 4.2 后段探针（48 题）结果

| 系统 | 设置 | ECR | tIoU@0.3 | PageAcc@1 | PageAcc@any（补） | 预测证据含页比例 |
|---|---|---:|---:|---:|---:|---:|
| b5_legacy | 旧页 | 0.854 | 85.4% | 0.0% | 0.0% | 29.2% |
| b5_legacy | 全片页 | 0.792 | 79.2% | 0.0% | **45.8%** | 41.0% |
| b5_llm_hybrid | 旧页 | 0.938 | 93.8% | 0.0% | 0.0% | 3.8% |
| b5_llm_hybrid | 全片页 | 0.958 | 89.6% | **66.7%** | **68.8%** | 69.0% |
| b4（离线字幕） | 旧页 / 全片页 | 0.938 / 0.938 | 93.8% / 93.8% | 0 / 0 | 0 / 0 | 0%（不产 page 证据） |

> `PageAcc@1` 是该仓库官方口径（只看第 1 条预测证据的 page）；b5_legacy 第 1 条常是 ASR 节点（page=None），
> 故其 @1 恒 0，这是度量假象。补充 `PageAcc@any`（任一证据页命中）与「预测证据含页比例」才反映页证据可用性。

### 4.3 结论

1. **页证据扩全片确实生效**：后段内容第一次拥有页级证据 —— b5_llm_hybrid PageAcc@1 0% → 66.7%，
   b5_legacy PageAcc@any 0% → 45.8%，引用页范围从 8—27（全在前 300s）变为 101—257（全片）。
2. **但检索/时间定位没有提升**：b5_llm_hybrid ECR 0.938 → 0.958（+0.02）、tIoU 93.8% → 89.6%（−4.2pp）；
   b5_legacy ECR/tIoU 0.854 → 0.792；b4 完全不变。探针 query 含原话片段，离线/混合检索已接近天花板，
   新增 OCR 节点还会轻微干扰融合排序 → **“页证据覆盖 ≠ 检索增益”**。
3. **原 120 题 + scenes_full 那组本轮未完成**（协调中在 6/120 被中断，按要求跳过）：页证据扩展对真实题集的影响未测；
   上一轮 120 题 b5_llm_hybrid（旧页）参照：test AnsAcc 25.5%、ECR 0.482、tIoU 0.145、PageAcc 36.4%。

## 5. 复现

```powershell
cd <repo R>
# 1) 视频（B 站 412 时脚本自动回退到本地同 BV/同格式副本，并在 media_meta.json 记录）
backend\.venv\Scripts\python.exe data/ceqa/long_full/scripts/download_media.py
# 2) 全片场景页（抽帧 + RapidOCR，约 3—5 分钟）
backend\.venv\Scripts\python.exe data/ceqa/long_full/scripts/build_scenes_full.py --every-sec 25
# 3) 后段探针
backend\.venv\Scripts\python.exe data/ceqa/long_full/scripts/build_probe_late.py
```

评测（每次运行前显式设置 API endpoint/model/key；不要打印 key）：

```powershell
# 探针：旧页证据 vs 全片页证据
python eval/run_ceqa.py --dataset data/ceqa/long_full/probe_late.jsonl --systems b5_legacy,b4 `
  --scenes data/ceqa/long/scenes_long.json --transcripts-dirs data/ceqa/long/transcripts `
  --out eval/results/long_probe/offline_old --judge rule --seed 42
python eval/run_ceqa.py --dataset data/ceqa/long_full/probe_late.jsonl --systems b5_legacy,b4 `
  --scenes data/ceqa/long_full/scenes_full.json --transcripts-dirs data/ceqa/long/transcripts `
  --out eval/results/long_probe/offline_new --judge rule --seed 42
python eval/run_ceqa.py --dataset data/ceqa/long_full/probe_late.jsonl --systems b5_llm_hybrid `
  --scenes data/ceqa/long/scenes_long.json --transcripts-dirs data/ceqa/long/transcripts `
  --out eval/results/long_probe/old_scenes_llm --judge rule --seed 42
# 单进程长跑被外部中断，故 full_scenes_llm 用 2 个 24 题 chunk 跑完后合并（_full_llm_chunk1/2）
python eval/run_ceqa.py --dataset data/ceqa/long_full/probe_late.jsonl --systems b5_llm_hybrid `
  --scenes data/ceqa/long_full/scenes_full.json --transcripts-dirs data/ceqa/long/transcripts `
  --out eval/results/long_probe/full_scenes_llm --judge rule --seed 42
# （未完成）原 120 题 + 页证据扩全片（union 保持 page 可比）
python eval/run_ceqa.py --dataset data/ceqa/long/ceqa_long.jsonl --systems b5_llm_hybrid `
  --scenes data/ceqa/long_full/scenes_full_union.json --transcripts-dirs data/ceqa/long/transcripts `
  --out eval/results/long_probe/q120_union --judge rule --seed 42
```

结果分析：`eval/results/long_probe/summary.md`。

## 6. 已知限制

1. **探针不是真实题目**：query 含原话片段，FQ 的「还说了什么」常是相邻分句，语义质量一般；AnsAcc 仅供参考，主看 ECR/tIoU/PageAcc。
2. **p8 无后段探针**：该讲本身只有 4.5 分钟。
3. **页证据来自抽帧 OCR**：字幕型画面能得到较好的 ocr_text；纯口述段落的页内要点来自 ASR 概括，
   因此「页证据」不是纯视觉证据，与原 scenes.json 的构造方式一致，比较时需注意。
4. **每 25s 一页**：页时间窗 ~25s，时间定位粒度与 tIoU@0.3 的匹配窗口一致但比原 300s 级页更细。
5. 视频因 B 站 2026-10-31 起对匿名请求返回 HTTP 412，本次部分/全部由同 BV、同格式（30016+30216）的本地副本回退得到，
   ffprobe 时长与转写 JSON 的 duration 一致（误差 < 0.01s）。
