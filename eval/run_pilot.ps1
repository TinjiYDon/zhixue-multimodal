<#
.SYNOPSIS
    CEQA 评测一键脚本（Windows / PowerShell）。
.DESCRIPTION
    设置 PYTHONPATH=R\backend（run_ceqa.py 也会自行插入），依次跑：
      1) 单元测试（可选 -Tests）
      2) mini 6 题夹具
      3) pilot60（存在才跑）
      4) CEQA v0.5 全量（存在才跑）
    所有数字来自真实运行；B1—B3 无 API Key 会自动 SKIP 并写原因。
.EXAMPLE
    .\eval\run_pilot.ps1
.EXAMPLE
    .\eval\run_pilot.ps1 -Mode pilot -Tests
.EXAMPLE
    .\eval\run_pilot.ps1 -Mode mini -Seed 7
#>
[CmdletBinding()]
param(
    [ValidateSet("mini", "pilot", "v05", "all")]
    [string]$Mode = "all",

    [int]$Seed = 42,

    [switch]$Tests,

    [string]$Python = ""
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    $Python = Join-Path $Root "backend\.venv\Scripts\python.exe"
}
if (-not (Test-Path $Python)) {
    throw "找不到 Python: $Python（请确认 backend\\.venv 已创建，或用 -Python 指定）"
}

$env:PYTHONPATH = Join-Path $Root "backend"
$env:PYTHONIOENCODING = "utf-8"

$Runner = Join-Path $Root "eval\run_ceqa.py"
$Systems = "b1,b2,b3,b4,b5,b5_legacy"

function Invoke-Eval {
    param(
        [Parameter(Mandatory = $true)][string]$Dataset,
        [Parameter(Mandatory = $true)][string]$OutDir
    )
    if (-not (Test-Path $Dataset)) {
        Write-Warning "数据不存在，跳过：$Dataset"
        return
    }
    Write-Host ""
    Write-Host "==> 评测 $Dataset" -ForegroundColor Cyan
    Write-Host "    -> $OutDir" -ForegroundColor DarkGray
    & $Python $Runner --dataset $Dataset --systems $Systems --out $OutDir --seed $Seed
    if ($LASTEXITCODE -ne 0) {
        throw "评测失败（exit $LASTEXITCODE）：$Dataset"
    }
}

if ($Tests) {
    Write-Host "==> 单元测试 eval/tests" -ForegroundColor Cyan
    & $Python -m pytest (Join-Path $Root "eval\tests") -q
    if ($LASTEXITCODE -ne 0) {
        throw "单元测试失败（exit $LASTEXITCODE）"
    }
}

switch ($Mode) {
    "mini" {
        Invoke-Eval -Dataset (Join-Path $Root "eval\tests\fixture_mini.jsonl") `
                    -OutDir (Join-Path $Root "eval\results\mini")
    }
    "pilot" {
        Invoke-Eval -Dataset (Join-Path $Root "data\ceqa\ceqa_pilot60.jsonl") `
                    -OutDir (Join-Path $Root "eval\results\pilot")
    }
    "v05" {
        Invoke-Eval -Dataset (Join-Path $Root "data\ceqa\ceqa_v0_5.jsonl") `
                    -OutDir (Join-Path $Root "eval\results\v05")
    }
    "all" {
        Invoke-Eval -Dataset (Join-Path $Root "eval\tests\fixture_mini.jsonl") `
                    -OutDir (Join-Path $Root "eval\results\mini")
        Invoke-Eval -Dataset (Join-Path $Root "data\ceqa\ceqa_pilot60.jsonl") `
                    -OutDir (Join-Path $Root "eval\results\pilot")
        Invoke-Eval -Dataset (Join-Path $Root "data\ceqa\ceqa_v0_5.jsonl") `
                    -OutDir (Join-Path $Root "eval\results\v05")
    }
}

Write-Host ""
Write-Host "完成。summary 见 eval/results/*/summary.md" -ForegroundColor Green
