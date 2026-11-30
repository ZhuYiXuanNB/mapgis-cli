r"""把 .MPJ 工程展开成与平台无关的绘制模型（纯数据，不画图）。

分成两层：
    model.py   文件字节 -> Scene（区域/线/点 + 已解析好的颜色、图案形状、符号形状）
    paint.py   Scene + dpi -> RGBA 图像（纯几何填充，不碰文件、不碰平台 API）

这样移植到 Dart/Kotlin/WASM 时，只需要按这份数据模型重写 paint 层。
"""
import math
import struct
from pathlib import Path

import numpy as np

from . import colors as colors_mod
from . import core

MPJ_MAGIC = b"WMAP\x60D2:"
HEADER_LEN = 1113
REC_LEN = 400
PAGE_OFF = 778


# ---------------------------------------------------------------- 数据结构

class Scene:
    """页面 + 三类绘制项；坐标一律是页面毫米、y 轴向上。"""

    def __init__(self, page):
        self.page = page            # (x0, y0, x1, y1) mm
        self.areas = []             # AreaItem
        self.lines = []             # LineItem
        self.points = []            # PointItem（子图点）
        self.texts = []             # TextItem（注记点）
        self.layers = []            # [{"name": "点.WT", "kind": "WT", "fields": [...]}]
        self.attr_rows = []         # 每层的属性行（与 layers 对齐）
        self.skipped = []           # 找不到的图层路径

    def as_dict(self):
        return {"page": list(self.page), "areas": len(self.areas),
                "lines": len(self.lines), "points": len(self.points),
                "texts": len(self.texts), "skipped": self.skipped}


class AreaItem:
    __slots__ = ("rings", "color", "pattern", "spacing_mm",
                 "outline_color", "outline_width_mm", "layer", "row")

    def __init__(self, rings, color, pattern=None, spacing_mm=10.0,
                 outline_color=(0, 0, 0), outline_width_mm=0.1, layer=0, row=-1):
        self.rings = rings
        self.color = color
        self.pattern = pattern          # [ (kind, pts[0..1], rgb, width_mm), ... ] 或 None
        self.spacing_mm = spacing_mm
        self.outline_color = outline_color
        self.outline_width_mm = outline_width_mm
        self.layer = layer
        self.row = row


class LineItem:
    __slots__ = ("pts", "color", "width_mm", "dash", "unit_mm", "layer", "row",
                 "aux", "color2")

    def __init__(self, pts, color, width_mm=0.1, dash=None, unit_mm=1.0, layer=0, row=-1,
                 aux=0, color2=None):
        self.pts = pts
        self.color = color
        self.width_mm = width_mm
        self.dash = dash                # [ (on, off) in 单位 ], None = 实线
        self.unit_mm = unit_mm          # 1 个线型单位 = 多少毫米
        self.layer = layer
        self.row = row
        self.aux = aux                  # 辅助线型号（|0x20 = 用第二颜色）
        self.color2 = color2            # 第二颜色 RGB，None 表示没有


class TextItem:
    __slots__ = ("x", "y", "text", "h_mm", "w_mm", "gap_mm", "angle", "color",
                 "cnfont", "enfont", "style", "layer", "row")

    def __init__(self, x, y, text, h_mm, w_mm, gap_mm, angle, color, cnfont, enfont, style,
                 layer=0, row=-1):
        self.x = x
        self.y = y
        self.text = text
        self.h_mm = h_mm
        self.w_mm = w_mm
        self.gap_mm = gap_mm
        self.angle = angle
        self.color = color
        self.cnfont = cnfont
        self.enfont = enfont
        self.style = style
        self.layer = layer
        self.row = row


class PointItem:
    __slots__ = ("x", "y", "color", "size_mm", "shapes", "angle", "layer", "row")

    def __init__(self, x, y, color, size_mm, shapes, angle=0.0, layer=0, row=-1):
        self.x = x
        self.y = y
        self.color = color
        self.size_mm = size_mm
        self.shapes = shapes
        self.angle = angle            # [ (kind, pts(符号单位), width_mm), ... ]


