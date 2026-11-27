r"""独立出图命令：mapgis-render（不依赖 MAPGIS）。

    mapgis-render 工程.mpj -o 出图.png --dpi 300
    mapgis-render 点.WT 线.WL 区.WP -o 出图.jpg --page 0,0,400,300

只给 .WT/.WL/.WP 时，会临时合成一个 Scene 直接渲染（页面按数据范围 + 页边距）。
"""
import argparse
import json
import sys
from pathlib import Path

from . import model, paint as paint_mod, raster


def _scene_from_layers(paths, page=None, margin=10.0):
    """没有 .MPJ 时：把点线区直接拼成一个临时工程再渲染。"""
    import tempfile
    import struct
    from . import proj

    if not page:
        boxes = []
        for p in paths:
            b = proj.layer_bbox(Path(p))
            if b:
                boxes.append(b)
        if not boxes:
            raise SystemExit("图层里没有几何，无法推断页面范围")
        page = [0.0, 0.0, max(b[2] for b in boxes) + margin, max(b[3] for b in boxes) + margin]
    tmp = Path(tempfile.mkdtemp(prefix="mapgis_render_"))
    for p in paths:
        src = Path(p)
        if not src.exists():
            raise SystemExit("找不到图层：%s" % src)
        target = tmp / src.name
        if not target.exists():
            target.write_bytes(src.read_bytes())
    mpj = tmp / "scene.mpj"
    proj.make_mpj([str(Path(p).name) for p in paths], str(mpj), str(tmp),
                  page=[float(v) for v in page])
    return str(mpj)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mapgis-render",
                                 description="把 .MPJ（或点线区文件）渲染成 PNG/JPEG，不需要 MAPGIS")
    ap.add_argument("inputs", nargs="+", help="一个 .mpj，或若干 .WT/.WL/.WP")
    ap.add_argument("-o", "--out", required=True, help="输出图片路径（.png/.jpg）")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--page", default=None, help="x0,y0,x1,y1（仅当输入是裸图层时）")
    ap.add_argument("--margin", type=float, default=10.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    try:
        mpj = a.inputs[0]
        if not mpj.lower().endswith(".mpj"):
            page = [float(v) for v in a.page.split(",")] if a.page else None
            mpj = _scene_from_layers(a.inputs, page, a.margin)
        res = raster.render_mpj(mpj, a.out, dpi=a.dpi)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        out = {"ok": False, "error": type(exc).__name__, "message": str(exc)}
        print(json.dumps(out, ensure_ascii=False))
        return 3

    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print("%s  %dx%d  %d dpi  区%d/线%d/点%d  %d 字节" % (
            res["out"], res["size"][0], res["size"][1], res["dpi"],
            res["stats"]["areas"], res["stats"]["lines"], res["stats"]["points"],
            res.get("bytes") or 0))
    return 0 if res.get("ok") else 4


if __name__ == "__main__":
    sys.exit(main())
