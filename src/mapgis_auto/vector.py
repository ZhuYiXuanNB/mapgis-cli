# -*- coding: utf-8 -*-
"""
MAPGIS 6.7 矢量文件读写：.WT 点 / .WL 线 / .WP 面 + 属性表 + 注记点
=====================================================================
纯 Python 二进制读写，不依赖 MAPGIS 桌面。

结构依据（本机字节级实测；细节见 reference/format.md 与仓库 docs/binary-format.md）：
  [657B 文件头][16 项 × 10B 索引区][数据体]
  索引项 = <int32 start><int32 volume><2B 0xFFFF>
  .WL: idx0 线索引(57B/条,首条空) idx1 坐标(2B 前导 + 16B/坐标对) idx2 属性
       idx3 结点表(24B) idx4 55B idx5 元数据(392B) idx6 框表(32B) idx7 标志(4+4n)
  .WT: idx0 点记录(93B/条,首条空) idx1 文本池(1602B 前缀 + 拼接 GBK) idx2 属性
       idx3 标注框((n+1)*32B) idx4 标志(4B + 4B*n)
  .WP: idx0 弧索引 idx1 坐标 idx2 元数据 idx3 拓扑(24B) idx8 区参数(40B) idx9 属性
       idx10 区标注框 idx12 文件脚

坐标单位：图面毫米（1:50000 时 1 mm = 50 m）；经纬度文件则另论。

主要 API
--------
read_wl(path) -> [{'id','xy','ltype','color','layer'}]
write_wl(path, polylines, ltype, color, width, layer, template=...)
read_wt(path) -> [(x, y, kind, symbol)]
write_wt(path, points, fields=..., rows=..., template=..., symbol=48, size=2.0,
         symbols/sizes/colors/angles=...)      # 后四个可传标量或逐点列表
read_wt_attrs(path) -> (fields, rows)
write_wt_annot(path, items, template=...)     # 注记点（文字）
read_wt_annot(path) -> [(x, y, text, h, w, gap, angle, color, layer)]
"""
import struct, os, sys
from pathlib import Path
import numpy as np

DATA_START = 657
W_MAGIC = b"WMAP`D21"     # 线
W3_MAGIC = b"WMAP`D23"    # 区
T_MAGIC = b"WMAP`D22"     # 点
P_MAGIC = b"WMAP`D23"     # 区


def _index(b):
    ds = struct.unpack_from("<i", b, 12)[0]
    return [(struct.unpack_from("<2i", b, ds + 10 * i)) for i in range(16)], ds


def read_header(b):
    g = lambda o, f: struct.unpack_from(f, b, o)[0]
    return dict(magic=b[:8], fileid=g(8, "<i"), data_start=g(12, "<i"),
                proj=b[109], ellip=b[110], scale=g(143, "<d"),
                counts=struct.unpack_from("<6I", b, 260),
                bbox=struct.unpack_from("<4d", b, 304), flag=b[336])


# --------------------------------------------------------------- WL reader
def read_wl(path):
    """返回 [{'id','xy','ltype','color','layer'}, ...]，xy 为 (N,2) float64"""
    b = open(path, "rb").read()
    idx, ds = _index(b)
    (lstart, lvol), (cstart, _) = idx[0], idx[1]
    n = lvol // 57 - 1
    out = []
    for i in range(1, n + 1):
        off = lstart + i * 57
        nnode, coff = struct.unpack_from("<2i", b, off + 10)
        if nnode <= 0:
            continue
        xy = np.frombuffer(b, dtype="<f8", count=2 * nnode,
                           offset=cstart + coff).reshape(-1, 2).copy()
        out.append(dict(id=i, xy=xy,
                        ltype=struct.unpack_from("<h", b, off + 22)[0],
                        aux=struct.unpack_from("<h", b, off + 24)[0],
                        color2=struct.unpack_from("<h", b, off + 43)[0],
                        color=struct.unpack_from("<h", b, off + 26)[0],
                        layer=b[off + 47],
                        width=struct.unpack_from("<f", b, off + 30)[0],
                        xcoef=struct.unpack_from("<f", b, off + 35)[0],
                        ycoef=struct.unpack_from("<f", b, off + 39)[0]))
    return out


