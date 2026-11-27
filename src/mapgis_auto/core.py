r"""仓库定位与核心模块装载。

slib.py（系统库）与 mapgis_wl.py（点/线/区文件）始终放在
skills/system-libs/scripts 与 skills/vector-io/scripts 下，作为唯一实现；
本模块只负责把它们装进 sys.path，方便命令行与脚本共用。

仓库根按以下顺序定位：
1. 环境变量 MAPGIS_AUTO_HOME
2. 从当前文件向上找，直到看见 skills/vector-io/scripts/mapgis_wl.py
3. 从当前工作目录向上找
"""
import importlib
import os
import sys
from pathlib import Path

_MARKER = Path("src/mapgis_auto/vector.py")
_cache = {}


def find_repo_root(start=None):
    env = os.environ.get("MAPGIS_AUTO_HOME")
    if env:
        p = Path(env).resolve()
        if (p / _MARKER).exists():
            return p
    bases = []
    if start is not None:
        bases.append(Path(start))
    bases.append(Path(__file__).resolve().parent)
    bases.append(Path.cwd())
    for base in bases:
        p = base.resolve()
        for parent in [p] + list(p.parents):
            if (parent / _MARKER).exists():
                return parent
    return None


def repo_root():
    if "root" not in _cache:
        root = find_repo_root()
        if root is None:
            raise SystemExit("找不到仓库根（缺 skills/vector-io/scripts/mapgis_wl.py）；"
                             "请设置 MAPGIS_AUTO_HOME 指向仓库目录")
        _cache["root"] = root
    return _cache["root"]


def _ensure_paths():
    root = repo_root()
    p = str(root / "scripts")
    if p not in sys.path:
        sys.path.insert(0, p)


def load(name):
    """装载包内实现模块（slib / vector），带缓存。"""
    if name not in _cache:
        _ensure_paths()
        _cache[name] = importlib.import_module("mapgis_auto." + name)
    return _cache[name]


def slib():
    return load("slib")


def wl():
    return load("vector")


def script(name):
    """仓库里某个脚本的绝对路径（PowerShell 脚本用）。"""
    return repo_root() / "scripts" / name
