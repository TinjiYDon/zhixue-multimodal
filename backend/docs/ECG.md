# ECG 模式：校准拒答 + 证据冲突提示

对应结项报告 6.7–6.8 节、式(18)–(20)。**默认关闭**，不改变旧客户端行为：
不传 `answer_mode` 且未设置 `ZHIXUE_ANSWER_MODE` 时，`/ask` 仍走 legacy CMTEI 话术。

## 1. 触发方式

| 方式 | 示例 |
|------|------|
| 请求参数 | `POST /api/v1/courses/{course_id}/ask`，body 加 `"answer_mode": "ecg"` |
| 环境变量 | `ZHIXUE_ANSWER_MODE=ecg`（请求未显式传参时生效） |

ECG 依赖 CMTEI 证据链：开启后忽略 `method=baseline`，强制走 CMTEI 检索。

## 2. 响应字段（只增不改）

旧字段 `course_id / answer / sources / evidence / retrieval / fusion_weights` 保持不变，
新增四个可选字段：

| 字段 | 类型 | 说明 |
|------|------|------|
| `abstained` | bool | 是否拒答；legacy 恒 `false` |
| `confidence` | float \| null | 式(19) 温度缩放后的置信度 ∈[0,1]；legacy `null` |
| `sufficiency` | float \| null | 式(18) 证据充分性 ∈[0,1]；legacy `null` |
| `conflicts` | list[dict] | 讲解(ASR)与课件(OCR)冲突列表；legacy `[]` |

`conflicts[]` 每条：`t_start / t_end / page / asr_text / ocr_text / kind
(数字|正负号|否定|术语) / severity(0-1) / hint(中文提示)`。

## 3. 固定话术

- 作答：`结论：…（时间 12–16s · 第2页）引用：…`
  - 若检测到冲突，追加一行：`提示：讲解与课件不一致 —— <hint>`
- 拒答：`证据不足：课程中未找到足够支撑，最接近的是 …（12–16s · 第2页）`
  - 拒答原因写入内部 meta：`no_evidence / insufficient_evidence /
    low_retrieval_confidence`（不外露为响应字段，便于日志与评测）

## 4. 参数（env 覆盖 & 离线拟合）

| 变量 | 缺省 | 说明 |
|------|------|------|
| `ZHIXUE_ANSWER_MODE` | `legacy` | 全局缺省模式，可选 `legacy` / `ecg` |
| `ZHIXUE_ECG_TOP_K` | `5` | ECG 取 CMTEI Top-K（含冲突检测） |
| `ZHIXUE_TAU_SUFFICIENCY` | `0.45` | 式(20) τ1：充分性阈值 |
| `ZHIXUE_TAU_CONFIDENCE` | `0.35` | 式(20) τ2：校准置信度阈值 |
| `ZHIXUE_TEMPERATURE` | `1.0` | 式(19) 温度 T；无标注数据时保持 1.0 |
| `ZHIXUE_CALIBRATION_PATH` | 空 | 可选：`Calibrator.save()` 产出的 JSON 参数文件 |

有标注/验证集时离线拟合（纯 Python + numpy，不依赖 sklearn）：

```python
from app.services.abstention import Calibrator

# 样本： (sufficiency, raw_confidence, correct)；只有 (confidence, correct) 时
# 只学温度 T 与 τ2，τ1 保持缺省
samples = [(0.9, 0.93, 1), (0.3, 0.4, 0), (0.85, 0.9, 1), (0.4, 0.35, 0)]
cal = Calibrator.fit(samples, target_abstain_rate=0.2, max_false_abstain=0.15)
cal.save("ecg_calibration.json")
# 部署时 export ZHIXUE_CALIBRATION_PATH=ecg_calibration.json
```

- `Calibrator.fit`：网格搜索温度 T 最小化验证集 NLL（式19），再按
  `target_abstain_rate`（拒答率目标）或 `max_false_abstain`（误拒上限）网格选 τ1/τ2（式20）。
- `abstention.fit_thresholds(samples, ...)`：只拟合阈值，返回 `(τ1, τ2)`。

## 5. 调用示例

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/courses/ecg-demo/ask" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"question": "评分标准", "answer_mode": "ecg"}'
```

```json
{
  "answer": "结论：本节课我们学习评分标准，SCORE 18 分的同学需要注意（时间 0–8s · 第1页）引用：本节课我们学习评分标准，SCORE 18 分的同学需要注意。；另见：评分标准 SCORE 16 分\n提示：讲解与课件不一致 —— 讲解中的数值「18」与课件「16」不一致，请以课件与教材核对。",
  "abstained": false,
  "confidence": 0.9414,
  "sufficiency": 0.9478,
  "conflicts": [{"kind": "数字", "severity": 0.99, "page": 1, "hint": "讲解中的数值「18」与课件「16」不一致，请以课件与教材核对。"}]
}
```

拒答示例：

```json
{
  "answer": "证据不足：课程中未找到足够支撑，最接近的是 要点二：数据验证（8–20s · 第2页）",
  "abstained": true,
  "confidence": 0.3312,
  "sufficiency": 0.2804,
  "conflicts": []
}
```

## 6. 测试

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_abstention.py tests/test_conflict.py -q
```

覆盖：充分性单调/边界、温度 NLL 下降、阈值拟合、三种拒答原因、数字/正负号/
否定/术语冲突、简繁混排、页码引用、空证据、fused 回退、ECG 端到端与 `/ask` 字段兼容。
