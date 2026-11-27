r"""颜色库解析链：颜色号 -> CMYK/RGB，按指纹缓存，适配"用户改过系统库"的情况。

为什么需要：
    矢量文件里存的是**颜色号**（Pcolor.lib 的下标），不是 RGB。
    不同机器上的 Pcolor.lib 可能被用户改过（加色标、改基色），
    所以渲染时必须用**目标机器那一份** Pcolor，否则颜色会错。

策略（优先级从高到低）：
    1. 显式参数（--pcolor / MAPGIS_PCOLOR 环境变量）
    2. MAPGIS 根目录（MAPGIS_ROOT 环境变量，或 C:\mapgis67）下的 Slib/Pcolor.lib
    3. 同目录的 Slib5000、SuvSlib
    4. 已缓存的 profile（按 sha256 指纹，work/color_profiles/<sha16>.json）
    5. 内置标准调色板（没有 MAPGIS 时兜底，会给出 warning）

缓存：Pcolor.lib 只有几十 KB，哈希一次是毫秒级；同一指纹复用缓存，不需要每次扫描。
"""
import hashlib
import json
import os
from pathlib import Path

from . import core

BUILTIN = {
    1: (0, 0, 0, 255), 2: (255, 0, 0, 0), 3: (0, 255, 0, 0), 4: (0, 0, 255, 0),
    5: (255, 255, 0, 0), 6: (0, 255, 255, 0), 7: (255, 0, 255, 0), 9: (0, 0, 0, 0),
}


def _profile_dir():
    return core.repo_root() / "work" / "color_profiles"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _candidates(explicit=None):
    out = []
    if explicit:
        out.append(Path(explicit))
    env = os.environ.get("MAPGIS_PCOLOR")
    if env:
        out.append(Path(env))
    root = os.environ.get("MAPGIS_ROOT") or r"C:\mapgis67"
    for sub in ("Slib", "Slib5000", "SuvSlib"):
        out.append(Path(root) / sub / "Pcolor.lib")
    return out


def _load_cached_by_sha(sha):
    p = _profile_dir() / (sha[:16] + ".json")
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if data.get("pcolor_sha256") != sha:
        return None
    return data


def _save_profile(sha, path, table):
    p = _profile_dir() / (sha[:16] + ".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "pcolor_sha256": sha,
        "pcolor_path": str(path),
        "count": len(table),
        "colors": {str(k): list(v) for k, v in sorted(table.items())},
    }
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def resolve(explicit=None, use_cache=True):
    """返回 dict: {source, path, sha256, table(颜色号->CMYK), rgb(颜色号->RGB), warning}"""
    sl = core.slib()

    if explicit and str(explicit).lower().endswith(".lib") and not Path(explicit).exists():
        raise ValueError("指定的 Pcolor.lib 不存在：%s" % explicit)

    for cand in _candidates(explicit):
        if not cand.exists():
            continue
        sha = sha256_file(cand)
        if use_cache:
            cached = _load_cached_by_sha(sha)
            if cached:
                table = {int(k): tuple(v) for k, v in cached["colors"].items()}
                return {"source": "cache", "path": str(cand), "sha256": sha,
                        "table": table, "rgb": {}, "warning": ""}
        table = sl.read_pcolor(cand)
        _save_profile(sha, cand, table)
        return {"source": "file", "path": str(cand), "sha256": sha,
                "table": table, "rgb": {}, "warning": ""}

    # 4) 没有可读文件：如果显式给了 profile json，用它
    if explicit and str(explicit).lower().endswith(".json") and Path(explicit).exists():
        data = json.loads(Path(explicit).read_text(encoding="utf-8"))
        table = {int(k): tuple(v) for k, v in data["colors"].items()}
        return {"source": "profile", "path": str(explicit),
                "sha256": data.get("pcolor_sha256", ""), "table": table,
                "rgb": {}, "warning": ""}

    # 5) 兜底
    return {"source": "builtin", "path": "", "sha256": "",
            "table": {k: v for k, v in BUILTIN.items()}, "rgb": {},
            "warning": "没有找到 Pcolor.lib，使用内置标准调色板（颜色可能与目标机器不一致）"}


def sanity(table):
    """常见色号是否与标准一致；被用户改过时会列出差异。"""
    issues = []
    for no, want in BUILTIN.items():
        got = tuple(table.get(no, ()))
        if got and got != want:
            issues.append({"no": no, "expect": list(want), "actual": list(got)})
    return {"ok": not issues, "issues": issues}


def summary(res):
    return {"source": res["source"], "path": res["path"], "sha256": res["sha256"][:16],
            "colors": len(res["table"]), "warning": res["warning"],
            "sanity": sanity(res["table"])}
