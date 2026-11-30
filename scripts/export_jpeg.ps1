<#
.SYNOPSIS
  无鼠标把 .MPJ 工程导出成 JPEG（MAPGIS 输出子系统）。

.DESCRIPTION
  流程：launch.ps1 打开工程（WM_COMMAND 57601 + 文件对话框）
        → PostMessage(WM_COMMAND 32796 = 光栅输出→生成JPEG图像)
        → 「设置输出位图的分辨率」对话框：按 确定（id=1），分辨率保持默认 300
     -Cmyk 时先 BM_CLICK 一下 id=1007（CMYK模式）再确定
     -Dpi 时全选并输入分辨率，读回数值后才确认
        → JPEG 写在 .MPJ 同目录、同主文件名

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\export_jpeg.ps1 -Mpj C:\mapgis67\SuvSlib\zdmap.mpj -Dpi 300
#>
param(
  [Parameter(Mandatory = $true)][string]$Mpj,
  [ValidateRange(0, 2147483647)][int]$Dpi = 0,  # 0 = 保留 MAPGIS 分辨率
  [int]$TimeoutSec = 120,
  [switch]$JsonOnly,
  [switch]$Cmyk          # 用 CMYK 模式导出（实测：像素值就是 Pcolor 的 CMYK 原值）
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$Mpj = (Resolve-Path -LiteralPath $Mpj).Path
$jpg = [IO.Path]::ChangeExtension($Mpj, ".JPG")

# 打开工程并取得实际加载工程的窗口。
$launch = Join-Path $PSScriptRoot "launch.ps1"
if (Test-Path -LiteralPath $jpg) { throw "输出文件已存在：$jpg" }
$opened = & powershell -NoProfile -ExecutionPolicy Bypass -File $launch -Module output -Open $Mpj -JsonOnly
if ($LASTEXITCODE -ne 0) { throw "无法在输出子系统中打开工程：$Mpj $opened" }
$window = $opened | ConvertFrom-Json
if (-not $window.ok -or -not $window.hwnd) { throw "未找到加载工程的输出窗口" }

# 2) 驱动导出
if (-not ("MgExport" -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class MgExport {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern int GetDlgCtrlID(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll", EntryPoint="SendMessageW", CharSet=CharSet.Unicode)]
  public static extern IntPtr SendStr(IntPtr h, uint m, IntPtr w, string l);
  [DllImport("user32.dll", EntryPoint="SendMessageW", CharSet=CharSet.Unicode)]
  public static extern IntPtr ReadText(IntPtr h, uint m, IntPtr w, StringBuilder l);
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  public static string T(IntPtr h){var s=new StringBuilder(512);GetWindowTextW(h,s,512);return s.ToString();}
  public static string C(IntPtr h){var s=new StringBuilder(256);GetClassNameW(h,s,256);return s.ToString();}
  public static IntPtr Child(IntPtr parent, int id, string cls) {
    IntPtr f = IntPtr.Zero;
    EnumChildWindows(parent, (h,l)=>{ if (GetDlgCtrlID(h)==id && C(h).Contains(cls)) { f=h; return false; } return true; }, IntPtr.Zero);
    return f;
  }
  public static IntPtr DpiDialog(uint pid) {
    IntPtr found = IntPtr.Zero;
    EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h, out p);
      if (p==pid && IsWindowVisible(h) && C(h)=="#32770" && Child(h,1005,"Edit")!=IntPtr.Zero) { found=h; return false; }
      return true; }, IntPtr.Zero);
    return found;
  }
}
"@
}
$hwnd = [IntPtr][long]$window.hwnd
if (-not [MgExport]::PostMessage($hwnd, 0x0111, [IntPtr]32796, [IntPtr]::Zero)) {
  throw "无法向输出子系统发送 JPEG 导出命令"
}
$dlg = [IntPtr]::Zero
for ($i = 0; $i -lt 60; $i++) {
  Start-Sleep -Milliseconds 250
  $dlg = [MgExport]::DpiDialog([uint32]$window.pid)
  if ($dlg -ne [IntPtr]::Zero) { break }
}
if ($dlg -eq [IntPtr]::Zero) { throw "未出现 JPEG 分辨率对话框" }
$dpiSet = $false
try {
  $edit = [MgExport]::Child($dlg, 1005, "Edit")
  if ($Dpi -gt 0) {
    $null = [MgExport]::SendMessage($edit, 0x00B1, [IntPtr]::Zero, [IntPtr](-1))   # EM_SETSEL 全选
    foreach ($ch in "$Dpi".ToCharArray()) {
      $null = [MgExport]::SendMessage($edit, 0x0102, [IntPtr][int][char]$ch, [IntPtr]::Zero)
    }
  }
  $text = [Text.StringBuilder]::new(32)
  $null = [MgExport]::ReadText($edit, 0x000D, [IntPtr]$text.Capacity, $text)
  $actualDpi = 0
  if (-not [int]::TryParse($text.ToString(), [ref]$actualDpi) -or $actualDpi -le 0) {
    throw "无法读取正数分辨率：$text"
  }
  if ($Dpi -gt 0 -and $actualDpi -ne $Dpi) { throw "分辨率写入失败，实际值为 $actualDpi" }
  $dpiSet = $Dpi -gt 0
  $cmykBtn = [MgExport]::Child($dlg, 1007, "Button")
  if ($cmykBtn -eq [IntPtr]::Zero) {
    if ($Cmyk) { throw "找不到 CMYK 选项" }
  } else {
    $checked = [MgExport]::SendMessage($cmykBtn, 0x00F0, [IntPtr]::Zero, [IntPtr]::Zero) -ne [IntPtr]::Zero
    if ($checked -ne [bool]$Cmyk) {
      $null = [MgExport]::SendMessage($cmykBtn, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero)
      $checked = [MgExport]::SendMessage($cmykBtn, 0x00F0, [IntPtr]::Zero, [IntPtr]::Zero) -ne [IntPtr]::Zero
      if ($checked -ne [bool]$Cmyk) { throw "无法设置 JPEG 色彩模式" }
    }
  }
  $ok = [MgExport]::Child($dlg, 1, "Button")
  if ($ok -eq [IntPtr]::Zero) { throw "找不到 JPEG 导出确认按钮" }
  if (-not [MgExport]::PostMessage($ok, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero)) {
    throw "无法确认 JPEG 导出"
  }
} catch {
  $null = [MgExport]::PostMessage($dlg, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero)
  throw
}

# 3) 等文件出现且大小稳定
$deadline = (Get-Date).AddSeconds($TimeoutSec)
$lastSize = -1
$finished = $false
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Milliseconds 500
  if (Test-Path $jpg) {
    $sz = (Get-Item $jpg).Length
    if ($sz -gt 0 -and $sz -eq $lastSize -and -not [MgExport]::IsWindowVisible($dlg)) {
      $finished = $true
      break
    }
    $lastSize = $sz
  }
}
$result = [ordered]@{
  mpj     = $Mpj
  jpg     = $jpg
  bytes   = if (Test-Path $jpg) { (Get-Item $jpg).Length } else { 0 }
  dpi     = $actualDpi
  dpiSet  = $dpiSet
  cmyk    = [bool]$Cmyk
  ok      = $finished
}
if (-not $finished) { $result.message = "等待 JPEG 导出超时：$jpg" }
if ($JsonOnly) { $result | ConvertTo-Json -Compress }
else {
  "[{0}] {1} -> {2} ({3} 字节, {4} dpi)" -f $(if ($result.ok) { "ok" } else { "FAIL" }), $Mpj, $jpg, $result.bytes, $actualDpi
}
if (-not $result.ok) { exit 2 }
