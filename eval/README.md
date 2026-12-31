# CEQA 评测脚手架（zhixue-multimodal）

CEQA（Chinese Classroom Evidence QA）中文课堂证据问答评测。本目录只依赖 `backend/.venv`（httpx/numpy 已有），**不修改** `backend/` 下任何文件，只 `import` 其服务；默认不联网。

当前状态（2026-10-29）：

- ✅ **B4_plain_rag**、**B5_ecca（ECG 校准拒答）**、**B5_legacy_cmtei（中期版 CMTEI 作答）** 已跑通。
- ✅ **B1_video_mllm / B5_llm_cmtei / B5_llm_hybrid / B5_llm_hybrid_rr** 已在配好 API Key 的环境跑通（结果见 `results/pilot60_api/`、`results/pilot60_api_v3/`、`results/pilot60_hybrid/`、`results/v06_test_hybrid/`、`results/pilot60_rerank_test2/`）。
- ✅ **混合检索（词法+向量）**：`ceqa/retrieval.py` 的 `HybridIndex`（ASR 段 + 完整 OCR 场景页、IDF 词法分 + text-embedding-v3 向量分融合、top-8 + 邻居扩展），供 `B5_llm_hybrid` 使用；向量语料缓存到 `eval/cache/emb/`。
- ✅ **交叉重排（LLM listwise）**：`retrieval.LLMReranker`（hybrid top-20 → LLM 输出排序 JSON → top-8，失败降级原序），供 `B5_llm_hybrid_rr` 使用；pilot 初步结果见 `results/pilot60_rerank_test2/`（v0.6 全量与长课程重排按优先级未跑）。
- ⏭️ **B2/B3** 未请求或按约定 SKIP（summary 中写明原因，不参与统计）。
- 结果：`results/mini/`（6 题夹具）、`results/pilot/`（pilot60）、`results/v05/`（全量 120 题）、`results/pilot60_hybrid/`（B1/B5_LLM/B5_LLM_HYBRID 同题对比）。
- 首轮发现：ECG 默认阈值 `τ1=0.45/τ2=0.35` 在教学片段上**过度拒答**（pilot60 test 可答误拒率 89.5%），阈值需在 dev 上拟合并到 test 复核（见下文「B5 阈值校准」）。

---

## 目录结构

```
eval/
├─ __init__.py
├─ README.md                  # 本文件
├─ run_ceqa.py                # CLI：跑评测 / --recompute 重算 summary
├─ run_pilot.ps1              # 一键：单元测试 + mini + pilot + v05（Windows）
├─ ceqa/
│  ├─ __init__.py
│  ├─ dataset.py              # JSONL 加载/校验/过滤（id 唯一、枚举、UQ 无 evidence）
│  ├─ metrics.py              # 归一匹配/char-F1/tIoU/PageAcc/ECR/CitP/拒答/ECE/延迟
│  ├─ stats.py                # McNemar 精确二项、bootstrap 95% CI、Holm–Bonferroni
│  ├─ providers.py            # OfflineTemplateProvider / OpenAICompatibleProvider / Judge
│  ├─ systems.py              # B1—B5、B5_legacy、B5_LLM、B5_LLM_HYBRID、B5_LLM_HYBRID_RR 适配器；clip 素材解析 + timeline/索引
│  ├─ retrieval.py            # HybridIndex：词法(IDF 2-4gram)+向量(text-embedding-v3) 混合检索、邻居扩展、向量缓存；LLMReranker：listwise 重排
│  ├─ report.py               # results.jsonl → summary.md（按 split、分任务、分片段、配对检验）
│  └─ calibrate.py            # （可选）B5 τ 在 dev 上的网格拟合，输出 backend 可加载的 JSON
├─ cache/emb/<clip>.json      # embedding 语料向量缓存（按 text hash；已加入 .gitignore，不提交）
├─ tests/
│  ├─ fixture_mini.jsonl      # 6 题自造迷你夹具（覆盖 FQ/TQ/CMQ/MQ/UQ）
│  └─ test_units.py           # 14 项纯离线单元测试
└─ results/
   ├─ mini/{results.jsonl,summary.md,run_meta.json}
   ├─ pilot/{results.jsonl,summary.md,run_meta.json}
   ├─ v05/{results.jsonl,summary.md,run_meta.json}
   ├─ pilot_taudfit/{...}      # 预跑：pilot60 dev 拟合 τ 后在 pilot60 test 上复评
   ├─ pilot60_hybrid/{...}     # B1 / B5_LLM / B5_LLM_HYBRID 同题对比（pilot60_v06，60 题）
   ├─ v06_test_hybrid/{...}    # 同三系统在 ceqa_v0_6 test 157 题上的全量确认
   ├─ pilot60_rerank_test2/{...}  # 有效：b5_llm_hybrid_rr 单系统补跑（pilot60_v06 test 39；embedding ok）
   ├─ pilot60_rerank_test/{...}   # 配置失误对照：缺 ZHIXUE_EMBED_MODEL → 降级纯词法
   └─ calib/b5_tau_pilot60_dev.json   # dev-only τ 网格拟合结果（backend 可加载）
```

