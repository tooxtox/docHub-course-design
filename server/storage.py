# -*- coding: utf-8 -*-
"""内容寻址对象存储、清单（manifest）、提交标识与审计/通知工具。"""
import hashlib
import json
import os
import re
import shutil

import db

HASH_RE = re.compile(r"^[0-9a-f]{64}$")


def obj_path(h):
    """对象在磁盘上的路径：objects/<前2位>/<完整哈希>。"""
    return os.path.join(db.OBJECTS_DIR, h[:2], h)


def has_object(conn, h):
    return conn.execute("SELECT 1 FROM objects WHERE hash=?", (h,)).fetchone() is not None


def get_object_size(conn, h):
    row = conn.execute("SELECT size FROM objects WHERE hash=?", (h,)).fetchone()
    return row["size"] if row else None


def read_object(conn, h):
    """读取对象字节；元数据库不存在记录时返回 None。"""
    if not HASH_RE.match(h or "") or not has_object(conn, h):
        return None
    p = obj_path(h)
    if not os.path.exists(p):
        return None
    with open(p, "rb") as f:
        return f.read()


def save_object(conn, data, commit=True):
    """按内容哈希写入对象；相同内容自动去重。返回 (hash, size)。"""
    h = hashlib.sha256(data).hexdigest()
    size = len(data)
    p = obj_path(h)
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp-" + str(os.getpid())
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
    cur = conn.execute(
        "INSERT OR IGNORE INTO objects(hash,size,created_at) VALUES(?,?,?)", (h, size, db.now_iso())
    )
    if cur.rowcount and commit:
        conn.commit()
    return h, size


def register_object_file(conn, h, size, tmp_path):
    """断点续传完成后，把临时文件登记为正式对象。"""
    p = obj_path(h)
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        os.replace(tmp_path, p)
    elif os.path.exists(tmp_path):
        try:
            os.remove(tmp_path)
        except OSError:
            pass
    conn.execute(
        "INSERT OR IGNORE INTO objects(hash,size,created_at) VALUES(?,?,?)", (h, size, db.now_iso())
    )


def canonical_manifest(files):
    """规范化的清单 JSON。files: {path: {'hash':..,'size':..}}"""
    clean = {p: {"hash": v["hash"], "size": int(v["size"])} for p, v in sorted(files.items())}
    return json.dumps({"files": clean, "version": 1}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def save_manifest(conn, files, commit=True):
    data = canonical_manifest(files).encode("utf-8")
    h, _ = save_object(conn, data, commit=commit)
    return h


def load_manifest(conn, manifest_hash):
    raw = read_object(conn, manifest_hash)
    if raw is None:
        return None
    return json.loads(raw.decode("utf-8"))["files"]


def compute_commit_sha(parent, parent2, manifest_hash, author, created_at, message):
    """提交标识：对提交元数据做 SHA-1，服务端与桌面客户端使用同一算法。"""
    payload = "\n".join([parent or "", parent2 or "", manifest_hash, author, created_at, message or ""])
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


# ---------------- 审计日志 / 通知 / 权限相关工具 ----------------

def audit(conn, user, action, repo_id=None, detail="", ip=""):
    """记录关键操作日志。user 可以是 dict/Row 或 None。"""
    uid = user["id"] if user else None
    uname = user["username"] if user else "anonymous"
    if isinstance(detail, (dict, list)):
        detail = json.dumps(detail, ensure_ascii=False)
    conn.execute(
        "INSERT INTO audit_logs(user_id,username,action,repo_id,detail,ip,created_at) VALUES(?,?,?,?,?,?,?)",
        (uid, uname, action, repo_id, detail or "", ip or "", db.now_iso()),
    )


def notify(conn, user_ids, ntype, title, body="", link=""):
    """向一组用户发送站内通知（去重、跳过 None）。不自行 commit，由调用方统一提交。"""
    seen = set()
    for uid in user_ids:
        if not uid or uid in seen:
            continue
        seen.add(uid)
        conn.execute(
            "INSERT INTO notifications(user_id,type,title,body,link,created_at) VALUES(?,?,?,?,?,?)",
            (uid, ntype, title, body or "", link or "", db.now_iso()),
        )


# ---------------- 标识与格式 ----------------

def parse_repo_name(name):
    """校验仓库/目录名，返回错误消息或 None。"""
    if not name or not name.strip():
        return "名称不能为空"
    name = name.strip()
    if len(name) > 80:
        return "名称不能超过 80 个字符"
    if not re.match(r"^[A-Za-z0-9\u4e00-\u9fa5][A-Za-z0-9\u4e00-\u9fa5._-]*$", name):
        return "名称只能包含中英文、数字、点、下划线和连字符，且以中英文或数字开头"
    if name in (".", "..") or name.endswith(".git"):
        return "保留名称不可用"
    return None


def normalize_path(path):
    """规范化仓库内文件路径，非法时抛出 ValueError。"""
    if path is None:
        return ""
    p = str(path).replace("\\", "/").strip()
    parts = []
    for seg in p.split("/"):
        if seg in ("", "."):
            continue
        if seg == ".." or "\x00" in seg or ":" in seg or seg.startswith(".docgit"):
            raise ValueError("非法路径")
        if seg in (".local-conflict",):
            raise ValueError("非法路径")
        parts.append(seg)
    out = "/".join(parts)
    if len(out) > 400:
        raise ValueError("路径过长")
    if any(len(seg) > 120 for seg in parts):
        raise ValueError("文件名过长")
    return out


def clean_text(s, limit=200):
    return (s or "").replace("\x00", "").strip()[:limit]


def dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total
