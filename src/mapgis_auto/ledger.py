r"""写操作的请求账本（append-only JSONL）。

设计参考 Nolanlaw/mapgis-local-agent 的 prepare/apply：
- 先记 planned（含输入哈希、目标输出、参数），再执行，成功后记 applied（含输出哈希）；
- 中断后先 reconcile，不盲目重做；
- 记录只追加，读取时按 id 取最后一条状态。

账本默认在 <仓库>/work/ledger.jsonl（work/ 不进版本库），可用 MAPGIS_LEDGER 覆盖。
"""
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

from . import core


def ledger_path():
    env = os.environ.get("MAPGIS_LEDGER")
    if env:
        return Path(env)
    return core.repo_root() / "work" / "ledger.jsonl"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def describe_file(path):
    """文件指纹；不存在就返回 exists=False（仍写进账本，便于对账）。"""
    p = Path(path)
    if not p.exists():
        return {"path": str(p), "exists": False}
    return {"path": str(p), "exists": True, "bytes": p.stat().st_size, "sha256": sha256_file(p)}


def new_id():
    return time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]


def append(record):
    p = ledger_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def record(op, status, args, inputs, outputs, request_id=None, note=""):
    rec = {
        "id": request_id or new_id(),
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "op": op,
        "status": status,
        "args": args,
        "inputs": inputs,
        "outputs": outputs,
        "note": note,
    }
    return append(rec)


def load():
    p = ledger_path()
    if not p.exists():
        return []
    out = []
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def latest():
    """按 id 取最后一次状态（保持首次出现顺序）。"""
    order = []
    last = {}
    for rec in load():
        rid = rec.get("id")
        if rid not in last:
            order.append(rid)
        last[rid] = rec
    return [last[rid] for rid in order]


def verify(only_applied=True):
    """对账：applied 记录的输出还在、哈希一致；planned 记录的输出若已存在，提示可收尾。"""
    ok, bad, pending = [], [], []
    for rec in latest():
        status = rec.get("status")
        if status == "applied":
            for out in rec.get("outputs", []):
                path = Path(out["path"])
                if not path.exists():
                    bad.append({"id": rec["id"], "op": rec["op"], "output": str(path),
                                "reason": "missing"})
                    continue
                digest = sha256_file(path)
                if out.get("sha256") and digest != out["sha256"]:
                    bad.append({"id": rec["id"], "op": rec["op"], "output": str(path),
                                "reason": "sha256_mismatch"})
                else:
                    ok.append({"id": rec["id"], "op": rec["op"], "output": str(path)})
        elif status == "planned":
            done = [o for o in rec.get("outputs", []) if Path(o["path"]).exists()]
            pending.append({"id": rec["id"], "op": rec["op"],
                            "outputs_done": len(done), "outputs_total": len(rec.get("outputs", []))})
    return {"ok": not bad, "verified": len(ok), "failed": bad, "pending": pending}