---

## 快速开始

> 所有命令在仓库根目录 `R` 下执行；`run_ceqa.py` 会自己把 `R` 与 `R/backend` 插入 `sys.path`，因此不需要改仓库配置。
> Python：`R\backend\.venv\Scripts\python.exe`（Windows PowerShell 用 `&` 调用）。

### 0. 自检（无网络）

```powershell
$PY = ".\backend\.venv\Scripts\python.exe"
& $PY -m pytest eval/tests -q          # 14 passed
```

### 1. mini 夹具（6 题，验证全链路）

```powershell
& $PY eval/run_ceqa.py `
  --dataset eval/tests/fixture_mini.jsonl `
  --systems b1,b2,b3,b4,b5,b5_legacy `
  --out eval/results/mini --seed 42
```

### 2. pilot60（正式 pilot）

```powershell
& $PY eval/run_ceqa.py `
  --dataset data/ceqa/ceqa_pilot60.jsonl `
  --systems b1,b2,b3,b4,b5,b5_legacy `
  --out eval/results/pilot --seed 42
```

### 3. 全量 CEQA v0.5（120 题）

```powershell
& $PY eval/run_ceqa.py `
  --dataset data/ceqa/ceqa_v0_5.jsonl `
  --systems b1,b2,b3,b4,b5,b5_legacy `
  --out eval/results/v05 --seed 42
