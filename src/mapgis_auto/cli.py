r"""mapgis 命令入口。

用法示例：
    mapgis --json lib info C:\mapgis67\Slib\Pcolor.lib
    mapgis lib colors C:\mapgis67\Slib\Pcolor.lib --limit 16
    mapgis proj make --layers a.WP --out work/x.mpj
    mapgis export jpeg --mpj work/x.mpj --cmyk
    mapgis call --arguments args.json      # 与 MCP 工具同构的单入口调用
    mapgis selftest                        # 跑 tests/test_cli.py
"""
import argparse
import json
import os
import subprocess
import sys

from . import colors as colors_mod
from . import core, export as export_mod, ledger as ledger_mod, lib as lib_mod
from . import model as model_mod
from . import mpj as mpj_mod
from . import proj as proj_mod, raster as raster_mod, render as render_mod, write as write_mod
from . import session as session_mod

# 工具名 -> (group, cmd, 参数表)；参数表项 = (JSON 键, 命令行开关或 None=位置参数, 类型)
TOOL_ARGS = {
    "lib.info": ("lib", "info", [("path", None, "str"), ("kind", "--kind", "str")]),
    "lib.colors": ("lib", "colors", [("path", None, "str"), ("limit", "--limit", "int"),
                                     ("numbers", "--numbers", "str")]),
    "wl.read": ("wl", "read", [("path", None, "str"), ("limit", "--limit", "int")]),
    "wl.render": ("wl", "render", [("path", None, "str"), ("out", "--out", "str"),
                                   ("width", "--width", "int"), ("margin", "--margin", "int"),
                                   ("linetype", "--no-linetype", "switch_inv"),
                                   ("color_table", "--color-table", "str"),
                                   ("color", "--color", "int"), ("dry_run", "--dry-run", "switch")]),
    "wp.read": ("wp", "read", [("path", None, "str")]),
    "wp.write": ("wp", "write", [("rings", "--rings", "str"), ("out", "--out", "str"),
                                 ("colors", "--colors", "str"), ("layers", "--layers", "str"),
                                 ("patterns", "--patterns", "str"), ("spacing", "--spacing", "float"),
                                 ("template", "--template", "str"), ("dry_run", "--dry-run", "switch")]),
    "proj.make": ("proj", "make", [("layers", "--layers", "list"), ("out", "--out", "str"),
                                   ("dir", "--dir", "str"), ("page", "--page", "str"),
                                   ("margin", "--margin", "float"), ("template", "--template", "str"),
                                   ("fallback", "--fallback", "str"), ("dry_run", "--dry-run", "switch")]),
    "proj.info": ("proj", "info", [("mpj", "--mpj", "str"),
                                   ("expect_sha256", "--expect-sha256", "str")]),
    "proj.write": ("proj", "write", [("layers", "--layers", "list"), ("out", "--out", "str"),
                                     ("extent", "--extent", "str"), ("page", "--page", "str"),
                                     ("scale", "--scale", "float"),
                                     ("template", "--template", "str"),
                                     ("render", "--render", "str"), ("dpi", "--dpi", "int"),
                                     ("scene", "--scene", "str"),
                                     ("dry_run", "--dry-run", "switch")]),
    "export.jpeg": ("export", "jpeg", [("mpj", "--mpj", "str"), ("dpi", "--dpi", "int"),
                                       ("cmyk", "--cmyk", "switch")]),
    "module.launch": ("module", "launch", [("module", "--module", "str"), ("open", "--open", "str"),
                                           ("force", "--force", "switch")]),
    "module.screenshot": ("module", "screenshot", [("title", "--title", "str"), ("out", "--out", "str")]),
    "attr.read": ("attr", "read", [("file", "--file", "str"), ("limit", "--limit", "int"),
                                   ("where", "--where", "str")]),
    "scene.export": ("scene", "export", [("mpj", "--mpj", "str"), ("out", "--out", "str"),
                                         ("pcolor", "--pcolor", "str"), ("layers", "--layers", "str"),
                                         ("bbox", "--bbox", "str"), ("simplify", "--simplify", "float"),
                                         ("v1", "--v1", "switch"), ("gzip", "--gzip", "switch"),
                                         ("no_checksum", "--no-checksum", "switch")]),
    "wl.write": ("wl", "write", [("csv", "--csv", "str"), ("out", "--out", "str"),
                                 ("width", "--width", "float"), ("color", "--color", "int"),
                                 ("ltype", "--ltype", "int"), ("xcoef", "--xcoef", "float"),
                                 ("dry_run", "--dry-run", "switch")]),
    "color.scan": ("color", "scan", [("pcolor", "--pcolor", "str"), ("out", "--out", "str")]),
    "color.check": ("color", "check", []),
    "render.mpj": ("render", "mpj", [("mpj", "--mpj", "str"), ("out", "--out", "str"),
                                     ("dpi", "--dpi", "int"), ("pcolor", "--pcolor", "str"),
                                     ("color_profile", "--color-profile", "str"),
                                     ("dry_run", "--dry-run", "switch")]),
    "ledger.show": ("ledger", "show", [("limit", "--limit", "int")]),
    "ledger.verify": ("ledger", "verify", []),
}


