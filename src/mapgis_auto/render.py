r"""离线渲染 .WL 成 PNG（不启动 MAPGIS），带账本。"""
import contextlib
import io
import sys
from pathlib import Path

from . import core, ledger


def render_wl(wl_path, out, width=1800, margin=40, linetype=True, color_table=None,
              color=None, dry_run=False):
    root = core.repo_root()
    sys.path.insert(0, str(root / "scripts"))
    import render_wl as rw          # scripts/render_wl.py

    out = Path(out)
    wl = Path(wl_path)
    if not wl.exists():
        raise ValueError("找不到 %s" % wl)
    table = color_table or r"C:\mapgis67\Slib\Pcolor.lib"

    force = None
    if color is not None:
        sl = core.slib()
        if Path(table).exists():
            force = sl.cmyk_to_rgb(sl.read_pcolor(table)[int(color)])
        else:
            raise ValueError("强制颜色需要可读的 color_table：%s" % table)

    args = {"wl": str(wl), "out": str(out), "width": width, "margin": margin,
            "linetype": bool(linetype), "color_table": table, "color": color}
    plan = {"png": str(out), "width": width, "margin": margin, "linetype": bool(linetype),
            "color_table": table}
    inputs = [ledger.describe_file(wl)]

    if dry_run:
        rec = ledger.record("wl.render", "dry-run", args, inputs, [{"path": str(out)}],
                            note="dry-run：未渲染")
        return {"ok": True, "dryRun": True, "ledgerId": rec["id"], "plan": plan}

    rec = ledger.record("wl.render", "planned", args, inputs, [{"path": str(out)}])
    out.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):   # 渲染脚本会 print，别污染 JSON 输出
            rw.render(str(wl), str(out), width=width, margin=margin, linetype=bool(linetype),
                      color_table=table if Path(table).exists() else None, force_color=force)
    except Exception as exc:
        ledger.record("wl.render", "failed", args, inputs, [{"path": str(out)}],
                      request_id=rec["id"], note=str(exc))
        raise

    log = buf.getvalue().strip()
    meta = ledger.describe_file(out)
    ledger.record("wl.render", "applied", args, inputs, [meta], request_id=rec["id"])
    return {"ok": True, "png": str(out), "bytes": meta.get("bytes"),
            "ledgerId": rec["id"], "plan": plan, "log": log}
