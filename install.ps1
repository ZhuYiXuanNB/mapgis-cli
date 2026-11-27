<#
.SYNOPSIS
  MAPGIS 自动化：一键安装（Python 包 + 环境检查 + 自检）

.DESCRIPTION
  1. 检查 Python 3.9+
  2. pip install -e .（装出 mapgis / mapgis-render 两个命令）
  3. 设置用户环境变量 MAPGIS_AUTO_HOME（让命令在任何目录都能找到仓库）
  4. 跑一遍自检（tests/test_cli.py）

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File install.ps1
  powershell -ExecutionPolicy Bypass -File install.ps1 -NoTest
#>
param(
  [switch]$NoTest,
  [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "== MAPGIS 自动化 一键安装 ==" -ForegroundColor Cyan
Write-Host "仓库: $root"

# 1) Python
$ver = & $Python -c "import sys;print('%d.%d' % sys.version_info[:2])" 2>$null
if (-not $ver) { throw "找不到 Python（$Python），请先安装 Python 3.9+ 并加入 PATH" }
$major, $minor = $ver.Split(".")
if ([int]$major -lt 3 -or ([int]$major -eq 3 -and [int]$minor -lt 9)) {
  throw "Python 版本过低：$ver（需要 3.9+）"
}
Write-Host "[ok] Python $ver" -ForegroundColor Green

# 2) 安装
Write-Host "[..] pip install -e ."
& $Python -m pip install -e $root --quiet
if ($LASTEXITCODE -ne 0) { throw "pip install 失败" }
Write-Host "[ok] 已安装 mapgis / mapgis-render" -ForegroundColor Green

# 3) 环境变量（用户级，指向仓库根）
[Environment]::SetEnvironmentVariable("MAPGIS_AUTO_HOME", $root, "User")
$env:MAPGIS_AUTO_HOME = $root
Write-Host "[ok] MAPGIS_AUTO_HOME=$root（已写入用户环境变量）" -ForegroundColor Green

# 4) 自检
if (-not $NoTest) {
  Write-Host "[..] 自检"
  & $Python (Join-Path $root "tests\test_cli.py")
  if ($LASTEXITCODE -ne 0) {
    Write-Host "[warn] 自检有失败项（多数是因为本机没有 work/slib 里的系统库副本）" -ForegroundColor Yellow
  }
}

Write-Host ""
Write-Host "装好了，试一下：" -ForegroundColor Cyan
Write-Host "  mapgis lib info C:\mapgis67\Slib\Pcolor.lib"
Write-Host "  mapgis-render 工程.mpj -o 出图.png --dpi 300"
Write-Host "  mapgis selftest"
Write-Host ""
Write-Host "完整命令表见 docs\cli.md；出图分层见 docs\status.md" -ForegroundColor DarkGray
