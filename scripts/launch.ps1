<#
.SYNOPSIS
  无鼠标启动 MAPGIS 子系统，并可直接打开文件/工程。

.DESCRIPTION
  MAPGIS 6.7 没有命令行接口，但各子系统是 MFC 程序：
    - 编辑/剖面/空间分析/数据转换 接受"文档路径"作为第一个参数（相当于双击打开）；
    - 输出子系统忽略参数，用 WM_COMMAND 57601 打开对话框，
      再 WM_SETTEXT 填文件名 + BM_CLICK 按"打开"；
    - 已有实例在跑时，编辑/输出改用各自的"打开"命令（32851 / 57601）走消息。
  全程只发窗口消息，不注入鼠标键盘，屏幕锁定时也能用。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\launch.ps1 -Module edit -Open C:\ws\a.WL
  powershell -ExecutionPolicy Bypass -File scripts\launch.ps1 -Module output -Force -Open C:\ws\p.mpj
  powershell -ExecutionPolicy Bypass -File scripts\launch.ps1 -Module anly -Open C:\ws\pts.WT
#>
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet("edit", "output", "dtm", "anly", "conv", "section", "att")]
  [string]$Module,
  [string]$Open = "",
  [string]$MapGisRoot = "C:\mapgis67",
  [int]$TimeoutSec = 20,
  [switch]$Force,
  [switch]$JsonOnly
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if ($Open) { $Open = (Resolve-Path -LiteralPath $Open).Path }

$map = @{
  edit    = "mdiedit6x.exe"
  output  = "mapout60.exe"
  dtm     = "W60_DTM.exe"
  anly    = "W60_Anly.exe"
  conv    = "W60_Conv.exe"
  section = "section.exe"
  att     = "W60_Att.exe"
}
# 已有实例时，"打开"命令的菜单 ID
$openCmd = @{ edit = 32851; output = 57601 }

$exe = Join-Path (Join-Path $MapGisRoot "program") $map[$Module]
if (-not (Test-Path $exe)) { throw "找不到 $exe" }
$procName = [IO.Path]::GetFileNameWithoutExtension($exe)

if (-not ("MgLaunch" -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class MgLaunch {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern int GetDlgCtrlID(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll", EntryPoint="SendMessageW", CharSet=CharSet.Unicode)]
  public static extern IntPtr SendMessageStr(IntPtr h, uint m, IntPtr w, string l);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  public static string Text(IntPtr h){var s=new StringBuilder(1024);GetWindowTextW(h,s,1024);return s.ToString();}
  public static string Cls(IntPtr h){var s=new StringBuilder(256);GetClassNameW(h,s,256);return s.ToString();}
  public static IntPtr FindTop(uint pid, string sub, string cls, bool visibleOnly) {
    IntPtr f = IntPtr.Zero;
    EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h, out p);
      if (p==pid && (!visibleOnly || IsWindowVisible(h)) &&
          (sub=="" || Text(h).Contains(sub)) && Cls(h).StartsWith(cls, StringComparison.Ordinal)) { f=h; return false; }
      return true; }, IntPtr.Zero);
    return f;
  }
  public static IntPtr FindChild(IntPtr parent, int id, string clsContains) {
    IntPtr f = IntPtr.Zero;
    EnumChildWindows(parent, (h,l)=>{ if (GetDlgCtrlID(h)==id && (clsContains=="" || Cls(h).Contains(clsContains))) { f=h; return false; } return true; }, IntPtr.Zero);
    return f;
  }
  public static string DialogMessage(IntPtr dialog) {
    var lines = new List<string>();
    EnumChildWindows(dialog, (h,l)=>{
      if (Cls(h) == "Static" && !String.IsNullOrWhiteSpace(Text(h))) lines.Add(Text(h));
      return true;
    }, IntPtr.Zero);
    return String.Join(" ", lines);
  }
  public static void DismissError(uint pid) {
    IntPtr d = FindTop(pid, "错误警告", "#32770", false);
    if (d != IntPtr.Zero) {
      IntPtr b = FindChild(d, 1, "Button");
      if (b != IntPtr.Zero) PostMessage(d, 0x0111, new IntPtr(1), b);
    }
  }
}
"@
}

function Get-Proc {
  Get-Process $procName -ErrorAction SilentlyContinue |
    Where-Object { $_.SessionId -eq (Get-Process -Id $PID).SessionId } |
    Select-Object -First 1
}
function Wait-Window($p, $sec) {
  $deadline = (Get-Date).AddSeconds($sec)
  while ((Get-Date) -lt $deadline) {
    $p.Refresh()
    if ($p.HasExited) { throw "进程 $procName 提前退出" }
    $frame = [MgLaunch]::FindTop([uint32]$p.Id, "", "Afx:", $true)
    if ($frame -ne [IntPtr]::Zero) { return $frame }
    $licensePrompt = [MgLaunch]::FindTop([uint32]$p.Id, "请选择网络卡", "#32770", $true)
    if ($licensePrompt -ne [IntPtr]::Zero) { throw "MAPGIS 正在等待选择授权服务器" }
    Start-Sleep -Milliseconds 300
  }
  return [IntPtr]::Zero
}

