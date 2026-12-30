# 打包声域工坊桌面端（Electron 便携版）
# 产物：dist/VocalAtelier-<version>-win-x64/ 与同名 zip
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $root 'VERSION') -Raw).Trim()
$name = "VocalAtelier-$version-win-x64"
$dist = Join-Path $root 'dist'
$outDir = Join-Path $dist $name
$electronDist = Join-Path $root 'desktop\node_modules\electron\dist'
if (-not (Test-Path (Join-Path $electronDist 'electron.exe'))) {
  throw "未找到 Electron 二进制：$electronDist。请先在 desktop 目录安装 electron@45.8.3 并执行 node install.js。"
}

if (Test-Path $outDir) { Remove-Item -LiteralPath $outDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

# 1) 复制 Electron 运行时
Copy-Item -Path (Join-Path $electronDist '*') -Destination $outDir -Recurse -Force
Rename-Item -LiteralPath (Join-Path $outDir 'electron.exe') -NewName 'VocalAtelier.exe'

# 2) 组装应用目录 resources/app
$appDir = Join-Path $outDir 'resources\app'
New-Item -ItemType Directory -Force -Path $appDir | Out-Null
Copy-Item -LiteralPath (Join-Path $root 'desktop\package.json') -Destination $appDir -Force
Copy-Item -LiteralPath (Join-Path $root 'desktop\main.js') -Destination $appDir -Force
foreach ($item in @('backend', 'frontend', 'assets', 'VERSION', 'LICENSE', 'README.md', 'CHANGELOG.md', 'requirements.txt')) {
  $src = Join-Path $root $item
  if (Test-Path $src) {
    Copy-Item -LiteralPath $src -Destination $appDir -Recurse -Force
  }
}
# 歌词对齐辅助脚本随应用一起打包
$alignSrc = Join-Path $root 'scripts\align'
if (Test-Path $alignSrc) {
  $alignDst = Join-Path $appDir 'scripts\align'
  New-Item -ItemType Directory -Force -Path $alignDst | Out-Null
  Copy-Item -Path (Join-Path $alignSrc '*') -Destination $alignDst -Recurse -Force
}
# 数据根：桌面端 VA_DATA_DIR 指向 resources/app/data；发布版不内置任何个人数据
$dataDir = Join-Path $appDir 'data'
New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
Set-Content -LiteralPath (Join-Path $dataDir '.gitkeep') -Value '' -Encoding UTF8
# 去掉开发期缓存与自测文件，保持包干净
Get-ChildItem -LiteralPath $appDir -Recurse -Directory -Filter '__pycache__' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force

# 3) 清掉默认示例应用
$defaultAsar = Join-Path $outDir 'resources\default_app.asar'
if (Test-Path $defaultAsar) { Remove-Item -LiteralPath $defaultAsar -Force }

# 4) 说明文件
$readme = @"
声域工坊 · Vocal Atelier v$version（Windows x64 便携桌面版）
====================================================
启动：双击 VocalAtelier.exe
数据：档案、报告、作品、设置都保存在 resources\app\data\ 下（不写系统盘）。
本发布版不内置任何歌手档案、录音或示例数据，首次打开为空状态。
依赖：本机需有 Python 音频环境（可用环境变量 VA_PYTHON 指定解释器）与 ffmpeg；
      YuE2 / 歌词对齐 / 本地克隆需要本机 ComfyUI 在线（http://127.0.0.1:8188）。
版本号：遵循 SemVer。
"@
Set-Content -LiteralPath (Join-Path $outDir 'README_桌面版.txt') -Value $readme -Encoding UTF8

# 5) 打 ZIP
$zip = Join-Path $dist "$name.zip"
if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $outDir '*') -DestinationPath $zip -CompressionLevel Optimal
Write-Output "桌面端已生成："
Write-Output "  目录: $outDir"
Write-Output "  ZIP : $zip ($([math]::Round((Get-Item $zip).Length / 1MB, 1)) MB)"
