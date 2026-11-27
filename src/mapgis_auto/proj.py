r"""生成 .MPJ 工程：用真实工程当模板，按扩展名克隆记录并替换图层路径。"""
import shutil
import struct
from pathlib import Path

from . import core, ledger

HEADER_LEN = 1113
REC_LEN = 400
PAGE_OFF = 778           # 页面范围 (x0,y0,x1,y1) mm，原点必须是 0,0

DEFAULT_TEMPLATE = r"C:\mapgis67\SuvSlib\zdmap.mpj"                # .WT/.WL 记录可用
FALLBACK_TEMPLATE = r"C:\mapgis67\sample\校正演示数据\校正演示数据.MPJ"  # .WP 记录可用


def load_template(path):
    b = Path(path).read_bytes()
    n = struct.unpack_from("<H", b, 12)[0]
    recs = {}
    for k in range(n):
        rec = b[HEADER_LEN + REC_LEN * k: HEADER_LEN + REC_LEN * (k + 1)]
        end = rec.find(b"\x00", 2)
        try:
            p = rec[2:end].decode("gbk")
        except Exception:
            continue
        ext = Path(p.replace("\\", "/")).suffix.upper()
        if ext and ext not in recs:
            recs[ext] = (rec, 2, p)
    return b[:HEADER_LEN], recs, b[HEADER_LEN + REC_LEN * n:]


def layer_bbox(path):
    mw = core.wl()
    ext = Path(path).suffix.upper()
    xs, ys = [], []
    if ext == ".WT":
        pts, _raw = mw.read_wt(str(path))
        for rec in pts:
            xs.append(rec[0]); ys.append(rec[1])
    elif ext == ".WL":
        for ln in mw.read_wl(str(path)):
            xs.extend(ln["xy"][:, 0]); ys.extend(ln["xy"][:, 1])
    elif ext == ".WP":
        for a in mw.read_wp(str(path))["arcs"]:
            xs.extend(a["xy"][:, 0]); ys.extend(a["xy"][:, 1])
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def make_mpj(layers, out, out_dir=None, template=None, fallback=None,
             page=None, margin=10.0, dry_run=False):
    template = template or DEFAULT_TEMPLATE
    fallback = fallback or FALLBACK_TEMPLATE
    header, recs, trailer = load_template(template)
    if fallback and Path(fallback).exists():
        _h, recs2, _t = load_template(fallback)
        for ext, val in recs2.items():
            recs.setdefault(ext, val)

    out = Path(out)
    target_dir = Path(out_dir) if out_dir else out.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    records = []
    for name in layers:
        ext = Path(name).suffix.upper()
        if ext not in recs:
            raise ValueError("模板里没有 %s 类型的记录（可用：%s）" % (ext, sorted(recs)))
        rec, pstart, tpl_path = recs[ext]
        rec = bytearray(rec)
        rel = ".\\" + Path(name).name
        gbk = rel.encode("gbk")
        cap = len(tpl_path.encode("gbk"))
        if len(gbk) > cap:
            raise ValueError("文件名太长：%s（%d > %d）" % (rel, len(gbk), cap))
        rec[pstart:pstart + cap] = gbk + b"\x00" * (cap - len(gbk))
        rec[200:300] = b"\x00" * 100          # 模板遗留范围清零，否则图层被判到页外
        records.append(bytes(rec))

    hl = bytearray(header)
    struct.pack_into("<H", hl, 12, len(records))
    if page:
        vals = [float(v) for v in page]
        if len(vals) != 4:
            raise ValueError("page 需要 x0,y0,x1,y1")
    else:
        def resolve(n):
            cand = target_dir / n
            return cand if cand.exists() else Path(n)
        boxes = [layer_bbox(resolve(n)) for n in layers]
        boxes = [b for b in boxes if b]
        if boxes:
            vals = [0.0, 0.0, max(b[2] for b in boxes) + margin, max(b[3] for b in boxes) + margin]
        else:
            vals = [0.0, 0.0, 800.0, 600.0]
    struct.pack_into("<4d", hl, PAGE_OFF, *vals)

    plan = {
        "mpj": str(out),
        "page": vals,
        "layers": [{"name": Path(n).name, "ext": Path(n).suffix.upper()} for n in layers],
        "outputs": [str(out)],
    }
    inputs = [ledger.describe_file(n) for n in layers]
    args = {"layers": [str(n) for n in layers], "out": str(out), "page": vals,
            "template": str(template), "fallback": str(fallback), "margin": margin}

    if dry_run:
        rec = ledger.record("proj.make", "dry-run", args, inputs,
                            [{"path": str(out)}], note="dry-run：未写盘")
        return {"ok": True, "dryRun": True, "ledgerId": rec["id"], "plan": plan,
                "inputs": inputs}

    rec = ledger.record("proj.make", "planned", args, inputs, [{"path": str(out)}])
    try:
        Path(out).write_bytes(bytes(hl) + b"".join(records) + trailer)
    except Exception as exc:
        ledger.record("proj.make", "failed", args, inputs, [{"path": str(out)}],
                      request_id=rec["id"], note=str(exc))
        raise

    copied = []
    for name in layers:
        src = Path(name)
        if src.exists() and src.resolve().parent != target_dir.resolve():
            dst = target_dir / src.name
            shutil.copy(src, dst)
            copied.append(str(dst))
    outputs = [ledger.describe_file(out)] + [ledger.describe_file(c) for c in copied]
    ledger.record("proj.make", "applied", args, inputs, outputs, request_id=rec["id"])
    return {"ok": True, "mpj": str(out), "layers": len(records), "page": vals,
            "copied": copied, "ledgerId": rec["id"],
            "outputs": [{"path": o["path"], "bytes": o.get("bytes")} for o in outputs]}