if ($Force) {
  Get-Proc | Stop-Process -Force
  Start-Sleep -Milliseconds 800
}

$existing = Get-Proc
$started = $false
$openVia = "none"
if (-not $existing) {
  $options = @{ FilePath = $exe; WorkingDirectory = (Split-Path -Parent $exe); PassThru = $true }
  if ($Open -and $Module -ne "output") { $options.ArgumentList = ('"' + $Open + '"') }
  $p = Start-Process @options
  $started = $true
  if ($options.ArgumentList) { $openVia = "argument" }
} else {
  $p = $existing
}
if (-not $p) { throw "进程 $procName 未启动" }
$hwnd = Wait-Window $p $TimeoutSec
if ($hwnd -eq [IntPtr]::Zero) { throw "等待 $procName 主窗口超时" }
[MgLaunch]::DismissError([uint32]$p.Id)

# 已有实例 + 需要打开文件：走消息里的"打开"命令
if ($Open -and ($existing -or $Module -eq "output")) {
  if (-not $openCmd.ContainsKey($Module)) {
    throw "$Module 已有实例在运行，且它只支持启动参数（请加 -Force 重启）"
  }
  $openVia = "messages"
  $leafName = [IO.Path]::GetFileName($Open)
  $opened = $false
  if ([MgLaunch]::FindTop([uint32]$p.Id, "打开", "#32770", $true) -ne [IntPtr]::Zero) {
    throw "已有『打开』对话框，请先关闭"
  }
  if (-not [MgLaunch]::PostMessage($hwnd, 0x0111, [IntPtr]$openCmd[$Module], [IntPtr]::Zero)) {
    throw "无法向 MAPGIS 发送『打开』命令"
  }
  $dlg = [IntPtr]::Zero
  $deadline = (Get-Date).AddSeconds(10)
  while ((Get-Date) -lt $deadline) {
    $dlg = [MgLaunch]::FindTop([uint32]$p.Id, "打开", "#32770", $true)
    if ($dlg -ne [IntPtr]::Zero) { break }
    Start-Sleep -Milliseconds 250
  }
  if ($dlg -eq [IntPtr]::Zero) { throw "没能弹出『打开』对话框" }
  $edit = [MgLaunch]::FindChild($dlg, 1152, "Edit")
  if ($edit -eq [IntPtr]::Zero) { throw "打开对话框里找不到文件名输入框" }
  if ([MgLaunch]::SendMessageStr($edit, 0x000C, [IntPtr]::Zero, $Open) -eq [IntPtr]::Zero) {
    throw "无法填写工程路径：$Open"
  }
  # 文件选择器的消息循环会把输入框的 Enter 交给默认按钮。
  if (-not [MgLaunch]::PostMessage($edit, 0x0100, [IntPtr]13, [IntPtr]0x1c0001)) {
    throw "无法提交文件名"
  }
  $deadline = (Get-Date).AddSeconds(10)
  while ((Get-Date) -lt $deadline) {
    $title = [MgLaunch]::Text($hwnd)
    if ($title.IndexOf($leafName, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
        -not [MgLaunch]::IsWindowVisible($dlg)) { $opened = $true; break }
    $openError = [MgLaunch]::FindTop([uint32]$p.Id, "错误", "#32770", $true)
    if ($openError -ne [IntPtr]::Zero) {
      throw "MAPGIS 无法打开文件：$([MgLaunch]::DialogMessage($openError))"
    }
    Start-Sleep -Milliseconds 250
  }
}

Start-Sleep -Milliseconds 500
$p.Refresh()
$title = [MgLaunch]::Text($hwnd)
$leaf = $(if ($Open) { [IO.Path]::GetFileName($Open) } else { "" })
$ok = $true
if ($Open) {
  if ($openVia -eq "messages") { $ok = $opened }
  else { $ok = $Module -eq "dtm" -or $title.IndexOf($leaf, [StringComparison]::OrdinalIgnoreCase) -ge 0 }
}
$result = [ordered]@{
  ok         = $ok
  module     = $Module
  exe        = $exe
  pid        = $p.Id
  hwnd       = [long]$hwnd
  title      = $title
  startedNew = $started
  openVia    = $openVia
  openOk     = $ok
}
if ($JsonOnly) {
  $result | ConvertTo-Json -Compress
} else {
  "[$(if ($ok) { 'ok' } else { 'FAIL' })] $Module -> PID $($result.pid) hwnd=$($result.hwnd)"
  "     标题: $title"
  if ($Open) { "     打开: $Open（$openVia，成功=$ok）" }
}
exit $(if ($ok) { 0 } else { 2 })