def emit(obj, as_json):
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=None if os.environ.get("MAPGIS_COMPACT") else 2))
    else:
        for k, v in obj.items():
            print("%-12s %s" % (k, v))
    return obj


def build_parser():
    ap = argparse.ArgumentParser(prog="mapgis", description="MAPGIS 6.7 自动化命令行")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    sub = ap.add_subparsers(dest="group", required=True)

    p_lib = sub.add_parser("lib", help="系统库信息")
    s_lib = p_lib.add_subparsers(dest="cmd", required=True)
    pi = s_lib.add_parser("info", help="库概况")
    pi.add_argument("path")
    pi.add_argument("--kind", default=None, choices=["pcolor", "colorlib", "linesty", "fillgrph", "subgraph"])
    pc = s_lib.add_parser("colors", help="颜色库逐条导出")
    pc.add_argument("path")
    pc.add_argument("--limit", type=int, default=0)
    pc.add_argument("--numbers", default="", help="逗号分隔的颜色号，例如 1,2,3,9")

    p_wl = sub.add_parser("wl", help="线文件")
    s_wl = p_wl.add_subparsers(dest="cmd", required=True)
    wr = s_wl.add_parser("read", help="读 .WL 概况")
    wr.add_argument("path")
    wr.add_argument("--limit", type=int, default=5)
    wrr = s_wl.add_parser("render", help="离线渲染成 PNG")
    wrr.add_argument("path")
    wrr.add_argument("--out", required=True)
    wrr.add_argument("--width", type=int, default=1800)
    wrr.add_argument("--margin", type=int, default=40)
    wrr.add_argument("--no-linetype", action="store_true", help="不画线型（全部实线）")
    wrr.add_argument("--color-table", default=None)
    wrr.add_argument("--color", type=int, default=None, help="强制颜色号")
    wrr.add_argument("--dry-run", action="store_true")

    p_wp = sub.add_parser("wp", help="区文件")
    s_wp = p_wp.add_subparsers(dest="cmd", required=True)
    wpr = s_wp.add_parser("read", help="读 .WP 概况")
    wpr.add_argument("path")
    wpw = s_wp.add_parser("write", help="写 .WP（环列表 JSON）")
    wpw.add_argument("--rings", required=True, help="环列表 JSON 文件或内联 JSON")
    wpw.add_argument("--out", required=True)
    wpw.add_argument("--colors", default=None, help="颜色号，标量或逗号分隔")
    wpw.add_argument("--layers", default=None, help="图层号，标量或逗号分隔")
    wpw.add_argument("--patterns", default=None, help="图案号，标量或逗号分隔（0=纯色）")
    wpw.add_argument("--spacing", type=float, default=15.0, help="图案间距 mm")
    wpw.add_argument("--template", default=None)
    wpw.add_argument("--dry-run", action="store_true")

    p_proj = sub.add_parser("proj", help="工程文件")
    s_proj = p_proj.add_subparsers(dest="cmd", required=True)
    pi = s_proj.add_parser("info", help="读取 .MPJ：层序/类型/状态/显示框/尾区/sha256")
    pi.add_argument("--mpj", required=True)
    pi.add_argument("--expect-sha256", default=None, help="哈希不符则拒绝")

    pw = s_proj.add_parser("write", help="记录级写 .MPJ（纯 Python，可原样重写）")
    pw.add_argument("--layers", nargs="+", required=True, help="按绘制顺序自底向上，WP/WL/WT")
    pw.add_argument("--out", required=True)
    pw.add_argument("--extent", default=None, help="xmin,ymin,xmax,ymax（mm）")
    pw.add_argument("--page", default=None,
                    help="出图窗口 xmin,ymin,xmax,ymax；缺省取 extent")
    pw.add_argument("--render", default=None, help="写完立刻离线渲染到 PNG/JPEG")
    pw.add_argument("--dpi", type=int, default=300)
    pw.add_argument("--scene", default=None, help="写完立刻导出场景 JSON（v2）")
    pw.add_argument("--scale", type=float, default=None)
    pw.add_argument("--template", default=None,
                    help="已保存工程；缺省读 MAPGIS_MPJ_TEMPLATE，再缺省用合成模板")
    pw.add_argument("--dry-run", action="store_true")

    pm = s_proj.add_parser("make", help="生成 .MPJ")
    pm.add_argument("--layers", nargs="+", required=True)
    pm.add_argument("--out", required=True)
    pm.add_argument("--dir", default=None)
    pm.add_argument("--page", default=None, help="x0,y0,x1,y1（默认按图层范围自动）")
    pm.add_argument("--margin", type=float, default=10.0)
    pm.add_argument("--template", default=None)
    pm.add_argument("--fallback", default=None)
    pm.add_argument("--dry-run", action="store_true", help="只算计划、不写盘，记入账本")

    p_ex = sub.add_parser("export", help="出图")
    s_ex = p_ex.add_subparsers(dest="cmd", required=True)
    ej = s_ex.add_parser("jpeg", help="工程导出 JPEG")
    ej.add_argument("--mpj", required=True)
    ej.add_argument("--dpi", type=int, default=0, help="0 = 不改分辨率（MAPGIS 默认 300）")
    ej.add_argument("--cmyk", action="store_true")

    p_mod = sub.add_parser("module", help="模块启动/截图")
    s_mod = p_mod.add_subparsers(dest="cmd", required=True)
    ml = s_mod.add_parser("launch", help="启动或打开文件")
    ml.add_argument("--module", required=True,
                    choices=["edit", "output", "dtm", "anly", "conv", "section", "att"])
    ml.add_argument("--open", default=None)
    ml.add_argument("--force", action="store_true")
    ml.add_argument("--no-autostart", action="store_true", help="打开失败时不自动先启动再重试")
    ms = s_mod.add_parser("screenshot", help="按标题截图")
    ms.add_argument("--title", required=True)
    ms.add_argument("--out", required=True)

    p_ses = sub.add_parser("session", help="GUI 会话锁")
    s_ses = p_ses.add_subparsers(dest="cmd", required=True)
    s_ses.add_parser("status", help="查看锁状态")
    sp_rel = s_ses.add_parser("release", help="强制释放锁")
    sp_rel.add_argument("--force", action="store_true", help="即使看起来在用也释放（默认也释放）")

    # 单入口调用（与将来的 MCP 工具同构）
    p_call = sub.add_parser("call", help="按 JSON 调用工具，例如 {\"tool\":\"lib.info\",\"arguments\":{...}}")
    p_call.add_argument("--arguments", default=None, help="JSON 文件路径")
    p_call.add_argument("--json-args", default=None, help="直接给 JSON 字符串")
    p_call.add_argument("--list", action="store_true", help="列出可用工具")

    s_lnw = s_wl.add_parser("write", help="从 CSV 折线写 .WL")
    s_lnw.add_argument("--csv", required=True, help="每行一条折线：x1,y1,x2,y2,...（毫米，y 向上）")
    s_lnw.add_argument("--out", required=True)
    s_lnw.add_argument("--width", type=float, default=0.15)
    s_lnw.add_argument("--color", type=int, default=1)
    s_lnw.add_argument("--ltype", type=int, default=1)
    s_lnw.add_argument("--xcoef", type=float, default=1.0)
    s_lnw.add_argument("--dry-run", action="store_true")

    p_attr = sub.add_parser("attr", help="属性表")
    s_attr = p_attr.add_subparsers(dest="cmd", required=True)
    ar = s_attr.add_parser("read", help="读点/线/区文件的属性表")
    ar.add_argument("--file", required=True)
    ar.add_argument("--limit", type=int, default=5)
    ar.add_argument("--where", default=None, help='过滤条件，如 "面积>100"（支持 > >= < <= = !=，可逗号分隔多个）')

    p_scene = sub.add_parser("scene", help="导出与平台无关的绘制场景 JSON（手机端可直接渲染）")
    s_scene = p_scene.add_subparsers(dest="cmd", required=True)
    se = s_scene.add_parser("export", help=".MPJ -> mapgis-scene/v1 JSON")
    se.add_argument("--mpj", required=True)
    se.add_argument("--out", required=True)
    se.add_argument("--pcolor", default=None)
    se.add_argument("--v1", action="store_true", help="导出 v1（对象数组，便于人读）")
    se.add_argument("--gzip", action="store_true", help="额外写 <out>.gz")
    se.add_argument("--layers", default=None, help="只导出这些图层（逗号分隔的文件名）")
    se.add_argument("--bbox", default=None, help="只导出与该范围相交的图元：x0,y0,x1,y1（毫米）")
    se.add_argument("--simplify", type=float, default=0.0, help="折线/区环简化容差（毫米）")
    se.add_argument("--no-checksum", action="store_true", help="不写 meta.sha256")

    p_col = sub.add_parser("color", help="颜色库解析（颜色号 -> RGB）")
    s_col = p_col.add_subparsers(dest="cmd", required=True)
    cs = s_col.add_parser("scan", help="解析 Pcolor.lib 并写入指纹缓存")
    cs.add_argument("--pcolor", default=None)
    cs.add_argument("--out", default=None, help="另存一份 profile JSON")
    cc = s_col.add_parser("check", help="检查常见色号是否被改过")
    cc.add_argument("--pcolor", default=None)
    cp = s_col.add_parser("path", help="显示当前解析到哪一份 Pcolor.lib")
    cp.add_argument("--pcolor", default=None)

    p_ren = sub.add_parser("render", help="离线栅格化（不启动 MAPGIS）")
    s_ren = p_ren.add_subparsers(dest="cmd", required=True)
    rm = s_ren.add_parser("mpj", help=".MPJ 工程 -> PNG/JPEG")
    rm.add_argument("--mpj", required=True)
    rm.add_argument("--out", required=True)
    rm.add_argument("--dpi", type=int, default=300)
    rm.add_argument("--pcolor", default=None, help="指定 Pcolor.lib（默认按 MAPGIS 安装目录自动找）")
    rm.add_argument("--color-profile", default=None, help="指定颜色 profile JSON")
    rm.add_argument("--dry-run", action="store_true")

    p_led = sub.add_parser("ledger", help="写操作账本")
    s_led = p_led.add_subparsers(dest="cmd", required=True)
    ls = s_led.add_parser("show", help="最近的记录")
    ls.add_argument("--limit", type=int, default=10)
    s_led.add_parser("verify", help="对账：输出是否还在、哈希是否一致")
    s_led.add_parser("path", help="账本文件位置")

    p_self = sub.add_parser("selftest", help="跑 tests/test_cli.py 冒烟测试")
    p_self.add_argument("--tests", default=None, help="测试脚本路径（默认 tests/test_cli.py）")

    return ap


