# 通过 gh api 推送本地跟踪文件到私有仓库（绕开沙箱下 SSH 命名管道限制）
# 换行符按 .gitattributes 归一为 LF；中文以 UTF-8 无 BOM 传输。
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$repo = $env:VA_REPO
if (-not $repo) { $repo = (gh repo view --json nameWithOwner -q .nameWithOwner) }
New-Item -ItemType Directory -Force -Path (Join-Path $root 'drafts') | Out-Null

function Write-JsonFile($obj, $path) {
  $json = $obj | ConvertTo-Json -Depth 10 -Compress
  [IO.File]::WriteAllText($path, $json, [Text.UTF8Encoding]::new($false))
}

function Api($method, $endpoint, $obj) {
  if ($null -eq $obj) {
    return gh api -X $method $endpoint
  }
  $tmp = Join-Path $root 'drafts\.api_body.json'
  Write-JsonFile $obj $tmp
  return gh api -X $method $endpoint --input $tmp
}

$files = @(git -c core.quotePath=false ls-files)
Write-Output "跟踪文件数: $($files.Count)"

# 空仓库无 main ref 时，先用 Contents API 建 README.md 产生首个提交
$ref = $null
$baseCommit = $null
try {
  $ref = Api 'GET' "repos/$repo/git/ref/heads/main" | ConvertFrom-Json
  $baseCommit = $ref.object.sha
} catch {}
if (-not $baseCommit) {
  Write-Output '远端为空，先创建初始提交...'
  $readme = [Convert]::ToBase64String([IO.File]::ReadAllBytes((Join-Path $root 'README.md')))
  Api 'PUT' "repos/$repo/contents/README.md" @{ message = 'chore: init private repo'; content = $readme } | Out-Null
  $ref = Api 'GET' "repos/$repo/git/ref/heads/main" | ConvertFrom-Json
  $baseCommit = $ref.object.sha
}
$orphan = $env:VA_ORPHAN -eq '1'
$baseTree = $null
if (-not $orphan) {
  $commitObj = Api 'GET' "repos/$repo/git/commits/$baseCommit" | ConvertFrom-Json
  $baseTree = $commitObj.tree.sha
}

# 为每个跟踪文件创建 blob（内容归一为 LF）
$treeItems = @()
foreach ($f in $files) {
  $full = Join-Path $root ($f.Replace('/', [IO.Path]::DirectorySeparatorChar))
  $text = [IO.File]::ReadAllText($full, [Text.Encoding]::UTF8)
  $norm = $text.Replace("`r`n", "`n")
  $bytes = [Text.Encoding]::UTF8.GetBytes($norm)
  $b64 = [Convert]::ToBase64String($bytes)
  $blob = Api 'POST' "repos/$repo/git/blobs" @{ content = $b64; encoding = 'base64' } | ConvertFrom-Json
  $treeItems += @{ path = $f; mode = '100644'; type = 'blob'; sha = $blob.sha }
  Write-Output "blob $f"
}

if ($orphan) {
  $tree = Api 'POST' "repos/$repo/git/trees" @{ tree = $treeItems } | ConvertFrom-Json
  $commitBody = @{ message = 'release: 声域工坊 v1.4.0（清理隐私路径与示例数据）'; tree = $tree.sha }
} else {
  $tree = Api 'POST' "repos/$repo/git/trees" @{ base_tree = $baseTree; tree = $treeItems } | ConvertFrom-Json
  $commitBody = @{ message = 'feat: 声域工坊更新'; tree = $tree.sha; parents = @($baseCommit) }
}
$newCommit = Api 'POST' "repos/$repo/git/commits" $commitBody | ConvertFrom-Json
Api 'PATCH' "repos/$repo/git/refs/heads/main" @{ sha = $newCommit.sha; force = $true } | Out-Null
Write-Output "推送完成: $($newCommit.sha)"
gh repo view $repo --json name,isPrivate,url
