r"""GUI 动作：导出 JPEG、启动/打开模块、截图（PowerShell 脚本的薄封装）。

约定：脚本都支持 -JsonOnly 或输出人类可读行，这里统一转成 dict 返回。
"""
import json
import os
import subprocess
import time
from pathlib import Path

from . import core, ledger, session


def _run_ps(script_name, args, timeout=900):
    if os.name != "nt":
        raise ValueError("GUI 动作需要 Windows + PowerShell；数据类命令（lib/scene/render/attr）在其它平台可用")
    ps = core.repo_root() / "scripts" / script_name
    if not ps.exists():
        raise ValueError("缺少脚本：%s" % ps)
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)] + [str(a) for a in args]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                       encoding="utf-8", errors="replace")
    return p


def _script_result(process):
    stdout = (process.stdout or "").strip()
    try:
        result = json.loads(stdout.splitlines()[-1]) if stdout else {}
    except json.JSONDecodeError:
        result = {"stdout": stdout[-2000:]}
    result["ok"] = process.returncode == 0 and result.get("ok") is True
    result["exitCode"] = process.returncode
    if process.stderr:
        result["stderr"] = process.stderr.strip()[-2000:]
    return result


def ensure_dogserver(auto_start=True):
    """确认加密狗服务 DogServer67 在跑；不在就按已知路径启动。

    MAPGIS 6.7 连不上狗服务时会弹「请选择网络卡(狗)所在的计算机名或IP地址」，
    之后导出全是 0 字节文件。这里先自愈，省得每次人工点。
    """
    root = core.repo_root()
    script = """
$p = Get-Process DogServer67 -ErrorAction SilentlyContinue | Select-Object -First 1
if ($p) { Write-Output ("RUNNING " + $p.Id); exit 0 }
$cands = @()
if ($env:MAPGIS_DOGSERVER) { $cands += $env:MAPGIS_DOGSERVER }
$cands += "C:\\mapgis67\\DogServer67.exe"
$cands += "C:\\mapgis67\\program\\DogServer67.exe"
$pre = "%(pre)s"
if (Test-Path $pre) {
  $j = Get-Content $pre -Raw | ConvertFrom-Json
  foreach ($e in $j.dogServer.exe) { if ($e -like "*.exe") { $cands += $e } }
}
$hit = $cands | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $hit) {
  $hit = Get-ChildItem "D:\\programfiles", "C:\\mapgis67" -Filter "DogServer67.exe" -Recurse -Depth 3 -File -ErrorAction SilentlyContinue |
         Select-Object -First 1 -ExpandProperty FullName
}
if (-not $hit) { Write-Output "NOT_FOUND"; exit 3 }
if ("%(auto)s" -ne "1") { Write-Output ("FOUND " + $hit); exit 0 }
Start-Process -FilePath $hit -WindowStyle Hidden | Out-Null
Start-Sleep -Seconds 2
$p = Get-Process DogServer67 -ErrorAction SilentlyContinue | Select-Object -First 1
if ($p) { Write-Output ("STARTED " + $p.Id + " " + $hit) } else { Write-Output ("START_FAILED " + $hit); exit 4 }
""" % {"pre": str(root / "work" / "preflight.json"), "auto": "1" if auto_start else "0"}
    proc = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    out = (proc.stdout or "").strip()
    first = out.splitlines()[-1] if out else ""
    parts = first.split()
    state = {"running": False, "pid": None, "exe": None, "started": False, "raw": first}
    if parts and parts[0] == "RUNNING":
        state["running"] = True
        state["pid"] = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
    elif parts and parts[0] == "STARTED":
        fields = first.split(maxsplit=2)
        state.update(running=True, started=True,
                     pid=int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else None,
                     exe=fields[2] if len(fields) > 2 else None)
    elif parts and parts[0] == "FOUND":
        state["exe"] = parts[1] if len(parts) > 1 else None
    return state


def export_jpeg(mpj, dpi=0, cmyk=False, timeout=900, force_lock=False):
    """走输出子系统导出 JPEG（默认 300dpi，即不传 -Dpi）。"""
    with session.guard("export:jpeg", force=force_lock):
        return _export_jpeg(mpj, dpi, cmyk, timeout)


def _export_jpeg(mpj, dpi=0, cmyk=False, timeout=900):
    mpj = Path(mpj).resolve(strict=True)
    if not mpj.is_file():
        raise ValueError("工程路径不是文件：%s" % mpj)
    if mpj.with_suffix(".JPG").exists():
        raise ValueError("输出文件已存在：%s" % mpj.with_suffix(".JPG"))
    if dpi < 0:
        raise ValueError("DPI 必须大于或等于 0")
    dog = ensure_dogserver()
    args = ["-Mpj", mpj, "-JsonOnly"]
    if dpi:
        args += ["-Dpi", dpi]
    if cmyk:
        args.append("-Cmyk")
    p = _run_ps("export_jpeg.ps1", args, timeout=timeout)
    data = _script_result(p)
    data["dogServer"] = dog
    out_path = data.get("jpg")
    args = {"mpj": str(mpj), "dpi": dpi, "cmyk": bool(cmyk)}
    inputs = [ledger.describe_file(mpj)]
    outputs = [ledger.describe_file(out_path)] if out_path else []
    ledger.record("export.jpeg", "applied" if data.get("ok") else "failed",
                  args, inputs, outputs,
                  note="" if data.get("ok") else (data.get("stderr") or "")[-300:])
    return data


def launch(module, open_path=None, force=False, autostart=True):
    """启动模块或打开文件。

    编辑子系统未运行时直接 -Open 会失败（旧脚本行为），这里先启动、等窗口起来、再打开一次。
    """
    with session.guard("launch:%s" % module, force=force):
        first = _launch_once(module, open_path, force)
        if first["ok"] or not open_path or not autostart:
            return first
        _launch_once(module, None, force)
        time.sleep(2.5)
        retry = _launch_once(module, open_path, force)
        retry["autostarted"] = True
        retry["firstAttempt"] = first
        return retry


def _launch_once(module, open_path, force):
    args = ["-Module", module, "-JsonOnly"]
    if open_path:
        args += ["-Open", str(Path(open_path).resolve())]
    if force:
        args.append("-Force")
    result = _script_result(_run_ps("launch.ps1", args, timeout=300))
    result.setdefault("pid", None)
    result.setdefault("title", "")
    return result


def screenshot(title_like, out, force_lock=False):
    with session.guard("screenshot", force=force_lock):
        return _screenshot(title_like, out)


def _screenshot(title_like, out):
    path = Path(out)
    p = _run_ps("screenshot.ps1", ["-TitleLike", title_like, "-Out", str(path.resolve()), "-JsonOnly"],
                timeout=120)
    result = _script_result(p)
    result["path"] = str(path)
    result["bytes"] = path.stat().st_size if result["ok"] and path.is_file() else 0
    result["ok"] = result["bytes"] > 0
    ledger.record("module.screenshot", "applied" if result["ok"] else "failed",
                  {"title": title_like, "out": str(path)}, [],
                  [ledger.describe_file(path)] if result["ok"] else [])
    return result