def run_tool(args):
    """把解析好的命名空间分派到具体实现，返回 dict。"""
    if args.group == "lib" and args.cmd == "info":
        return lib_mod.info(args.path, args.kind)
    if args.group == "lib" and args.cmd == "colors":
        nums = [int(x) for x in args.numbers.split(",")] if args.numbers else None
        return lib_mod.dump_color(args.path, args.limit or None, nums)
    if args.group == "wl" and args.cmd == "read":
        mw = core.wl()
        lines = mw.read_wl(args.path)
        return {"path": args.path, "lines": len(lines),
                "ltypes": sorted({ln["ltype"] for ln in lines}),
                "sample": [{"id": ln["id"], "ltype": ln["ltype"], "color": ln["color"],
                            "aux": int(ln.get("aux") or 0),
                            "color2": int(ln.get("color2") or 0),
                            "width": round(ln["width"], 4), "points": int(len(ln["xy"]))}
                           for ln in lines[:args.limit]]}
    if args.group == "wp" and args.cmd == "read":
        mw = core.wl()
        wp = mw.read_wp(args.path)
        areas = []
        for a in wp["areas"][:10]:
            raw = a["raw"]
            areas.append({"id": a["id"], "color": a["color"], "layer": raw[1], "pattern": raw[13]})
        return {"path": args.path, "arcs": len(wp["arcs"]), "areas": len(wp["areas"]),
                "sample": areas}
    if args.group == "wp" and args.cmd == "write":
        def nums(val, default):
            if val is None:
                return default
            parts = [x for x in str(val).split(",") if x != ""]
            return int(parts[0]) if len(parts) == 1 else [int(x) for x in parts]
        # 类码默认 2：输出子系统里 0/1 的区不绘制
        return write_mod.write_wp(args.out, args.rings,
                                  colors=nums(args.colors, 1), layers=nums(args.layers, 2),
                                  patterns=nums(args.patterns, 0), spacing=args.spacing,
                                  template=args.template, dry_run=args.dry_run)
    if args.group == "wl" and args.cmd == "render":
        return render_mod.render_wl(args.path, args.out, width=args.width, margin=args.margin,
                                    linetype=not args.no_linetype, color_table=args.color_table,
                                    color=args.color, dry_run=args.dry_run)
    if args.group == "proj" and args.cmd == "info":
        data = mpj_mod.project_summary(args.mpj, args.expect_sha256)
        return {"ok": True, **data}

    if args.group == "proj" and args.cmd == "write":
        extent = None
        if args.extent:
            parts = [float(v) for v in str(args.extent).replace(";", ",").split(",")]
            if len(parts) != 4:
                raise ValueError("--extent 需要 4 个数：xmin,ymin,xmax,ymax")
            extent = parts
        page = None
        if args.page:
            parts = [float(v) for v in str(args.page).replace(";", ",").split(",")]
            if len(parts) != 4:
                raise ValueError("--page 需要 4 个数：xmin,ymin,xmax,ymax")
            page = parts
        from pathlib import Path as _LayerPath
        # 记录里只存相对名：接受完整路径，但只取文件名，图层必须与工程同目录。
        names = [_LayerPath(v).name for v in args.layers]
        if args.dry_run:
            return {"ok": True, "dryRun": True, "out": args.out, "layers": names,
                    "count": len(names), "extent": extent, "page": page or extent,
                    "render": args.render, "scene": args.scene,
                    "template": args.template or os.environ.get("MAPGIS_MPJ_TEMPLATE")}
        result = mpj_mod.write_project(args.out, names, extent=extent, page=page,
                                       scale=args.scale, template=args.template)
        from pathlib import Path as _Path
        target = _Path(args.out)
        missing = [layer["file"] for layer in result["layers"]
                   if not (target.parent / layer["file"]).is_file()]
        files = [ledger_mod.describe_file(target)]
        rendered = None
        if args.render:
            rendered = raster_mod.render_mpj(str(target), args.render, dpi=args.dpi)
            files.append(ledger_mod.describe_file(args.render))
        scene_out = None
        if args.scene:
            from pathlib import Path as _ScenePath
            scene_obj = model_mod.load_scene(str(target))
            path = _ScenePath(args.scene)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(model_mod.scene_to_compact(scene_obj),
                                       ensure_ascii=False, separators=(",", ":")),
                            encoding="utf-8")
            scene_out = {"out": str(path), "bytes": path.stat().st_size,
                         "page": list(scene_obj.page)}
            files.append(ledger_mod.describe_file(args.scene))
        ledger_mod.record("proj.write", "applied",
                          {"out": args.out, "layers": args.layers,
                           "render": args.render, "scene": args.scene},
                          [], files)
        return {"ok": True, "out": str(target.resolve()), "count": result["count"],
                "extent": list(result["extent"]), "page": list(result["page"]),
                "trailer_bytes": len(result["trailer"]),
                "layers": [layer["file"] for layer in result["layers"]],
                "missing_files": missing,
                "template": args.template or os.environ.get("MAPGIS_MPJ_TEMPLATE"),
                "sha256": mpj_mod.project_summary(args.out)["sha256"],
                "render": rendered, "scene": scene_out}

    if args.group == "proj" and args.cmd == "make":
        page = None
        if args.page:
            page = [float(v) for v in str(args.page).replace(" ", "").split(",")]
        return proj_mod.make_mpj(args.layers, args.out, args.dir, args.template,
                                 args.fallback, page, args.margin,
                                 getattr(args, "dry_run", False))
    if args.group == "export" and args.cmd == "jpeg":
        return export_mod.export_jpeg(args.mpj, args.dpi, args.cmyk)
    if args.group == "session":
        if args.cmd == "status":
            st = session_mod.status()
            return {"ok": True, **st}
        session_mod.release()
        return {"ok": True, "released": True}

    if args.group == "module" and args.cmd == "launch":
        return export_mod.launch(args.module, args.open, args.force,
                                 autostart=not getattr(args, "no_autostart", False))
    if args.group == "module" and args.cmd == "screenshot":
        return export_mod.screenshot(args.title, args.out)
    if args.group == "attr" and args.cmd == "read":
        mw = core.wl()
        data = mw.read_attrs(args.file)
        rows = data["rows"]
        if args.where:
            rows = _filter_rows(data["fields"], rows, args.where)
        return {"ok": True, "file": args.file,
                "fields": data["fields"],
                "count": len(rows),
                "rows": rows[: max(0, args.limit)]}

    if args.group == "scene" and args.cmd == "export":
        import json as _json
        from pathlib import Path as _P
        sc = model_mod.load_scene(args.mpj, pcolor=args.pcolor)
        if args.layers or args.bbox or args.simplify:
            layers = [s.strip() for s in str(args.layers).split(",") if s.strip()] if args.layers else None
            bbox = None
            if args.bbox:
                vals = [float(v) for v in str(args.bbox).replace(" ", "").split(",")]
                if len(vals) != 4:
                    raise ValueError("--bbox 需要 4 个数：x0,y0,x1,y1")
                bbox = vals
            sc = model_mod.filter_scene(sc, layers=layers, bbox=bbox, simplify=args.simplify)
        data = model_mod.scene_to_dict(sc) if args.v1 else model_mod.scene_to_compact(sc)
        _P(args.out).parent.mkdir(parents=True, exist_ok=True)
        body = _json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        meta = {"generator": "mapgis-cli", "counts": {
            "areas": len(data["areas"]), "lines": len(data["lines"]),
            "points": len(data["points"]), "texts": len(data["texts"])}}
        if not args.no_checksum:
            import hashlib as _hash
            meta["sha256"] = _hash.sha256(body.encode("utf-8")).hexdigest()[:16]
        data["meta"] = meta
        raw = _json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        _P(args.out).write_bytes(raw)
        out = {"ok": True, "out": args.out, "format": data["format"],
               "page": data["page"], "areas": len(data["areas"]),
               "lines": len(data["lines"]), "points": len(data["points"]),
               "texts": len(data["texts"]), "bytes": len(raw)}
        if args.gzip:
            import gzip as _gz
            gz_path = _P(str(args.out) + ".gz")
            with _gz.open(str(gz_path), "wb", compresslevel=9) as fh:
                fh.write(raw)
            out["gzip"] = str(gz_path)
            out["gzipBytes"] = gz_path.stat().st_size
        return out

    if args.group == "wl" and args.cmd == "write":
        return write_mod.write_wl_csv(args.csv, args.out, width=args.width,
                                      color=args.color, ltype=args.ltype,
                                      xcoef=args.xcoef, dry_run=args.dry_run)

    if args.group == "color" and args.cmd in ("scan", "check", "path"):
        import json as _json
        res = colors_mod.resolve(args.pcolor if hasattr(args, "pcolor") else None,
                                 use_cache=(args.cmd != "scan"))
        info = colors_mod.summary(res)
        if args.cmd == "scan":
            if args.out:
                from pathlib import Path as _P
                _P(args.out).write_text(_json.dumps(
                    {"pcolor_sha256": res["sha256"], "pcolor_path": res["path"],
                     "colors": {str(k): list(v) for k, v in sorted(res["table"].items())}},
                    ensure_ascii=False), encoding="utf-8")
            return {"ok": True, **info, "table": None}
        return {"ok": True, **info}

    if args.group == "render" and args.cmd == "mpj":
        return raster_mod.render_mpj(args.mpj, args.out, dpi=args.dpi, dry_run=args.dry_run,
                                     pcolor=getattr(args, "pcolor", None),
                                     color_profile=getattr(args, "color_profile", None))
    if args.group == "ledger" and args.cmd == "show":
        recs = ledger_mod.latest()[-args.limit:]
        return {"ok": True, "path": str(ledger_mod.ledger_path()), "count": len(recs),
                "records": [{"id": r["id"], "ts": r.get("ts"), "op": r["op"],
                             "status": r["status"],
                             "outputs": [o.get("path") for o in r.get("outputs", [])]}
                            for r in recs]}
    if args.group == "ledger" and args.cmd == "verify":
        res = ledger_mod.verify()
        res["path"] = str(ledger_mod.ledger_path())
        return res
    if args.group == "ledger" and args.cmd == "path":
        return {"ok": True, "path": str(ledger_mod.ledger_path())}
    raise ValueError("未知命令：%s %s" % (args.group, getattr(args, "cmd", "")))


