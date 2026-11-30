<#
.SYNOPSIS
  截取指定窗口（按标题子串）为 PNG —— 不注入鼠标键盘，屏幕锁定也能试。

.DESCRIPTION
  MAPGIS 6.7 是纯 GDI 程序，PrintWindow(PW_RENDERFULLCONTENT) 能把窗口内容画到内存 DC，
  因此可以在不激活、不点击窗口的情况下拿到画面。自动化验证（如离线渲染 vs MAPGIS 显示）
  就靠它取基准图。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\screenshot.ps1 -TitleLike "MAPGIS 编辑子系统" -Out work\cap.png
#>
param(
  [Parameter(Mandatory = $true)][string]$TitleLike,
  [Parameter(Mandatory = $true)][string]$Out,
  [switch]$JsonOnly
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)

if (-not ("MgShot" -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.Text;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public class MgShot {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  public static IntPtr Find(string sub) {
    IntPtr found = IntPtr.Zero;
    EnumWindows((h, l) => {
      var sb = new StringBuilder(512); GetWindowTextW(h, sb, 512);
      if (sb.ToString().Contains(sub) && IsWindowVisible(h)) { found = h; return false; }
      return true; }, IntPtr.Zero);
    return found;
  }
  public static string Cap(IntPtr h, string path) {
    RECT r; GetWindowRect(h, out r);
    int w = r.R - r.L, hh = r.B - r.T;
    if (w <= 0 || hh <= 0) return "bad-rect";
    using (var bmp = new Bitmap(w, hh, PixelFormat.Format32bppArgb))
    using (var g = Graphics.FromImage(bmp)) {
      IntPtr hdc = g.GetHdc();
      bool ok = PrintWindow(h, hdc, 2);
      g.ReleaseHdc(hdc);
      if (ok) bmp.Save(path, ImageFormat.Png);
      return ok ? "ok" : "printwindow-failed";
    }
  }
}
"@ -ReferencedAssemblies System.Drawing
}

$dir = Split-Path -Parent $Out
if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }

$hwnd = [MgShot]::Find($TitleLike)
if ($hwnd -eq [IntPtr]::Zero) { throw "找不到可见窗口：$TitleLike" }
$res = [MgShot]::Cap($hwnd, $Out)
$size = if ($res -eq "ok") { (Get-Item -LiteralPath $Out).Length } else { 0 }
$result = [ordered]@{ ok = ($res -eq "ok"); hwnd = [long]$hwnd; out = $Out; bytes = $size; method = $res }
if ($JsonOnly) { $result | ConvertTo-Json -Compress }
else { "[$res] $TitleLike -> $Out ($size B, $res)" }
if ($res -ne "ok") { exit 2 }
