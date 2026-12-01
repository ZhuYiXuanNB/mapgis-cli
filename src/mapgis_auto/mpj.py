"""MPJ 工程记录级读写：纯 Python，不依赖 MAPGIS 运行时。

与 proj.make_mpj 的分工：那边用真实工程当模板、按扩展名克隆记录；这里只解释
层类型(@0)、显示状态(@1)、相对名缓冲区(@2..258) 和显示框(@258)，
其余字节来自同类原型。缺省原型由文档结构合成，**不含任何样本工程字节**；
需要保留某个已保存工程的未知字段时传 template 或设 MAPGIS_MPJ_TEMPLATE。

约定：
    read_project(path)  -> {header, layers:[{file,kind,state,extent,raw}], trailer, count, extent}
    write_project(out, layers, extent=, scale=, template=) -> 同 read_project 的结果
逐字节往返：read_project 得到的 layers（含 raw）再交给 write_project，且 template
传同一份工程（保留头与尾区），输出与输入完全一致。
"""
from __future__ import annotations

import hashlib
import math
import os
import struct
from pathlib import Path

HEADER_LEN = 1113
REC_LEN = 400
PAGE_OFF = 778
NAME_OFF = 2
NAME_LEN = 256
BOX_OFF = 258
MAGIC = b"WMAP" + b"\x60" + b"D2:" + bytes([9, 0, 0, 0])
KINDS = {".WL": 0, ".WT": 1, ".WP": 2}
KIND_NAMES = {0: "WL", 1: "WT", 2: "WP"}
DEFAULT_PAGE = (0.0, 0.0, 297.0, 210.0)      # A4 横向，仅作新工程缺省


def _synthetic_template():
    """按文档结构生成的头 + 每类一条零值原型记录（不含任何样本字节）。"""
    header = bytearray(HEADER_LEN)
    header[:12] = MAGIC
    struct.pack_into("<H", header, 12, 0)
    struct.pack_into("<I", header, 750, HEADER_LEN)
    struct.pack_into("<2d", header, 770, 1.0, 1.0)
    struct.pack_into("<4d", header, PAGE_OFF, *DEFAULT_PAGE)
    prototypes = {}
    for kind in KINDS.values():
        raw = bytearray(REC_LEN)
        raw[0] = kind
        raw[1] = 2                            # 可见；其余字段留给调用方或模板
        prototypes[kind] = bytes(raw)
    return bytes(header), prototypes


def layer_name(value):
    """接受 ".\name" 形式，返回裸文件名；只允许 WP/WL/WT。"""
    text = str(value).strip()
    if text.startswith(".\\"):
        text = text[2:]
    elif text.startswith("."):
        text = text[1:]
    if not text or any(ch in text for ch in "\\/:\0") or text in (".", ".."):
        raise ValueError("MPJ_LAYER_NAME: 图层必须是裸文件名")
    if Path(text).suffix.upper() not in KINDS:
        raise ValueError("MPJ_LAYER_TYPE: 只支持 WP/WL/WT 图层")
    return text


def _extent(value):
    box = tuple(float(v) for v in value)
    if len(box) != 4 or not all(math.isfinite(v) for v in box):
        raise ValueError("MPJ_EXTENT: 需要 4 个有限数")
    if box[0] >= box[2] or box[1] >= box[3]:
        raise ValueError("MPJ_EXTENT: 需要 xmin<xmax 且 ymin<ymax")
    return box


def _resolve_template(template):
    if template:
        return template
    return os.environ.get("MAPGIS_MPJ_TEMPLATE") or None


def read_project(path):
    data = Path(path).read_bytes()
    if len(data) < HEADER_LEN or data[:12] != MAGIC:
        raise ValueError("MPJ_HEADER: 不是可识别的工程文件：%s" % path)
    if struct.unpack_from("<I", data, 750)[0] != HEADER_LEN:
        raise ValueError("MPJ_LAYOUT: 首记录偏移不是 1113")
    count = struct.unpack_from("<H", data, 12)[0]
    end = HEADER_LEN + count * REC_LEN
    if len(data) < end:
        raise ValueError("MPJ_TRUNCATED: 层记录超出文件长度")
    layers = []
    for i in range(count):
        raw = data[HEADER_LEN + i * REC_LEN: HEADER_LEN + (i + 1) * REC_LEN]
        name = raw[NAME_OFF:NAME_OFF + NAME_LEN].split(b"\0", 1)[0].decode("gbk", "replace")
        layers.append({
            "file": layer_name(name) if name else "",
            "kind": raw[0],
            "state": raw[1],
            "extent": struct.unpack_from("<4d", raw, BOX_OFF),
            "raw": raw,
        })
    return {"header": data[:HEADER_LEN], "layers": layers, "trailer": data[end:],
            "count": count, "extent": struct.unpack_from("<4d", data[:HEADER_LEN], 14),
            "page": struct.unpack_from("<4d", data[:HEADER_LEN], PAGE_OFF)}


