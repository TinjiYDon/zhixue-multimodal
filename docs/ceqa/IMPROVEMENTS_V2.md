# CEQA 第二轮：分层、学习式页选择、扩数据、词级对齐

> 结论先行：**有正向成效，但不是四项全部正向。**
> 正向：B5_PRF 检索/证据指标、学习式页选择、零 API token、页号可溯源。
> 负向/未完成：讲级分层路由、弱标注自动扩数据重训 LTR、WhisperX A/B。
> 不把弱标注冒充人工双标，不把失败包装成创新。

## 1. 最终可用的两个系统

| 系统 | 目标 | 证据 |
|---|---|---|
| `b5_prf`（B5PRF-H） | ECR/命中优先 | PRF + 时间窗页融合 |
| `b5_prf_learned`（B5PRF-L） | PageAcc/页溯源优先 | PRF + 学习式页选择 |

### v0.6 test（n=157；检索指标分母 n=131）

| 系统 | AnsAcc | ECR | tIoU@0.3 | PageAcc@1 |
|---|---:|---:|---:|---:|
| B4 纯字幕 RAG | 17.6% | 0.374 | 38.9% | 0.0% |
| B5_legacy CMTEI | 15.3% | 0.626 | 31.3% | 21.4% |
| **B5PRF-H** | **34.4%** | **0.992** | **75.6%** | **67.2%** |
| **B5PRF-L** | **33.6%** | **0.939** | **75.6%** | **82.4%** |

### 长课 test（n=67；检索指标分母 n=55；union 页号）

| 系统 | AnsAcc | ECR | tIoU@0.3 | PageAcc@1 |
|---|---:|---:|---:|---:|
| B4 | 12.7% | 0.345 | 34.5% | 0.0% |
| B5_legacy | 7.3% | 0.218 | 16.4% | 3.6% |
| **B5PRF-H** | **21.8%** | **0.636** | **54.5%** | **9.1%** |
| **B5PRF-L** | **21.8%** | **0.636** | **54.5%** | **18.2%** |

- **学习式页选择是正向的**：v0.6 PageAcc 67.2→82.4（+15.2pp），长课 9.1→18.2（+9.1pp）。
- 代价：v0.6 ECR 99.2→93.9（−5.3pp）；长课 ECR 不变。按任务选 H 或 L。
- 两者都不调用 LLM/embedding API：**0 prompt/completion tokens，cost=0**，P95 v0.6≈20–50ms，长课≈0.3–0.7s（CPU/本地缓存）。

## 2. 学习式页选择（正向）

新增 `eval/ceqa/page_selector.py`：

- 候选页特征：页词法分、页排名、与 ASR 时间重叠/间隔、页意图、时间意图、页文本长度；
- 9 维特征 + 逻辑回归（numpy），在 dev 上训练；
- 集成到 `b5_prf_learned`；模型文件 `eval/results/page_selector_v1/model_*.json`。

对比规则页融合（`page_selector_v1`）：

| split | n | rule PageAcc | learned PageAcc |
|---|---:|---:|---:|
| v0.6 test | 131 | 0.817 | **0.824** |
| long test | 55 | 0.236 | **0.309** |

> 注意：这里的 rule 是同一候选集上的规则排序；系统级 rule 是 B5PRF-H 的 PageAcc，数值不同。

## 3. 讲级分层检索（负向，不部署）

新增 `eval/ceqa/hierarchical.py` + `eval/run_hier.py`：

- 5 讲路由（按每讲最优 ASR 词法分），再做 PRF/页融合。
- 路由准确率：top1=50.9%，top2=74.6%。
- 长课 test：full ECR 0.636；route_top1 0.382；route_top2 0.509。
- **结论：路由错误比全课检索更伤，不部署。** 保留负结果。

## 4. 弱标注自动扩数据（459 题；不是人工双标）

新增 `data/ceqa/expanded/ceqa_expanded_auto.jsonl`：

- 459 题，来自长课 5 讲转写，FQ/TQ 模板，页号来自 `scenes_full_union`；
- `annotator=auto_weak`、`verified=false`、`weak_label=true`、全部 `split=train`；
- **没有冒充人工双标**：自动模板只能做弱监督/压力测试，不能算独立双标。

重训结果（human test 不变）：

| 训练/测试 | 指标 | baseline | LTR+459 auto |
|---|---|---:|---:|
| v0.6 test | Hit@8 / ECR | 0.878 / 0.870 | 0.649 / 0.645 |
| long test | Hit@8 / ECR | 0.636 / 0.636 | 0.509 / 0.509 |
| long test | PageAcc | 0.145 | 0.000 |

- 弱标注 LTR **退化**；自动页选择器在长课也退化（0.236→0.164）。
- 结论：**扩数据方向对，但这批自动模板不是可用训练数据；需要人工双标 400—600 题。**
- 产物：`data/ceqa/expanded/`、`eval/results/ltr_expanded_v1/`、`page_selector_expanded_v1/`。

## 5. 词级对齐 A/B（未完成）

- 环境没有 `whisperx`；`faster_whisper` 有包，但没有本地模型缓存，直接跑会触发下载。
- 本轮**没有伪造 WhisperX 数字**；因此词级对齐 A/B 未完成，报告为阻塞，而不是负结果。
- 降级路径：用 `faster-whisper word_timestamps=True` 做代理对齐，或安装 WhisperX + 对齐模型后重跑。

## 6. 正成效汇总（用户要的“不是全是负成果”）

1. **命中率/证据**：v0.6 ECR 0.374/0.626 → **0.992**；长课 0.345/0.218 → **0.636**。
2. **正确率**：v0.6 AnsAcc 17.6%/15.3% → **34.4%**；长课 12.7%/7.3% → **21.8%**。
3. **PageAcc/可溯源**：v0.6 最高 **82.4%**；长课 9.1% → **18.2%**。
4. **成本/token**：B5PRF-H/L **0 API tokens、cost=0**；无付费 embedding 调用；P95 本地 20–700ms。
5. **负结果也留痕**：分层路由、弱标注 LTR、自动页选择器均记录失败，不包装。

## 7. 复现

```powershell
cd "C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal"
$env:PYTHONPATH="backend;."

backend\.venv\Scripts\python.exe eval\run_ceqa.py --dataset data\ceqa\ceqa_v0_6.jsonl --systems b4,b5_legacy,b5_prf,b5_prf_learned --out eval\results\final_v06 --judge rule --seed 42

backend\.venv\Scripts\python.exe eval\run_ceqa.py --dataset data\ceqa\long\ceqa_long.jsonl --transcripts-dirs data\ceqa\long\transcripts --scenes data\ceqa\long_full\scenes_full_union.json --systems b4,b5_legacy,b5_prf,b5_prf_learned --out eval\results\final_long --judge rule --seed 42

backend\.venv\Scripts\python.exe eval\run_page_selector.py
backend\.venv\Scripts\python.exe eval\run_hier.py
```