# ---------------------------------------------------------------- .MPJ

def read_mpj(path):
    b = Path(path).read_bytes()
    if b[:8] != MPJ_MAGIC:
        raise ValueError("不是 .MPJ：%s" % path)
    n = struct.unpack_from("<H", b, 12)[0]
    page = struct.unpack_from("<4d", b, PAGE_OFF)
    layers = []
    for k in range(n):
        rec = b[HEADER_LEN + REC_LEN * k: HEADER_LEN + REC_LEN * (k + 1)]
        end = rec.find(b"\x00", 2)
        try:
            p = rec[2:end].decode("gbk")
        except Exception:
            continue
        layers.append(p)
    return page, layers


def resolve_layer(mpj_path, layer):
    p = Path(layer.replace("\\", "/"))
    if p.is_absolute():
        return p
    return Path(mpj_path).parent / p.name


# ---------------------------------------------------------------- 颜色/线型

def _rgb(sl, table, no, fallback=(0, 0, 0)):
    c = table.get(int(no or 0))
    if c is None:
        return fallback
    return sl.cmyk_to_rgb(c)


def _dash(sl, info, ltype):
    rec = ltype - 1
    try:
        if len(sl.linesty_units(info, rec)) == 0:
            return None
        els = sl.linesty_elements(info, rec, 0)
    except Exception:
        return None
    on = []
    for e in els:
        fl = e["floats"]
        if e["type"] in (0, 5) and len(fl) >= 4:
            a, b = sorted((abs(fl[0]), abs(fl[2])))
            if b - a > 1e-6:
                on.append((a, b))
        elif e["type"] == 3 and len(fl) >= 3:
            r = abs(fl[2]) or 0.02
            on.append((abs(fl[0]) - r, abs(fl[0]) + r))
    if not on:
        return None
    on.sort()
    cur, merged = 0.0, []
    for a, b in on:
        a, b = max(0.0, a), max(b, cur)
        if a - cur > 1e-6:
            merged.append((cur, a))
        cur = max(cur, b)
    if cur < 1.0:
        merged.append((cur, 1.0))
    seq, pos = [], 0.0
    for a, b in merged:
        if a - pos > 1e-6:
            seq.append((0.0, a - pos))
        seq.append((b - a, 0.0))
        pos = b
    if pos < 1.0:
        seq.append((0.0, 1.0 - pos))
    return seq or None


def _pattern_shapes(sl, lib, no, table):
    """图案记录 -> [(kind, pts[0..1], rgb, width_mm)]。"""
    out = []
    try:
        # 实测：.WP 的图案号是 1-based，取库记录要减 1（值 1 -> 记录 0 = 砖墙）。
        idx = max(0, int(no) - 1)
        _r, shapes = sl.fillgrph_shapes(lib, idx)
    except Exception:
        return out
    for t, pts, d in shapes:
        if len(pts) < 2:
            continue
        brush = int(d.get("brush") or 0)
        pen = int(d.get("pen") or 0)
        width = sl.pen_width_mm(int(d.get("width") or 0))
        if t < 2 and brush > 1:
            out.append(("fill", pts, _rgb(sl, table, brush), width))
        if t in (1, 2, 3, 5, 6):
            out.append(("stroke", pts, _rgb(sl, table, pen if pen > 0 else 1), width))
    return out


def _symbol_shapes(sl, lib, no):
    try:
        rec = sl.subgraph_symbol_record(lib, no)
        _s, shapes = sl.subgraph_shapes(rec)
    except Exception:
        return []
    out = []
    for t, pts, d in shapes:
        if len(pts) < 2:
            continue
        out.append((t, pts, sl.pen_width_mm(int(d.get("width") or 0))))
    return out


