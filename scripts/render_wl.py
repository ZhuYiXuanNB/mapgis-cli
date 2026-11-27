r"""把 .WL 离线渲染成 PNG —— 不启动 MAPGIS。

颜色走系统库 Pcolor.lib（CMYK），线型走 LINESTY.lib（虚线/点/横杠），
线宽用记录里的毫米值，坐标是页面毫米、y 轴向上。

用法：
    python scripts\render_wl.py work\frieren3.WL --out work\frieren_render.png
    python scripts\render_wl.py x.WL --out x.png --width 2000 --linetype --stats
    python scripts\render_wl.py x.WL --out x.png --color 1            # 全部当黑色
"""
import argparse
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))

try:                                   # 公开仓库：实现都在包里
    from mapgis_auto import slib                       # noqa: E402
    from mapgis_auto import vector as mw               # noqa: E402
except ImportError:                    # 私有仓库：兼容 skills 下的薄壳
    sys.path.insert(0, str(ROOT / "skills" / "vector-io" / "scripts"))
    sys.path.insert(0, str(ROOT / "skills" / "system-libs" / "scripts"))
    import mapgis_wl as mw                             # noqa: E402
    import slib                                        # noqa: E402

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover
    sys.exit("需要 pillow：pip install pillow")


def color_rgb(table, no, fallback=(0, 0, 0)):
    """系统库颜色号 -> RGB；0 号按黑处理。"""
    if no in table:
        return slib.cmyk_to_rgb(table[no])
    return fallback


def dash_profile(info, ltype):
    """从 LINESTY 记录推出 (on, off) 交替的虚线序列 + 周期。

    规则（2026-11-27 与 MAPGIS 输出对照定案）：
    - 线型号 N 对应记录 N-1（线型 1 = 实线 = 记录 0）；
    - 元素坐标在单位周期 [0,1] 内，平铺周期固定 1.0（不是元素的最大沿线坐标）；
    - 记录有多个子单元时取第 0 个（实测线型 1..16 与 MAPGIS 输出逐条吻合）。
    """
    if not info or ltype < 1:
        return None
    rec = ltype - 1
    try:
        n_units = len(slib.linesty_units(info, rec))
    except Exception:
        return None
    if not n_units:
        return None
    try:
        els = slib.linesty_elements(info, rec, 0)
    except Exception:
        return None
    period = slib.linesty_tile_period()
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
    cur = 0.0
    merged = []
    for a, b in on:
        a, b = max(0.0, a), max(b, cur)
        if a - cur > 1e-6:
            merged.append((cur, a))
        cur = max(cur, b)
    if cur < period:
        merged.append((cur, period))
    seq = []
    pos = 0.0
    for a, b in merged:
        if a - pos > 1e-6:
            seq.append((0.0, a - pos))
        seq.append((b - a, 0.0))
        pos = b
    if pos < period:
        seq.append((0.0, period - pos))
    if not seq:
        return None
    cycle = sum(a + b for a, b in seq)
    return seq, cycle


def draw_dashed(dr, pts, seq, cycle, scale, color, width):
    """沿折线按 (on,off) 序列铺虚线。"""
    if not seq or cycle <= 0:
        return False
    si = 0
    on_len, off_len = seq[0]
    phase = on_len  # 已消耗
    drawing = on_len > 1e-9
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg = float(np.hypot(x1 - x0, y1 - y0))
        if seg < 1e-9:
            continue
        ux, uy = (x1 - x0) / seg, (y1 - y0) / seg
        pos = 0.0
        while pos < seg:
            remain = (on_len if drawing else off_len) - (on_len - phase if drawing else off_len - phase)
            remain = (on_len - phase) if drawing else (off_len - phase)
            remain = max(1e-9, remain)
            step = min(remain, seg - pos)
            if drawing:
                ax = x0 + ux * pos
                ay = y0 + uy * pos
                bx = x0 + ux * (pos + step)
                by = y0 + uy * (pos + step)
                dr.line([(ax, ay), (bx, by)], fill=color, width=width)
            pos += step
            phase += step
            if drawing and phase >= on_len - 1e-9:
                drawing = False
                si = (si + 1) % len(seq)
                on_len, off_len = seq[si]
                phase = 0.0
            elif not drawing and phase >= off_len - 1e-9:
                drawing = True
                si = (si + 1) % len(seq)
                on_len, off_len = seq[si]
                phase = 0.0
    return True


