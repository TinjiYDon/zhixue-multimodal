# 跑 B1—B3（通用多模态大模型基线）需要什么 Key

## 一句话

只需要**一个支持图片输入的 OpenAI 兼容 API Key**（B1/B2/B3 与 LLM 判分共用），填进 4 个环境变量即可；没有 Key 时评测会自动 SKIP，不会报错。

```powershell
$env:ZHIXUE_EVAL_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"
$env:ZHIXUE_EVAL_API_KEY="sk-..."
$env:ZHIXUE_EVAL_MODEL="qwen-vl-max"     # 或 gpt-4o / glm-4v-plus / doubao-vision
$env:ZHIXUE_EVAL_PRICE_PER_1K_CNY="0.02" # 成本占位单价，仅影响汇总列
```

## 推荐（按国内可用性/价格）

| 方案 | 模型名示例 | 能力 | 120 题 × 3 系统的大致费用 | 备注 |
| --- | --- | --- | ---: | --- |
| 阿里云百炼 | `qwen-vl-max` / `qwen-vl-plus` | 多图+OCR 较强 | ¥30—80 | 有免费额度，实名即可 |
| 智谱开放平台 | `glm-4v-plus` | 多图 | ¥30—80 | 注册送额度 |
| 火山方舟（豆包） | `doubao-vision-pro` | 多图 | ¥20—60 | 需开通方舟 |
| OpenAI | `gpt-4o` | 最强基线 | $3—8（约 ¥25—60） | 需外币卡/中转 |
| 月之暗面 | `moonshot-v1-vision` | 多图 | ¥20—60 | 长文本友好 |

> 费用估算口径：每题送 8—12 张关键帧 + 转写/场景摘要，约 3k—6k input tokens、300 output tokens；90 道 test × 3 系统 ≈ 1.5M tokens。实际以调用日志为准。

## 只用文本模型可以吗

可以跑 **B2（仅字幕）** 和 **LLM 判分**，但 **B1/B3 需要视觉**（关键帧/OCR 图）。所以：
- 只有文本 Key：能补 LLM 判分与 B2，仍缺 B1/B3；
- 有视觉 Key：B1/B2/B3 + LLM 判分全齐。

## 安全

- Key 只放环境变量或 `backend/.env`，**不要提交到仓库**（仓库 `.gitignore` 已忽略 `.env`）；
- `run_meta.json` 只记录“是否设置”，不写 Key；
- 跑完把结果目录里的 `run_meta.json` 发我即可，不含密钥。

## 跑法

```powershell
cd "C:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal"
$env:PYTHONPATH="$PWD\backend"
.\backend\.venv\Scripts\python.exe eval\run_ceqa.py `
  --dataset data\ceqa\ceqa_v0_5.jsonl --systems b1,b2,b3,b4,b5,b5_legacy `
  --judge auto --out eval\results\v05_api --seed 42
```

结果看 `eval/results/v05_api/summary.md`：B1—B3 不再 SKIP，且 `run_meta.judge` 会变成 `llm:...`。

## 相关

- [COST.md](COST.md)：三档预算、免费模型、省 token 开关与命令。
