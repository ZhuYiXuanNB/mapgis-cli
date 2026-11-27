r"""写 区文件（.WP）：从环列表生成，支持纯色/图案填充，带账本。"""
import json
from pathlib import Path

from . import core, ledger

DEFAULT_TEMPLATE = r"C:\dev\mapgis-automation\work\colorout\色表.WP"


def load_rings(arg):
    """rings 可以是 JSON 文件路径、或直接的内联 JSON 字符串。

    支持两种形态：
      1) 纯数组：[[[x,y], ...], ...]
      2) 对象：{"rings": [...], "colors": [...], "patterns": [...], "layers": [...]}
    """
    text = None
    p = Path(arg)
    if p.exists():
        text = p.read_text(encoding="utf-8-sig")
    elif arg.strip().startswith(("[", "{")):
        text = arg
    else:
        raise ValueError("rings 参数既不是文件也不是 JSON：%s" % arg)
    data = json.loads(text)
    if isinstance(data, list):
        return {"rings": data}
    if isinstance(data, dict):
        if "rings" not in data:
            raise ValueError("JSON 对象里缺少 rings")
        return data
    raise ValueError("rings 结构不认识")


def _as_list(value, n, name):
    if isinstance(value, (list, tuple)):
        if len(value) != n:
            raise ValueError("%s 个数 %d 与环数 %d 不一致" % (name, len(value), n))
        return list(value)
    return [value] * n


def write_wp(path, rings_arg, colors=1, layers=2, patterns=0, spacing=15.0,
             template=None, dry_run=False):
    doc = load_rings(rings_arg)   # 注：输出子系统里类码 0/1 的区不绘制，默认用 2
    rings = doc["rings"]
    colors = doc.get("colors", colors)
    layers = doc.get("layers", layers)
    patterns = doc.get("patterns", patterns)
    spacing = doc.get("spacing", spacing)

    if not rings:
        raise ValueError("没有环")
    norm = []
    for i, ring in enumerate(rings):
        pts = [(float(p[0]), float(p[1])) for p in ring]
        if len(pts) < 3:
            raise ValueError("第 %d 个环只有 %d 个点" % (i + 1, len(pts)))
        norm.append(pts)

    n = len(norm)
    col_list = _as_list(colors, n, "colors")
    lay_list = _as_list(layers, n, "layers")
    pat_list = _as_list(patterns, n, "patterns")

    out = Path(path)
    tpl = template or DEFAULT_TEMPLATE
    plan = {"wp": str(out), "areas": n,
            "colors": col_list, "layers": lay_list, "patterns": pat_list,
            "spacing": float(spacing), "template": str(tpl),
            "bounds": [min(min(p[0] for p in r) for r in norm), min(min(p[1] for p in r) for r in norm),
                       max(max(p[0] for p in r) for r in norm), max(max(p[1] for p in r) for r in norm)]}
    inputs = [ledger.describe_file(tpl)] + ([ledger.describe_file(doc["_source"])] if doc.get("_source") else [])
    args = {"rings": "%d 个环" % n, "out": str(out), "colors": col_list,
            "layers": lay_list, "patterns": pat_list, "spacing": float(spacing)}

    if dry_run:
        rec = ledger.record("wp.write", "dry-run", args, inputs, [{"path": str(out)}],
                            note="dry-run：未写盘")
        return {"ok": True, "dryRun": True, "ledgerId": rec["id"], "plan": plan}

    if not Path(tpl).exists():
        raise ValueError("模板不存在：%s" % tpl)

    rec = ledger.record("wp.write", "planned", args, inputs, [{"path": str(out)}])
    try:
        mw = core.wl()
        mw.write_wp(str(out), norm, colors=col_list, layers=lay_list,
                    patterns=pat_list, pattern_spacing=float(spacing), template=tpl)
    except Exception as exc:
        ledger.record("wp.write", "failed", args, inputs, [{"path": str(out)}],
                      request_id=rec["id"], note=str(exc))
        raise

    outputs = [ledger.describe_file(out)]
    ledger.record("wp.write", "applied", args, inputs, outputs, request_id=rec["id"])
    return {"ok": True, "wp": str(out), "areas": n, "colors": col_list,
            "patterns": pat_list, "spacing": float(spacing),
            "ledgerId": rec["id"], "outputs": [{"path": o["path"], "bytes": o.get("bytes")} for o in outputs]}

def write_wl_csv(csv_path, out, width=0.15, color=1, ltype=1, xcoef=1.0,
                 template=None, dry_run=False):
    """把 CSV 折线写成 .WL：每行一条折线，x1,y1,x2,y2,...（单位毫米，y 向上）。"""
    import csv as _csv
    mw = core.wl()
    polylines = []
    with open(csv_path, encoding="utf-8-sig", newline="") as fh:
        for raw in _csv.reader(fh):
            vals = [v.strip() for v in raw if v.strip()]
            if len(vals) < 4:
                continue
            nums = [float(v) for v in vals]
            pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            if len(pts) >= 2:
                polylines.append(pts)
    if not polylines:
        raise ValueError("CSV 里没有解析到折线（每行至少 x1,y1,x2,y2）")
    if dry_run:
        xs = [x for pl in polylines for x, _y in pl]
        ys = [y for pl in polylines for _x, y in pl]
        return {"ok": True, "dryRun": True, "lines": len(polylines),
                "bbox": [min(xs), min(ys), max(xs), max(ys)]}
    mw.write_wl(out, polylines, ltype=ltype, color=color, width=width,
                xcoef=xcoef, template=template)
    return {"ok": True, "out": str(out), "lines": len(polylines),
            "width": width, "color": color, "ltype": ltype, "xcoef": xcoef}
