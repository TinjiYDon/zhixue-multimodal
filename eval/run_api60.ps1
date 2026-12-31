# CEQA 60 题 × 3 系统（B1/B4/B5）一键脚本
# 用法：
#   1) 双击运行，或在仓库根目录执行：  .\eval\run_api60.ps1
#   2) 按提示输入 Base URL、模型名、API Key（Key 输入时不显示）
#   3) 结果在 eval\results\pilot60_api\summary.md
#
# 说明：只跑 60 题（dev21/test39），只跑 B1（MLLM）+ B4（普通 RAG）+ B5（ECCA），
#       规则判分，不额外调用 LLM 判分，费用最低。

param(
    [string]$BaseUrl = "",
    [string]$Model = "",
    [string]$ApiKey = "",
    [string]$OutDir = "eval\results\pilot60_api"
)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo

$Py = Join-Path $Repo "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { throw "找不到后端 Python：$Py" }

if (-not $BaseUrl) {
    Write-Host "Base URL 示例："
    Write-Host "  阿里云百炼: https://dashscope.aliyuncs.com/compatible-mode/v1"
    Write-Host "  智谱:       https://open.bigmodel.cn/api/paas/v4"
    $BaseUrl = Read-Host "Base URL"
    if (-not $BaseUrl) { $BaseUrl = "https://dashscope.aliyuncs.com/compatible-mode/v1" }
}
if (-not $Model) {
    $Model = Read-Host "模型名（如 qwen-vl-plus / glm-4v-plus / glm-4v-flash，直接复制控制台里的 ID）"
    if (-not $Model) { $Model = "qwen-vl-plus" }
}
if (-not $ApiKey) {
    $sec = Read-Host "API Key（输入时不显示）" -AsSecureString
    $ApiKey = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}
if (-not $ApiKey) { throw "没有输入 API Key" }

$env:ZHIXUE_EVAL_BASE_URL = $BaseUrl
$env:ZHIXUE_EVAL_MODEL = $Model
$env:ZHIXUE_EVAL_API_KEY = $ApiKey
$env:ZHIXUE_EVAL_TIMEOUT = "90"
$env:PYTHONPATH = (Join-Path $Repo "backend")
$env:PYTHONIOENCODING = "utf-8"

Write-Host ""
Write-Host "开始跑 60 题 × B1/B4/B5 ..."
& $Py "eval\run_ceqa.py" `
    --dataset "data\ceqa\ceqa_pilot60_v06.jsonl" `
    --systems "b1,b4,b5" `
    --judge "rule" `
    --out $OutDir `
    --seed 42

if ($LASTEXITCODE -ne 0) { throw "评测失败，退出码 $LASTEXITCODE" }

Write-Host ""
Write-Host "完成。结果：$OutDir\summary.md"
Write-Host "费用：查看 $OutDir\run_meta.json 里的 token 统计（cost 列按 ZHIXUE_EVAL_PRICE_PER_1K_CNY 估算，未设置则为 0）"
Write-Host "如需按实际单价估算，可设置：`$env:ZHIXUE_EVAL_PRICE_PER_1K_CNY=\"0.008\" 后重跑。"
