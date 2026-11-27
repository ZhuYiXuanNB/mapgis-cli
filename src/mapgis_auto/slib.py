"""MAPGIS 6.7 系统库（Slib）读写小工具。

覆盖：
  * Pcolor.lib   颜色库（1578 色，记录 4 字节 = K,C,M,Y）
  * Colorlib.lib 旧版/C.U.G 颜色表（871 色，4 字节 K,C,M,Y）
  * subgraph.lib 子图库（符号）
  * LINESTY.lib  线型库
  * FILLGRPH.lib 图案库
  * Geomap.dic   地学名称字典

约定：颜色对外一律用 (C,M,Y,K)，各分量 0..255（255 = 100% 油墨）。
注意文件里的字节顺序是 K,C,M,Y —— 第一个字节是黑版，不是青版。
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

PCOLOR_SIG = b"PCOLOR 3"
PCOLOR_HEADER = 124
PCOLOR_REC = 32


def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


# ---------------------------------------------------------------- Pcolor.lib
def read_pcolor(path):
    """读 Pcolor.lib，返回 dict[int, (C,M,Y,K)]，颜色号 -> CMYK。

    颜色号 1..N 对应第 1..N 条记录；第 0 条是与 1 号重复的黑色，颜色号 0 不使用。
    """
    p = Path(path)
    b = p.read_bytes()
    if b[:8] != PCOLOR_SIG:
        raise ValueError(p.name + ": 不是 Pcolor.lib")
    count = _u16(b, 8)
    need = PCOLOR_HEADER + PCOLOR_REC * count
    if len(b) != need:
        raise ValueError(p.name + ": 大小不符 " + str(len(b)) + " != " + str(need))
    out = {}
    for no in range(count):
        o = PCOLOR_HEADER + PCOLOR_REC * no
        k, c, m, y = b[o], b[o + 1], b[o + 2], b[o + 3]
        out[no] = (c, m, y, k)
    return out


def write_pcolor(path, colors, template=None):
    """写 Pcolor.lib：只改给出的颜色号，其余沿用 template。

    colors: dict[int, (C,M,Y,K)]，如 {100: (255, 0, 255, 0)}。
    template 必填，用真实 Pcolor.lib 克隆 124 B 头与全部记录。
    """
    if template is None:
        raise ValueError("write_pcolor 需要 template（真实 Pcolor.lib）")
    b = bytearray(Path(template).read_bytes())
    count = _u16(b, 8)
    for no, cmyk in colors.items():
        if not 0 <= no < count:
            raise ValueError("颜色号 " + str(no) + " 超出 0.." + str(count - 1))
        c, m, y, k = cmyk
        o = PCOLOR_HEADER + PCOLOR_REC * no
        b[o:o + 4] = bytes((k, c, m, y))
    Path(path).write_bytes(bytes(b))
    return bytes(b)


def cmyk_to_rgb(cmyk):
    """CMYK(0..255) -> RGB，朴素公式 R = 255*(1-C)*(1-K)。"""
    c, m, y, k = cmyk
    r = round(255 * (255 - c) / 255 * (255 - k) / 255)
    g = round(255 * (255 - m) / 255 * (255 - k) / 255)
    bl = round(255 * (255 - y) / 255 * (255 - k) / 255)
    return (r, g, bl)


def rgb_to_cmyk(rgb):
    """RGB -> CMYK(0..255)，cmyk_to_rgb 的逆。"""
    r, g, b = rgb
    k = 255 - max(r, g, b)
    if k == 255:
        return (0, 0, 0, 255)
    den = 255 - k
    c = round((den - r) * 255 / den)
    m = round((den - g) * 255 / den)
    y = round((den - b) * 255 / den)
    return (c, m, y, k)


def nearest_color(table, rgb):
    """在颜色表里找最接近 rgb 的颜色号（加权欧氏距离）。"""
    tr, tg, tb = rgb
    best = None
    for no, cmyk in table.items():
        r, g, b = cmyk_to_rgb(cmyk)
        d = 2 * (r - tr) ** 2 + 4 * (g - tg) ** 2 + 3 * (b - tb) ** 2
        if best is None or d < best[0]:
            best = (d, no)
    return best[1]


# -------------------------------------------------------------- Colorlib.lib
COLORLIB_SIG = b"C.U.G  Color"
COLORLIB_HEADER = 16
COLORLIB_REC = 4


def read_colorlib(path):
    """读 Colorlib.lib，返回 dict[int, (C,M,Y,K)]，下标 0 起。"""
    p = Path(path)
    b = p.read_bytes()
    if b[:12] != COLORLIB_SIG:
        raise ValueError(p.name + ": 不是 Colorlib.lib")
    count = _u32(b, 12)
    if len(b) != COLORLIB_HEADER + COLORLIB_REC * count:
        raise ValueError(p.name + ": 大小不符")
    out = {}
    for i in range(count):
        o = COLORLIB_HEADER + 4 * i
        k, c, m, y = b[o], b[o + 1], b[o + 2], b[o + 3]
        out[i] = (c, m, y, k)
    return out


# ------------------------------------------------------------------- 容器
def _check_monotonic(offs, name):
    for i in range(len(offs) - 1):
        if offs[i + 1] and offs[i] >= offs[i + 1]:
            raise ValueError(name + ": 第 " + str(i) + " 条偏移不递增")


def read_subgraph(path):
    """读子图库索引：count / offsets / 36 B 填充块。

    注意：u32@0 是"条数 + 1"，最后一项是 0 哨兵；真正的符号号是 0..count-2。
    """
    p = Path(path)
    b = p.read_bytes()
    count = _u32(b, 0)
    table_end = 4 + 4 * count
    offsets = [_u32(b, 4 + 4 * i) for i in range(count)]
    _check_monotonic(offsets[:-1], p.name)
    return {"count": count, "symbols": count - 1, "offsets": offsets,
            "table_end": table_end, "gap_block": b[table_end:offsets[0]], "data": b}


def subgraph_symbol_record(info, sym):
    """按 MAPGIS 的符号号取记录（**1 起**）：符号 N 的记录在 offsets[N-1]。

    索引表 516 项 = 515 个真实符号 + 1 个 0 哨兵，所以合法符号号是 1..515。
    这一点由「写 .WT 指定符号号 → 开 MAPGIS 截图 → 与离线渲染逐像素比对」验证：
    符号 15/3/456/48 分别对上 offsets[14]/[2]/[455]/[47]，墨迹质心一致（≤1px）。
    """
    if not 1 <= sym <= len(info["offsets"]) - 1:
        raise IndexError("符号号超出范围（1..%d）" % (len(info["offsets"]) - 1))
    return subgraph_record(info, sym - 1)


def subgraph_record(info, no):
    """取索引表第 no 项（**0 起**）的原始记录；外部一般用 subgraph_symbol_record。"""
    offs = info["offsets"]
    if not 0 <= no < len(offs):
        raise IndexError("符号号超出范围")
    start = offs[no]
    nxt = offs[no + 1] if no + 1 < len(offs) else 0
    end = nxt if nxt > start else len(info["data"])   # 末项是 0 哨兵
    return info["data"][start:end]


def subgraph_header(rec):
    """子图记录前 4 字节：(类型, 长度字段)。"""
    return struct.unpack_from("<2H", rec, 0)


def read_linesty(path):
    """读线型库索引：count / entries[(绝对偏移, 子单元数)] / 54 B 填充块。"""
    return _read_bytes_lib(path)


def read_fillgrph(path):
    """读图案库索引，结构同线型库。"""
    return _read_bytes_lib(path)


def _read_bytes_lib(path):
    p = Path(path)
    b = p.read_bytes()
    count = _u32(b, 0)
    table_end = 6 + 6 * count
    if table_end > len(b):
        raise ValueError(p.name + ": 条数与文件大小不符")
    entries = []
    for i in range(count):
        o = 6 + 6 * i
        entries.append((_u32(b, o), _u16(b, o + 4)))
    _check_monotonic([e[0] for e in entries[:-1]], p.name)
    return {"count": count, "symbols": count - 1, "entries": entries,
            "table_end": table_end, "gap_block": b[table_end:entries[0][0]], "data": b}


def linesty_units(info, no):
    """线型记录开头的 (绝对偏移, 字节数) 子单元表；图案库不适用。"""
    return bytes_lib_units(info, no)


def fillgrph_record(info, no):
    """图案库记录：返回 (原始字节, 头字段)。

    头字段：u16 kind, u16 段长, u32 段数, u16 保留, hmm 之后才是参数与浮点坐标。
    这里只做容器级解析，具体图案语义尚未完整逆出。
    """
    rec = bytes_lib_record(info, no)
    if len(rec) < 10:
        raise ValueError("图案记录太短")
    kind, seglen, segcount = struct.unpack_from("<HHI", rec, 0)
    return rec, {"kind": kind, "seglen": seglen, "segcount": segcount}


def bytes_lib_record(info, no):
    """取线型/图案库第 no 条记录原始字节。"""
    entries = info["entries"]
    if not 0 <= no < len(entries):
        raise IndexError("记录号超出范围")
    start = entries[no][0]
    nxt = entries[no + 1][0] if no + 1 < len(entries) else 0
    end = nxt if nxt > start else len(info["data"])   # 末项是 0 哨兵
    return info["data"][start:end]


def bytes_lib_units(info, no):
    """把记录开头的 (绝对偏移, 长度) 子单元表解析出来。"""
    rec_start = info["entries"][no][0]
    n = info["entries"][no][1]
    if n == 0:
        return []
    out = []
    for i in range(n):
        o = rec_start + 6 * i
        out.append((_u32(info["data"], o), _u16(info["data"], o + 4)))
    return out


# ------------------------------------------------------------- 线型元素解析
# 线型库是三层结构（GetType / 线型生成 / 线型绘制 实测确认）：
#   [文件] u32 count + count×6B(u32 记录偏移, u16 子单元数) + 54B 0
#   [线型] 子单元表：每个子单元 6B = (u32 绝对偏移, u16 字节数)
#   [子单元] 形状记录：u16 n + n×6B 元素描述符 + f32 数组
# 元素描述符 = {u8 type; u8 pen; u16 npts; u16 idx}
#   type 低 5 位是类型，|0x20 表示"用第二种颜色"（线型绘制 里读 this+0x1df 而不是 +0x1db）
#   pen  = 0 表示沿用线宽，否则是笔宽档位（查 PEN_WIDTH_MM）
#   npts = 元素消费的浮点数个数（type 0/1/5 是点的个数 ×2；2/3 是 3；4 是 5）
#   idx  = 起始浮点下标
LINESTY_TYPES = {
    0: "线段(4 浮点: x0,y0,x1,y1)",
    1: "折线/填充块(2n 浮点)",
    2: "圆环(3 浮点: x,y,r)",
    3: "实心圆(3 浮点: x,y,r)",
    4: "圆弧(5 浮点: x,y,r,a0,a1)",
    5: "粗线段(2 点，带接头)",
    6: "填充带(5 浮点: x0,y0,x1,y1,h)",
}


def linesty_elements(info, no, unit=0):
    """解析线型 no 的第 unit 个子单元，返回元素列表。

    每个元素: {"type","flag","pen","npts","idx","floats"}
      type   0..6，见 LINESTY_TYPES
      flag   True = 描述符带 0x20，MAPGIS 用第二种颜色画
      pen    笔宽档位（0 = 沿用线宽）
      floats 该元素占用的浮点（个数按类型换算好）
    """
    units = linesty_units(info, no)
    if not 0 <= unit < len(units):
        raise IndexError("子单元号超出范围")
    off, ln = units[unit]
    data = info["data"]
    rec = data[off:off + ln]
    if len(rec) != ln:
        raise ValueError("子单元越界")
    n = struct.unpack_from("<H", rec, 0)[0]
    if n == 0 or 2 + 6 * n > ln:
        raise ValueError("元素表长度不符")
    nfloat = (ln - 2 - 6 * n) // 4
    fl = list(struct.unpack_from("<%df" % nfloat, rec, 2 + 6 * n))
    out = []
    for i in range(n):
        raw, pen, npts, idx = struct.unpack_from("<BBHH", rec, 2 + 6 * i)
        flag = raw >= 0x20
        typ = raw - 0x20 if flag else raw
        if typ in (0, 1, 5, 6):
            count = 2 * npts
        elif typ == 4:
            count = 5
        else:
            count = 3
        if idx + count > len(fl):
            raise ValueError("元素 %d 的浮点越界" % i)
        out.append({"type": typ, "flag": flag, "pen": pen, "npts": npts,
                    "idx": idx, "floats": fl[idx:idx + count]})
    return out


# 线型平铺周期：元素坐标设计在单位周期 [0,1] 内，沿线按 1.0 重复
# （实测 2026-11-27：周期取"最大沿线坐标"会错，线型 1 的 0.625 只是段长，
#   真正平铺周期是 1.0；再乘 .WL 里的 X 系数/线型比例得到实际毫米）
LINESTY_TILE_PERIOD = 1.0


def linesty_tile_period(info=None, no=None, unit=0):
    """线型平铺周期（库单位）= 1.0；实际长度 = 1.0 × 线型比例（.WL +35/+39 的 X 系数）。"""
    return LINESTY_TILE_PERIOD


def linesty_period(info, no, unit=0):
    """一个子单元沿线的"周期长度"：取元素里最大的沿线坐标。

    线型库没有单独的周期字段，MAPGIS 用子单元之间首尾相接的方式铺开
    （线型绘制 里按累计长度续接），所以取最大 x 作为本段的长度。
    """
    els = linesty_elements(info, no, unit)
    best = 0.0
    for e in els:
        fl = e["floats"]
        if e["type"] in (0, 5, 6):
            best = max(best, abs(fl[0]), abs(fl[2]) if len(fl) > 2 else 0.0)
        elif e["type"] == 1:
            best = max(best, max(abs(fl[0::2]) or [0.0]))
        else:
            best = max(best, abs(fl[0]))
    return best or 1.0


# ---------------------------------------------------------------- Geomap.dic
def read_geomap_names(path):
    """Geomap.dic 里 NUL 分隔、空格填充的名称（GBK）。"""
    b = Path(path).read_bytes()
    names = []
    for chunk in b.split(b"\0"):
        s = chunk.decode("gbk", errors="replace").strip()
        if s:
            names.append(s)
    return names


# ------------------------------------------------------- 「输出色表」点文件
def read_color_table_wt(path):
    """解析 MAPGIS「输出色表」点文件，返回 {颜色号: (C,M,Y,K)}。

    每格 5 条注记：No:N / K=.. / C=.. / M=.. / Y=..
    """
    b = Path(path).read_bytes()
    if b[:8] != b"WMAP\x60D22":
        raise ValueError(Path(path).name + ": 不是点文件")
    ds = struct.unpack_from("<i", b, 12)[0]
    idx = [struct.unpack_from("<2i", b, ds + 10 * i) for i in range(16)]
    r0, v0 = idx[0]
    n = v0 // 93 - 1
    o1, v1 = idx[1]
    pool = b[o1:o1 + v1]
    bypos = {}
    for i in range(1, n + 1):
        rec = b[r0 + 93 * i: r0 + 93 * (i + 1)]
        x = round(struct.unpack_from("<d", rec, 7)[0], 2)
        y = round(struct.unpack_from("<d", rec, 15)[0], 2)
        ln = struct.unpack_from("<H", rec, 1)[0]
        off = struct.unpack_from("<I", rec, 3)[0]
        bypos[(x, y)] = pool[off:off + ln].decode("gbk", "replace")
    colors = {}
    for (x, y), t in bypos.items():
        m = re.match(r"No:(\d+)$", t)
        if not m:
            continue
        no = int(m.group(1))
        d = {}
        for dy in (-2, -4, -6, -8):
            v = bypos.get((x, y + dy), "")
            mm = re.match(r"([CMYK])=(\d+)$", v)
            if mm:
                d[mm.group(1)] = int(mm.group(2))
        if len(d) == 4:
            colors[no] = (d["C"], d["M"], d["Y"], d["K"])
    return colors

# ---------------------------------------------------------- 图案库记录
# 图案记录读取 实测结果：图案记录与 subgraph.lib **完全同构**
#   seek(图案号*6) -> {u32 记录偏移; u16 子块数}（索引项与线型库一致）
#   记录：u16 parts + u16 nfloats + parts×10B 描述符 + Σnpoly×u16 点数 + nfloats×f32
# 所以直接复用 subgraph_symbol / subgraph_shapes 解析。


def fillgrph_symbol(info, no):
    """解析图案库第 no 号图案（1 起），返回与 subgraph_symbol 相同的结构。

    实测：本机 Slib 193 个图案、SuvSlib 40 个，按子图记录格式解析**全部自洽**。
    """
    return subgraph_symbol(bytes_lib_record(info, no))


def fillgrph_shapes(info, no, arc_steps=64):
    """图案 -> [(type, [(x,y)...], desc)]，坐标归一化 0..1（y 向上）。"""
    return subgraph_shapes(bytes_lib_record(info, no), arc_steps)


# ---------------------------------------------------------- 笔宽档位表
# _SetPen(int width, int color) 里 width 不是毫米，而是档位（0..32），
# 真正毫米数查 mapdsp60.dll 的 .data:0x34020 那张 doubles 表，再乘当前缩放。
# 实测：档位 4 -> 0.15 mm，在 1 px/mm 的显示下就是 1 px 细线。
PEN_WIDTH_MM = (
    0.05, 0.05, 0.08, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40,   # 0..9
    0.50, 0.60, 0.70, 0.80, 0.90, 1.00, 1.10, 1.20, 1.30, 1.40,   # 10..19
    1.50, 1.60, 1.70, 1.80, 1.90, 2.00, 2.10, 2.20, 2.30, 2.40,   # 20..29
    2.50, 2.60, 2.70,                                             # 30..32
)


def pen_width_mm(level):
    """子图描述符里的 width 档位 -> 毫米。"""
    return PEN_WIDTH_MM[min(max(int(level), 0), len(PEN_WIDTH_MM) - 1)]


# ---------------------------------------------------------- 子图记录解析
def subgraph_symbol(rec):
    """解析子图记录（格式由实测确认）。

    返回 dict:
      parts   子块数
      descs   [{type, brush, pen, width, npoly}, ...] 每个子块 10 字节
      counts  每条折线的点数（sum(npoly) 个 u16）
      floats  坐标浮点数（类型 0/1/2 为 x,y 交替；类型 3..6 为 6 个浮点）
      used    实际消费的字节数（应等于 len(rec)）
    """
    import struct as _s
    parts, nfloats = _s.unpack_from("<HH", rec, 0)
    o = 4
    descs = []
    for _ in range(parts):
        if o + 10 > len(rec):
            raise ValueError("子图记录在描述符处截断")
        t, brush, pen, width, npoly = _s.unpack_from("<5H", rec, o)
        descs.append({"type": t, "brush": brush, "pen": pen,
                      "width": width, "npoly": npoly})
        o += 10
    npolys = sum(d["npoly"] for d in descs)
    if o + 2 * npolys + 4 * nfloats > len(rec):
        raise ValueError("子图记录长度与头部不符")
    counts = list(_s.unpack_from("<%dH" % npolys, rec, o))
    o += 2 * npolys
    floats = list(_s.unpack_from("<%df" % nfloats, rec, o))
    o += 4 * nfloats
    return {"parts": parts, "descs": descs, "counts": counts,
            "floats": floats, "used": o, "size": len(rec)}


def arc_points(cx, cy, r, a0, a1, steps=64):
    """按 _Arc 的算法把 (圆心, 半径, 起止角) 采样成折线，文件坐标（y 与符号库一致）。

    实测 _Arc 确认：
      * 角度单位为度，画的是 **圆** 的一段（没有椭圆）——只有 1 个半径；
      * 步数由驱动器的弧段设置决定，默认 20 段；
      * 从 a0 逆着 +角度方向走到 a1，跨度为 2π 时补满整圈；
      * 点 = (cx + r*cos(a), cy + r*sin(a))，a 递增。
    """
    import math
    raw = a1 - a0
    if raw == 0.0:
        # _Arc 对 (a0 == a1) 只画起点；整圆由调用方显式传 0/360（类型 4/5/6）
        return [(cx + r * math.cos(math.radians(a0)),
                 cy + r * math.sin(math.radians(a0)))]
    span = raw % 360.0 or 360.0
    n = max(2, int(round(steps * span / 360.0)))
    out = []
    for k in range(n + 1):
        a = math.radians(a0 + span * k / n)
        out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def subgraph_shapes(rec, arc_steps=64):
    """把记录展开成 [(type, [(x,y), ...], desc)]，坐标为文件原始值（0..1 归一化）。

    类型语义由实测确认（vtable +0x98 起点 / +0xa0 弧 /
    +0xa8 圆 / +0xb0 实心圆 / +0xc0 折线 / +0xc4 填充）：

      type 0  只填充            brush
      type 1  填充 + 描边       brush + pen
      type 2  只描边            pen
      type 3  圆弧             6 浮点 cx,cy,r,a0,a1,保留；只描边（+0xa0）
      type 4  实心圆           3 浮点 cx,cy,r；只填充（+0xb0）
      type 5  实心圆 + 圆环     填充 + 描边（+0xb0 和 +0xa8 各画一次）
      type 6  圆环             只描边（+0xa8）

    返回 (s, out)。类型 3..6 的 6 个浮点里第 6 个在本机 Slib 的 387 个子块中恒为 0，
    实测里也没有被读取——是保留字段，不是第二个半径。

    坐标沿用文件里的符号坐标：**y 轴向上**（与 MAPGIS 显示一致，但和屏幕 y 向下相反）。
    出图时要把 y 取反，见 render_symbols.py；这一点已用「MAPGIS 截图 vs 离线渲染」
    的墨迹质心比对确认（锚符号 456 的质心在插入点上方 74px，翻转后完全重合）。
    """
    s = subgraph_symbol(rec)
    out = []
    fi = ci = 0
    for d in s["descs"]:
        t, n = d["type"], d["npoly"]
        if t < 3 or t > 6:
            for _ in range(n):
                cnt = s["counts"][ci]
                ci += 1
                pts = [(s["floats"][fi + 2 * k], s["floats"][fi + 2 * k + 1])
                       for k in range(cnt)]
                fi += 2 * cnt
                out.append((t, pts, d))
        else:
            if fi + 6 > len(s["floats"]):
                raise ValueError("圆弧子块浮点数不足：需要 6 个")
            cx, cy, r, a0, a1 = s["floats"][fi:fi + 5]
            fi += 6
            if t == 3:
                pts = arc_points(cx, cy, r, a0, a1, arc_steps)
            else:
                pts = arc_points(cx, cy, r, 0.0, 360.0, arc_steps)
            out.append((t, pts, d))
            ci += n
    return s, out


# ---------------------------------------------------------------- 颜色查找表（.xqw）
# Cmyklut.xqw  = CMYK -> RGB，4 维表，每维 20 级（级值 0,13,26,...,247）
#   [10B 头 01*10] + 20^4 条 × 10 B：[c][m][y][k][R][G][B][X][0][0]
#   索引 = ((c级*20 + m级)*20 + y级)*20 + k级
# Rgblut.xqw  = RGB -> CMYK，3 维表，每维 52 级（级值 0,5,10,...,255）
#   [10B 头] + 52^3 条 × 10 B：[r][g][b][C][M][Y][K][u32]
#   Lablut.xqw  = 同尺寸的 RGB -> Lab（未细解）
# 注意：MAPGIS 的**屏幕显示**与**输出子系统 RGB 模式导出 JPEG** 用的是朴素公式
#       R=255*(1-C)*(1-K)，不是 Cmyklut（12 色实测误差 11 vs 1723）；
#       Cmyklut 只在 CMYK 模式/打印链路里用。
CMYKLUT_LEVELS = 20
CMYKLUT_REC = 10
RGBLUT_LEVELS = 52


def _xvq_path(path):
    return Path(path)


def read_cmyklut(path):
    """读 Cmyklut.xqw，返回原始字节（1 600 010 B）。"""
    b = Path(path).read_bytes()
    n = CMYKLUT_LEVELS ** 4
    if len(b) != 10 + n * CMYKLUT_REC:
        raise ValueError("%s: 大小不符 %d != %d" % (
            Path(path).name, len(b), 10 + n * CMYKLUT_REC))
    if b[:10] != b"\x01" * 10:
        raise ValueError("%s: 头不是 01*10" % Path(path).name)
    return b


def _cmyk_level(v):
    i = int(round(v * (CMYKLUT_LEVELS - 1) / 255.0))
    return max(0, min(CMYKLUT_LEVELS - 1, i))


def cmyk_to_rgb_lut(lut, c, m, y, k):
    """按 Cmyklut 把 CMYK（0..255）转成 RGB（取最近格点）。"""
    idx = ((_cmyk_level(c) * CMYKLUT_LEVELS + _cmyk_level(m)) * CMYKLUT_LEVELS
           + _cmyk_level(y)) * CMYKLUT_LEVELS + _cmyk_level(k)
    o = 10 + CMYKLUT_REC * idx
    return lut[o + 4], lut[o + 5], lut[o + 6]


def cmyk_to_rgb_lut_entry(lut, ci, mi, yi, ki):
    """按级别（0..19）直接取一条记录：返回 (c,m,y,k,r,g,b,x)。"""
    idx = ((ci * CMYKLUT_LEVELS + mi) * CMYKLUT_LEVELS + yi) * CMYKLUT_LEVELS + ki
    o = 10 + CMYKLUT_REC * idx
    r = lut[o:o + 8]
    return tuple(r)


def read_rgblut(path):
    """读 Rgblut.xqw（RGB -> CMYK，52^3 × 10 B）。"""
    b = Path(path).read_bytes()
    n = RGBLUT_LEVELS ** 3
    if len(b) != 10 + n * 10:
        raise ValueError("%s: 大小不符" % Path(path).name)
    return b


def rgb_to_cmyk_lut(lut, r, g, b):
    """按 Rgblut 把 RGB 转成 CMYK（取最近格点）。"""
    def lv(v):
        i = int(round(v * (RGBLUT_LEVELS - 1) / 255.0))
        return max(0, min(RGBLUT_LEVELS - 1, i))
    idx = (lv(r) * RGBLUT_LEVELS + lv(g)) * RGBLUT_LEVELS + lv(b)
    o = 10 + 10 * idx
    return lut[o + 3], lut[o + 4], lut[o + 5], lut[o + 6]
