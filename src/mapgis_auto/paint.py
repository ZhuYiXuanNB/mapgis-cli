r"""Scene -> 图像（纯绘制层，不碰文件系统与平台 API）。

输入是 model.Scene（页面毫米 + 已解析的图形/颜色），输出 PIL.Image。
移植到 Dart/Kotlin/WASM 时，按这个文件的绘制语义重写即可。
"""
import math

MM_PER_INCH = 25.4


def _dashed(dr, pts, seq, unit_px, color, width, color2=None):
    if not seq or unit_px <= 0:
        return False
    lengths = [max(1e-6, v * unit_px) for pair in seq for v in pair]
    drawing = seq[0][0] > 1e-9
    si, phase = 0, 0.0
    dash_index = 0
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg < 1e-9:
            continue
        ux, uy = (x1 - x0) / seg, (y1 - y0) / seg
        pos = 0.0
        while pos < seg - 1e-9:
            idx = si * 2 + (0 if drawing else 1)
            remain = lengths[idx] - phase
            if remain <= 1e-9:
                drawing = not drawing
                si = (si + 1) % len(seq)
                phase = 0.0
                continue
            step = min(remain, seg - pos)
            if drawing:
                use = color
                if color2 and (dash_index % 2):
                    use = color2
                dr.line([(x0 + ux * pos, y0 + uy * pos),
                         (x0 + ux * (pos + step), y0 + uy * (pos + step))],
                        fill=use, width=width)
                dash_index += 1
            pos += step
            phase += step
    return True


def _tile(pattern, tile_px, k, ss=2):
    """把图案的一组形状画成一格 RGBA（坐标 0..1 → 0..size）。"""
    from PIL import Image, ImageDraw
    size = max(4, int(tile_px * ss))
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    m = size - 1
    for kind, pts, rgb, width_mm in pattern:
        poly = [(min(m, max(0.0, x * m)), min(m, max(0.0, y * m))) for x, y in pts]
        if len(poly) < 2:
            continue
        if kind == "fill":
            dr.polygon(poly, fill=rgb)
        else:
            lw = max(1, int(round(width_mm * k * ss)))
            dr.line(poly, fill=rgb, width=lw)
    return img.resize((max(4, int(tile_px)), max(4, int(tile_px))), Image.LANCZOS)