def render(wl_path, out_path, width=1800, margin=40, linetype=False,
           color_table=None, force_color=None, stats=False, scale_pow=2):
    lines = mw.read_wl(wl_path)
    if not lines:
        raise SystemExit("没有线")
    xs = np.concatenate([l["xy"][:, 0] for l in lines])
    ys = np.concatenate([l["xy"][:, 1] for l in lines])
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    span_x, span_y = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    ss = scale_pow if scale_pow > 0 else 1          # 超采样倍数
    W, M = width * ss, margin * ss
    sc = (W - 2 * M) / span_x
    height = int(span_y * sc) + 2 * M
    img = Image.new("RGB", (W, height), "white")
    dr = ImageDraw.Draw(img)

    table = slib.read_pcolor(color_table) if color_table else {}
    info = slib.read_linesty(Path(color_table).parent / "LINESTY.lib") if (color_table and linetype) else None
    profiles = {}

    def T(x, y):
        return (M + (x - x0) * sc, M + (y1 - y) * sc)

    n_dash = 0
    for line in lines:
        pts = [T(x, y) for x, y in line["xy"]]
        col = force_color or color_rgb(table, line["color"])
        w = max(1, int(round((line.get("width") or 0.2) * sc)))
        prof = None
        if info is not None:
            lt = line["ltype"]
            if lt not in profiles:
                profiles[lt] = dash_profile(info, lt)
            prof = profiles[lt]
        if prof:
            seq, cycle = prof
            k = (line.get("xcoef") or 1.0) * sc      # 线型单位 -> 像素（含记录里的 X 系数）
            seq_px = [(a * k, b * k) for a, b in seq]
            if draw_dashed(dr, pts, seq_px, cycle * k, sc, col, w):
                n_dash += 1
                continue
        dr.line(pts, fill=col, width=w)

    if ss > 1:                              # 超采样，线条更干净
        img = img.resize((width, int(round(height / ss))), Image.LANCZOS)
    img.save(out_path)
    print("写出 %s  %dx%d  折线 %d 条%s" % (
        out_path, img.size[0], img.size[1], len(lines),
        "（虚线 %d 条）" % n_dash if n_dash else ""))
    if stats:
        import collections
        print("  范围 x %.1f..%.1f  y %.1f..%.1f" % (x0, x1, y0, y1))
        print("  颜色", dict(sorted(collections.Counter(l["color"] for l in lines).items())))
        print("  线型", dict(sorted(collections.Counter(l["ltype"] for l in lines).items())))
        print("  图层", dict(sorted(collections.Counter(l["layer"] for l in lines).items())))
        print("  线宽", dict(sorted(collections.Counter(round(l.get("width") or 0, 2) for l in lines).items())))
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wl")
    ap.add_argument("--out", default="wl_render.png")
    ap.add_argument("--width", type=int, default=1800)
    ap.add_argument("--margin", type=int, default=40)
    ap.add_argument("--linetype", action="store_true", help="按 LINESTY 画虚线")
    ap.add_argument("--color-table", default=r"C:\mapgis67\Slib\Pcolor.lib")
    ap.add_argument("--color", type=int, default=None, help="强制颜色号")
    ap.add_argument("--stats", action="store_true")
    a = ap.parse_args()
    fc = slib.read_pcolor(a.color_table) if (a.color is not None and a.color_table) else None
    force = color_rgb(fc, a.color) if fc is not None else None
    render(a.wl, a.out, a.width, a.margin, a.linetype, a.color_table, force, a.stats)


if __name__ == "__main__":
    main()