# --------------------------------------------------------------- WP reader
def read_wp(path):
    """读 .WP 面文件：弧段几何 + 拓扑 + 区参数 + 区标注框 + 文件脚。

    返回 dict:
      arcs   [{id, xy, kind, arcno, ltype, color, width}, ...]
      topo   [{node_a, node_b, left, right}, ...]     左/右区号，0 = 外部
      areas  [{id, kind, layer, mid24, color, pattern, raw}, ...]
      boxes  [(x0, y0, x1, y1), ...]  区标注框
      footer [int, ...]

    坐标段布局（本机 色表.WP 反推，1549 矩形弧全部自洽）：
      [2 B 前导] 然后每条弧 [nnode×16 B 坐标][8 B: i32 kind(=6) + i32 弧号]
    所以弧记录的 coff 是"字节偏移"，相邻弧间隔 = 16·nnode + 8。
    """
    b = open(path, "rb").read()
    idx, ds = _index(b)
    (a_off, a_size), (c_off, _c) = idx[0], idx[1]
    n_arc = a_size // 57 - 1
    arcs = []
    for i in range(1, n_arc + 1):
        off = a_off + 57 * i
        nnode, coff = struct.unpack_from("<2i", b, off + 10)
        if nnode <= 0:
            continue
        xy = np.frombuffer(b, dtype="<f8", count=2 * nnode,
                           offset=c_off + coff).reshape(-1, 2).copy()
        tail = c_off + coff + 16 * nnode
        kind, arcno = struct.unpack_from("<2i", b, tail) if tail + 8 <= len(b) else (0, 0)
        arcs.append(dict(id=i, xy=xy, kind=kind, arcno=arcno,
                         ltype=struct.unpack_from("<h", b, off + 22)[0],
                        aux=struct.unpack_from("<h", b, off + 24)[0],
                        color2=struct.unpack_from("<h", b, off + 43)[0],
                         color=struct.unpack_from("<h", b, off + 26)[0],
                         width=struct.unpack_from("<f", b, off + 30)[0]))
    topo = []
    if idx[3][1]:
        for i in range(1, idx[3][1] // 24):
            o = idx[3][0] + 24 * i
            na, nb, left, right = struct.unpack_from("<4i", b, o)
            topo.append(dict(node_a=na, node_b=nb, left=left, right=right))
    areas = []
    if idx[8][1]:
        for i in range(1, idx[8][1] // 40):
            o = idx[8][0] + 40 * i
            raw = b[o:o + 40]
            mid24 = raw[5] | (raw[6] << 8) | (raw[7] << 16)
            areas.append(dict(id=i, kind=raw[0], layer=raw[1], mid24=mid24,
                              color=struct.unpack_from("<H", b, o + 9)[0],
                              pattern=raw[13], pattern_spacing=struct.unpack_from("<f", raw, 15)[0], raw=raw))
    boxes = []
    if idx[10][1]:
        for i in range(1, idx[10][1] // 32):
            o = idx[10][0] + 32 * i
            boxes.append(struct.unpack_from("<4d", b, o))
    footer = []
    if idx[12][1]:
        footer = [struct.unpack_from("<i", b, idx[12][0] + 4 * i)[0]
                  for i in range(idx[12][1] // 4)]
    return dict(arcs=arcs, topo=topo, areas=areas, boxes=boxes, footer=footer)



# --------------------------------------------------------------- WP writer
def write_wp(path, polygons, colors=1, layers=1, template=None,
             patterns=0, pattern_spacing=15.0, attr_fields=None, attr_rows=None):
    """写出 .WP 面文件：每个多边形 = 一条闭合弧 + 一个区。

    polygons : [[(x,y), ...], ...]，不闭合会自动补首点
    colors   : 区颜色号（Pcolor 索引），标量或逐区列表
    layers   : 区类码 = 图层（0 不显示），标量或逐区列表
    patterns : 图案号（FILLGRPH 索引，0 = 纯色填充），标量或逐区列表
    pattern_spacing : 图案间距 mm（实测 @15 f32；15 mm 较常用）
    template : **建议给**一个真实 .WP；657 B 头与 20576/392 B 元数据段从它克隆，
               否则这两段补零（可能能解析但不显示）
    """
    import numpy as np
    src = open(template, "rb").read() if template else None
    if src is not None:
        head = bytearray(src[:DATA_START])
        idx, _ds = _index(src)
        meta2 = src[idx[2][0]:idx[2][0] + idx[2][1]]
        m5 = src[idx[5][0]:idx[5][0] + idx[5][1]]
        prefix = src[idx[9][0]:idx[9][0] + 322]
    else:
        head = bytearray(DATA_START)
        head[0:8] = W3_MAGIC
        struct.pack_into("<i", head, 8, 2)
        struct.pack_into("<i", head, 12, DATA_START)
        head[16] = 0x10
        meta2 = bytes(20576)
        m5 = bytes(392)
        prefix = None

    rings = []
    for poly in polygons:
        xy = np.asarray(poly, dtype=float)
        if len(xy) < 3:
            raise ValueError("区至少要 3 个点")
        if not (abs(xy[0][0] - xy[-1][0]) < 1e-12 and abs(xy[0][1] - xy[-1][1]) < 1e-12):
            xy = np.vstack([xy, xy[:1]])
        rings.append(xy)
    n = len(rings)

    def _per(i, v):
        return v[i] if isinstance(v, (list, tuple)) else v

    col_list = [int(_per(i, colors)) for i in range(n)]
    lay_list = [int(_per(i, layers)) for i in range(n)]
    pat_list = [int(_per(i, patterns)) for i in range(n)]

    # --- 段0 弧索引 57 B
    asec = bytearray(57)
    csec = bytearray(2)
    tsec = bytearray(24)
    bsec = bytearray(32)
    fsec = bytearray(4)          # 段7 标志
    psec = bytearray(40)         # 段8 区参数
    lsec = bytearray(32)         # 段10 标注框
    zsec = bytearray(4)          # 段12 文件脚
    coop = 2
    for i, xy in enumerate(rings):
        rec = bytearray(57)
        rec[0], rec[1] = 1, 2
        struct.pack_into("<i", rec, 10, len(xy))
        struct.pack_into("<i", rec, 14, coop)
        struct.pack_into("<h", rec, 22, 1)      # 线型
        struct.pack_into("<h", rec, 26, 1)      # 弧颜色（区填充另存）
        struct.pack_into("<f", rec, 30, 0.0)    # 线宽
        asec += rec
        csec += xy.astype("<f8").tobytes()
        csec += struct.pack("<2i", 6, i + 1)     # 每弧 8 B 尾：kind + 弧号
        coop += 16 * len(xy) + 8
        tsec += struct.pack("<6i", 0, 0, i + 1, 0, 0, 0)   # 左区 = 区号
        x0, y0 = xy[:, 0].min(), xy[:, 1].min()
        x1, y1 = xy[:, 0].max(), xy[:, 1].max()
        bsec += struct.pack("<4d", x0, y0, x1, y1)
        lsec += struct.pack("<4d", x0, y0, x1, y1)
        fsec += struct.pack("<i", 65536)
        zsec += struct.pack("<i", 65536)
        # 区参数 @5 是个"指针"：指向本区弧段 8 B 尾（在坐标段里的偏移）。
        # 实测 色表.WP：区 k 的 @5 = 82 + 88(k-1)，正好等于第 k 条弧尾部记录的偏移。
        trailer_off = 2 + sum(16 * len(r) + 8 for r in rings[:i]) + 16 * len(xy)
        pre = bytearray(40)
        pre[0] = 1
        pre[1] = lay_list[i] & 0xff
        struct.pack_into("<I", pre, 5, trailer_off)
        struct.pack_into("<H", pre, 9, col_list[i] & 0xffff)
        # @13 = 图案号（0 纯色）；@15/@19 = f32 图案间距（实测 @15 生效）
        pre[13] = pat_list[i] & 0xff
        sp_i = float(pattern_spacing[i]) if isinstance(pattern_spacing, (list, tuple))             else float(pattern_spacing)
        struct.pack_into("<f", pre, 15, sp_i)
        struct.pack_into("<f", pre, 19, sp_i)
        psec += pre
    psec[0] = 4                                   # 首条空区参数 kind=4（实测）

    if attr_fields is None:
        attr_fields = [("ID", "int", 4)]
        attr_rows = [(i + 1,) for i in range(n)]
    attr = _attr_section(list(attr_fields), list(attr_rows), prefix_template=prefix)

    sections = [(0, bytes(asec)), (1, bytes(csec)), (2, meta2), (3, bytes(tsec)),
                (4, bytes(55)), (5, m5), (6, bytes(bsec)), (7, bytes(fsec)),
                (8, bytes(psec)), (9, attr), (10, bytes(lsec)), (12, bytes(zsec))]

    # --- 头里的计数与范围
    struct.pack_into("<8I", head, 260, n, n + 1, 0, 1, n, n + 1, n + 1, 0)
    struct.pack_into("<6I", head, 284, n + 1, 0, 1, 0, 0, 0)
    allpts = np.vstack(rings)
    struct.pack_into("<4d", head, 304, allpts[:, 0].min(), allpts[:, 1].min(),
                     allpts[:, 0].max(), allpts[:, 1].max())

    ds = DATA_START
    body_off = ds + 16 * 10
    idxb = bytearray()
    cur = body_off
    order = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12]
    for k in range(16):
        data = dict(sections).get(k)
        if data is None:
            idxb += struct.pack("<2i", 0, 0) + b"\xff\xff"
        else:
            idxb += struct.pack("<2i", cur, len(data)) + b"\xff\xff"
            cur += len(data)
    out = bytes(head) + bytes(idxb)
    for k in order:
        out += dict(sections)[k]
    with open(path, "wb") as f:
        f.write(out)
    return out


# --------------------------------------------------------------- WT writer
_FIELD_TYPES = {"str": 0, "byte": 1, "short": 2, "int": 3, "float": 4, "double": 5}
_TPY_WIDTH = {"byte": 1, "short": 2, "int": 4, "float": 4, "double": 8}


def _attr_section(fields, rows, prefix_template=None):
    """fields: [(name, kind, width)]  rows: list of tuples"""
    fdesc = b""
    pos = 1
    layout = []
    for name, kind, width in fields:
        t = _FIELD_TYPES[kind]
        nb = name.encode("gbk")
        decl = width if kind == "str" else _TPY_WIDTH[kind]
        w2 = decl if kind == "str" else 15
        flag = 256 if kind == "str" else 512 + 6
        fdesc += struct.pack("<20sBihhih4x", nb, t, pos, decl, w2, flag, len(layout))
        layout.append((kind, width, pos))
        pos += width
    reclen = pos
    recs = b""
    for r in rows:
        rec = bytearray(reclen)
        rec[0] = 0x01
        for (kind, width, p), v in zip(layout, r):
            if kind == "str":
                s = str(v).encode("gbk")[:width - 1]
                rec[p:p + len(s)] = s
            elif kind == "double":
                rec[p:p + 8] = struct.pack("<d", float(v))
            elif kind == "int":
                rec[p:p + 4] = struct.pack("<i", int(v))
            elif kind == "byte":
                rec[p] = int(v)
            elif kind == "short":
                rec[p:p + 2] = struct.pack("<h", int(v))
            elif kind == "float":
                rec[p:p + 4] = struct.pack("<f", float(v))
        recs += bytes(rec)
    empty = bytearray(reclen); empty[0] = 0x01
    head = (prefix_template[:322] if prefix_template and len(prefix_template) >= 322
            else bytes(322))
    body = head + struct.pack("<h", len(fields)) + struct.pack("<i", len(rows) + 1) + \
        struct.pack("<h", reclen) + bytes(18) + fdesc + bytes(empty) + recs
    return body


def write_wt(path, points, fields=(), rows=(), template=None, symbol=48,
             size=2.0, color=1, layer=0, pen=0.1,
             symbols=None, sizes=None, colors=None, angles=None):
    """写出 MapGIS .WT 点文件
    points: [(x_mm, y_mm), ...]
    fields/rows: 属性表（可空，空则写 1 个 ID 整数字段）
    template: 现有 .WT 文件路径或 657 字节头，用于继承坐标系/常数块
    symbols/sizes/colors/angles: 可以为标量或与 points 等长的列表，
        用于逐点指定子图号、子图高宽(mm)、颜色号、旋转角(度)
    """
    if template is None:
        print("[warn] write_wt: 未给 template —— 头部常量与附属段（55B/392B）为空白，"
              "文件可能被解析但不显示；正式生成请传真实 .WT 作模板。", file=sys.stderr)
        head = bytearray(DATA_START)          # 必须是 657 字节，否则索引区错位
        head[0:8] = T_MAGIC
        struct.pack_into("<i", head, 8, 1)
        struct.pack_into("<i", head, 12, DATA_START)
        head[16] = 0x10                       # 头标志位：不给这个字节 MAPGIS 会打开但什么都不画
        struct.pack_into("<d", head, 143, 0.0)
        struct.pack_into("<2d", head, 244, 1.0, 1.0)
        head[336] = 0x80
    else:
        src = open(template, "rb").read() if isinstance(template, str) else template
        head = bytearray(src[:DATA_START])
        if head[16] == 0:                      # 模板本身若是我们早期生成的文件，补上标志位
            head[16] = 0x10
        attr_prefix = src
        try:
            idx, _ = _index(src)
            attr_prefix = src[idx[2][0]:idx[2][0] + 322]
        except Exception:
            attr_prefix = None

    pts = np.asarray(points, dtype=float)
    n = len(pts)
    struct.pack_into("<6I", head, 260, n, n + 1, 0, 0, 0, 0)
    struct.pack_into("<4d", head, 304, pts[:, 0].min(), pts[:, 1].min(),
                     pts[:, 0].max(), pts[:, 1].max())

    # --- 点记录区 (93B, 首条空)
    coord = bytearray(93)
    boxes = bytearray(32)          # 首条空标注框
    flags = bytearray(4)
    def _per(i, v, default):
        if v is None:
            return default
        if isinstance(v, (list, tuple)):
            return v[i]
        return v

    sym_list = [int(_per(i, symbols, symbol)) for i in range(n)]
    size_list = [float(_per(i, sizes, size)) for i in range(n)]
    col_list = [int(_per(i, colors, color)) for i in range(n)]
    ang_list = [float(_per(i, angles, 0.0)) for i in range(n)]
    for i, (x, y) in enumerate(pts):
        s_size = size_list[i]
        rec = bytearray(93)
        rec[0] = 1
        struct.pack_into("<d", rec, 7, x)
        struct.pack_into("<d", rec, 15, y)
        rec[31] = 1                                    # 1 = 子图点
        struct.pack_into("<h", rec, 33, sym_list[i])
        struct.pack_into("<f", rec, 37, s_size)        # 高
        struct.pack_into("<f", rec, 41, s_size)        # 宽
        struct.pack_into("<f", rec, 45, ang_list[i])   # 旋转角
        struct.pack_into("<f", rec, 49, pen)           # 笔宽
        rec[75] = col_list[i]
        rec[83] = layer
        coord += rec
        boxes += struct.pack("<4d", x - s_size / 2, y - s_size / 2,
                             x + s_size / 2, y + s_size / 2)
        flags += struct.pack("<i", 65536)

    if not fields:
        fields = [("ID", "int", 4)]
        rows = [(i + 1,) for i in range(n)]
    attr = _attr_section(list(fields), list(rows),
                         prefix_template=locals().get("attr_prefix"))

    text_pool = bytes(2)
    sections = [bytes(coord), text_pool, attr, bytes(boxes), bytes(flags)]

    # --- 组装
    ds = DATA_START
    body_off = ds + 16 * 10
    idx_bytes = bytearray()
    cur = body_off
    for data in sections:
        idx_bytes += struct.pack("<2i", cur, len(data)) + b"\xff\xff"
        cur += len(data)
    for _ in range(16 - len(sections)):
        idx_bytes += struct.pack("<2i", 0, 0) + b"\xff\xff"
    out = bytes(head) + bytes(idx_bytes) + b"".join(sections)
    with open(path, "wb") as f:
        f.write(out)
    return out


# --------------------------------------------------------------- WL writer
def write_wl(path, polylines, ltype=1, aux=0, color=1, width=0.1, layer=0,
             xcoef=1.0, ycoef=1.0, template=None, attr_fields=None, attr_rows=None,
             ltypes=None, colors=None, widths=None, layers=None,
             auxs=None, color2s=None):
    """写出 MapGIS .WL 线文件（含 8 个索引段：线索引/坐标/属性/结点/55B/元数据/框表/标志）"""
    src = None
    if template:
        src = open(template, "rb").read()
        head = bytearray(src[:DATA_START])
        if head[16] == 0:                      # 模板本身若是我们早期生成的文件，补上标志位
            head[16] = 0x10
        idx, _ = _index(src)
        h5 = src[idx[4][0]:idx[4][0] + idx[4][1]]
        meta = src[idx[5][0]:idx[5][0] + idx[5][1]]
        prefix = src[idx[2][0]:idx[2][0] + 322]
    else:
        print("[warn] write_wl: 未给 template —— 55B/392B 元数据段为空白，"
              "文件可能被解析但不显示；正式生成请传真实 .WL 作模板。", file=sys.stderr)
        head = bytearray(DATA_START)
        head[0:8] = W_MAGIC
        struct.pack_into("<i", head, 8, 0)
        struct.pack_into("<i", head, 12, DATA_START)
        head[16] = 0x10                       # 头标志位：不给这个字节 MAPGIS 会打开但什么都不画
        struct.pack_into("<2d", head, 244, 1.0, 1.0)
        head[336] = 0
        h5, meta, prefix = bytes(55), bytes(392), None

    n = len(polylines)
    struct.pack_into("<6I", head, 260, n, n + 1, 0, 1, 0, 0)
    struct.pack_into("<3I", head, 284, n + 1, 0, 1)   # 与图框.WL 的头部计数序列一致
    allpts = np.vstack([np.asarray(p, float) for p in polylines])
    struct.pack_into("<4d", head, 304, allpts[:, 0].min(), allpts[:, 1].min(),
                     allpts[:, 0].max(), allpts[:, 1].max())

    lsec = bytearray(57)                     # 首条空记录
    csec = bytearray(2)                      # 坐标区 2B 前导
    bsec = bytearray(32)                     # 首条空框
    fsec = bytearray(4)
    off = 2                                  # 坐标区有 2 字节前导，第一线的偏移从 2 起
    def _per(i, v, default):
        if v is None:
            return default
        return v[i] if isinstance(v, (list, tuple)) else v

    for i, xy in enumerate(polylines):
        xy = np.asarray(xy, dtype=float)
        ltype_i = int(_per(i, ltypes, ltype))
        color_i = int(_per(i, colors, color))
        width_i = float(_per(i, widths, width))
        layer_i = int(_per(i, layers, layer))
        rec = bytearray(57)
        rec[0], rec[1] = 1, 2
        struct.pack_into("<i", rec, 10, len(xy))
        struct.pack_into("<i", rec, 14, off)
        struct.pack_into("<h", rec, 22, ltype_i)
        struct.pack_into("<h", rec, 24, int(_per(i, auxs, aux)))
        struct.pack_into("<h", rec, 26, color_i)
        struct.pack_into("<f", rec, 30, width_i)
        struct.pack_into("<f", rec, 35, xcoef)
        struct.pack_into("<f", rec, 39, ycoef)
        struct.pack_into("<h", rec, 43, int(_per(i, color2s, color_i)))
        rec[47] = layer_i
        lsec += rec
        csec += xy.astype("<f8").tobytes()
        off += len(xy) * 16
        bsec += struct.pack("<4d", xy[:, 0].min(), xy[:, 1].min(),
                            xy[:, 0].max(), xy[:, 1].max())
        fsec += struct.pack("<i", 65536)

    nsec = bytes(24 * (n + 1))
    if attr_fields is None:
        attr = _attr_section([("ID", "int", 4)], [(i + 1,) for i in range(n)],
                             prefix_template=prefix)
    else:
        attr = _attr_section(attr_fields, attr_rows, prefix_template=prefix)

    sections = [bytes(lsec), bytes(csec), attr, nsec, bytes(h5), bytes(meta),
                bytes(bsec), bytes(fsec)]
    ds = DATA_START
    cur = ds + 16 * 10
    idxb = bytearray()
    for data in sections:
        idxb += struct.pack("<2i", cur, len(data)) + b"\xff\xff"
        cur += len(data)
    for _ in range(16 - len(sections)):
        idxb += struct.pack("<2i", 0, 0) + b"\xff\xff"
    out = bytes(head) + bytes(idxb) + b"".join(sections)
    with open(path, "wb") as f:
        f.write(out)
    return out


# ------------------------------------------------------- WT 注记点写出
_ANNOT_POOL_HEAD = 1602          # 常见前缀长度（地质.WT/图框.WT）；非固定，输出色表点文件只有 2 B


def _annot_pool_head(template):
    """从真实点文件里取文本池的 1602 字节前缀（字体/样式块，原样克隆最安全）"""
    if not template:
        return bytes(_ANNOT_POOL_HEAD)
    b = open(template, "rb").read()
    idx, _ = _index(b)
    tstart, tvol = idx[1]
    head = b[tstart:tstart + min(_ANNOT_POOL_HEAD, tvol)]
    return head + bytes(max(0, _ANNOT_POOL_HEAD - len(head)))


def write_wt_annot(path, items, template=None, fields=None, rows=None):
    """写出"注记点"（文字点）的 .WT
    items: [dict(x, y, text, h=2.0, w=2.0, gap=0.1, angle=0.0, color=1, layer=0,
                 cnfont=2, enfont=2, style=0)]
    点记录（93B）: [1B 标志][u16 文本字节数][u32 文本在池中的偏移][f64 X][f64 Y][70B 参数]
    文本池: [1602B 样式前缀][逐条 GBK 文本首尾相接]
    """
    if template:
        src = open(template, "rb").read()
        head = bytearray(src[:DATA_START])
        idx, _ = _index(src)
        prefix = src[idx[2][0]:idx[2][0] + 322]
    else:
        head = bytearray(DATA_START)
        head[0:8] = T_MAGIC
        struct.pack_into("<i", head, 8, 1)
        struct.pack_into("<i", head, 12, DATA_START)
        struct.pack_into("<2d", head, 244, 1.0, 1.0)
        head[336] = 0x80
        prefix = None

    n = len(items)
    struct.pack_into("<6I", head, 260, n, n + 1, 0, 0, 0, 0)
    xs = [it["x"] for it in items]; ys = [it["y"] for it in items]
    struct.pack_into("<4d", head, 304, min(xs), min(ys), max(xs), max(ys))

    pool = bytearray(_annot_pool_head(template))
    coord = bytearray(93)          # 首条空记录
    boxes = bytearray(32)
    flags = bytearray(4)
    for it in items:
        txt = str(it["text"]).encode("gbk")
        off = len(pool)
        pool += txt
        h = float(it.get("h", 2.0)); w = float(it.get("w", 2.0))
        gap = float(it.get("gap", 0.1)); ang = float(it.get("angle", 0.0))
        rec = bytearray(93)
        rec[0] = 1
        struct.pack_into("<H", rec, 1, len(txt))
        struct.pack_into("<I", rec, 3, off)
        struct.pack_into("<d", rec, 7, it["x"])
        struct.pack_into("<d", rec, 15, it["y"])
        rec[31] = 0                                  # 0 = 注释点（文字）
        struct.pack_into("<f", rec, 33, h)
        struct.pack_into("<f", rec, 37, w)
        struct.pack_into("<f", rec, 41, gap)
        struct.pack_into("<f", rec, 45, ang)
        rec[49] = int(it.get("cnfont", 2))
        rec[51] = int(it.get("enfont", 2))
        rec[53] = int(it.get("style", 0))
        rec[75] = int(it.get("color", 1))
        rec[83] = int(it.get("layer", 0))
        coord += rec
        nch = max(1, len(str(it["text"])))
        tw = nch * (w * 0.95 + gap)
        boxes += struct.pack("<4d", it["x"], it["y"] - h * 0.35,
                             it["x"] + tw, it["y"] + h * 0.95)
        flags += struct.pack("<i", 65536)

    if fields is None:
        fields = [("ID", "int", 4)]
        rows = [(i + 1,) for i in range(n)]
    attr = _attr_section(list(fields), list(rows), prefix_template=prefix)

    sections = [bytes(coord), bytes(pool), attr, bytes(boxes), bytes(flags)]
    cur = DATA_START + 16 * 10
    idxb = bytearray()
    for data in sections:
        idxb += struct.pack("<2i", cur, len(data)) + b"\xff\xff"
        cur += len(data)
    for _ in range(16 - len(sections)):
        idxb += struct.pack("<2i", 0, 0) + b"\xff\xff"
    out = bytes(head) + bytes(idxb) + b"".join(sections)
    with open(path, "wb") as f:
        f.write(out)
    return out


def read_wt_annot(path):
    """回读注记点：返回 [(x, y, text, h, w, gap, angle, color, layer)]"""
    b = open(path, "rb").read()
    idx, _ = _index(b)
    cstart, cvol = idx[0]
    tstart, tvol = idx[1]
    n = cvol // 93 - 1
    out = []
    for i in range(1, n + 1):
        off = cstart + i * 93
        ln = struct.unpack_from("<H", b, off + 1)[0]
        toff = struct.unpack_from("<I", b, off + 3)[0]
        x, y = struct.unpack_from("<2d", b, off + 7)
        txt = b[tstart + toff: tstart + toff + ln].decode("gbk", "replace")
        out.append((x, y, txt,
                    struct.unpack_from("<f", b, off + 33)[0],
                    struct.unpack_from("<f", b, off + 37)[0],
                    struct.unpack_from("<f", b, off + 41)[0],
                    struct.unpack_from("<f", b, off + 45)[0],
                    b[off + 75], b[off + 83]))
    return out


def read_wt_attrs(path):
    """读取 .WT 的属性表 -> (字段列表, 记录列表)
    字段: [(name, type, pos, width)]；记录: list[dict]
    """
    b = open(path, "rb").read()
    idx, _ = _index(b)
    a = idx[2][0]
    nf = struct.unpack_from("<h", b, a + 322)[0]
    nr = struct.unpack_from("<i", b, a + 324)[0]
    rl = struct.unpack_from("<h", b, a + 328)[0]
    fields = []
    for k in range(nf):
        o = a + 348 + 39 * k
        name = b[o:o + 20].split(b"\x00")[0].decode("gbk", "ignore")
        typ = b[o + 20]
        pos = struct.unpack_from("<i", b, o + 21)[0]
        w1 = struct.unpack_from("<h", b, o + 25)[0]
        fields.append((name, typ, pos, w1))
    base = a + 348 + 39 * nf
    rows = []
    for i in range(nr):
        rec = b[base + i * rl: base + (i + 1) * rl]
        if len(rec) < rl:
            break
        d = {}
        for (name, typ, pos, width) in fields:
            w = width
            if typ == 0:
                d[name] = rec[pos:pos + w].split(b"\x00")[0].decode("gbk", "ignore")
            elif typ == 1:
                d[name] = rec[pos]
            elif typ == 2:
                d[name] = struct.unpack_from("<h", rec, pos)[0]
            elif typ == 3:
                d[name] = struct.unpack_from("<i", rec, pos)[0]
            elif typ == 4:
                d[name] = struct.unpack_from("<f", rec, pos)[0]
            elif typ == 5:
                d[name] = struct.unpack_from("<d", rec, pos)[0]
            else:
                d[name] = rec[pos:pos + w]
        rows.append(d)
    return fields, rows


def read_wt(path):
    b = open(path, "rb").read()
    idx, ds = _index(b)
    (cstart, cvol) = idx[0]
    n = cvol // 93 - 1
    pts = []
    for i in range(1, n + 1):
        off = cstart + i * 93
        x, y = struct.unpack_from("<2d", b, off + 7)
        pts.append((x, y, b[off + 31], struct.unpack_from("<h", b, off + 33)[0]))
    return pts, b

ATTR_SECTION = {".WP": 9, ".WL": 2, ".WT": 2}


def read_attrs(path):
    """读点/线/区文件的属性表 -> {"fields": [...], "rows": [[值...]], "section": n}

    属性段位置：.WT/.WL = 第 2 段，.WP = 第 9 段；段内 322 字节前缀之后是字段表与记录。
    字段 39 字节：name(20) + type(1) + pos(4,i32) + width(2,i16)
    type: 0 字符串 / 1 字节 / 2 i16 / 3 i32 / 4 f32 / 5 f64
    """
    p = Path(path)
    b = p.read_bytes()
    idx, _ = _index(b)
    sec = ATTR_SECTION.get(p.suffix.upper(), 2)
    if sec >= len(idx) or idx[sec][0] <= 0:
        return {"fields": [], "rows": [], "section": sec}
    a = idx[sec][0]
    try:
        nf = struct.unpack_from("<h", b, a + 322)[0]
        nr = struct.unpack_from("<i", b, a + 324)[0]
        rl = struct.unpack_from("<h", b, a + 328)[0]
    except struct.error:
        return {"fields": [], "rows": [], "section": sec}
    if not (0 <= nf <= 64 and 0 <= nr <= 2000000 and 4 <= rl <= 8192):
        return {"fields": [], "rows": [], "section": sec}

    fields = []
    for k in range(nf):
        o = a + 348 + 39 * k
        name = b[o:o + 20].split(b"\x00")[0].decode("gbk", "ignore")
        typ = b[o + 20]
        pos = struct.unpack_from("<i", b, o + 21)[0]
        width = struct.unpack_from("<h", b, o + 25)[0]
        fields.append({"name": name, "type": typ, "pos": pos, "width": width})

    base = a + 348 + 39 * nf
    rows = []
    for i in range(nr):
        rec = b[base + i * rl: base + (i + 1) * rl]
        if len(rec) < rl:
            break
        vals = []
        for f in fields:
            pos, w, typ = f["pos"], f["width"], f["type"]
            if typ == 0:
                vals.append(rec[pos:pos + w].split(b"\x00")[0].decode("gbk", "ignore"))
            elif typ == 1:
                vals.append(rec[pos])
            elif typ == 2:
                vals.append(struct.unpack_from("<h", rec, pos)[0])
            elif typ == 3:
                vals.append(struct.unpack_from("<i", rec, pos)[0])
            elif typ == 4:
                vals.append(round(struct.unpack_from("<f", rec, pos)[0], 4))
            elif typ == 5:
                vals.append(round(struct.unpack_from("<d", rec, pos)[0], 6))
            else:
                vals.append(rec[pos:pos + w].hex())
        rows.append(vals)
    return {"fields": [{"name": f["name"], "type": f["type"]} for f in fields],
            "rows": rows, "section": sec}