def tool_argv(tool, arguments):
    """把 {tool, arguments} 翻译成命令行参数列表（供 call 使用）。"""
    if tool not in TOOL_ARGS:
        raise ValueError("未知工具：%s（可用：%s）" % (tool, ", ".join(sorted(TOOL_ARGS))))
    group, cmd, spec = TOOL_ARGS[tool]
    argv = [group, cmd]
    known = {key for key, _flag, _kind in spec}
    extra = set(arguments) - known
    if extra:
        raise ValueError("工具 %s 不认识的参数：%s" % (tool, ", ".join(sorted(extra))))
    for key, flag, kind in spec:
        if key not in arguments:
            continue
        val = arguments[key]
        if kind == "switch":
            if val:
                argv.append(flag)
            continue
        if kind == "switch_inv":
            if not val:
                argv.append(flag)
            continue
        if kind == "list":
            argv.append(flag)
            argv.extend(str(v) for v in val)
            continue
        argv.extend([flag, str(val)] if flag else [str(val)])
    return argv


def run_call(args):
    if args.list:
        return {"tools": [{"tool": k, "cli": " ".join(TOOL_ARGS[k][:2]),
                           "params": [p[0] for p in TOOL_ARGS[k][2]]}
                          for k in sorted(TOOL_ARGS)]}
    raw = None
    if args.arguments:
        path = args.arguments
        if not os.path.isabs(path) and not os.path.exists(path):
            path = str(core.repo_root() / path)
        raw = open(path, encoding="utf-8-sig").read()
    elif args.json_args:
        raw = args.json_args
    else:
        raise ValueError("需要 --arguments 或 --json-args（或用 --list 看工具）")
    payload = json.loads(raw)
    tool = payload.get("tool")
    arguments = payload.get("arguments") or {}
    inner = build_parser().parse_args(["--json"] + tool_argv(tool, arguments))
    return run_tool(inner)


