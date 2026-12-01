r"""CLI 冒烟测试（纯 Python 部分，不启动 MAPGIS）。

    python tests\test_cli.py
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = dict(os.environ)
ENV["PYTHONPATH"] = str(ROOT / "src")
ENV["PYTHONIOENCODING"] = "utf-8"
ENV["MAPGIS_AUTO_HOME"] = str(ROOT)
os.environ["MAPGIS_AUTO_HOME"] = str(ROOT)
sys.path.insert(0, str(ROOT / "src"))

PASS, FAIL = [], []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print("  ok   " + name)
    else:
        FAIL.append(name + (" " + str(detail) if detail else ""))
        print("  FAIL " + name + " " + str(detail))


def run(*args):
    p = subprocess.run([sys.executable, "-m", "mapgis_auto.cli"] + list(args),
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", cwd=str(ROOT), env=ENV)
    return p


def jrun(*args):
    p = run(*(list(args) + ["--json"]))
    try:
        return json.loads(p.stdout), p
    except Exception:
        return None, p


def main():
    out_dir0 = ROOT / "work" / "cli_test"
    out_dir0.mkdir(parents=True, exist_ok=True)
    ENV["MAPGIS_LEDGER"] = str(out_dir0 / "ledger.jsonl")
    if (out_dir0 / "ledger.jsonl").exists():
        (out_dir0 / "ledger.jsonl").unlink()
    slib = ROOT / "work" / "slib" / "Slib"
    pcolor = slib / "Pcolor.lib"
    linesty = slib / "Linesty.lib"
    fillgrph = slib / "Fillgrph.lib"

    if pcolor.exists():
        data, p = jrun("lib", "info", str(pcolor))
        check("lib info pcolor 退出码", p.returncode == 0, p.stderr[-300:])
        check("lib info pcolor 颜色数 > 1000", bool(data) and data.get("colors", 0) > 1000,
              data and data.get("colors"))
        check("lib info pcolor 颜色 2 = 青",
              bool(data) and data["sample"]["2"] == [255, 0, 0, 0], data and data.get("sample", {}).get("2"))
        data, p = jrun("lib", "colors", str(pcolor), "--numbers", "1,2,3,9")
        check("lib colors 指定号", bool(data) and [c["no"] for c in data["colors"]] == [1, 2, 3, 9],
              data and [c["no"] for c in data["colors"]])
        check("lib colors 白 = (255,255,255)",
              bool(data) and data["colors"][3]["rgb"] == [255, 255, 255],
              data and data["colors"][3]["rgb"])

    if linesty.exists():
        data, p = jrun("lib", "info", str(linesty))
        check("lib info linesty 线型 66", bool(data) and data.get("linetypes") == 66,
              data and data.get("linetypes"))
        check("linesty 平铺周期 1.0", bool(data) and data.get("tile_period") == 1.0)

    if fillgrph.exists():
        data, p = jrun("lib", "info", str(fillgrph))
        check("lib info fillgrph 图案 193", bool(data) and data.get("patterns") == 193,
              data and data.get("patterns"))

    sample_wl = ROOT / "docs" / "samples" / "linetype" / "lt6.WL"
    if sample_wl.exists():
        data, p = jrun("wl", "read", str(sample_wl))
        check("wl read 6 条线", bool(data) and data.get("lines") == 6, data and data.get("lines"))
        check("wl read 线型集合", bool(data) and data.get("ltypes") == [1, 2, 3, 5, 8, 16],
              data and data.get("ltypes"))

    wp = ROOT / "work" / "symtest" / "area_pattern.WP"
    if wp.exists():
        data, p = jrun("wp", "read", str(wp))
        check("wp read 3 个区", bool(data) and data.get("areas") == 3, data and data.get("areas"))
        check("wp read 图案号 1/6/24",
              bool(data) and [a["pattern"] for a in data["sample"]] == [1, 6, 24],
              data and [a["pattern"] for a in data["sample"]])

    # proj make：用仓库样例拼一个工程
    out_dir = ROOT / "work" / "cli_test"
    out_dir.mkdir(parents=True, exist_ok=True)
    mpj = None
    if sample_wl.exists():
        mpj = out_dir / "t.mpj"
        data, p = jrun("proj", "make", "--layers", str(sample_wl), "--out", str(mpj),
                       "--dir", str(out_dir))
        check("proj make 退出码", p.returncode == 0, p.stderr[-300:])
        check("proj make 写出文件", mpj.exists() and mpj.stat().st_size > 1000,
              mpj.stat().st_size if mpj.exists() else 0)
        check("proj make 图层数 1", bool(data) and data.get("layers") == 1, data)

    # wp write / wl render
    rings = out_dir / "rings.json"
    rings.parent.mkdir(parents=True, exist_ok=True)
    rings.write_text(json.dumps({
        "rings": [[[100, 100], [300, 100], [300, 250], [100, 250]],
                  [[400, 100], [600, 100], [600, 250], [400, 250]]],
        "colors": [6, 5], "patterns": [6, 0], "spacing": 25}), encoding="utf-8")
    tpl = ROOT / "work" / "colorout" / "色表.WP"
    if tpl.exists():
        wp_out = out_dir / "w2.WP"
        if wp_out.exists():
            wp_out.unlink()
        data, p = jrun("wp", "write", "--rings", str(rings), "--out", str(wp_out), "--dry-run")
        check("wp write dry-run 不写文件", not wp_out.exists())
        data, p = jrun("wp", "write", "--rings", str(rings), "--out", str(wp_out),
                       "--template", str(tpl))
        check("wp write 退出码", p.returncode == 0, p.stderr[-300:])
        check("wp write 写出文件", wp_out.exists() and wp_out.stat().st_size > 1000)
        data, p = jrun("wp", "read", str(wp_out))
        check("wp write 图案 6/0 写入正确",
              bool(data) and [a["pattern"] for a in data["sample"]] == [6, 0],
              data and [a["pattern"] for a in data["sample"]])
        check("wp write 颜色 6/5 写入正确",
              bool(data) and [a["color"] for a in data["sample"]] == [6, 5],
              data and [a["color"] for a in data["sample"]])

    if sample_wl.exists():
        png = out_dir / "r.png"
        if png.exists():
            png.unlink()
        data, p = jrun("wl", "render", str(sample_wl), "--out", str(png), "--width", "600")
        check("wl render 写出 PNG", png.exists() and png.stat().st_size > 500,
              png.stat().st_size if png.exists() else 0)
        check("wl render 返回字节数", bool(data) and (data.get("bytes") or 0) > 500, data)

    # CSV 折线 -> .WL -> 读回
    csvp = out_dir / "lines.csv"
    csvp.write_text("0,0,10,0,20,10\n5,5,15,25\n", encoding="utf-8")
    wl_out = out_dir / "lines.WL"
    data, p = jrun("wl", "write", "--csv", str(csvp), "--out", str(wl_out), "--width", "0.3")
    check("wl write 成功", bool(data) and data.get("lines") == 2, data)
    check("wl write 文件存在", wl_out.exists() and wl_out.stat().st_size > 600, wl_out.stat().st_size if wl_out.exists() else 0)
    data, p = jrun("wl", "read", str(wl_out), "--json")
    check("wl write 后能读回", bool(data) and data.get("lines") == 2, data)

    # 没有仓库样例时，用刚写出的 .WL 拼一个工程，保证后续用例自足
    if mpj is None:
        mpj = out_dir / "t.mpj"
        jrun("proj", "make", "--layers", str(wl_out), "--out", str(mpj),
             "--dir", str(out_dir))

    # 颜色库解析（含用户改过系统库的场景）
    pcol = ROOT / "work" / "slib" / "Slib" / "Pcolor.lib"
    if pcol.exists():
        data, p = jrun("color", "path", "--pcolor", str(pcol))
        check("color path 有指纹", bool(data) and len(data.get("sha256", "")) == 16, data)
        check("color path 颜色数 > 1000", bool(data) and data.get("colors", 0) > 1000, data)

        # 复制一份、把颜色 6 改成别的值 -> sanity 应该失败
        mod = out_dir / "Pcolor_mod.lib"
        raw = bytearray(pcol.read_bytes())
        o = 124 + 6 * 32
        raw[o:o + 4] = bytes([255, 0, 0, 0])
        mod.write_bytes(bytes(raw))
        data, p = jrun("color", "check", "--pcolor", str(mod))
        check("改过的库能被识别", bool(data) and data.get("sanity", {}).get("ok") is False, data)
        check("问题色号是 6",
              bool(data) and any(i["no"] == 6 for i in data["sanity"]["issues"]),
              data and data.get("sanity"))

    # 属性表（.WP 由 wp write 生成，默认带 ID 字段）
    wp_attr = out_dir / "w2.WP"
    if wp_attr.exists():
        data, p = jrun("attr", "read", "--file", str(wp_attr), "--limit", "3")
        check("attr read 成功", bool(data) and data.get("count", 0) >= 1, data)
        check("attr fields 是 ID", bool(data) and [f["name"] for f in data["fields"]] == ["ID"],
              data and data.get("fields"))
        check("attr 行数与区数一致", bool(data) and data.get("count") == 3, data and data.get("count"))

    # 场景 JSON（手机端/JS 渲染入口）
    sc_json = out_dir / "scene.json"
    data, p = jrun("scene", "export", "--mpj", str(mpj), "--out", str(sc_json))
    check("scene export 成功", bool(data) and str(data.get("format", "")).startswith("mapgis-scene/"), data)
    check("scene 文件存在", sc_json.exists() and sc_json.stat().st_size > 200)
    if sc_json.exists():
        import json as _json
        sc = _json.loads(sc_json.read_text(encoding="utf-8"))
        check("scene 区数一致", len(sc["areas"]) == data.get("areas"), sc.get("areas"))
        check("scene 页面是 4 个数", len(sc.get("page", [])) == 4, sc.get("page"))
        check("scene 带 attrRows", isinstance(sc.get("attrRows"), list), type(sc.get("attrRows")))
        check("scene 图层带字段名",
              all(isinstance(l.get("fields"), list) for l in sc.get("layers", [])), sc.get("layers"))

    # 场景带图层信息（预览器的图层开关/拾取依赖它）
    lay = out_dir / "scene_layers.json"
    data, p = jrun("scene", "export", "--mpj", str(mpj), "--out", str(lay))
    check("scene 带 layers", bool(data), data)
    if lay.exists():
        import json as _json
        sc = _json.loads(lay.read_text(encoding="utf-8"))
        check("layers 非空", isinstance(sc.get("layers"), list) and len(sc["layers"]) >= 1, sc.get("layers"))
        check("图元带 layer 下标",
              all(len(a) >= 5 for a in sc["areas"]) and all(len(l) >= 6 for l in sc["lines"]),
              (sc["areas"][:1], sc["lines"][:1]))

    # 场景裁剪与简化 + meta 校验和
    cut = out_dir / "scene_cut.json"
    data, p = jrun("scene", "export", "--mpj", str(mpj), "--out", str(cut),
                   "--bbox", "0,0,600,460", "--simplify", "0.3")
    check("scene 裁剪成功", bool(data) and data.get("areas", 0) <= 3, data)
    if cut.exists():
        import json as _json
        sc = _json.loads(cut.read_text(encoding="utf-8"))
        check("scene 带 meta 校验和", bool(sc.get("meta", {}).get("sha256")), sc.get("meta"))

    # 属性过滤
    wp_attr2 = out_dir / "w2.WP"
    if wp_attr2.exists():
        data, p = jrun("attr", "read", "--file", str(wp_attr2), "--limit", "2")
        all_count = data.get("count", 0)
        data, p = jrun("attr", "read", "--file", str(wp_attr2), "--where", "ID>=1", "--limit", "2")
        check("attr where 过滤生效", bool(data) and data.get("count", 0) < all_count,
              (data.get("count"), all_count))

    # 场景 JSON v2 紧凑格式 + gzip
    v2 = out_dir / "scene2.json"
    data, p = jrun("scene", "export", "--mpj", str(mpj), "--out", str(v2), "--gzip")
    check("scene v2 格式", bool(data) and data.get("format") == "mapgis-scene/v2", data)
    gz = out_dir / "scene2.json.gz"
    check("gzip 已生成", gz.exists(), gz.stat().st_size if gz.exists() else 0)
    if gz.exists():
        check("gzip 明显更小", gz.stat().st_size < v2.stat().st_size, (gz.stat().st_size, v2.stat().st_size))
    v1 = out_dir / "scene1.json"
    data, p = jrun("scene", "export", "--mpj", str(mpj), "--out", str(v1), "--v1")
    check("scene v1 兼容仍可用", bool(data) and data.get("format") == "mapgis-scene/v1", data)
    check("v2 比 v1 小", v2.stat().st_size < v1.stat().st_size, (v2.stat().st_size, v1.stat().st_size))

    # 文字点（注记）
    ct = ROOT / "work" / "colorout" / "色表.WT"
    if ct.exists():
        ct_dir = out_dir / "ct"
        ct_dir.mkdir(parents=True, exist_ok=True)
        import shutil as _sh
        dst = ct_dir / "色表.WT"
        try:
            if dst.exists():
                os.chmod(dst, 0o666)      # 源文件带只读属性时拷过来也会只读
                dst.unlink()
        except OSError:
            pass
        _sh.copyfile(ct, dst)
        try:
            os.chmod(dst, 0o666)
        except OSError:
            pass
        mpj = ct_dir / "ct.mpj"
        jrun("proj", "make", "--layers", "色表.WT", "--out", str(mpj), "--dir", str(ct_dir))
        from mapgis_auto import model as _model
        scene = _model.load_scene(str(mpj))
        check("文字点解析 > 1000", len(scene.texts) > 1000, len(scene.texts))
        check("文字内容可读", bool(scene.texts) and scene.texts[0].text.startswith("No:"),
              scene.texts[0].text if scene.texts else "")
        png = ct_dir / "ct.png"
        data, p = jrun("render", "mpj", "--mpj", str(mpj), "--out", str(png), "--dpi", "72")
        check("文字工程能出图", png.exists() and png.stat().st_size > 1000)

    # 离线栅格化 render mpj
    mpj_for_render = out_dir / "render.mpj"
    if sample_wl.exists():
        jrun("proj", "make", "--layers", str(sample_wl), "--out", str(mpj_for_render),
             "--dir", str(out_dir))
        png = out_dir / "off.png"
        if png.exists():
            png.unlink()
        data, p = jrun("render", "mpj", "--mpj", str(mpj_for_render), "--out", str(png),
                       "--dpi", "96", "--dry-run")
        check("render mpj dry-run 不写文件", not png.exists())
        data, p = jrun("render", "mpj", "--mpj", str(mpj_for_render), "--out", str(png),
                       "--dpi", "96")
        check("render mpj 退出码", p.returncode == 0, p.stderr[-300:])
        check("render mpj 写出图片", png.exists() and png.stat().st_size > 500,
              png.stat().st_size if png.exists() else 0)
        check("render mpj 尺寸与页面一致",
              bool(data) and data.get("size") == [int(round(230 * 96 / 25.4)),
                                                  int(round(190 * 96 / 25.4))],
              data and data.get("size"))

    # dry-run + 账本
    if sample_wl.exists():
        dry = out_dir / "dry.mpj"
        if dry.exists():
            dry.unlink()
        data, p = jrun("proj", "make", "--layers", str(sample_wl), "--out", str(dry),
                       "--dir", str(out_dir), "--dry-run")
        check("dry-run 不写文件", not dry.exists())
        check("dry-run 返回计划", bool(data) and data.get("dryRun") is True, data)
        check("dry-run 记入账本", bool(data) and data.get("ledgerId"), data)

        real = out_dir / "real.mpj"
        if real.exists():
            real.unlink()
        data, p = jrun("proj", "make", "--layers", str(sample_wl), "--out", str(real),
                       "--dir", str(out_dir))
        check("apply 写出文件", real.exists())
        check("apply 返回 ledgerId", bool(data) and data.get("ledgerId"), data)

        data, p = jrun("ledger", "verify")
        check("ledger verify 通过", bool(data) and data.get("ok") is True, data)

        with open(real, "ab") as fh:
            fh.write(b"tamper")
        data, p = jrun("ledger", "verify")
        check("篡改后 verify 失败", bool(data) and data.get("ok") is False, data)
        check("篡改原因 sha256_mismatch",
              bool(data) and data.get("failed") and data["failed"][0]["reason"] == "sha256_mismatch",
              data)

    # call：单入口调用
    data, p = jrun("call", "--list")
    check("call --list 工具数 20", bool(data) and len(data.get("tools", [])) == 20,
          data and len(data.get("tools", [])))
    if pcolor.exists():
        args_file = out_dir / "args.json"
        args_file.parent.mkdir(parents=True, exist_ok=True)
        args_file.write_text(json.dumps({"tool": "lib.info",
                                         "arguments": {"path": str(pcolor)}}), encoding="utf-8")
        data, p = jrun("call", "--arguments", str(args_file))
        check("call 按文件调用 lib.info", bool(data) and data.get("kind") == "pcolor", data)
    data, p = jrun("call", "--json-args", "{}")
    check("call 空参数 -> 非零退出码", p.returncode != 0, p.returncode)

    # GUI 会话锁
    from mapgis_auto import session as session_mod
    session_mod.release()
    data, p = jrun("session", "status")
    check("session status 初始未锁", bool(data) and data.get("locked") is False, data)
    held = session_mod.acquire("test-holder")
    try:
        data, p = jrun("session", "status")
        check("session status 显示已锁", bool(data) and data.get("locked") is True, data)
        check("session 记录持有者", bool(data) and data.get("what") == "test-holder", data)
        busy_raised = False
        try:
            session_mod.acquire("second")
        except session_mod.Busy:
            busy_raised = True
        check("第二个会话被 Busy 拒绝", busy_raised)
        data, p = jrun("session", "release")
        check("session release 成功", bool(data) and data.get("ok") is True, data)
    finally:
        session_mod.release()
    data, p = jrun("session", "status")
    check("release 后未锁", bool(data) and data.get("locked") is False, data)

    # 助手：辅助线型号 / 第二颜色字段（0x20 位才读颜色）
    if sample_wl.exists():
        data, p = jrun("wl", "read", str(sample_wl))
        rows = (data or {}).get("sample") or []
        check("wl read 带 aux 字段", bool(rows) and "aux" in rows[0], rows[:1])
        check("wl read 带 color2 字段", bool(rows) and "color2" in rows[0], rows[:1])

    # 图案语义（需本机安装的 MAPGIS 系统库）：号码 1-based、间距读回
    fillgrph_inst = Path(r"C:\mapgis67\Slib\Fillgrph.lib")
    pcolor_inst = Path(r"C:\mapgis67\Slib\Pcolor.lib")
    if fillgrph_inst.exists() and pcolor_inst.exists():
        from mapgis_auto import model as _model, proj as _proj, vector as _vec
        wp_sem = out_dir / "pat_semantics.WP"
        mpj_sem = out_dir / "pat_semantics.MPJ"
        tpl = ROOT / "work" / "cli" / "area.WP"
        _vec.write_wp(str(wp_sem), [[(0, 0), (20, 0), (20, 20), (0, 20)]],
                      colors=9, layers=2, patterns=[1], pattern_spacing=[10.0],
                      template=str(tpl) if tpl.exists() else None)
        _proj.make_mpj([str(wp_sem)], str(mpj_sem), out_dir=str(out_dir),
                       page=[0, 0, 20, 20])
        sc = _model.load_scene(str(mpj_sem), pcolor=str(pcolor_inst))
        a0 = sc.areas[0]
        check("图案间距读回 10mm", abs(a0.spacing_mm - 10.0) < 1e-6, a0.spacing_mm)
        check("图案号 1 取库记录 0（12 条线）",
              bool(a0.pattern) and len(a0.pattern) == 12, len(a0.pattern or []))

    # MPJ 记录级读写
    mpj_dir = out_dir / "mpj"
    mpj_dir.mkdir(parents=True, exist_ok=True)
    data, p = jrun("proj", "write", "--layers", "a.WP", "b.WL", "c.WT",
                   "--out", str(mpj_dir / "w.MPJ"), "--extent", "0,0,100,50")
    check("proj write -> ok", data.get("ok") is True, data)
    check("proj write -> 3 层", data.get("count") == 3, data)
    check("proj write -> 尾区 0", data.get("trailer_bytes") == 0, data)
    data2, p2 = jrun("proj", "info", "--mpj", str(mpj_dir / "w.MPJ"))
    check("proj info -> 3 层", data2.get("count") == 3, data2)
    check("proj info -> 类码 2/0/1",
          [layer["kind"] for layer in data2.get("layers", [])] == [2, 0, 1], data2)
    check("proj info -> 显示状态 2",
          all(layer["state"] == 2 for layer in data2.get("layers", [])), data2)
    check("proj info -> sha256 64 位", len(data2.get("sha256", "")) == 64, data2)

    from mapgis_auto import mpj as _mpj
    tpl = mpj_dir / "w_trail.MPJ"
    tpl.write_bytes((mpj_dir / "w.MPJ").read_bytes() + b"TRAILER" * 16)
    proj = _mpj.read_project(tpl)
    rt = mpj_dir / "w_rt.MPJ"
    _mpj.write_project(rt, proj["layers"], template=tpl)
    check("MPJ 往返逐字节一致", rt.read_bytes() == tpl.read_bytes(), rt.stat().st_size)
    rt2 = mpj_dir / "w_no_tpl.MPJ"
    _mpj.write_project(rt2, proj["layers"])
    check("不带模板 -> 尾区丢失",
          len(_mpj.read_project(rt2)["trailer"]) == 0, rt2.stat().st_size)

    ENV_TPL = dict(ENV)
    ENV_TPL["MAPGIS_MPJ_TEMPLATE"] = str(tpl)
    p3 = subprocess.run([sys.executable, "-m", "mapgis_auto.cli", "proj", "write",
                         "--layers", "a.WP", "b.WL", "c.WT",
                         "--out", str(mpj_dir / "w_env.MPJ"), "--json"],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", cwd=str(ROOT), env=ENV_TPL)
    e3 = json.loads(p3.stdout)
    check("env 模板 -> 保留尾区 112", e3.get("trailer_bytes") == 112, e3)

    chain = mpj_dir / "chain"
    chain.mkdir(parents=True, exist_ok=True)
    ENV_LED = dict(ENV)
    ENV_LED["MAPGIS_LEDGER"] = str(chain / "ledger.jsonl")
    p5 = subprocess.run([sys.executable, "-m", "mapgis_auto.cli", "proj", "write",
                         "--layers", "a.WP", "--out", str(chain / "c.MPJ"),
                         "--extent", "0,0,100,50", "--render", str(chain / "c.png"),
                         "--dpi", "200", "--scene", str(chain / "c.json"), "--json"],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", cwd=str(ROOT), env=ENV_LED)
    e5 = json.loads(p5.stdout)
    check("chain -> page 取 extent", e5.get("page") == [0.0, 0.0, 100.0, 50.0], e5.get("page"))
    check("chain -> 渲染尺寸 787x394", e5.get("render", {}).get("size") == [787, 394],
          e5.get("render"))
    check("chain -> 场景 page 一致", e5.get("scene", {}).get("page") == [0.0, 0.0, 100.0, 50.0],
          e5.get("scene"))
    p6 = subprocess.run([sys.executable, "-m", "mapgis_auto.cli", "ledger", "verify", "--json"],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", cwd=str(ROOT), env=ENV_LED)
    e6 = json.loads(p6.stdout)
    check("chain -> 账本对账通过", e6.get("ok") is True and e6.get("verified", 0) >= 1, e6)

    data4, p4 = jrun("proj", "info", "--mpj", str(mpj_dir / "w.MPJ"),
                     "--expect-sha256", "0" * 64)
    check("sha256 不符 -> 非零退出", p4.returncode != 0, p4.returncode)

    # 错误路径
    data, p = jrun("lib", "info", str(ROOT / "no_such_file.lib"))
    check("不存在文件 -> 非零退出码", p.returncode != 0, p.returncode)
    check("不存在文件 -> JSON 带 error", bool(data) and data.get("ok") is False, data)

    print()
    print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
    for f in FAIL:
        print("  - " + f)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