def _area_rings(wp, area_id, tol=1e-6):
    arcs = {a["id"]: a for a in wp["arcs"]}
    pieces = []
    for i, t in enumerate(wp["topo"]):
        aid = i + 1
        if aid not in arcs:
            continue
        xy = arcs[aid]["xy"]
        if t.get("left") == area_id:
            pieces.append(xy)
        elif t.get("right") == area_id:
            pieces.append(xy[::-1])
    rings = []
    while pieces:
        cur = pieces.pop(0)
        changed = True
        while changed and len(cur) and pieces:
            changed = False
            for j, p in enumerate(pieces):
                if math.hypot(*(cur[-1] - p[0])) < tol:
                    cur = np.concatenate((cur, p[1:]))
                    pieces.pop(j)
                    changed = True
                    break
                if math.hypot(*(cur[-1] - p[-1])) < tol:
                    cur = np.concatenate((cur, p[::-1][1:]))
                    pieces.pop(j)
                    changed = True
                    break
        rings.append(cur)
    return rings


# ---------------------------------------------------------------- 组装

def load_scene(mpj_path, pcolor=None, color_profile=None):
    """读 .MPJ 与各图层，返回 Scene（颜色/图案/符号都已解析成形状）。"""
    sl = core.slib()
    mw = core.wl()
    page, layers = read_mpj(mpj_path)
    scene = Scene(page)

    color_info = colors_mod.resolve(pcolor or color_profile)
    table = color_info["table"]
    lib_dir = Path(color_info["path"]).parent if color_info["path"] else None
    linesty = fillgrph = subgraph = False

    for layer in layers:
        p = resolve_layer(mpj_path, layer)
        if not p.exists():
            scene.skipped.append(str(p))
            continue
        ext = p.suffix.upper()
        lidx = len(scene.layers)
        try:
            attrs = mw.read_attrs(str(p))
        except Exception:
            attrs = {"fields": [], "rows": []}
        scene.layers.append({"name": p.name, "kind": ext[1:],
                             "fields": [f["name"] for f in attrs["fields"]]})
        scene.attr_rows.append(attrs["rows"])
        nrows = len(attrs["rows"])

        def row_of(i):
            return i if 0 <= i < nrows else -1
        if ext == ".WP":
            wp = mw.read_wp(str(p))
            for area in wp["areas"]:
                if fillgrph is False and lib_dir:
                    fp = lib_dir / "Fillgrph.lib"
                    fillgrph = sl.read_fillgrph(fp) if fp.exists() else None
                pat = None
                spacing = 10.0
                if area.get("pattern") and fillgrph:
                    spacing = float(area.get("pattern_spacing") or 10.0)
                    pat = _pattern_shapes(sl, fillgrph, area["pattern"], table)
                    pat = pat or None
                scene.areas.append(AreaItem(
                    rings=_area_rings(wp, area["id"]),
                    color=_rgb(sl, table, area["color"]),
                    pattern=pat, spacing_mm=spacing, layer=lidx,
                    row=row_of(area["id"] - 1)))
            for arc in wp["arcs"]:
                scene.lines.append(LineItem(
                    pts=[(float(x), float(y)) for x, y in arc["xy"]],
                    color=_rgb(sl, table, arc.get("color") or 1),
                    width_mm=float(arc.get("width") or 0.1), layer=lidx))
        elif ext == ".WL":
            for i, ln in enumerate(mw.read_wl(str(p))):
                if linesty is False and lib_dir:
                    lp = lib_dir / "Linesty.lib"
                    linesty = sl.read_linesty(lp) if lp.exists() else None
                dash = None
                if linesty and ln["ltype"] and ln["ltype"] > 1:
                    dash = _dash(sl, linesty, ln["ltype"])
                scene.lines.append(LineItem(
                    pts=[(float(x), float(y)) for x, y in ln["xy"]],
                    color=_rgb(sl, table, ln["color"]),
                    width_mm=float(ln.get("width") or 0.1),
                    dash=dash,
                    unit_mm=float(ln.get("xcoef") or 1.0), layer=lidx, row=row_of(i),
                    aux=int(ln.get("aux") or 0),
                    color2=(_rgb(sl, table, ln.get("color2") or 0) if (int(ln.get("aux") or 0) & 0x20) else None)))
        elif ext == ".WT":
            b = p.read_bytes()
            idx, _ds = mw._index(b)
            cstart, cvol = idx[0]
            n = cvol // 93 - 1
            pool_start = idx[1][0] if len(idx) > 1 else None   # 段1 = 文本池
            for i in range(1, n + 1):
                off = cstart + i * 93
                kind = b[off + 31]
                x, y = struct.unpack_from("<2d", b, off + 7)
                color = b[off + 75] or 1
                if kind == 1:                      # 子图点
                    sym = struct.unpack_from("<h", b, off + 33)[0]
                    size = struct.unpack_from("<f", b, off + 37)[0] or 2.0
                    angle = struct.unpack_from("<f", b, off + 45)[0]
                    if subgraph is False and lib_dir:
                        sp = lib_dir / "Subgraph.lib"
                        subgraph = sl.read_subgraph(sp) if sp.exists() else None
                    if not subgraph:
                        continue
                    shapes = _symbol_shapes(sl, subgraph, sym)
                    if shapes:
                        scene.points.append(PointItem(x=float(x), y=float(y),
                                                      color=_rgb(sl, table, color),
                                                      size_mm=float(size), shapes=shapes,
                                                      angle=float(angle), layer=lidx,
                                                      row=row_of(i - 1)))
                elif kind == 0 and pool_start is not None:   # 注记点（文字）
                    tlen = struct.unpack_from("<H", b, off + 1)[0]
                    toff = struct.unpack_from("<I", b, off + 3)[0]
                    if not tlen or toff + tlen > len(b):
                        continue
                    try:
                        txt = b[pool_start + toff: pool_start + toff + tlen].decode("gbk")
                    except Exception:
                        continue
                    h_mm = struct.unpack_from("<f", b, off + 33)[0] or 2.0
                    w_mm = struct.unpack_from("<f", b, off + 37)[0] or h_mm
                    gap = struct.unpack_from("<f", b, off + 41)[0]
                    ang = struct.unpack_from("<f", b, off + 45)[0]
                    scene.texts.append(TextItem(
                        x=float(x), y=float(y), text=txt, h_mm=float(h_mm), w_mm=float(w_mm),
                        gap_mm=float(gap), angle=float(ang), color=_rgb(sl, table, color),
                        cnfont=b[off + 49], enfont=b[off + 51], style=b[off + 53],
                        layer=lidx, row=row_of(i - 1)))
    scene.color = colors_mod.summary(color_info)
    return scene

