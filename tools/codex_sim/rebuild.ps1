$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '../..'))
if (Test-Path -LiteralPath '.zb-separated') {
    throw '分离模式请运行恢复决赛演示数据.bat，禁止在运行目录原地重建。'
}
python -X utf8 tools/codex_sim/generate.py
if ($LASTEXITCODE -ne 0) { throw '仿真生成失败，查看控制台；仅操作 data_codex。' }
Write-Host '已重建独立仿真。启动：python -X utf8 tools/codex_sim/serve.py'