def write_project(path, layers, extent=None, scale=None, template=None, page=None):
    """写 .MPJ。layers 为文件名或 {file, visible|state, extent, raw} 字典，按绘制顺序自底向上。"""
    template = _resolve_template(template)
    if template:
        source = read_project(template)
        header_bytes, trailer = source["header"], source["trailer"]
        prototypes = {}
        for layer in source["layers"]:
            prototypes.setdefault(layer["kind"], layer["raw"])
    else:
        header_bytes, prototypes = _synthetic_template()
        trailer = b""

    items = list(layers)
    if not items:
        raise ValueError("MPJ_LAYERS: 至少需要一个图层")
    if len(items) > 65535:
        raise ValueError("MPJ_LAYERS: 图层过多")

    names = [layer_name(it["file"] if isinstance(it, dict) else it) for it in items]
    header = bytearray(header_bytes)
    struct.pack_into("<H", header, 12, len(names))
    box = _extent(extent) if extent is not None else None
    if box is not None:
        struct.pack_into("<4d", header, 14, *box)
    # 出图窗口：显式 page > 显示范围 > 模板原页面 > A4 横向。渲染器按页面矩形裁切并平移。
    if page is not None:
        window = _extent(page)
    elif box is not None:
        window = box
    elif template is None:
        window = DEFAULT_PAGE
    else:
        window = None                     # 保留模板页面，保证逐字节往返
    if window is not None:
        struct.pack_into("<4d", header, PAGE_OFF, *window)
    if scale is not None:
        value = float(scale)
        if not math.isfinite(value) or value <= 0:
            raise ValueError("MPJ_SCALE: 需要正的有限比例")
        struct.pack_into("<2d", header, 770, value, value)

    records = bytearray()
    for it, name in zip(items, names):
        kind = KINDS[Path(name).suffix.upper()]
        prototype = prototypes.get(kind)
        if prototype is None:
            raise ValueError("MPJ_PROTOTYPE: 缺少 %s 的原型记录" % name)
        raw = bytearray(it.get("raw", prototype) if isinstance(it, dict) else prototype)
        previous = raw[NAME_OFF:NAME_OFF + NAME_LEN].split(b"\0", 1)[0].decode("gbk", "replace")
        if not previous or layer_name(previous) != name:
            encoded = (".\\" + name).encode("gbk")
            if len(encoded) > NAME_LEN:
                raise ValueError("MPJ_LAYER_NAME: 相对名超过 255 字节缓冲区")
            raw[NAME_OFF:NAME_OFF + NAME_LEN] = encoded + b"\0" * (NAME_LEN - len(encoded))
        raw[0] = kind
        if isinstance(it, dict):
            if "state" in it:
                raw[1] = int(it["state"]) & 0xFF
            elif "visible" in it:
                raw[1] = 2 if it["visible"] else 0
            if it.get("extent") is not None:
                struct.pack_into("<4d", raw, BOX_OFF, *_extent(it["extent"]))
        if box is not None:
            struct.pack_into("<4d", raw, BOX_OFF, *box)
        records += bytes(raw)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(bytes(header) + bytes(records) + trailer)
    result = read_project(target)
    if [layer["file"] for layer in result["layers"]] != names:
        raise ValueError("MPJ_READBACK: 写出后图层顺序变化")
    return result


def project_summary(path, expect_sha256=None):
    """给 CLI 用的只读摘要：层序/类型/状态/显示框 + 尾区字节数 + sha256。"""
    data = Path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expect_sha256 is not None and digest.lower() != str(expect_sha256).lower():
        raise ValueError("sha256_mismatch: 工程与 expected_sha256 不符")
    project = read_project(path)
    kinds = {}
    for layer in project["layers"]:
        kinds[KIND_NAMES.get(layer["kind"], str(layer["kind"]))] = \
            kinds.get(KIND_NAMES.get(layer["kind"], str(layer["kind"])), 0) + 1
    return {"mpj": str(Path(path).resolve()), "sha256": digest, "count": project["count"],
            "extent": list(project["extent"]), "trailer_bytes": len(project["trailer"]),
            "kinds": kinds,
            "layers": [{"file": layer["file"], "kind": layer["kind"],
                        "kind_name": KIND_NAMES.get(layer["kind"], str(layer["kind"])),
                        "state": layer["state"], "extent": list(layer["extent"])}
                       for layer in project["layers"]]}