# ---------------------------------------------------------------- 序列化（手机端/JS 共用）

SCENE_FORMAT = "mapgis-scene/v1"


def _r2(v, nd=3):
    return round(float(v), nd)


def _flat(pts):
    out = []
    for x, y in pts:
        out.append(_r2(x))
        out.append(_r2(y))
    return out


def _rgb_list(c):
    return [int(c[0]), int(c[1]), int(c[2])]


def scene_to_dict(scene):
    """把 Scene 转成与语言无关的 JSON（手机端直接吃这份数据渲染）。"""
    data = {
        "format": SCENE_FORMAT,
        "page": [_r2(v) for v in scene.page],
        "color": getattr(scene, "color", None),
        "areas": [],
        "lines": [],
        "points": [],
        "texts": [],
        "layers": list(getattr(scene, "layers", [])),
        "attrRows": getattr(scene, "attr_rows", []),
        "attrRows": getattr(scene, "attr_rows", []),
    }
    for a in scene.areas:
        item = {"rings": [_flat(r) for r in a.rings], "color": _rgb_list(a.color),
                "layer": int(a.layer), "row": int(a.row)}
        if a.pattern:
            item["spacing"] = _r2(a.spacing_mm)
            item["pattern"] = [
                {"kind": k, "pts": _flat(pts), "color": _rgb_list(c), "width": _r2(w)}
                for k, pts, c, w in a.pattern
            ]
        data["areas"].append(item)
    for ln in scene.lines:
        item = {"pts": _flat(ln.pts), "color": _rgb_list(ln.color), "width": _r2(ln.width_mm),
                "layer": int(ln.layer), "row": int(ln.row)}
        if ln.dash:
            item["dash"] = [[_r2(a), _r2(b)] for a, b in ln.dash]
            item["unit"] = _r2(ln.unit_mm)
        data["lines"].append(item)
    for pt in scene.points:
        data["points"].append({
            "x": _r2(pt.x), "y": _r2(pt.y), "color": _rgb_list(pt.color),
            "size": _r2(pt.size_mm), "angle": _r2(pt.angle), "layer": int(pt.layer),
            "row": int(pt.row),
            "shapes": [{"type": int(t), "pts": _flat(pts), "width": _r2(w)}
                       for t, pts, w in pt.shapes],
        })
    for tx in scene.texts:
        data["texts"].append({
            "x": _r2(tx.x), "y": _r2(tx.y), "text": tx.text,
            "h": _r2(tx.h_mm), "w": _r2(tx.w_mm), "gap": _r2(tx.gap_mm),
            "angle": _r2(tx.angle), "color": _rgb_list(tx.color),
            "cnfont": int(tx.cnfont), "enfont": int(tx.enfont), "layer": int(tx.layer),
            "row": int(tx.row),
        })
    return data

