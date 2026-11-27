r"""离线栅格化：.MPJ 工程 -> PNG/JPEG（不启动 MAPGIS）。

编排层：model 解析成 Scene，paint 纯绘制，这里只负责落盘与记账。
"""
from pathlib import Path

from . import ledger, model, paint as paint_mod


def render_mpj(mpj_path, out_path, dpi=300, background="white", dry_run=False,
               pcolor=None, color_profile=None):
    scene = model.load_scene(mpj_path, pcolor=pcolor, color_profile=color_profile)
    img = paint_mod.paint(scene, dpi=dpi, background=background)
    out = Path(out_path)
    stats = scene.as_dict()
    color_info = getattr(scene, "color", None)

    args = {"mpj": str(mpj_path), "out": str(out), "dpi": dpi}
    inputs = [ledger.describe_file(mpj_path)]
    if dry_run:
        rec = ledger.record("render.mpj", "dry-run", args, inputs, [{"path": str(out)}],
                            note="dry-run：未渲染")
        return {"ok": True, "dryRun": True, "ledgerId": rec["id"],
                "plan": {"out": str(out), "page": list(scene.page),
                         "size": list(img.size), "layers": stats}}

    rec = ledger.record("render.mpj", "planned", args, inputs, [{"path": str(out)}])
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.suffix.lower() in (".jpg", ".jpeg"):
            img.save(out, quality=92)
        else:
            img.save(out)
    except Exception as exc:
        ledger.record("render.mpj", "failed", args, inputs, [{"path": str(out)}],
                      request_id=rec["id"], note=str(exc))
        raise
    meta = ledger.describe_file(out)
    ledger.record("render.mpj", "applied", args, inputs, [meta], request_id=rec["id"])
    return {"ok": True, "out": str(out), "size": list(img.size), "dpi": dpi,
            "page": list(scene.page), "stats": stats, "color": color_info,
            "bytes": meta.get("bytes"), "ledgerId": rec["id"]}
