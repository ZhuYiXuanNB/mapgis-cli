r"""系统库命令：颜色库 / 线型库 / 图案库 / 子图库的信息与抽样。"""
from pathlib import Path

from . import core


def detect_kind(path):
    """按文件名猜库类型。"""
    name = Path(path).name.lower()
    if name.startswith("pcolor"):
        return "pcolor"
    if name.startswith("colorlib"):
        return "colorlib"
    if name.startswith("linesty"):
        return "linesty"
    if name.startswith("fillgrph"):
        return "fillgrph"
    if name.startswith("subgraph"):
        return "subgraph"
    return None


def info_pcolor(path):
    s = core.slib()
    colors = s.read_pcolor(path)
    used = [c for k, c in colors.items() if k > 0]
    empty = [k for k, c in colors.items() if k > 0 and c == (0, 0, 0, 0)]
    return {
        "kind": "pcolor",
        "path": str(path),
        "records": len(colors),
        "colors": len(used),
        "black_zero_k": sum(1 for c in used if c[3] == 255 and c[:3] == (0, 0, 0)),
        "white": sum(1 for c in used if c[:3] == (0, 0, 0) and c[3] == 0),
        "sample": {str(k): list(colors[k]) for k in (1, 2, 3, 4, 5, 6, 7, 9) if k in colors},
    }


def info_linesty(path):
    s = core.slib()
    lib = s.read_linesty(path)
    n = lib["symbols"]
    units = [len(s.linesty_units(lib, i)) for i in range(n)]
    return {
        "kind": "linesty",
        "path": str(path),
        "linetypes": n,
        "sub_units_total": sum(units),
        "sub_units": units[:12],
        "tile_period": s.LINESTY_TILE_PERIOD,
        "note": "线型号 N 对应记录 N-1；平铺周期 1.0 个库单位",
    }


def info_fillgrph(path):
    s = core.slib()
    lib = s.read_fillgrph(path)
    n = lib["symbols"]
    ok = 0
    shapes = []
    for k in range(1, n + 1):
        try:
            shp = s.fillgrph_shapes(lib, k)
            ok += 1
            if k in (1, 6, 24):
                shapes.append({"pattern": k, "shapes": len(shp)})
        except Exception:
            pass
    return {"kind": "fillgrph", "path": str(path), "count_field": lib["count"],
            "patterns": ok, "shapes_sample": shapes,
            "note": "记录与子图同构；区参数 @13 图案号、@15 间距 mm"}


def info_subgraph(path):
    s = core.slib()
    lib = s.read_subgraph(path)
    n = lib.get("symbols") or len(lib.get("entries", [])) - 1
    return {"kind": "subgraph", "path": str(path), "symbols": n,
            "note": "符号号 N（1 起）对 offsets[N-1]；坐标 y 向上"}


def info(path, kind=None):
    kind = kind or detect_kind(path)
    if kind == "pcolor":
        return info_pcolor(path)
    if kind == "colorlib":
        s = core.slib()
        colors = s.read_colorlib(path) if hasattr(s, "read_colorlib") else None
        return {"kind": "colorlib", "path": str(path), "records": len(colors) if colors else None}
    if kind == "linesty":
        return info_linesty(path)
    if kind == "fillgrph":
        return info_fillgrph(path)
    if kind == "subgraph":
        return info_subgraph(path)
    raise ValueError("无法判断库类型：%s（可加 --kind）" % path)


def dump_color(path, limit=None, numbers=None):
    s = core.slib()
    colors = s.read_pcolor(path)
    rows = []
    for k in sorted(colors):
        if k == 0:
            continue
        if numbers and k not in numbers:
            continue
        c, m, y, kk = colors[k]
        rgb = (int(255 * (1 - c / 255) * (1 - kk / 255)),
               int(255 * (1 - m / 255) * (1 - kk / 255)),
               int(255 * (1 - y / 255) * (1 - kk / 255)))
        rows.append({"no": k, "cmyk": [c, m, y, kk], "rgb": list(rgb)})
        if limit and len(rows) >= limit:
            break
    return {"kind": "pcolor", "path": str(path), "count": len(rows), "colors": rows}