def scene_to_compact(scene):
    """紧凑版场景（mapgis-scene/v2）：用数组代替对象，坐标保留 2 位小数。

    结构：
        page     [x0,y0,x1,y1]
        areas    [[rings, [r,g,b], spacing, pattern]]   rings=[[x,y,...],...]
        lines    [[pts, [r,g,b], width, dash, unit]]    dash=[[on,off],...] 或 null
        points   [[x, y, [r,g,b], size, angle, shapes]] shapes=[[type, pts, width],...]
        texts    [[x, y, text, h, w, gap, angle, [r,g,b], cnfont, enfont]]
        pattern  [[kind, pts, [r,g,b], width]]          kind: 0=fill 1=stroke
    """
    def q(v):
        return round(float(v), 2)

    def flat(pts):
        out = []
        for x, y in pts:
            out.append(q(x))
            out.append(q(y))
        return out

    def rgb(c):
        return [int(c[0]), int(c[1]), int(c[2])]

    areas = []
    for a in scene.areas:
        pat = None
        if a.pattern:
            pat = [[0 if k == "fill" else 1, flat(pts), rgb(c), q(w)]
                   for k, pts, c, w in a.pattern]
        areas.append([ [flat(r) for r in a.rings], rgb(a.color), q(a.spacing_mm), pat,
                       int(a.layer), int(a.row) ])

    lines = []
    for ln in scene.lines:
        dash = [[q(x), q(y)] for x, y in ln.dash] if ln.dash else None
        lines.append([flat(ln.pts), rgb(ln.color), q(ln.width_mm),
                      dash, q(ln.unit_mm) if ln.dash else None, int(ln.layer), int(ln.row)])

    points = []
    for pt in scene.points:
        shapes = [[int(t), flat(pts), q(w)] for t, pts, w in pt.shapes]
        points.append([q(pt.x), q(pt.y), rgb(pt.color), q(pt.size_mm), q(pt.angle), shapes,
                       int(pt.layer), int(pt.row)])

    texts = []
    for tx in scene.texts:
        texts.append([q(tx.x), q(tx.y), tx.text, q(tx.h_mm), q(tx.w_mm), q(tx.gap_mm),
                      q(tx.angle), rgb(tx.color), int(tx.cnfont), int(tx.enfont),
                      int(tx.layer), int(tx.row)])

    return {
        "format": "mapgis-scene/v2",
        "page": [q(v) for v in scene.page],
        "layers": list(getattr(scene, "layers", [])),
        "attrRows": getattr(scene, "attr_rows", []),
        "color": getattr(scene, "color", None),
        "areas": areas,
        "lines": lines,
        "points": points,
        "texts": texts,
    }