```

### 4. 只重算 summary（不重跑系统）

```powershell
& $PY eval/run_ceqa.py --recompute --out eval/results/pilot
```

### 5. 一键（Windows）

```powershell
.\eval\run_pilot.ps1                 # 单元测试 + mini + pilot + v05
.\eval\run_pilot.ps1 -Mode pilot     # 只跑 pilot60
.\eval\run_pilot.ps1 -Mode mini -Tests
```

---

## 数据格式（`data/ceqa/*.jsonl`）

每行一题（UTF-8，允许额外字段）：

```json
{"id":"ceqa-v05-0001","clip":"mooc_short","course_title":"...","task_type":"FQ",
 "question":"...","answer":"...","evidence":[{"t_start":0.0,"t_end":6.04,"page":1}],
 "answerable":true,"difficulty":"easy","split":"dev","annotator":"draft",
 "verified":false,"notes":"..."}
```

- `task_type ∈ {FQ, TQ, CMQ, MQ, UQ}`；`split ∈ {dev, test}`；`UQ` 必须 `answerable=false` 且 `evidence=[]`。
- 时间单位统一为**所属 clip 内秒**；`page` 可选，来自 `data/ceqa/scenes.json`。
- 硬校验失败（JSON 不可解析、id 重复、枚举非法、时间非法、UQ 带 evidence）会中止并报错；软问题（非 UQ 无 evidence、`verified=false`、`answerable` 与类型不一致）作为 warning 记录到 `run_meta.json`。

素材解析（`systems.AssetResolver`，按优先级）：

1. 题内嵌 `cues`/`segments`（便于自包含夹具）；
2. `--transcripts-dirs` / `CEQA_TRANSCRIPTS_DIR` / `R/data/ceqa/transcripts/` / `~/Documents/deepseek-harness/default-workspace/guochuang/exec/transcripts/` 下的 `<clip>.json`（接受 `segments`/`cues`，字段 `start/end/text` 或 `t_start/t_end/text`）；
3. 35s 旧转写兜底：`R/docs/video-realtime/asr_result.json`（仅 `mooc_short`/`realtime`）。
4. 场景页：`--scenes`（默认 `R/data/ceqa/scenes.json`，支持 `{clip: [...]}`、`{"clips": {...}}`、带 `clip` 字段的扁平列表）→ 兜底 `docs/video-realtime/scene_pages.json`（仅 35s 片段）。

> 无真实场景页的 clip 会显式清空 timeline.slides，避免 `timeline_from_fixture_segments` 造出的“自动页”污染 PageAcc/ECR。

---

## 系统说明

| key | 名称 | 说明 | 依赖 |
| --- | --- | --- | --- |
| `b1` | B1_video_mllm | 转写+关键画面页（含 OCR）→ OpenAI 兼容模型（提示词要求给时间/页） | API Key |
| `b2` | B2_subtitle_llm | 仅转写 → 模型 | API Key |
| `b3` | B3_ocr_llm | 仅画面页/OCR → 模型 | API Key |
| `b4` | B4_plain_rag | 仅字幕块 `baseline_substring_search`（top-8，引用 top-3），抽取式模板作答 | 无（离线） |
| `b5` | B5_ecca | timeline（转写 cues + scenes）→ `agent.index_from_timeline` → `answer_question(method="cmtei", answer_mode="ecg")` | backend 服务 |
| `b5_legacy` | B5_legacy_cmtei | 同 B5，但 `answer_mode="legacy"`（中期版 CMTEI 作答，无校准拒答） | backend 服务 |
| `b5_llm` | B5_llm_cmtei | 直接取 CMTEI Top-12 → 同一 LLM（qwen3-vl-plus）作答（隔离“检索”与“生成”） | API Key + backend |
| `b5_llm_hybrid` | B5_llm_hybrid | `retrieval.HybridIndex` 混合检索 Top-8（+ASR ±1 邻居扩展）→ 与 `b5_llm` **同 prompt/同解析/同模型**，只换检索器 | API Key（不依赖 backend） |
| `b5_llm_hybrid_rr` | B5_llm_hybrid_rr | 在 `b5_llm_hybrid` 上多一步 **LLM listwise 重排**：hybrid top-20 → LLM 只输出排序 JSON → 取 top-8 → 同 prompt/解析作答；重排失败自动降级原序 | API Key（+1 次 rerank 调用/题） |
| `b5_llm_hybrid_frr` | B5_llm_hybrid_frr | 同 hybrid_rr，但重排换成 **DashScope 原生 text-rerank（qwen3-vl-rerank）**：20 候选一次 API ≈1–2.6s，逐候选分数磁盘缓存 `eval/cache/rerank/`，命中不调 API | API Key（+1 次 rerank 调用/题，可缓存） |
| `b5_llm_hybrid_fused` | B5_llm_hybrid_fused | 同 hybrid，但检索用 `HybridIndex.search_fused`：**ASR 优先 + 时间窗 ±15s 场景页融合**（ASR 证据附 `page/page_text`，未被覆盖高分页补足）；同 prompt/解析 | API Key（不依赖 backend） |

防御式适配：`inspect.signature` 检查 `answer_question` 是否支持 `answer_mode`；不支持则退回默认调用并记录到 summary 的 ECG 探针字段；读取 `meta` 一律用 `.get`。

**新增系统**：在 `systems.py` 实现 `CeqaSystem` 子类（`ensure_ready` + `run(item, assets)`，返回 `{answer, evidence, abstained, confidence, latency_ms, tokens, meta, error}`），在 `SYSTEM_NAMES` 与 `build_systems` 注册即可；`evidence` 元素至少含 `t_start/t_end`，可选 `page/text/score`。

---

## 混合检索（B5_LLM_HYBRID）

`eval/ceqa/retrieval.py` 提供与 backend CMTEI 解耦的 `HybridIndex`，只用于评测对照（**不修改 backend**）：

- **候选节点**：ASR 每条 segment；场景页每页（打分文本 = title + summary + bullets + **完整 ocr_text**，修复原 CMTEI OCR 节点只取 `slide.title` 导致“画面页只有标题”的缺陷）。
- **词法分 `lex`**：问题字符 2–4 gram 的 **IDF 加权覆盖率** + 数字/英文 token 命中 + 最长公共子串（≤10 字）补偿。
- **向量分 `cos`**：`ZHIXUE_EVAL_BASE_URL/embeddings` + `ZHIXUE_EMBED_MODEL`（text-embedding-v3，1024 维），L2 归一后点积。
- **融合分** `fused = 0.5*cos + 0.5*lex`；取 top-8 后，对命中的 ASR 段向前后各扩 1 段拼接为一条证据（场景页文本已含 bullets/OCR）。
- **向量缓存**：`eval/cache/emb/<clip>.json`，按 `sha256(model+text)` 逐条缓存（已加入 `.gitignore`，不提交）；问题向量每进程每题一次。缓存命中时不重复调用 embedding。
- **降级**：embedding 不可用或调用失败时整条索引退回纯词法，`results.jsonl` 每条记录的 `meta.embedding_status` 标为 `degraded: <原因>`，`meta.embedding` 记录调用次数/token/失败数（不阻断评测）。

```powershell
& $PY eval/run_ceqa.py --dataset data/ceqa/ceqa_pilot60_v06.jsonl `
  --systems b1,b5_llm,b5_llm_hybrid --judge rule --out eval/results/pilot60_hybrid --seed 42
```

> **结果（pilot60_v06 test 39 题，judge=rule）**：B5_LLM → B5_LLM_HYBRID 的 ECR 从 **0.333 → 0.833**（+0.500），AnsAcc **18.2% → 48.5%**（+30.3pp），可答误拒率 **54.5% → 3.0%**；tIoU@0.3 21.2% → 63.6%。B1 同轮参照为 AnsAcc 48.5% / ECR 0.803。
> **全量确认（ceqa_v0_6 test 157 题）**：ECR **0.416 → 0.824**（+0.408），AnsAcc **22.9% → 58.0%**（+35.1pp），可答误拒率 **48.9% → 5.3%**；B1 参照 AnsAcc 61.8% / ECR 0.855。结果稳定，见 `results/v06_test_hybrid/summary.md`。
> B5_LLM 与 B5_LLM_HYBRID 仅检索器不同（同 prompt/解析/模型），差值是“检索升级”的净效应。
> **embedding 用量**：冷启动 474 条语料 + 60 题共 110 次调用（约 9.9k tokens）；缓存命中后 pilot 轮仅 60 次、全量轮仅 157 次问题向量调用，`failures=0`、`embedding_status=ok`。

---

## 交叉重排（B5_LLM_HYBRID_RR）

`retrieval.LLMReranker` 在 hybrid 检索之上做 **LLM listwise 重排**（API 无 `/reranks`，故用 chat 实现）：

- **候选**：`HybridIndex.search(top-20)`（同样含 ASR ±1 邻居扩展）；
- **重排**：把 20 条候选（编号 + 时间/页 + 截断文本）给 `qwen3-vl-plus`，要求**只输出按相关性降序的 JSON 编号数组**（如 `[3,0,7]`），取前 **8**；模型给少了按原顺序补齐；
- **降级**：provider 不可用 / 网络失败 / JSON 解析失败 → **保持原顺序**，逐题 `meta.rerank.status` 记为 `unavailable|error|parse_failed`，`meta.rerank.fallback=true`；调用的 prompt/completion tokens 计入该题 tokens（成本列含重排）；
- **开关**：`ZHIXUE_RERANK=llm|off`（默认 llm，仅 `b5_llm_hybrid_rr` 使用；`off` 时直接返回 hybrid 原序、不产生调用）；
- `b5_llm_hybrid_rr` 与 `b5_llm_hybrid` 同 prompt/解析/生成，仅检索多一步重排，差值是“交叉重排”的净效应。

```powershell
& $PY eval/run_ceqa.py --dataset data/ceqa/ceqa_pilot60_v06.jsonl `
  --systems b1,b5_llm_hybrid,b5_llm_hybrid_rr --judge rule --out eval/results/pilot60_rerank --seed 42
```

> 结果：pilot 初步见 `results/pilot60_rerank_test2/`（`results/pilot60_rerank_test/` 为配置失误的纯词法降级对照）；v0.6 test 与长课程重排按优先级**未跑**。
>
> **初步结果（pilot60_v06 test 39 题，judge=rule；有效数据在 `results/pilot60_rerank_test2/`：`b5_llm_hybrid_rr` 单系统补跑，与同数据集上一轮 `pilot60_hybrid` 的 hybrid 同题配对）**：
> 38/39 题完成（1 题 API SSL handshake 超时），配对 38 题：AnsAcc **50.0% → 56.25%**（+6.3pp，+2 题）、ECR **0.828 → 0.875**（+0.047）、tIoU@0.3 62.5% → 59.4%（-3.1pp）、可答误拒 3.1% → 6.3%（+1 题）；成本 ¥0.0247 → ¥0.0715（≈2.9×，其中 rerank 占 ¥0.0469）。
> rerank 统计：39 次调用，网络失败 0，解析失败 3（均为 UQ 题模型返回 `[]`，按原序降级），顺序被改写 28/36；逐题 `meta.rerank.status` 可追溯。
> 结论：**排序层有正向信号（AnsAcc/ECR 提升），但 tIoU 与误拒略差、成本近 3×；可答题仅 32 题，Δ 约 ±2 题量级，需在正确配置（含 `ZHIXUE_EMBED_MODEL`）下做同轮 hybrid+rr 复跑确认。**
> ⚠️ 同目录 `results/pilot60_rerank_test/` 是**缺 `ZHIXUE_EMBED_MODEL` 的降级运行**（纯词法，`embedding_status=degraded`），只能说明“词法+rerank”效果，不可与 hybrid（含向量）混作同轮对比。

---

## 快速重排（B5_LLM_HYBRID_FRR）与页融合（B5_LLM_HYBRID_FUSED）

**快速重排** `retrieval.APIReranker`：不走 chat listwise，直接用 DashScope 原生接口
`POST {host}/api/v1/services/rerank/text-rerank/text-rerank`（`model=qwen3-vl-rerank`，
body `{"input":{"query","documents"},"parameters":{"return_documents":false}}`），
按 `output.results[].relevance_score` 降序取 top-8；候选默认 20，单次约 1–2.6s。

- **磁盘缓存**：`eval/cache/rerank/<sha256(model|query|doc)>.json`，逐候选分数缓存，命中不调 API
  （同题重跑/重复进程复用；冷启动 0% → 热缓存 100%）；
- **降级**：不可用/网络/格式失败 → 原顺序，`meta.rerank.status=unavailable|error`，`meta.rerank.fallback=true`；
- **统计**：逐题 `meta.rerank`（calls/cache_hits/cache_misses/input_tokens/latency_ms）+ `cumulative`；
- `b5_llm_hybrid_frr` 与 `b5_llm_hybrid` 同 prompt/解析/生成，只多一步快速重排。

**页融合** `HybridIndex.search_fused(question, top_k=8, window=15, page_weight=0.3)`：

1. 先只在 ASR 节点上按融合分取 top-k（避免大量 OCR 页稀释词法分）；
2. 每条 ASR 证据在 `[t_start-window, t_end+window]` 内按“页融合分 + page_weight×时间邻近度”选 1 页，
   写入证据的 `page/page_text`，并把页文本拼进证据 `text`；
3. 未被任何 ASR 证据覆盖的高分页补足到 top_k；统计写入 `index.last_fused_stats`
   （逐题 `meta.fused`：fused_pages/uncovered_pages/overlap_page_hits）。

> 结果见 `results/pilot60_fast/`（短片段 test 39）、`results/v06_test_fast/`（全量 test 157）、
> `results/long_course_fused/`（长课 120，含同轮 hybrid 对照）、`results/long_probe/fused_llm/`（后段探针 48，含同轮 hybrid 对照）。
>
> **结果（judge=rule，全部 err=0）**：
> - **短片段 pilot60_v06 test39**：B1 42.4%/ECR 0.773；hybrid 48.5%/0.818/Page 33.3%；**frr 51.5%/0.788/Page 45.5%**（ΔAnsAcc +3.0pp、ΔECR −0.030、ΔPage +12.1pp；cache 100% 命中）；**fused 45.5%/0.864/Page 72.7%**（ΔECR +0.045、ΔPage +39.4pp、ΔAnsAcc −3.0pp）。
> - **全量 v0.6 test157**：hybrid 59.5%/ECR 0.821/Page 39.7%、¥0.1048；**frr 60.3%/0.828/Page 48.9%**（ΔAnsAcc +0.8pp、ΔECR +0.008、ΔPage +9.2pp；hurt 4 / helped 5）。fused 全量可选未跑。
> - **长课 120（union 181 页，同轮配对 test 67）**：hybrid 27.3%/ECR 0.418/tIoU 18.2%；**fused 32.7%/0.473/23.6%**（ΔAnsAcc +5.5pp、ΔECR +0.055、ΔtIoU +5.5pp；cost 0.085→0.154 元）。
> - **后段探针 48（union 181 页，同轮配对）**：hybrid 64.6%/ECR 0.958/Page 70.8%；**fused 66.7%/0.958/Page 81.2%**（ΔAnsAcc +2.1pp、ΔtIoU +2.1pp、ΔPage +10.4pp；cost 0.051→0.109 元）。
> - **rerank 延迟/成本（分口径）**：原生 API 冷调用 **rerank-only P50≈2.4s / P95≈3.8s**（n=10 bench，≈2.1k tokens/题；pilot 冷启动 n=37 为 P50≈1.4s/P95≈2.8s），候选缓存命中时 **0 API 调用**。**process-level** P50/P95：pilot frr 4.8/6.8s、full frr 6.8/16.6s；同轮 hybrid 4.6/8.1s、5.3/8.4s——process P95 主要由 chat API 波动决定，非 rerank。
> **结论**：快速 rerank 把重排从 listwise chat（P95 贡献约 5–15s）降到原生 API（rerank-only P95≈3.8s），但短/全量上 AnsAcc/ECR 提升有限（+0.8~+3.0pp / ±0.03），主要收益是 PageAcc（+9~12pp）；页融合在长课/探针上稳定提升 ECR 与 PageAcc（长课 test ECR +0.055；探针 Page +10.4pp），代价是 prompt 变长（成本约 1.8–2.1×）与个别 TQ 时间区间变粗。

---

## 真视觉基线（B1V/B3V）

给通用多模态模型 **真图像输入**（而不是文本化的场景摘要/OCR），用于报告里的“多模态对比”。

### 文件与缓存

- `eval/ceqa/vision.py`：关键帧抽取 + 两个视觉系统 + 冒烟 CLI；
- `eval/cache/frames/<clip>/frame_01.jpg…frame_07.jpg`（宽 640、JPEG q=3；`eval/cache/` 已 gitignore）；
- `eval/cache/frames/<clip>/frames_meta.json`：每帧 `path/t/t_start/t_end/bytes` + 源视频 size/mtime（幂等校验）；
- `eval/cache/frames/frames_meta.json`：全局 `clip → [{path,t}]` 映射。

抽帧为**均匀 midpoint 采样**：`t_i = duration·(i+0.5)/7`；7 个 clip 均已预抽（mooc_short / mooc_clip / fudan_p1/p6/p7/p8/p10）。已抽过且源视频未变时自动跳过，`--force` 可重抽。

### 命令

```powershell
$PY = ".\backend\.venv\Scripts\python.exe"
& $PY eval/ceqa/vision.py frames            # 预抽 7 个 clip（幂等）
& $PY eval/ceqa/vision.py info              # 查看缓存状态
& $PY eval/ceqa/vision.py smoke --dataset data/ceqa/ceqa_pilot60_v06.jsonl --limit 5 `
  --out eval/results/vision_smoke `
  --env-file "C:\Users\lenovo\Documents\deepseek-harness\default-workspace\guochuang\exec\api_env.ps1" `
  --base-url "https://llm-qcm4d6pxv68chfx3.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
```

`--env-file` 直接解析 `$env:NAME = "value"` 行并写入进程 env（避免 PowerShell dot-source 作用域问题；不会打印 Key）；`--base-url` 显式覆盖 endpoint。冒烟结果写 `eval/results/vision_smoke/{results.jsonl,summary.md,run_meta.json}`，summary §11 含单题 token/成本/P95 与 39 题外推。

### 系统与构造签名

| key | name | 输入 | 构造 |
| --- | --- | --- | --- |
| `b1v` | `B1_vision_mllm` | 问题 + 7 帧图像 + 全转写文本 | `B1Vision(provider, *, n_frames=7, frame_cache_dir=None, max_context_chars=6000, max_tokens=256, temperature=0.0)` |
| `b3v` | `B3_vision_only` | 问题 + 7 帧图像（无转写） | `B3Vision(provider, *, n_frames=7, frame_cache_dir=None, max_tokens=256, temperature=0.0)` |

- `provider` 为 `providers.OpenAICompatibleProvider`（位置参数，便于注册时 `B1Vision(llm)`）；
- 图像通过 `provider.chat(messages, images=[data_uri…])` 以 OpenAI 多模态 `image_url` 放入最后一条 user 消息，prompt 文本同时给出 7 帧时间戳图例（便于 TQ 引用时间）；
- 输出 dict 与现有系统兼容：`answer/evidence/abstained/confidence/tokens/latency_ms/meta`，另含 `cited_evidence` 别名；`meta` 记录 `n_frames/frame_timestamps/image_bytes/image_data_uri_count/cost_cny/model`；
- 注册（`systems.SYSTEM_NAMES` + `build_systems`）由 Lead 完成，本模块不改 `systems.py`。

### 冒烟基线（pilot60_v06 前 5 题，2026-10-31）

| 系统 | calls | errors | AnsAcc | 平均 prompt tok | 平均成本/题 | P50 | P95 | max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1_vision_mllm | 5 | 0 | 60% (3/5) | 2039 | ¥0.00206 | 10.0s | 13.0s | 13.6s |
| B3_vision_only | 5 | 0 | 20% (1/5，另 2 拒答) | 1734 | ¥0.00175 | 5.0s | 10.8s | 12.2s |

- 图片确实进入 prompt：每题 7 张 data URI、约 206KB；prompt tokens 约 1.7k（纯图）～2.0k（图+转写），符合“每帧约 200–250 tokens”的视觉 token 量级；
- 39 题（test split）外推：B1V ≈ ¥0.080、B3V ≈ ¥0.068，两系统合计 ≈ ¥0.149；P95 取冒烟最大值（13.0s / 10.8s，含冷启动，样本少仅量级参考）；
- 冒烟样本为 dev/mooc_short，正式 39 题为 mooc_clip + fudan_*，转写长度/画面复杂度不同，成本与延迟以全量结果为准。

---

## 指标定义

| 指标 | 定义 |
| --- | --- |
| **AnsAcc** | 可答题正确率（UQ 不计入；可答题拒答一律判错）。TQ 判对 = 答案匹配 **或** 引用时间 tIoU≥0.3 命中 |
| **charF1** | 繁简/标点/空白归一后字符多重集 F1 |
| **tIoU@0.3** | 预测证据与 gold 时间区间最大 IoU ≥ 0.3 的题目比例（分母：有 gold 时间的可答题） |
| **PageAcc@1** | Top-1 引用页命中任一 gold 页（分母：gold 带页号的可答题；B4 不产出页号，恒为 0 属设计使然） |
| **ECR** | gold 证据被引用证据覆盖的比例（时间 IoU≥0.3 或页号相同）；无引用记 0 |
| **CitP** | 引用证据中与 gold 匹配的比例；无引用记 0 |
| **UQ 拒答率** | 不可答题中系统明确拒答的比例 |
| **可答误拒率** | 可答题中被拒答的比例（越低越好，但需与 UQ 拒答率平衡） |
| **AbstF1** | 以“拒答”为正类的 F1（TP=UQ 拒答，FP=可答误拒，FN=UQ 未拒答） |
| **ECE** | 10 箱期望校准误差（只在可答+已作答+有置信度的题上计算） |
| **P50/P95** | 单问延迟分位数（毫秒） |
| **成本** | 占位：无 API 时 token=0、cost=0，并在 `results.jsonl` 标注 |

判分：默认 **规则判分** `rule:v1(norm_match|char_f1>=0.6)`（`providers.RuleJudge`）；`--judge llm` 时使用 `OpenAICompatibleProvider` 的 LLM 判分，判决名称写入 `run_meta.judge`。`--judge auto`：有 Key 用 LLM，否则规则。

---

## 切换 API / 接 MLLM 基线

只为 B1—B3 / LLM judge 使用，不设变量就完全离线：

| 变量 | 用途 |
| --- | --- |
| `ZHIXUE_EVAL_BASE_URL` | OpenAI 兼容 base URL（如 `https://api.example.com/v1`） |
| `ZHIXUE_EVAL_API_KEY` | Key（无 Key 时 B1—B3 自动 SKIP） |
| `ZHIXUE_EVAL_MODEL` | 模型名 |
| `ZHIXUE_EVAL_TIMEOUT` | 超时秒数（默认 60） |
| `ZHIXUE_EVAL_PRICE_PER_1K_CNY` | 成本占位单价（默认 0，只影响汇总成本列） |
| `ZHIXUE_EVAL_JUDGE` | `rule`/`llm`/`auto`（CLI `--judge` 优先） |
| `ZHIXUE_EMBED_MODEL` | `B5_llm_hybrid` 用的 embedding 模型（如 `text-embedding-v3`，1024 维）；缺失则降级纯词法 |
| `ZHIXUE_EMBED_CACHE_DIR` | 向量缓存目录（默认 `eval/cache/emb/`） |
| `ZHIXUE_EMBED_BATCH` | embedding 单请求批大小（默认 10） |
| `ZHIXUE_EMBED_TIMEOUT` | embedding 超时秒数（默认 60） |
| `ZHIXUE_RERANK` | `llm`/`off`：`b5_llm_hybrid_rr` 的 listwise 重排开关（默认 `llm`；`off` 时退化为 hybrid 原序、零调用） |
| `ZHIXUE_RERANK_CANDIDATES` | 重排候选数（默认 20） |
| `ZHIXUE_RERANK_TOPN` | 重排后保留数（默认 8） |
| `ZHIXUE_RERANK_MAXCHARS` | 重排 prompt 中单条候选截断字符数（默认 120） |
| `ZHIXUE_RERANK_MODEL` | 原生 rerank 模型（默认 `qwen3-vl-rerank`；`b5_llm_hybrid_frr` 使用） |
| `ZHIXUE_RERANK_CACHE_DIR` | 原生 rerank 逐候选分数缓存目录（默认 `eval/cache/rerank/`） |
| `ZHIXUE_RERANK_TIMEOUT` | 原生 rerank 超时秒数（默认 30） |
| `ZHIXUE_FUSE_WINDOW` | 页融合时间窗（秒，默认 15） |
| `ZHIXUE_FUSE_PAGE_WEIGHT` | 页融合中时间邻近度权重（默认 0.3） |

```powershell
$env:ZHIXUE_EVAL_BASE_URL="https://.../v1"; $env:ZHIXUE_EVAL_API_KEY="sk-..."; $env:ZHIXUE_EVAL_MODEL="qwen2.5-vl-72b"
& $PY eval/run_ceqa.py --dataset data/ceqa/ceqa_pilot60.jsonl --systems b1,b2,b3,b4,b5 --out eval/results/pilot_api
```

注意：B1—B3 的 prompt 只包含**文本化的转写与场景页摘要/OCR**，本仓库没有实现真正的视频帧抽取；接入真实 MLLM 时请在此适配器内补帧上传，并在 summary 中更新输入规格。

---

## 统计检验

- **McNemar 精确二项**（双侧，无 scipy）：配对单元为“同题正确性”（可答题按任务口径，UQ 以是否拒答）；`b`/`c` 为不一致对，`p = 2·P(X≤min(b,c))`（截断到 1）。
- **bootstrap 95% CI**：1000 次重采样，固定 seed（默认 42），百分位法。
- **Holm–Bonferroni**：同一 split 内 B5 与各基线的多重比较校正。
- 主结论用 **test split**；dev 只用于拟合/参考，不用 test 调参。

---

## B5 阈值校准（ECG τ）

B5 的拒答阈值由 backend `abstention.Calibrator` 控制，默认 `τ1=0.45 / τ2=0.35`，可用环境变量覆盖：

```powershell
$env:ZHIXUE_TAU_SUFFICIENCY="0.20"
$env:ZHIXUE_TAU_CONFIDENCE="0.15"
# 或加载校准 JSON（backend 可读格式）
$env:ZHIXUE_CALIBRATION_PATH="eval/results/calib/b5_tau.json"
```

`eval/ceqa/calibrate.py` 提供 **dev-only** 网格拟合（禁止用 test 调参）：

```powershell
& $PY eval/ceqa/calibrate.py --dataset data/ceqa/ceqa_pilot60.jsonl --out eval/results/calib/b5_tau.json
```

输出 JSON 可直接用 `ZHIXUE_CALIBRATION_PATH` 传给下一次 test 评测；也可直接用 CLI 覆盖阈值：

```powershell
& $PY eval/run_ceqa.py --dataset data/ceqa/ceqa_v0_5.jsonl `
  --systems b4,b5,b5_legacy --out eval/results/v05_taudfit `
  --b5-calibration eval/results/calib/b5_tau.json
# 或：--b5-tau-sufficiency 0.20 --b5-tau-confidence 0.15
```

`run_meta.json` 会记录所用 τ 与校准文件路径（env 快照 / 每条 B5 记录的 `meta.tau_*`）。首轮 pilot 未做拟合（默认阈值），ECG 过保守的结论见 `results/pilot/summary.md` §9。

---

## 结果与追溯

每个结果目录含：

- `results.jsonl`：逐题记录（gold/预测/证据/abstained/confidence/latency/全部单题指标/错误信息）；
- `summary.md`：系统×指标（按 split）、分任务类型、分片段、B5 vs 基线的 McNemar/bootstrap/Holm、SKIP 原因、失败样例、已知限制；
- `run_meta.json`：数据 SHA256、分布、clip 素材来源、judge 名称、B5 变体 τ/充分性分布、SKIP 原因、env 快照（Key 只记是否设置）、git commit。

summary 中每个数字都能由 `results.jsonl` 通过 `--recompute` 重算，杜绝手填。

---

## 已知限制

1. **无 LLM 生成 / 无 MLLM 基线**：B4/B5 为确定性抽取式模板；B1—B3 无 Key 未运行。收益不能归因于生成模型。
2. **规则判分**：字符匹配偏保守/偏抽取式，同义改写与数字格式差异可能误判；尚未做 LLM judge 与人工 κ 复核。
3. **ECG 默认阈值过保守**：pilot60 test 可答误拒率 89.5%，需 dev 拟合 τ 后复跑（见上节）。
4. **split 与 clip 混杂**：pilot60 的 dev 全为 mooc_short、test 全为 mooc_clip；跨 split 迁移存在域偏移，不能等同同分布泛化。
5. **B4 不产出页号**：PageAcc@1 恒为 0；B5_legacy 的 CMTEI Top-1 可能是 fused 节点（ASR+OCR 拼接），易出现“引用命中但答案抽错”。
6. **成本占位**：离线 token=0、cost=0；接 API 后按真实 usage 与单价重算。
7. **AEFW 默认关闭**：评测默认 `ZHIXUE_AEFW_ONLINE=0`，避免系统间提问顺序改变检索权重；`--aefw-online` 可开启做自适应消融。
8. **数据为草案**：`verified=false`，标注一致性与 κ 尚未复核。
9. **转写为 faster-whisper base 自动结果**：同音字/断句错误会直接影响抽取式作答与字符匹配。
10. **B5_LLM_HYBRID 的增益来自“检索升级”整体**：同 prompt/解析/模型下 ECR/AnsAcc 大幅提升，说明原 CMTEI 的“OCR 节点只有标题 + 纯词法排序”是主要瓶颈；但混合检索含 IDF 词法、向量、邻居扩展三项改动，本轮未做逐项消融，不能把差值单独归因于向量检索。
11. **邻居扩展会放大时间区间**：ASR ±1 段拼接后引用区间变宽，个别题因边界偏移导致 tIoU<0.3（如 ceqa-v05-0036）；命中页号时 ECR 仍按页匹配，影响较小。
12. **embedding 成本与依赖**：语料向量缓存于 `eval/cache/emb/`（已 gitignore）；换 embedding 模型会作废旧缓存；embedding 服务不可用时自动降级纯词法，需检查逐题 `meta.embedding_status`（`degraded: ...`）。
13. **LLM 重排的成本与稳定性**：`b5_llm_hybrid_rr` 每题多 1 次 chat 调用（20 候选 ≈ 2–3k prompt tokens），成本约为 hybrid 的 2 倍；重排是生成式输出，可能解析失败/顺序不稳定，失败时按原序降级并在 `meta.rerank` 记录状态；本轮未做多次采样平均。
14. **rerank 对比口径与配置陷阱**：pilot 初次补跑（`results/pilot60_rerank_test/`）因未设 `ZHIXUE_EMBED_MODEL` 降级为纯词法，只能说明“词法+rerank”；有效对比用 `results/pilot60_rerank_test2/`（`embedding_status=ok`）与上一轮同数据集 hybrid 同题配对，属**跨运行**对比（非严格同轮），且 1 题因 SSL 超时失败（n=38）。
15. **快速 rerank 的 P95 口径**：`rerank-only`（原生 API 单次调用，P50≈2.4s/P95≈3.8s）与 `process-level`（检索+rerank+chat 整题，P95 6.8–16.6s）差别很大；process P95 主要由 qwen3-vl-plus chat API 的时段波动决定（同轮 hybrid 也可达 8s+），不能把 process P95 归因于 rerank。候选分数缓存命中时（同题重跑）rerank API 调用为 0、tokens 为 0，成本列会显著偏低。
16. **页融合的边界效应**：`search_fused` 的 ±15s 时间窗在长课（平均 25s/页）可能选到相邻页（如 ceqa-v06-0045 选到 page167 而 gold 是 page15）；页文本并入证据会使 prompt 变长（长课 cost 1.8×、探针 2.1×）；个别 TQ 因回答改引页而弱化时间引用（tIoU 下降）。`uncovered_pages` 在本轮三个数据集上均为 0（ASR 证据已填满 top-8），该分支未实际生效。

---

## 新增：PRF + 页融合与 learned reranker

见 `docs/ceqa/RETRIEVAL_EXPERIMENTS.md`。可离线运行：

```powershell
$env:PYTHONPATH="backend;."
backend\.venv\Scripts\python.exe eval\run_prf.py
backend\.venv\Scripts\python.exe eval\run_ceqa.py --dataset data\ceqa\ceqa_v0_6.jsonl --systems b4,b5_legacy,b5_prf --out eval\results\prf_compare_v06 --judge rule --seed 42
```

结论先说：**PRF + 页融合明显提升 ECR/tIoU/PageAcc；learned reranker 在长课上退化，不部署。** 不要把“加了 ML”当成效果保证。

---

## 复现环境

- Python 3.12（`backend/.venv`，httpx/numpy/pytest 已装；**无 openai 包**，用 httpx 调 OpenAI 兼容接口）。
- Windows 10/11 + PowerShell；文件统一 UTF-8。`run_ceqa.py` 会把 stdout 切到 UTF-8，summary/results 写 UTF-8 无 BOM。
- 不修改 `backend/`；`sys.path.insert` 仅影响当前进程。
