# -*- coding: utf-8 -*-
"""认证、令牌与权限判定。"""
import hashlib
import hmac
import os
import re
import secrets

import db

ORG_ROLES = ("owner", "admin", "developer", "readonly")
REPO_ROLES = ("admin", "developer", "readonly")


def hash_password(password, salt):
    """PBKDF2-HMAC-SHA256 口令哈希（12 万次迭代）。"""
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 120000)
    return dk.hex()


def new_salt():
    return secrets.token_hex(16)


def new_token():
    return "dh_" + secrets.token_hex(24)


def validate_username(u):
    if not u or not re.match(r"^[A-Za-z0-9_\u4e00-\u9fa5-]{2,24}$", u):
        return "用户名需为 2-24 位中英文、数字、下划线或连字符"
    return None


def validate_password(p):
    if not p or len(p) < 6:
        return "密码至少 6 位"
    if len(p) > 64:
        return "密码过长"
    return None


def create_user(conn, username, password, email="", display_name="", is_admin=False):
    username = (username or "").strip()
    salt = new_salt()
    now = db.now_iso()
    cur = conn.execute(
        "INSERT INTO users(username,email,display_name,password_hash,salt,is_admin,created_at) VALUES(?,?,?,?,?,?,?)",
        (username, (email or "").strip(), (display_name or username).strip(),
         hash_password(password, salt), salt, 1 if is_admin else 0, now),
    )
    return get_user(conn, cur.lastrowid)


def get_user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def get_user_by_name(conn, username):
    return conn.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()


def authenticate(conn, username, password):
    u = get_user_by_name(conn, (username or "").strip())
    if not u:
        return None
    if hmac.compare_digest(hash_password(password or "", u["salt"]), u["password_hash"]):
        return u
    return None


def issue_token(conn, user_id, name="Web 登录"):
    t = new_token()
    conn.execute(
        "INSERT INTO tokens(user_id,name,token,created_at) VALUES(?,?,?,?)", (user_id, name or "令牌", t, db.now_iso())
    )
    return t


def verify_token(conn, token):
    if not token:
        return None
    row = conn.execute(
        "SELECT u.* FROM tokens t JOIN users u ON u.id=t.user_id WHERE t.token=? AND t.revoked=0", (token,)
    ).fetchone()
    if row:
        conn.execute("UPDATE tokens SET last_used_at=? WHERE token=?", (db.now_iso(), token))
        conn.commit()
    return row


def public_user(u):
    if not u:
        return None
    return {
        "id": u["id"],
        "username": u["username"],
        "display_name": u["display_name"] or u["username"],
        "email": u["email"] or "",
        "is_admin": bool(u["is_admin"]),
        "created_at": u["created_at"],
        "last_login_at": u["last_login_at"],
    }


# ---------------- 权限 ----------------

def org_role(conn, org_id, user_id):
    row = conn.execute("SELECT role FROM org_members WHERE org_id=? AND user_id=?", (org_id, user_id)).fetchone()
    return row["role"] if row else None


def repo_access(conn, repo, user):
    """计算用户对仓库的访问能力：view / write / admin 与角色名。"""
    res = {"view": False, "write": False, "admin": False, "role": None}
    if repo is None:
        return res
    vis = repo["visibility"]
    if user is None:
        res["view"] = vis == "public"
        res["role"] = "anonymous" if res["view"] else None
        return res
    uid = user["id"]
    if user["is_admin"]:
        return {"view": True, "write": True, "admin": True, "role": "admin"}
    if repo["owner_type"] == "user" and repo["owner_id"] == uid:
        return {"view": True, "write": True, "admin": True, "role": "owner"}
    if vis in ("public", "internal"):
        res["view"] = True
        res["role"] = "read"
    if repo["owner_type"] == "org":
        r = org_role(conn, repo["owner_id"], uid)
        if r == "owner":
            return {"view": True, "write": True, "admin": True, "role": "owner"}
        if r == "admin":
            return {"view": True, "write": True, "admin": True, "role": "admin"}
        if r == "developer":
            res["view"] = True
            res["write"] = True
        elif r == "readonly":
            res["view"] = True
    m = conn.execute("SELECT role FROM repo_members WHERE repo_id=? AND user_id=?", (repo["id"], uid)).fetchone()
    if m:
        role = m["role"]
        res["view"] = True
        if role == "admin":
            return {"view": True, "write": True, "admin": True, "role": "admin"}
        if role == "developer":
            res["write"] = True
    if res["admin"]:
        res["role"] = "admin"
    elif res["write"]:
        res["role"] = "developer" if res["role"] not in ("owner",) else res["role"]
    elif res["view"] and res["role"] is None:
        res["role"] = "readonly"
    return res


def repo_effective_role(conn, repo, user):
    acc = repo_access(conn, repo, user)
    if acc["admin"]:
        if repo["owner_type"] == "user" and user and repo["owner_id"] == user["id"]:
            return "owner"
        return "admin"
    if acc["write"]:
        return "developer"
    if acc["view"]:
        if user and repo["visibility"] in ("public", "internal") and acc["role"] in (None, "read"):
            return "read"
        return acc["role"] or "readonly"
    return None


def repo_can_manage_members(conn, repo, user):
    return repo_access(conn, repo, user)["admin"]
