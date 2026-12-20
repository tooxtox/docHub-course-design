# -*- coding: utf-8 -*-
"""定期备份、数据恢复与过期回收站清理。"""
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone

import db

DEFAULT_BACKUP_INTERVAL_HOURS = 24


def create_backup(conn, note=""):
    """把元数据库快照与全部对象打包为 zip 备份，返回备份记录。"""
    db.ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = "backup-%s.zip" % stamp
    n = 1
    while os.path.exists(os.path.join(db.BACKUP_DIR, name)):
        n += 1
        name = "backup-%s-%d.zip" % (stamp, n)
    path = os.path.join(db.BACKUP_DIR, name)
    tmp_dir = tempfile.mkdtemp(prefix="dhbak_")
    tmp_db = os.path.join(tmp_dir, "meta.db")
    try:
        # 先登记备份记录，使快照本身包含这条记录（恢复后仍能在列表中看到该备份）
        created_at = db.now_iso()
        cur = conn.execute("INSERT INTO backups(name,size,note,created_at) VALUES(?,?,?,?)", (name, 0, note or "定期备份", created_at))
        conn.commit()
        # 使用 SQLite 在线备份 API 获得一致性的数据库快照
        dst = sqlite3.connect(tmp_db)
        conn.commit()
        conn.backup(dst)
        dst.close()
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, "meta.db")
            for root, _dirs, files in os.walk(db.OBJECTS_DIR):
                for fn in files:
                    fp = os.path.join(root, fn)
                    rel = os.path.relpath(fp, db.OBJECTS_DIR).replace("\\", "/")
                    zf.write(fp, "objects/" + rel)
        size = os.path.getsize(path)
        conn.execute("UPDATE backups SET size=? WHERE id=?", (size, cur.lastrowid))
        db.set_setting(conn, "last_backup_at", db.now_iso())
        conn.commit()
        return conn.execute("SELECT * FROM backups WHERE id=?", (cur.lastrowid,)).fetchone()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def restore_backup(conn, name):
    """从 zip 备份恢复数据库与对象（对象按哈希合并，不会丢失备份之后的新对象）。"""
    name = os.path.basename(name or "")
    path = os.path.join(db.BACKUP_DIR, name)
    if not name.endswith(".zip") or not os.path.exists(path):
        raise FileNotFoundError("备份文件不存在")
    tmp_dir = tempfile.mkdtemp(prefix="dhrestore_")
    try:
        with zipfile.ZipFile(path) as zf:
            zf.extractall(tmp_dir)
        src_db = os.path.join(tmp_dir, "meta.db")
        if not os.path.exists(src_db):
            raise ValueError("备份文件缺少 meta.db")
        # 把对象合并回对象库
        obj_root = os.path.join(tmp_dir, "objects")
        if os.path.isdir(obj_root):
            for root, _dirs, files in os.walk(obj_root):
                for fn in files:
                    src = os.path.join(root, fn)
                    rel = os.path.relpath(src, obj_root)
                    dst = os.path.join(db.OBJECTS_DIR, rel)
                    if not os.path.exists(dst):
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copy2(src, dst)
        # 用备份库覆盖当前元数据库
        src = sqlite3.connect(src_db)
        conn.commit()
        src.backup(conn)
        src.close()
        conn.commit()
        # 备份快照内该备份记录的大小为 0，恢复后按实际文件大小修正
        conn.execute("UPDATE backups SET size=? WHERE name=?", (os.path.getsize(path), name))
        conn.commit()
        return True
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def purge_repo_rows(conn, repo_id):
    """彻底删除一个仓库的所有元数据（对象仍保留在对象库，可由 GC 回收）。"""
    for table in ("branches", "commits", "tags", "comments", "repo_members", "share_links", "locks", "upload_sessions"):
        conn.execute("DELETE FROM %s WHERE repo_id=?" % table, (repo_id,))
    prs = conn.execute("SELECT id FROM pull_requests WHERE repo_id=?", (repo_id,)).fetchall()
    for pr in prs:
        conn.execute("DELETE FROM pr_events WHERE pr_id=?", (pr["id"],))
    conn.execute("DELETE FROM pull_requests WHERE repo_id=?", (repo_id,))
    conn.execute("DELETE FROM repos WHERE id=?", (repo_id,))


def purge_expired(conn):
    """清理超过保留期的回收站仓库。"""
    now = db.now_iso()
    rows = conn.execute("SELECT id FROM repos WHERE deleted_at IS NOT NULL AND purge_at IS NOT NULL AND purge_at < ?", (now,)).fetchall()
    for r in rows:
        purge_repo_rows(conn, r["id"])
    if rows:
        conn.commit()
    return len(rows)


class BackupScheduler(threading.Thread):
    """后台守护线程：按设定周期自动备份，并清理过期的回收站仓库。"""

    def __init__(self):
        super().__init__(daemon=True, name="dochub-backup")

    def run(self):
        time.sleep(5)
        while True:
            try:
                conn = db.connect()
                try:
                    purge_expired(conn)
                    hours = float(db.get_setting(conn, "backup_interval_hours", DEFAULT_BACKUP_INTERVAL_HOURS))
                    if hours <= 0:
                        hours = DEFAULT_BACKUP_INTERVAL_HOURS
                    last = db.get_setting(conn, "last_backup_at")
                    due = True
                    if last:
                        try:
                            lt = datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                            due = datetime.now(timezone.utc) - lt >= timedelta(hours=hours)
                        except ValueError:
                            due = True
                    has_data = conn.execute("SELECT COUNT(*) c FROM repos").fetchone()["c"] > 0
                    if due and has_data:
                        create_backup(conn, "自动定期备份")
                finally:
                    conn.close()
            except Exception as e:  # 后台任务不能因单次失败退出
                print("[backup] 定时任务异常：", e)
            time.sleep(60)
