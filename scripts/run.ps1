$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = $env:VA_PYTHON
if (-not $py) { $venvPy = Join-Path $root '.venv\Scripts\python.exe'; if (Test-Path $venvPy) { $py = $venvPy } else { $py = 'python' } }
Write-Output "声域工坊启动中... Python: $py"
Write-Output "浏览器打开: http://127.0.0.1:8767"
& $py (Join-Path $root 'backend\app.py')