def run_selftest(args):
    script = args.tests or str(core.repo_root() / "tests" / "test_cli.py")
    p = subprocess.run([sys.executable, script], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=str(core.repo_root()))
    tail = (p.stdout or "").strip().splitlines()
    summary = tail[-1] if tail else ""
    return {"ok": p.returncode == 0, "exitCode": p.returncode, "summary": summary,
            "output_tail": tail[-6:]}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    force_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    args = build_parser().parse_args(argv)
    as_json = force_json or getattr(args, "json", False) or os.environ.get("MAPGIS_JSON") == "1"

    try:
        if args.group == "call":
            out = run_call(args)
        elif args.group == "selftest":
            out = run_selftest(args)
        else:
            out = run_tool(args)
    except KeyboardInterrupt:
        return 130
    except session_mod.Busy as exc:
        emit({"ok": False, "error": "gui_busy", "message": str(exc),
              "holder": getattr(exc, "info", {})}, as_json)
        return 5
    except Exception as exc:  # noqa: BLE001
        emit({"ok": False, "error": type(exc).__name__, "message": str(exc)}, as_json)
        return 3

    emit(out, as_json)
    if isinstance(out, dict) and out.get("ok") is False:
        return 4
    return 0


def _parse_value(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        return v[1:-1]
    try:
        return float(v) if "." in v or "e" in v.lower() else int(v)
    except ValueError:
        return v


def _match(cond, fields, row):
    import re as _re
    m = _re.match(r"^\s*([^<>=!\s]+)\s*(>=|<=|!=|=|>|<)\s*(.+?)\s*$", cond)
    if not m:
        raise ValueError("where 条件无法解析：%s" % cond)
    name, op, raw = m.group(1), m.group(2), m.group(3)
    names = [f["name"] for f in fields]
    if name not in names:
        raise ValueError("字段不存在：%s（可用：%s）" % (name, ", ".join(names)))
    got = row[names.index(name)]
    want = _parse_value(raw)
    try:
        got_v = float(got)
        want_v = float(want)
        a, b = got_v, want_v
    except (TypeError, ValueError):
        a, b = str(got), str(want)
    if op == ">":
        return a > b
    if op == ">=":
        return a >= b
    if op == "<":
        return a < b
    if op == "<=":
        return a <= b
    if op == "=":
        return a == b
    return a != b


def _filter_rows(fields, rows, where):
    conds = [c for c in str(where).split(",") if c.strip()]
    out = [r for r in rows if all(_match(c, fields, r) for c in conds)]
    return out


if __name__ == "__main__":
    sys.exit(main())