def paint(scene, dpi=300, background="white"):
    """把 Scene 画成 PIL.Image（RGB）。"""
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = scene.page
    k = dpi / MM_PER_INCH
    W = max(1, int(round((x1 - x0) * k)))
    H = max(1, int(round((y1 - y0) * k)))
    img = Image.new("RGB", (W, H), background)
    dr = ImageDraw.Draw(img)

    def T(x, y):
        return ((x - x0) * k, H - (y - y0) * k)

    # --- 区：先填底色，再铺图案，最后画边界
    for area in scene.areas:
        for ring in area.rings:
            poly = [T(float(x), float(y)) for x, y in ring]
            if len(poly) < 3:
                continue
            dr.polygon(poly, fill=area.color)
            if area.pattern:
                # 实测（300/150dpi，spacing 2..15mm）：图案单元边长 = spacing（不是 spacing/4；
                # 看到的 1/4 间距是图案内部的横线间距）。对应 scale=(spacing/zoom)/10、zoom=1。
                tile_px = max(4, int(round(area.spacing_mm * k)))
                tile = _tile(area.pattern, tile_px, k)
                xs = [q[0] for q in poly]
                ys = [q[1] for q in poly]
                bx0, by0 = int(min(xs)), int(min(ys))
                bx1, by1 = int(max(xs)), int(max(ys))
                if bx1 > bx0 and by1 > by0:
                    mask = Image.new("L", (bx1 - bx0, by1 - by0), 0)
                    ImageDraw.Draw(mask).polygon([(q[0] - bx0, q[1] - by0) for q in poly], fill=255)
                    under = Image.new("RGB", (bx1 - bx0, by1 - by0), area.color)
                    tw, th = tile.size
                    # 相位锚在页面左下角 (x0, y0)：x 从 0 起，y 从图像底边起（图像 y 向下）
                    gx0 = bx0 - (bx0 % tw)
                    off_y = H % th                      # 底边对齐到网格线
                    gy0 = off_y + th * ((by0 - off_y) // th)
                    for gy in range(gy0, by1, th):
                        for gx in range(gx0, bx1, tw):
                            under.paste(tile, (gx - bx0, gy - by0), tile)
                    img.paste(under, (bx0, by0), mask)

    # --- 线
    for ln in scene.lines:
        pts = [T(float(x), float(y)) for x, y in ln.pts]
        if len(pts) < 2:
            continue
        w = max(1, int(round(ln.width_mm * k)))
        unit_px = ln.unit_mm * k
        # aux（@24）语义未定：实测 MAPGIS 在 aux≠0 时根本不画这条线，
        # 我们仍按主色绘制（不丢数据），但不使用未证实的「第二颜色」。
        if ln.dash and _dashed(dr, pts, ln.dash, unit_px, ln.color, w):
            continue
        dr.line(pts, fill=ln.color, width=w)

    # --- 点（子图符号）
    for pt in scene.points:
        cx, cy = T(pt.x, pt.y)
        ys = [q[1] for _t, p, _w in pt.shapes for q in p]
        if not ys:
            continue
        hgt = max(max(ys) - min(ys), 1e-6)
        sc = (pt.size_mm * k) / hgt
        ang = math.radians(pt.angle or 0.0)

        def R(x, y):
            # 符号坐标 y 向上、绕点中心旋转，再映射到屏幕
            px, py = x * sc, -y * sc
            if ang:
                ca, sa = math.cos(ang), math.sin(ang)
                px, py = px * ca - py * sa, px * sa + py * ca
            return (cx + px, cy + py)

        for t, pts, width_mm in pt.shapes:
            if len(pts) < 2:
                continue
            poly = [R(q[0], q[1]) for q in pts]
            lw = max(1, int(round(width_mm * k)))
            if t in (0, 1, 4, 5):
                dr.polygon(poly, fill=pt.color)
            if t in (1, 2, 5, 6):
                dr.line(poly, fill=pt.color, width=lw)
            if t == 3:
                dr.line(poly, fill=pt.color, width=lw)

    # --- 注记（文字点）：PIL 不能直接旋转文字，先画到小图再旋转贴回
    if scene.texts:
        _draw_texts(img, scene, k, T)

    return img


_FONT_PATHS = [
    r"C:\Windows\Fonts\simsun.ttc",      # 宋体：MAPGIS 默认中文注记就是宋体
    r"C:\Windows\Fonts\simfang.ttf",     # 仿宋
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\arial.ttf",
]


_FONT_PATHS = [
    r"C:\Windows\Fonts\simsun.ttc",      # 宋体：MAPGIS 默认中文注记字体
    r"C:\Windows\Fonts\simfang.ttf",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
]

# 实测（fonts2_montage）：MAPGIS enfont=2 的 ASCII 是衬线体（Times 类，A 墨迹 ≈0.72em），
# 而宋体的拉丁字形只有 ≈0.54em —— 混排时英文会明显偏窄。故 ASCII 单独用 Times。
_LATIN_FONT = r"C:\Windows\Fonts\times.ttf"


def _font(size_px, cjk=True):
    from PIL import ImageFont
    paths = _FONT_PATHS if cjk else [_LATIN_FONT] + _FONT_PATHS
    for path in paths:
        try:
            return ImageFont.truetype(path, size_px)
        except Exception:
            continue
    return ImageFont.load_default()


def _is_cjk(ch):
    return ord(ch) > 0x2E7F


def _render_line(text, h_px, color):
    """逐字排版：CJK 用宋体、ASCII 用 Times（对应 .WT 的 cnfont/enfont）。"""
    from PIL import Image, ImageDraw
    fonts = {}
    widths = []
    for ch in text:
        key = _is_cjk(ch)
        f = fonts.get(key)
        if f is None:
            f = _font(h_px, cjk=key)
            fonts[key] = f
        widths.append(f.getlength(ch))
    total = max(1, int(round(sum(widths))))
    pad = int(h_px * 1.5)
    canvas = Image.new("RGBA", (total + pad * 2, int(h_px * 2.2) + pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    x = float(pad)
    base = pad + int(h_px * 1.05)
    for ch, w in zip(text, widths):
        f = fonts[_is_cjk(ch)]
        d.text((x, base), ch, font=f, fill=color, anchor="ls")
        x += w
    return canvas


def _draw_texts(img, scene, k, T):
    from PIL import Image, ImageDraw
    for tx in scene.texts:
        # 实测：字高字段就是 em（墨迹高 ≈0.93*字高）
        h_px = max(4, int(round(tx.h_mm * k)))
        tmp = _render_line(tx.text, h_px, tx.color)
        sx = 1.0 if not tx.h_mm else max(0.2, (tx.w_mm or tx.h_mm) / tx.h_mm)
        ink = tmp.getbbox()
        if not ink:
            continue
        tmp = tmp.crop(ink)
        if abs(sx - 1.0) > 0.02:
            tmp = tmp.resize((max(1, int(tmp.size[0] * sx)), tmp.size[1]), Image.LANCZOS)

        # 注记样式（@53）实测：
        #   0x01 左斜 / 0x02 右斜 → 水平剪切（竖线倾斜，横线不动）
        #   0x04 → **纵向剪切**（横线倾斜、竖线仍竖直，字高按 0.2*字宽 增大），不是横向斜切
        style = int(getattr(tx, "style", 0) or 0)
        shear, v_shear = 0.0, 0.0
        if style & 0x01:
            shear = 0.23
        elif style & 0x02:
            shear = -0.38
        if style & 0x04:
            v_shear = 0.20
        if abs(v_shear) > 1e-3:
            w1, h1 = tmp.size
            extra = int(abs(v_shear) * w1) + 2
            canvas = Image.new("RGBA", (w1, h1 + extra), (0, 0, 0, 0))
            canvas.paste(tmp.transform((w1, h1 + extra), Image.AFFINE,
                                       (1.0, 0.0, 0.0, -v_shear, 1.0, 0.0), Image.BICUBIC), (0, 0))
            bb0 = canvas.getbbox()
            tmp = canvas.crop(bb0) if bb0 else canvas
        if abs(shear) > 1e-3:
            w1, h1 = tmp.size
            extra = int(abs(shear) * h1) + 2
            canvas = Image.new("RGBA", (w1 + extra, h1), (0, 0, 0, 0))
            c_off = -abs(shear) * h1 if shear < 0 else 0.0
            canvas.paste(tmp.transform((w1 + extra, h1), Image.AFFINE,
                                       (1.0, -shear, c_off, 0.0, 1.0, 0.0), Image.BICUBIC), (0, 0))
            bb = canvas.getbbox()
            tmp = canvas.crop(bb) if bb else canvas
        if tx.angle:
            tmp = tmp.rotate(-tx.angle, expand=True, resample=Image.BICUBIC)
        x, y = T(tx.x, tx.y)
        h_mm = tx.h_mm or 1.0
        img.paste(tmp, (int(round(x + 0.175 * h_mm * k)),
                        int(round(y - 0.97 * h_mm * k))), tmp)
