"""GUI 会话锁：同一时刻只允许一个 MAPGIS 实例被驱动。

MAPGIS 6.7 的单实例限制 + 我们靠窗口标题找句柄，两个进程同时点菜单会互相抢焦点。
这里用 §work/gui.lock§（原子创建）串行化；进程崩溃留下的陈旧锁按 pid 存活 + 年龄判定。
"""
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from . import core

STALE_SECONDS = 2 * 3600


class Busy(RuntimeError):
    """已有其它会话持锁。"""

    def __init__(self, info):
        self.info = info
        super().__init__("MAPGIS 会话忙：pid=%s (%s)" % (info.get("pid"), info.get("what")))


def lock_file():
    return core.repo_root() / "work" / "gui.lock"


def _pid_alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        try:
            import ctypes

            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return True
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def read():
    p = lock_file()
    if not p.exists():
        return None
    try:
        info = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"pid": None, "what": "unreadable", "ts": 0}
    return info


def is_stale(info):
    if not info:
        return True
    if not _pid_alive(info.get("pid")):
        return True
    return (time.time() - float(info.get("ts") or 0)) > STALE_SECONDS


def acquire(what="gui", force=False):
    p = lock_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            info = read()
            if force or is_stale(info):
                try:
                    p.unlink()
                except FileNotFoundError:
                    pass
                continue
            raise Busy(info or {})
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "what": what, "ts": time.time()}, fh)
        return p
    raise Busy(read() or {})


def release():
    try:
        lock_file().unlink()
    except FileNotFoundError:
        pass
    return {"released": True}


@contextmanager
def guard(what="gui", force=False):
    """with session.guard("export"): ... —— 忙则抛 Busy，异常时也释放。"""
    acquire(what, force=force)
    try:
        yield
    finally:
        release()


def status():
    info = read()
    if not info:
        return {"locked": False}
    return {"locked": True, "stale": is_stale(info), **info}