# ---------------------------------------------------------------- 场景裁剪 / 简化

def _bbox_pts(pts):
    xs = pts[0::2]
    ys = pts[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def _intersect(a, b):
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def _rdp(pts, eps):
    """Douglas-Peucker（pts 为 [(x,y),...]），eps 单位与坐标一致（毫米）。"""
    if len(pts) < 3 or eps <= 0:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    norm = math.hypot(dx, dy) or 1e-12
    dmax, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        x0, y0 = pts[i]
        d = abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / norm
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        left = _rdp(pts[:idx + 1], eps)
        right = _rdp(pts[idx:], eps)
        return left[:-1] + right
    return [pts[0], pts[-1]]


def _simplify_pts(pts, eps):
    if not pts or eps <= 0:
        return pts
    return _rdp(list(pts), eps)


def filter_scene(scene, layers=None, bbox=None, simplify=0.0):
    """按图层名 / 包围盒裁剪场景，并对折线、区环做 Douglas-Peucker 简化（毫米）。"""
    keep = None
    if layers:
        names = {str(x).lower() for x in layers}
        keep = set()
        for i, l in enumerate(scene.layers):
            nm = l["name"].lower()
            if nm in names or any(nm == n or nm.endswith("/" + n) for n in names):
                keep.add(i)
    out = Scene(scene.page)
    out.color = getattr(scene, "color", None)
    out.layers = list(scene.layers)
    out.attr_rows = list(scene.attr_rows)
    out.skipped = list(scene.skipped)

    def wanted(layer):
        return keep is None or layer in keep

    def hit(pts_flat):
        if bbox is None:
            return True
        return _intersect(_bbox_pts(pts_flat), bbox)

    for a in scene.areas:
        if not wanted(a.layer):
            continue
        rings = []
        for r in a.rings:
            flat = [v for xy in r for v in (float(xy[0]), float(xy[1]))]
            if not hit(flat):
                continue
            pts = _simplify_pts([(flat[i], flat[i + 1]) for i in range(0, len(flat) - 1, 2)], simplify)
            if len(pts) >= 3:
                rings.append(np_array(pts))
        if rings:
            a.rings = rings
            out.areas.append(a)
    for ln in scene.lines:
        if not wanted(ln.layer):
            continue
        flat = [v for xy in ln.pts for v in (float(xy[0]), float(xy[1]))] if isinstance(ln.pts[0], (tuple, list)) else list(ln.pts)
        if not hit(flat):
            continue
        pts = _simplify_pts([(flat[i], flat[i + 1]) for i in range(0, len(flat) - 1, 2)], simplify)
        if len(pts) >= 2:
            ln.pts = np_array(pts)
            out.lines.append(ln)
    rb = None
    if bbox is not None:
        rb = [bbox[0], bbox[1], bbox[2], bbox[3]]
    for pt in scene.points:
        if not wanted(pt.layer):
            continue
        if rb is not None and not (bbox[0] <= pt.x <= bbox[2] and bbox[1] <= pt.y <= bbox[3]):
            continue
        out.points.append(pt)
    for tx in scene.texts:
        if not wanted(tx.layer):
            continue
        if rb is not None and not (bbox[0] <= tx.x <= bbox[2] and bbox[1] <= tx.y <= bbox[3]):
            continue
        out.texts.append(tx)
    return out


def np_array(pts):
    """把 [(x,y),...] 变成与解析结果一致的 2 列数组（不依赖 numpy 类型名）。"""
    import numpy as _np
    return _np.asarray(pts, dtype=float).reshape(-1, 2)
