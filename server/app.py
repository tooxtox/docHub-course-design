# -*- coding: utf-8 -*-
"""DocHub 后端服务：REST API + Web 静态资源 + 同步协议 + 管理后台。"""
import base64
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import quote

from flask import Flask, Response, g, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

import auth
import backup
import db
import diffing
import parsers
import repo_logic
import storage

APP_VERSION = "1.0.0"
CLIENT_VERSION = "1.0.0"
STARTED_AT = time.time()
WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
DESKTOP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "desktop")

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024  # 单次请求最大 300MB
app.json.ensure_ascii = False


class ApiError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra


@app.errorhandler(ApiError)
def handle_api_error(e):
    payload = {"error": e.message}
    payload.update(e.extra)
    return jsonify(payload), e.status


@app.errorhandler(HTTPException)
def handle_http_error(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": e.description or e.name}), e.code
    return e


@app.errorhandler(Exception)
def handle_unexpected(e):
    app.logger.exception("unhandled error")
    if request.path.startswith("/api/"):
        return jsonify({"error": "服务器内部错误：%s" % str(e)[:200]}), 500
    return "Internal Server Error", 500


# ------------------------------------------------------------------ 基础工具

def body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def ok(**kw):
    return jsonify(kw)


def require(cond, msg, status=400, **extra):
    if not cond:
        raise ApiError(status, msg, **extra)


def client_ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "")[:64]


def log_action(action, repo_id=None, detail=""):
    storage.audit(g.db, g.get("user"), action, repo_id=repo_id, detail=detail, ip=client_ip())
    g.db.commit()


def extract_token():
    h = request.headers.get("Authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return request.args.get("token") or request.headers.get("X-Auth-Token") or ""


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = extract_token()
        user = auth.verify_token(g.db, token) if token else None
        if not user:
            raise ApiError(401, "请先登录")
        g.user = user
        g.token = token
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = extract_token()
        user = auth.verify_token(g.db, token) if token else None
        if not user:
            raise ApiError(401, "请先登录")
        if not user["is_admin"]:
            raise ApiError(403, "需要系统管理员权限")
        g.user = user
        g.token = token
        return fn(*args, **kwargs)
    return wrapper


def public_user(u):
    return auth.public_user(u)


def owner_name(conn, repo):
    if repo["owner_type"] == "user":
        u = auth.get_user(conn, repo["owner_id"])
        return u["username"] if u else "unknown"
    o = conn.execute("SELECT slug FROM orgs WHERE id=?", (repo["owner_id"],)).fetchone()
    return o["slug"] if o else "unknown"


def get_repo_row(rid, include_deleted=False):
    repo = g.db.execute("SELECT * FROM repos WHERE id=?", (rid,)).fetchone()
    require(repo is not None, "仓库不存在", 404)
    if repo["deleted_at"] and not include_deleted:
        raise ApiError(404, "仓库已在回收站中")
    return repo


def load_repo(rid, need="view", include_deleted=False):
    """加载仓库并校验当前用户权限。need: view / write / admin"""
    repo = g.db.execute("SELECT * FROM repos WHERE id=?", (rid,)).fetchone()
    require(repo is not None, "仓库不存在", 404)
    if repo["deleted_at"] and not include_deleted:
        raise ApiError(404, "仓库已在回收站中")
    acc = auth.repo_access(g.db, repo, g.get("user"))
    if need == "admin":
        require(acc["admin"], "需要仓库管理员权限", 403)
    elif need == "write":
        if repo["deleted_at"]:
            raise ApiError(400, "回收站中的仓库不可修改，请先恢复")
        require(acc["write"], "需要开发者及以上权限", 403)
    else:
        if repo["deleted_at"]:
            require(acc["admin"], "无权访问回收站中的仓库", 403)
        else:
            require(acc["view"], "无权访问该仓库", 403)
    return repo, acc


def repo_summary(conn, repo, acc=None, user=None):
    """仓库列表/详情使用的摘要信息。"""
    branch = repo_logic.get_branch(conn, repo["id"], repo["default_branch"])
    head = branch["head_sha"] if branch else None
    latest = repo_logic.get_commit(conn, repo["id"], head) if head else None
    files = storage.load_manifest(conn, latest["manifest_hash"]) if latest else {}
    files = files or {}
    commit_count = conn.execute("SELECT COUNT(*) c FROM commits WHERE repo_id=?", (repo["id"],)).fetchone()["c"]
    formats = {}
    total_size = 0
    for p, v in files.items():
        fmt = parsers.detect_format(p)
        formats[fmt] = formats.get(fmt, 0) + 1
        total_size += v.get("size", 0)
    d = {
        "id": repo["id"],
        "name": repo["name"],
        "description": repo["description"] or "",
        "owner_type": repo["owner_type"],
        "owner_id": repo["owner_id"],
        "owner_name": owner_name(conn, repo),
        "visibility": repo["visibility"],
        "default_branch": repo["default_branch"],
        "archived": bool(repo["archived"]),
        "deleted_at": repo["deleted_at"],
        "purge_at": repo["purge_at"],
        "created_at": repo["created_at"],
        "updated_at": repo["updated_at"],
        "commit_count": commit_count,
        "file_count": len(files),
        "size": total_size,
        "formats": formats,
        "latest_commit": repo_logic.serialize_commit(latest) if latest else None,
    }
    if acc is not None:
        d["access"] = acc
    return d


def normalize_branch_name(name):
    name = (name or "").strip()
    if not re.match(r"^[A-Za-z0-9\u4e00-\u9fa5][A-Za-z0-9\u4e00-\u9fa5._/-]{0,60}$", name or ""):
        raise ApiError(400, "分支名只能包含中英文、数字、点、下划线、斜杠和连字符")
    if ".." in name or name.endswith("/") or name.startswith("/") or name.endswith(".lock"):
        raise ApiError(400, "分支名不合法")
    return name


def safe_unlink(path):
    try:
        os.remove(path)
    except OSError:
        pass


@app.before_request
def before_request():
    g.db = db.connect()
    g.user = None


@app.teardown_request
def teardown_request(exc):
    conn = g.pop("db", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


@app.after_request
def add_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# ------------------------------------------------------------------ 静态页面

@app.route("/")
def index_page():
    return send_from_directory(WEB_DIR, "index.html")


@app.route("/share/<token>")
def share_page(token):
    return send_from_directory(WEB_DIR, "index.html")


@app.route("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(WEB_DIR, filename)


@app.route("/api/health")
def health():
    return ok(status="ok", version=APP_VERSION, time=db.now_iso(), uptime=int(time.time() - STARTED_AT))


@app.route("/api/meta/formats")
def meta_formats():
    return ok(
        formats=[{"format": k, "label": parsers.FORMAT_LABEL[k], "diff_kind": parsers.diff_kind(k),
                  "previewable": k in ("txt", "markdown", "csv", "docx", "xlsx", "pptx", "pdf", "image")}
                 for k in parsers.FORMAT_LABEL],
        max_upload_mb=300, client_version=CLIENT_VERSION,
    )


# ------------------------------------------------------------------ 认证与个人

@app.route("/api/auth/register", methods=["POST"])
def register():
    d = body()
    username = (d.get("username") or "").strip()
    password = d.get("password") or ""
    err = auth.validate_username(username) or auth.validate_password(password)
    require(err is None, err or "参数错误")
    require(auth.get_user_by_name(g.db, username) is None, "用户名已被占用")
    is_first = g.db.execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == 0
    user = auth.create_user(g.db, username, password, d.get("email", ""), d.get("display_name", "") or username, is_admin=is_first)
    token = auth.issue_token(g.db, user["id"], "Web 登录")
    storage.audit(g.db, user, "auth.register", detail="注册账号" + ("（首个用户自动成为系统管理员）" if is_first else ""), ip=client_ip())
    g.db.commit()
    return ok(token=token, user=public_user(user))


@app.route("/api/auth/login", methods=["POST"])
def login():
    d = body()
    user = auth.authenticate(g.db, d.get("username", ""), d.get("password", ""))
    require(user is not None, "用户名或密码错误", 401)
    g.db.execute("UPDATE users SET last_login_at=? WHERE id=?", (db.now_iso(), user["id"]))
    token = auth.issue_token(g.db, user["id"], "Web 登录")
    storage.audit(g.db, user, "auth.login", detail="登录系统", ip=client_ip())
    g.db.commit()
    user = auth.get_user(g.db, user["id"])
    return ok(token=token, user=public_user(user))


@app.route("/api/auth/logout", methods=["POST"])
@login_required
def logout():
    g.db.execute("UPDATE tokens SET revoked=1 WHERE token=?", (g.token,))
    log_action("auth.logout", detail="退出登录")
    return ok()


@app.route("/api/me")
@login_required
def me():
    u = g.user
    unread = g.db.execute("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND is_read=0", (u["id"],)).fetchone()["c"]
    mine = g.db.execute("SELECT COUNT(*) c FROM repos WHERE owner_type='user' AND owner_id=? AND deleted_at IS NULL", (u["id"],)).fetchone()["c"]
    orgs = g.db.execute("SELECT COUNT(*) c FROM org_members WHERE user_id=?", (u["id"],)).fetchone()["c"]
    return ok(user=public_user(u), unread=unread, repo_count=mine, org_count=orgs)


@app.route("/api/me", methods=["PUT"])
@login_required
def update_me():
    d = body()
    u = g.user
    display_name = (d.get("display_name") or u["display_name"] or u["username"]).strip()[:40]
    email = (d.get("email") if "email" in d else u["email"] or "").strip()[:80]
    g.db.execute("UPDATE users SET display_name=?, email=? WHERE id=?", (display_name, email, u["id"]))
    if d.get("new_password"):
        require(auth.authenticate(g.db, u["username"], d.get("old_password", "")) is not None, "原密码不正确")
        err = auth.validate_password(d["new_password"])
        require(err is None, err or "密码不合法")
        salt = auth.new_salt()
        g.db.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?",
                     (auth.hash_password(d["new_password"], salt), salt, u["id"]))
    log_action("user.update", detail="更新个人信息" + ("（含修改密码）" if d.get("new_password") else ""))
    return ok(user=public_user(auth.get_user(g.db, u["id"])))


@app.route("/api/me/tokens")
@login_required
def list_tokens():
    rows = g.db.execute("SELECT id,name,token,created_at,last_used_at,revoked FROM tokens WHERE user_id=? ORDER BY id DESC", (g.user["id"],)).fetchall()
    out = []
    for r in rows:
        t = r["token"]
        out.append({"id": r["id"], "name": r["name"], "masked": t[:8] + "…" + t[-4:], "created_at": r["created_at"],
                    "last_used_at": r["last_used_at"], "revoked": bool(r["revoked"]), "current": t == g.token})
    return ok(tokens=out)


@app.route("/api/me/tokens", methods=["POST"])
@login_required
def create_token():
    name = storage.clean_text(body().get("name") or "桌面客户端", 40)
    t = auth.issue_token(g.db, g.user["id"], name)
    log_action("token.create", detail="创建访问令牌：" + name)
    return ok(token=t, name=name)


@app.route("/api/me/tokens/<int:tid>", methods=["DELETE"])
@login_required
def revoke_token(tid):
    row = g.db.execute("SELECT * FROM tokens WHERE id=? AND user_id=?", (tid, g.user["id"])).fetchone()
    require(row is not None, "令牌不存在", 404)
    g.db.execute("UPDATE tokens SET revoked=1 WHERE id=?", (tid,))
    log_action("token.revoke", detail="吊销访问令牌：" + (row["name"] or ""))
    return ok()


@app.route("/api/users")
@login_required
def search_users():
    q = (request.args.get("q") or "").strip()
    if q:
        rows = g.db.execute("SELECT * FROM users WHERE username LIKE ? OR display_name LIKE ? ORDER BY id LIMIT 20",
                            ("%" + q + "%", "%" + q + "%")).fetchall()
    else:
        rows = g.db.execute("SELECT * FROM users ORDER BY id LIMIT 20").fetchall()
    return ok(users=[{"id": u["id"], "username": u["username"], "display_name": u["display_name"] or u["username"]} for u in rows])


# ------------------------------------------------------------------ 组织 / 团队

def org_member_role(org_id, uid):
    return auth.org_role(g.db, org_id, uid)


def require_org(oid, role="view"):
    org = g.db.execute("SELECT * FROM orgs WHERE id=?", (oid,)).fetchone()
    require(org is not None, "组织不存在", 404)
    role_now = org_member_role(oid, g.user["id"])
    if g.user["is_admin"]:
        return org, "owner"
    require(role_now is not None, "你不是该组织成员", 403)
    if role == "manage":
        require(role_now in ("owner", "admin"), "需要组织所有者或管理员权限", 403)
    elif role == "owner":
        require(role_now == "owner", "需要组织所有者权限", 403)
    return org, role_now


@app.route("/api/orgs")
@login_required
def list_orgs():
    rows = g.db.execute(
        "SELECT o.*, m.role AS my_role, (SELECT COUNT(*) FROM org_members x WHERE x.org_id=o.id) AS member_count, "
        "(SELECT COUNT(*) FROM repos r WHERE r.owner_type='org' AND r.owner_id=o.id AND r.deleted_at IS NULL) AS repo_count "
        "FROM orgs o JOIN org_members m ON m.org_id=o.id WHERE m.user_id=? ORDER BY o.id", (g.user["id"],)).fetchall()
    return ok(orgs=[dict(r) for r in rows])


@app.route("/api/orgs", methods=["POST"])
@login_required
def create_org():
    d = body()
    name = storage.clean_text(d.get("name"), 60)
    require(bool(name), "组织名称不能为空")
    slug = (d.get("slug") or "").strip().lower()
    if not slug:
        base = re.sub(r"[^a-z0-9-]+", "", name.lower())
        slug = base or "org-%s" % secrets.token_hex(3)
    require(re.match(r"^[a-z0-9][a-z0-9-]{1,39}$", slug) is not None, "组织标识需为 2-40 位小写字母、数字或连字符")
    require(g.db.execute("SELECT 1 FROM orgs WHERE slug=?", (slug,)).fetchone() is None, "组织标识已存在")
    now = db.now_iso()
    cur = g.db.execute("INSERT INTO orgs(name,slug,description,owner_id,created_at) VALUES(?,?,?,?,?)",
                       (name, slug, storage.clean_text(d.get("description"), 300), g.user["id"], now))
    g.db.execute("INSERT INTO org_members(org_id,user_id,role,created_at) VALUES(?,?,?,?)", (cur.lastrowid, g.user["id"], "owner", now))
    g.db.commit()
    storage.audit(g.db, g.user, "org.create", detail="创建组织：%s (%s)" % (name, slug), ip=client_ip())
    g.db.commit()
    return ok(org_id=cur.lastrowid, slug=slug)


@app.route("/api/orgs/<int:oid>")
@login_required
def org_detail(oid):
    org, my_role = require_org(oid)
    members = g.db.execute(
        "SELECT m.role, m.created_at, u.id AS user_id, u.username, u.display_name FROM org_members m JOIN users u ON u.id=m.user_id WHERE m.org_id=? ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 WHEN 'developer' THEN 2 ELSE 3 END, u.id",
        (oid,)).fetchall()
    repos = g.db.execute("SELECT * FROM repos WHERE owner_type='org' AND owner_id=? AND deleted_at IS NULL ORDER BY updated_at DESC", (oid,)).fetchall()
    repo_list = []
    for r in repos:
        acc = auth.repo_access(g.db, r, g.user)
        if acc["view"]:
            repo_list.append(repo_summary(g.db, r, acc))
    return ok(org=dict(org, my_role=my_role), members=[dict(m) for m in members], repos=repo_list)


@app.route("/api/orgs/<int:oid>", methods=["PATCH"])
@login_required
def update_org(oid):
    org, _role = require_org(oid, "manage")
    d = body()
    name = storage.clean_text(d.get("name", org["name"]), 60) or org["name"]
    desc = storage.clean_text(d.get("description", org["description"]), 300)
    g.db.execute("UPDATE orgs SET name=?, description=? WHERE id=?", (name, desc, oid))
    log_action("org.update", detail="修改组织信息：%s" % name)
    return ok()


@app.route("/api/orgs/<int:oid>", methods=["DELETE"])
@login_required
def delete_org(oid):
    require_org(oid, "owner")
    cnt = g.db.execute("SELECT COUNT(*) c FROM repos WHERE owner_type='org' AND owner_id=? AND deleted_at IS NULL", (oid,)).fetchone()["c"]
    require(cnt == 0, "组织下仍有 %d 个仓库，请先删除或转移仓库" % cnt)
    g.db.execute("DELETE FROM org_members WHERE org_id=?", (oid,))
    g.db.execute("DELETE FROM orgs WHERE id=?", (oid,))
    log_action("org.delete", detail="删除组织 #%d" % oid)
    return ok()


@app.route("/api/orgs/<int:oid>/members", methods=["POST"])
@login_required
def add_org_member(oid):
    _org, _role = require_org(oid, "manage")
    d = body()
    role = d.get("role") or "readonly"
    require(role in ("admin", "developer", "readonly"), "角色不合法（owner 只能通过转让产生）")
    u = auth.get_user_by_name(g.db, (d.get("username") or "").strip())
    require(u is not None, "用户不存在：" + str(d.get("username")), 404)
    require(auth.org_role(g.db, oid, u["id"]) is None, "该用户已是组织成员")
    g.db.execute("INSERT INTO org_members(org_id,user_id,role,created_at) VALUES(?,?,?,?)", (oid, u["id"], role, db.now_iso()))
    g.db.commit()
    if u["id"] != g.user["id"]:
        storage.notify(g.db, [u["id"]], "permission", "你已被加入组织", "角色：%s" % role, "/#/orgs/%d" % oid)
        g.db.commit()
    log_action("org.member.add", detail="添加成员 %s 为 %s" % (u["username"], role))
    return ok()


@app.route("/api/orgs/<int:oid>/members/<int:uid>", methods=["PUT"])
@login_required
def update_org_member(oid, uid):
    _org, my_role = require_org(oid, "manage")
    role = body().get("role") or ""
    require(role in ("admin", "developer", "readonly"), "角色不合法")
    cur = org_member_role(oid, uid)
    require(cur is not None, "成员不存在", 404)
    require(cur != "owner", "不能修改组织所有者的角色")
    g.db.execute("UPDATE org_members SET role=? WHERE org_id=? AND user_id=?", (role, oid, uid))
    g.db.commit()
    storage.notify(g.db, [uid], "permission", "组织角色已变更", "新角色：%s" % role, "/#/orgs/%d" % oid)
    g.db.commit()
    log_action("org.member.update", detail="调整成员 #%d 角色为 %s" % (uid, role))
    return ok()


@app.route("/api/orgs/<int:oid>/members/<int:uid>", methods=["DELETE"])
@login_required
def remove_org_member(oid, uid):
    _org, my_role = require_org(oid, "manage")
    cur = org_member_role(oid, uid)
    require(cur is not None, "成员不存在", 404)
    require(cur != "owner", "不能移除组织所有者")
    if my_role == "admin":
        require(cur in ("developer", "readonly"), "管理员只能移除开发者或只读成员")
    g.db.execute("DELETE FROM org_members WHERE org_id=? AND user_id=?", (oid, uid))
    g.db.commit()
    storage.notify(g.db, [uid], "permission", "你已被移出组织", "", "/#/orgs")
    g.db.commit()
    log_action("org.member.remove", detail="移除成员 #%d" % uid)
    return ok()


# ------------------------------------------------------------------ 仓库

def insert_repo_with_readme(name, description, visibility, owner_type, owner_id, user, init_readme=False):
    now = db.now_iso()
    cur = g.db.execute(
        "INSERT INTO repos(name,description,owner_type,owner_id,visibility,default_branch,created_by,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (name, description, owner_type, owner_id, visibility, "main", user["id"], now, now))
    rid = cur.lastrowid
    g.db.execute("INSERT INTO branches(repo_id,name,head_sha,updated_at) VALUES(?,?,?,?)", (rid, "main", None, now))
    if init_readme:
        content = ("# %s\n\n%s\n\n> 本仓库由 DocHub 创建于 %s。\n" % (name, description or "文档仓库", now[:10])).encode("utf-8")
        h, size = storage.save_object(g.db, content, commit=False)
        files = {"README.md": {"hash": h, "size": size}}
        c = repo_logic.make_commit(g.db, rid, files, "初始化仓库", user["id"], user["username"])
        repo_logic.set_branch_head(g.db, rid, "main", c["sha"])
    return rid


@app.route("/api/repos")
@login_required
def list_repos():
    scope = request.args.get("scope", "all")
    q = (request.args.get("q") or "").strip()
    include_archived = request.args.get("archived") == "1"
    org_id = request.args.get("org_id", type=int)
    sql = "SELECT * FROM repos WHERE deleted_at IS NULL"
    args = []
    if not include_archived:
        sql += " AND archived=0"
    if org_id:
        sql += " AND owner_type='org' AND owner_id=?"
        args.append(org_id)
    if q:
        sql += " AND (name LIKE ? OR description LIKE ?)"
        args += ["%" + q + "%", "%" + q + "%"]
    sql += " ORDER BY updated_at DESC, id DESC"
    rows = g.db.execute(sql, args).fetchall()
    out = []
    for r in rows:
        acc = auth.repo_access(g.db, r, g.user)
        if not acc["view"]:
            continue
        if scope == "mine":
            is_owner = (r["owner_type"] == "user" and r["owner_id"] == g.user["id"])
            has_org = r["owner_type"] == "org" and auth.org_role(g.db, r["owner_id"], g.user["id"]) is not None
            is_member = g.db.execute("SELECT 1 FROM repo_members WHERE repo_id=? AND user_id=?", (r["id"], g.user["id"])).fetchone() is not None
            if not (is_owner or has_org or is_member):
                continue
        elif scope == "public":
            if r["visibility"] != "public":
                continue
        out.append(repo_summary(g.db, r, acc))
    return ok(repos=out)


@app.route("/api/repos", methods=["POST"])
@login_required
def create_repo():
    d = body()
    name = (d.get("name") or "").strip()
    err = storage.parse_repo_name(name)
    require(err is None, err or "仓库名不合法")
    visibility = d.get("visibility") or "private"
    require(visibility in ("public", "internal", "private"), "可见性不合法")
    owner_type = d.get("owner_type") or "user"
    require(owner_type in ("user", "org"), "所有者类型不合法")
    if owner_type == "user":
        owner_id = g.user["id"]
    else:
        owner_id = d.get("owner_id")
        org = g.db.execute("SELECT * FROM orgs WHERE id=?", (owner_id,)).fetchone()
        require(org is not None, "组织不存在", 404)
        role = auth.org_role(g.db, owner_id, g.user["id"])
        require(role in ("owner", "admin", "developer") or g.user["is_admin"], "需要组织所有者、管理员或开发者权限", 403)
    dup = g.db.execute("SELECT 1 FROM repos WHERE owner_type=? AND owner_id=? AND name=? COLLATE NOCASE AND deleted_at IS NULL",
                       (owner_type, owner_id, name)).fetchone()
    require(dup is None, "同名仓库已存在")
    rid = insert_repo_with_readme(name, storage.clean_text(d.get("description"), 300), visibility, owner_type, owner_id,
                                  g.user, init_readme=bool(d.get("init_readme", True)))
    g.db.commit()
    log_action("repo.create", rid, "创建仓库 %s（可见性：%s）" % (name, visibility))
    repo = g.db.execute("SELECT * FROM repos WHERE id=?", (rid,)).fetchone()
    return ok(repo=repo_summary(g.db, repo, auth.repo_access(g.db, repo, g.user)))


@app.route("/api/repos/trash")
@login_required
def repo_trash():
    rows = g.db.execute("SELECT * FROM repos WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC").fetchall()
    out = []
    for r in rows:
        acc = auth.repo_access(g.db, r, g.user)
        if acc["admin"]:
            out.append(repo_summary(g.db, r, acc))
    return ok(repos=out)


@app.route("/api/repos/<int:rid>")
@login_required
def repo_detail(rid):
    repo, acc = load_repo(rid, "view")
    d = repo_summary(g.db, repo, acc)
    branches = g.db.execute("SELECT * FROM branches WHERE repo_id=? ORDER BY CASE WHEN name=? THEN 0 ELSE 1 END, name",
                            (rid, repo["default_branch"])).fetchall()
    bl = []
    for b in branches:
        c = repo_logic.get_commit(g.db, rid, b["head_sha"]) if b["head_sha"] else None
        bl.append({"name": b["name"], "head_sha": b["head_sha"], "updated_at": b["updated_at"],
                   "is_default": b["name"] == repo["default_branch"],
                   "commit": {"sha": c["sha"], "short": c["sha"][:8], "message": c["message"], "author_name": c["author_name"],
                              "created_at": c["created_at"]} if c else None})
    d["branches"] = bl
    members = g.db.execute(
        "SELECT m.role, m.added_at, u.id AS user_id, u.username, u.display_name FROM repo_members m JOIN users u ON u.id=m.user_id WHERE m.repo_id=? ORDER BY u.id",
        (rid,)).fetchall()
    d["members"] = [dict(m) for m in members]
    d["tag_count"] = g.db.execute("SELECT COUNT(*) c FROM tags WHERE repo_id=?", (rid,)).fetchone()["c"]
    d["tags"] = [dict(t) for t in g.db.execute("SELECT t.*, u.username AS created_by_name FROM tags t LEFT JOIN users u ON u.id=t.created_by WHERE t.repo_id=? ORDER BY t.id DESC", (rid,)).fetchall()]
    ra = g.db.execute("SELECT COUNT(*) c FROM repos WHERE deleted_at IS NULL").fetchone()["c"]
    d["platform_repos"] = ra
    return ok(repo=d)


@app.route("/api/repos/<int:rid>", methods=["PATCH"])
@login_required
def update_repo(rid):
    repo, acc = load_repo(rid, "view")
    require(acc["admin"], "需要仓库管理员权限", 403)
    d = body()
    name = (d.get("name") or repo["name"]).strip()
    if name != repo["name"]:
        err = storage.parse_repo_name(name)
        require(err is None, err or "仓库名不合法")
        dup = g.db.execute("SELECT 1 FROM repos WHERE owner_type=? AND owner_id=? AND name=? COLLATE NOCASE AND deleted_at IS NULL AND id<>?",
                           (repo["owner_type"], repo["owner_id"], name, rid)).fetchone()
        require(dup is None, "同名仓库已存在")
    visibility = d.get("visibility") or repo["visibility"]
    require(visibility in ("public", "internal", "private"), "可见性不合法")
    desc = storage.clean_text(d.get("description", repo["description"]), 300)
    archived = 1 if d.get("archived", bool(repo["archived"])) else 0
    default_branch = repo["default_branch"]
    if d.get("default_branch"):
        require(repo_logic.get_branch(g.db, rid, d["default_branch"]) is not None, "目标分支不存在")
        default_branch = d["default_branch"]
    changes = []
    if name != repo["name"]:
        changes.append("重命名 %s → %s" % (repo["name"], name))
    if visibility != repo["visibility"]:
        changes.append("可见性 %s → %s" % (repo["visibility"], visibility))
    if archived != repo["archived"]:
        changes.append("归档" if archived else "取消归档")
    if default_branch != repo["default_branch"]:
        changes.append("默认分支 → %s" % default_branch)
    g.db.execute("UPDATE repos SET name=?, description=?, visibility=?, archived=?, default_branch=?, updated_at=? WHERE id=?",
                 (name, desc, visibility, archived, default_branch, db.now_iso(), rid))
    g.db.commit()
    if visibility != repo["visibility"]:
        members = [m["user_id"] for m in g.db.execute("SELECT user_id FROM repo_members WHERE repo_id=?", (rid,)).fetchall()]
        storage.notify(g.db, members + ([repo["owner_id"]] if repo["owner_type"] == "user" else []), "permission",
                       "仓库可见性已变更", "%s：%s → %s" % (name, repo["visibility"], visibility), "/#/repos/%d" % rid)
        g.db.commit()
    log_action("repo.update", rid, "；".join(changes) or "更新仓库信息")
    repo = get_repo_row(rid)
    return ok(repo=repo_summary(g.db, repo, auth.repo_access(g.db, repo, g.user)))


@app.route("/api/repos/<int:rid>", methods=["DELETE"])
@login_required
def delete_repo(rid):
    repo, acc = load_repo(rid, "view")
    require(acc["admin"], "需要仓库管理员权限", 403)
    now = datetime.now(timezone.utc)
    purge_at = (now + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    g.db.execute("UPDATE repos SET deleted_at=?, purge_at=?, archived=0 WHERE id=?", (now.strftime("%Y-%m-%dT%H:%M:%SZ"), purge_at, rid))
    g.db.commit()
    log_action("repo.delete", rid, "删除仓库 %s（进入回收站，保留 30 天）" % repo["name"])
    return ok(purge_at=purge_at)


@app.route("/api/repos/<int:rid>/restore", methods=["POST"])
@login_required
def restore_repo(rid):
    repo, acc = load_repo(rid, "view", include_deleted=True)
    require(acc["admin"], "需要仓库管理员权限", 403)
    require(repo["deleted_at"] is not None, "仓库不在回收站中")
    g.db.execute("UPDATE repos SET deleted_at=NULL, purge_at=NULL, updated_at=? WHERE id=?", (db.now_iso(), rid))
    g.db.commit()
    log_action("repo.restore", rid, "从回收站恢复仓库 %s" % repo["name"])
    return ok()


@app.route("/api/repos/<int:rid>/purge", methods=["DELETE"])
@login_required
def purge_repo(rid):
    repo, acc = load_repo(rid, "view", include_deleted=True)
    require(acc["admin"], "需要仓库管理员权限", 403)
    require(repo["deleted_at"] is not None, "只能彻底删除回收站中的仓库")
    backup.purge_repo_rows(g.db, rid)
    g.db.commit()
    log_action("repo.purge", None, "彻底删除仓库 %s (#%d)" % (repo["name"], rid))
    return ok()


@app.route("/api/repos/<int:rid>/members", methods=["POST"])
@login_required
def add_repo_member(rid):
    repo, acc = load_repo(rid, "view")
    require(acc["admin"], "需要仓库管理员权限", 403)
    d = body()
    role = d.get("role") or "readonly"
    require(role in auth.REPO_ROLES, "角色不合法")
    u = auth.get_user_by_name(g.db, (d.get("username") or "").strip())
    require(u is not None, "用户不存在", 404)
    require(g.db.execute("SELECT 1 FROM repo_members WHERE repo_id=? AND user_id=?", (rid, u["id"])).fetchone() is None, "该用户已是仓库成员")
    g.db.execute("INSERT INTO repo_members(repo_id,user_id,role,added_at) VALUES(?,?,?,?)", (rid, u["id"], role, db.now_iso()))
    g.db.commit()
    storage.notify(g.db, [u["id"]], "permission", "你已被邀请加入仓库", "%s · 角色：%s" % (repo["name"], role), "/#/repos/%d" % rid)
    g.db.commit()
    log_action("repo.member.add", rid, "添加成员 %s（%s）" % (u["username"], role))
    return ok()


@app.route("/api/repos/<int:rid>/members/<int:uid>", methods=["PUT"])
@login_required
def update_repo_member(rid, uid):
    repo, acc = load_repo(rid, "view")
    require(acc["admin"], "需要仓库管理员权限", 403)
    role = body().get("role") or ""
    require(role in auth.REPO_ROLES, "角色不合法")
    require(g.db.execute("SELECT 1 FROM repo_members WHERE repo_id=? AND user_id=?", (rid, uid)).fetchone() is not None, "成员不存在", 404)
    g.db.execute("UPDATE repo_members SET role=? WHERE repo_id=? AND user_id=?", (role, rid, uid))
    g.db.commit()
    storage.notify(g.db, [uid], "permission", "仓库角色已变更", "%s · 新角色：%s" % (repo["name"], role), "/#/repos/%d" % rid)
    g.db.commit()
    log_action("repo.member.update", rid, "调整成员 #%d 角色为 %s" % (uid, role))
    return ok()


@app.route("/api/repos/<int:rid>/members/<int:uid>", methods=["DELETE"])
@login_required
def remove_repo_member(rid, uid):
    repo, acc = load_repo(rid, "view")
    require(acc["admin"], "需要仓库管理员权限", 403)
    g.db.execute("DELETE FROM repo_members WHERE repo_id=? AND user_id=?", (rid, uid))
    g.db.commit()
    log_action("repo.member.remove", rid, "移除成员 #%d" % uid)
    return ok()


# ------------------------------------------------------------------ 文件树、预览、提交历史

def resolve_ref_or_400(repo, ref):
    try:
        return repo_logic.resolve_ref(g.db, repo, ref)
    except ValueError as e:
        raise ApiError(404, str(e))


@app.route("/api/repos/<int:rid>/tree")
@login_required
def repo_tree(rid):
    repo, acc = load_repo(rid, "view")
    ref = request.args.get("ref") or ""
    path = storage.normalize_path(request.args.get("path") or "")
    sha = resolve_ref_or_400(repo, ref)
    commit = repo_logic.get_commit(g.db, rid, sha)
    require(commit is not None, "提交不存在", 404)
    files = repo_logic.commit_manifest(g.db, commit)
    prefix = (path + "/") if path else ""
    dirs, file_entries = {}, []
    for p, v in files.items():
        if prefix and not p.startswith(prefix):
            continue
        rest = p[len(prefix):]
        if "/" in rest:
            dname = rest.split("/", 1)[0]
            dirs[dname] = True
        elif rest:
            fmt = parsers.detect_format(rest)
            file_entries.append({"name": rest, "path": p, "type": "file", "size": v["size"], "hash": v["hash"],
                                 "format": fmt, "label": parsers.format_label(fmt), "kind": parsers.diff_kind(fmt)})
    entries = [{"name": d, "path": (prefix + d), "type": "dir"} for d in sorted(dirs)]
    entries += sorted(file_entries, key=lambda x: x["name"].lower())
    # 每个条目最近一次改动提交
    lookup = {e["path"]: {"path": e["path"], "is_dir": e["type"] == "dir"} for e in entries}
    latest = repo_logic.latest_changes(g.db, rid, sha, lookup)
    for e in entries:
        c = latest.get(e["path"])
        e["last_commit"] = {"sha": c["sha"], "short": c["sha"][:8], "message": c["message"],
                            "author_name": c["author_name"], "created_at": c["created_at"]} if c else None
    # 面包屑
    crumbs = []
    acc_path = ""
    for seg in [s for s in path.split("/") if s]:
        acc_path = (acc_path + "/" + seg) if acc_path else seg
        crumbs.append({"name": seg, "path": acc_path})
    # 根目录附带 README 预览
    readme = None
    if path == "":
        for cand in ("README.md", "readme.md", "README.txt", "README"):
            if cand in files:
                data = storage.read_object(g.db, files[cand]["hash"])
                if data is not None:
                    pv = parsers.parse_preview(parsers.detect_format(cand), data, cand)
                    readme = {"name": cand, "hash": files[cand]["hash"], "text": parsers.decode_text(data)[:8000], "kind": pv["kind"]}
                break
    return ok(ref=ref or repo["default_branch"], sha=sha, path=path, entries=entries, crumbs=crumbs, readme=readme,
              commit=repo_logic.serialize_commit(commit))


@app.route("/api/repos/<int:rid>/file")
@login_required
def repo_file(rid):
    repo, acc = load_repo(rid, "view")
    path = storage.normalize_path(request.args.get("path") or "")
    require(bool(path), "缺少 path 参数")
    ref = request.args.get("ref") or ""
    sha = resolve_ref_or_400(repo, ref)
    commit = repo_logic.get_commit(g.db, rid, sha)
    files = repo_logic.commit_manifest(g.db, commit)
    entry = files.get(path)
    require(entry is not None, "文件在当前版本中不存在：%s" % path, 404)
    data = storage.read_object(g.db, entry["hash"])
    require(data is not None, "文件对象缺失", 500)
    fmt = parsers.detect_format(path)
    pv = parsers.parse_preview(fmt, data, path)
    # 该文件的最近提交与历史
    history = repo_logic.commit_line(g.db, rid, sha, path=path, limit=100)
    last = history[0] if history else commit
    # 文件锁
    lock = g.db.execute("SELECT l.*, u.username, u.display_name FROM locks l JOIN users u ON u.id=l.user_id WHERE l.repo_id=? AND l.path=? AND l.expires_at>?",
                        (rid, path, db.now_iso())).fetchone()
    return ok(path=path, ref=ref or repo["default_branch"], sha=sha, hash=entry["hash"], size=entry["size"],
              format=fmt, label=pv["label"], kind=pv["kind"], diff_kind=parsers.diff_kind(fmt), meta=pv["meta"],
              preview=pv["preview"], parse_error=pv["error"],
              last_commit={"sha": last["sha"], "short": last["sha"][:8], "message": last["message"], "author_name": last["author_name"],
                           "author_id": last["author_id"], "created_at": last["created_at"]},
              version_count=len(history),
              lock={"username": lock["username"], "display_name": lock["display_name"] or lock["username"],
                    "user_id": lock["user_id"], "expires_at": lock["expires_at"]} if lock else None)


@app.route("/api/repos/<int:rid>/file-history")
@login_required
def repo_file_history(rid):
    repo, acc = load_repo(rid, "view")
    path = storage.normalize_path(request.args.get("path") or "")
    require(bool(path), "缺少 path 参数")
    sha = resolve_ref_or_400(repo, request.args.get("ref") or "")
    commits = repo_logic.commit_line(g.db, rid, sha, path=path, limit=200)
    out = []
    for c in commits:
        files = repo_logic.commit_manifest(g.db, c)
        parent = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, c["parent_sha"]))
        e = files.get(path)
        pe = parent.get(path)
        status = "A" if pe is None and e is not None else ("D" if e is None else "M")
        out.append({"sha": c["sha"], "short": c["sha"][:8], "message": c["message"], "author_name": c["author_name"],
                    "created_at": c["created_at"], "status": status, "hash": e["hash"] if e else None, "size": e["size"] if e else None})
    return ok(path=path, history=out)


@app.route("/api/repos/<int:rid>/blob/<hash>")
@login_required
def repo_blob(rid, hash):
    repo, acc = load_repo(rid, "view")
    data = storage.read_object(g.db, hash)
    require(data is not None, "对象不存在", 404)
    fmt = None
    # 根据请求的 path 推断 MIME（没有 path 时按二进制下载）
    path = request.args.get("path") or ""
    fmt = parsers.detect_format(path)
    download = request.args.get("download") == "1"
    mime, name = mime_for(fmt, path)
    resp = send_file(io.BytesIO(data), mimetype=mime, as_attachment=download or fmt not in ("pdf", "image", "txt", "markdown", "csv"),
                     download_name=name or hash[:8], max_age=0)
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp


def mime_for(fmt, path=""):
    name = os.path.basename(path) or "file"
    mime_map = {
        "pdf": "application/pdf", "image": "image/png", "txt": "text/plain; charset=utf-8",
        "markdown": "text/plain; charset=utf-8", "csv": "text/plain; charset=utf-8",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }
    ext = os.path.splitext(path)[1].lower()
    if fmt == "image":
        mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".bmp": "image/bmp",
                ".webp": "image/webp", ".svg": "image/svg+xml"}.get(ext, "image/png")
    else:
        mime = mime_map.get(fmt, "application/octet-stream")
    return mime, name


@app.route("/api/repos/<int:rid>/commits")
@login_required
def repo_commits(rid):
    repo, acc = load_repo(rid, "view")
    sha = resolve_ref_or_400(repo, request.args.get("ref") or "")
    path = request.args.get("path")
    path = storage.normalize_path(path) if path else None
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(100, max(1, request.args.get("per_page", 20, type=int)))
    all_commits = repo_logic.commit_line(g.db, rid, sha, path=path, limit=500)
    total = len(all_commits)
    items = all_commits[(page - 1) * per_page: page * per_page]
    out = []
    for c in items:
        d = repo_logic.serialize_commit(c)
        d["is_merge"] = bool(c["parent2_sha"])
        out.append(d)
    return ok(commits=out, total=total, page=page, per_page=per_page, head=sha)


@app.route("/api/repos/<int:rid>/commits/<sha>")
@login_required
def repo_commit_detail(rid, sha):
    repo, acc = load_repo(rid, "view")
    c = repo_logic.get_commit(g.db, rid, sha)
    require(c is not None, "提交不存在", 404)
    parent = repo_logic.get_commit(g.db, rid, c["parent_sha"])
    ma = repo_logic.commit_manifest(g.db, parent)
    mb = repo_logic.commit_manifest(g.db, c)
    changes = repo_logic.diff_manifests(ma, mb)
    stats = {"added": sum(1 for x in changes if x["status"] == "A"), "removed": sum(1 for x in changes if x["status"] == "D"),
             "modified": sum(1 for x in changes if x["status"] == "M")}
    d = repo_logic.serialize_commit(c)
    d["changes"] = changes
    d["stats"] = stats
    d["is_merge"] = bool(c["parent2_sha"])
    if c["parent2_sha"]:
        d["second_parent"] = repo_logic.serialize_commit(repo_logic.get_commit(g.db, rid, c["parent2_sha"]))
    return ok(commit=d)


@app.route("/api/repos/<int:rid>/compare")
@login_required
def repo_compare(rid):
    repo, acc = load_repo(rid, "view")
    base_ref = request.args.get("base") or ""
    head_ref = request.args.get("head") or ""
    require(bool(base_ref) and bool(head_ref), "请提供 base 与 head 两个版本")
    base = repo_logic.get_commit(g.db, rid, resolve_ref_or_400(repo, base_ref))
    head = repo_logic.get_commit(g.db, rid, resolve_ref_or_400(repo, head_ref))
    ma = repo_logic.commit_manifest(g.db, base)
    mb = repo_logic.commit_manifest(g.db, head)
    changes = repo_logic.diff_manifests(ma, mb)
    for ch in changes:
        enrich_change(ch)
    stats = {"added": sum(1 for x in changes if x["status"] == "A"), "removed": sum(1 for x in changes if x["status"] == "D"),
             "modified": sum(1 for x in changes if x["status"] == "M")}
    return ok(base=repo_logic.serialize_commit(base), head=repo_logic.serialize_commit(head), files=changes, stats=stats)


def enrich_change(ch):
    """为一条变更补充差异 / 预览数据。"""
    if ch["status"] == "M":
        da = storage.read_object(g.db, ch["old_hash"])
        db_ = storage.read_object(g.db, ch["new_hash"])
        if da is None or db_ is None:
            ch["error"] = "对象缺失，无法比对"
            return
        if max(len(da), len(db_)) > 25 * 1024 * 1024:
            ch["diff"] = {"engine": "binary", "oversize": True, "kind": ch["kind"],
                          "meta": {"a": {"size": len(da), "hash": ch["old_hash"]}, "b": {"size": len(db_), "hash": ch["new_hash"]},
                                   "identical": False, "size_delta": len(db_) - len(da)}}
            return
        ch["diff"] = diffing.diff_blobs(ch["path"], ch["old_hash"], da, ch["new_hash"], db_)
    else:
        h = ch["new_hash"] if ch["status"] == "A" else ch["old_hash"]
        data = storage.read_object(g.db, h)
        if data is None:
            ch["error"] = "对象缺失"
            return
        pv = parsers.parse_preview(ch["format"], data, ch["path"])
        ch["preview"] = pv["preview"]
        ch["meta"] = pv["meta"]


# ------------------------------------------------------------------ 在线提交（Web 端）

@app.route("/api/repos/<int:rid>/commit", methods=["POST"])
@login_required
def repo_commit(rid):
    repo, acc = load_repo(rid, "write")
    d = body()
    branch_name = d.get("branch") or repo["default_branch"]
    branch = repo_logic.get_branch(g.db, rid, branch_name)
    require(branch is not None, "分支不存在", 404)
    message = storage.clean_text(d.get("message"), 200)
    require(bool(message), "请填写提交说明")
    changes = d.get("changes") or []
    require(isinstance(changes, list) and 0 < len(changes) <= 200, "变更列表不合法")
    head_sha = branch["head_sha"]
    files = dict(repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, head_sha)))
    now = db.now_iso()
    touched = []
    for ch in changes:
        op = ch.get("op")
        if op == "put":
            path = storage.normalize_path(ch.get("path"))
            require(bool(path), "缺少文件路径")
            if "content_text" in ch and ch["content_text"] is not None:
                raw = str(ch["content_text"]).encode("utf-8")
            else:
                try:
                    raw = base64.b64decode(ch.get("content_base64") or "", validate=True)
                except Exception:
                    raise ApiError(400, "文件内容不是合法的 Base64")
            check_lock(rid, path)
            h, size = storage.save_object(g.db, raw, commit=False)
            files[path] = {"hash": h, "size": size}
            touched.append(path)
        elif op == "delete":
            path = storage.normalize_path(ch.get("path"))
            check_lock(rid, path)
            if path in files:
                files.pop(path)
            touched.append(path)
        elif op == "move":
            old = storage.normalize_path(ch.get("path"))
            new = storage.normalize_path(ch.get("new_path"))
            require(bool(old) and bool(new) and old != new, "移动路径不合法")
            check_lock(rid, old)
            check_lock(rid, new)
            require(old in files, "源文件不存在：%s" % old)
            files[new] = files.pop(old)
            touched += [old, new]
        else:
            raise ApiError(400, "不支持的变更类型：%s" % op)
    old_manifest = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, head_sha))
    if files == old_manifest:
        raise ApiError(400, "内容与当前版本完全一致，没有产生变更")
    c = repo_logic.make_commit(g.db, rid, files, message, g.user["id"], g.user["username"], parent_sha=head_sha)
    repo_logic.set_branch_head(g.db, rid, branch_name, c["sha"])
    for p in touched:
        g.db.execute("DELETE FROM locks WHERE repo_id=? AND path=?", (rid, p))
    storage.audit(g.db, g.user, "commit.create", repo_id=rid,
                  detail="在 %s 提交 %s：%s（%d 个文件变更）" % (branch_name, c["sha"][:8], message, len(changes)), ip=client_ip())
    g.db.commit()
    return ok(commit=repo_logic.serialize_commit(c))


def check_lock(rid, path):
    """若文件被其他用户的租约锁定且未过期，拒绝写入。"""
    lock = g.db.execute("SELECT l.*, u.username, u.display_name FROM locks l JOIN users u ON u.id=l.user_id WHERE l.repo_id=? AND l.path=? AND l.expires_at>?",
                        (rid, path, db.now_iso())).fetchone()
    if lock and lock["user_id"] != g.user["id"] and not g.user["is_admin"]:
        raise ApiError(409, "文件「%s」正被 %s 编辑（租约至 %s），请稍后再试" % (path, lock["display_name"] or lock["username"], lock["expires_at"][11:19] + " UTC"),
                       holder=lock["username"], path=path)


@app.route("/api/repos/<int:rid>/upload", methods=["POST"])
@login_required
def repo_upload(rid):
    repo, acc = load_repo(rid, "write")
    branch_name = request.form.get("branch") or repo["default_branch"]
    branch = repo_logic.get_branch(g.db, rid, branch_name)
    require(branch is not None, "分支不存在", 404)
    message = storage.clean_text(request.form.get("message"), 200) or "上传文件"
    target_dir = storage.normalize_path(request.form.get("dir") or "")
    uploads = request.files.getlist("files")
    require(len(uploads) > 0, "没有收到文件")
    head_sha = branch["head_sha"]
    files = dict(repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, head_sha)))
    touched = []
    for f in uploads:
        fname = os.path.basename((f.filename or "").replace("\\", "/"))
        require(bool(fname), "文件名不合法")
        path = storage.normalize_path((target_dir + "/" + fname) if target_dir else fname)
        check_lock(rid, path)
        raw = f.read()
        h, size = storage.save_object(g.db, raw, commit=False)
        files[path] = {"hash": h, "size": size}
        touched.append(path)
    if files == repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, head_sha)):
        raise ApiError(400, "上传内容与当前版本一致，没有产生变更")
    c = repo_logic.make_commit(g.db, rid, files, message, g.user["id"], g.user["username"], parent_sha=head_sha)
    repo_logic.set_branch_head(g.db, rid, branch_name, c["sha"])
    for p in touched:
        g.db.execute("DELETE FROM locks WHERE repo_id=? AND path=?", (rid, p))
    storage.audit(g.db, g.user, "upload", repo_id=rid,
                  detail="上传 %d 个文件到 %s（提交 %s）：%s" % (len(touched), branch_name, c["sha"][:8], "、".join(touched)[:200]), ip=client_ip())
    g.db.commit()
    return ok(commit=repo_logic.serialize_commit(c), files=touched)


@app.route("/api/repos/<int:rid>/rollback", methods=["POST"])
@login_required
def repo_rollback(rid):
    repo, acc = load_repo(rid, "write")
    d = body()
    target = repo_logic.get_commit(g.db, rid, d.get("commit") or "")
    require(target is not None, "目标版本不存在", 404)
    branch_name = d.get("branch") or repo["default_branch"]
    branch = repo_logic.get_branch(g.db, rid, branch_name)
    require(branch is not None, "分支不存在", 404)
    head = repo_logic.get_commit(g.db, rid, branch["head_sha"])
    cur_files = dict(repo_logic.commit_manifest(g.db, head))
    target_files = repo_logic.commit_manifest(g.db, target)
    path = storage.normalize_path(d.get("path")) if d.get("path") else ""
    if path:
        require(bool(target_files), "目标版本没有任何文件")
        if path in target_files:
            cur_files[path] = target_files[path]
        else:
            cur_files.pop(path, None)
        default_msg = "回滚文件 %s 到 %s：%s" % (path, target["sha"][:8], target["message"])
    else:
        cur_files = dict(target_files)
        default_msg = "回滚仓库到 %s：%s" % (target["sha"][:8], target["message"])
    if cur_files == repo_logic.commit_manifest(g.db, head):
        raise ApiError(400, "当前内容已与目标版本一致，无需回滚")
    message = storage.clean_text(d.get("message"), 200) or default_msg
    c = repo_logic.make_commit(g.db, rid, cur_files, message, g.user["id"], g.user["username"], parent_sha=head["sha"])
    repo_logic.set_branch_head(g.db, rid, branch_name, c["sha"])
    storage.audit(g.db, g.user, "repo.rollback", repo_id=rid,
                  detail="回滚%s到 %s，生成新提交 %s" % ("文件 " + path + " " if path else "仓库", target["sha"][:8], c["sha"][:8]), ip=client_ip())
    g.db.commit()
    return ok(commit=repo_logic.serialize_commit(c))


# ------------------------------------------------------------------ 文件租约锁

@app.route("/api/repos/<int:rid>/locks")
@login_required
def list_locks(rid):
    repo, acc = load_repo(rid, "view")
    rows = g.db.execute("SELECT l.*, u.username, u.display_name FROM locks l JOIN users u ON u.id=l.user_id WHERE l.repo_id=? AND l.expires_at>?",
                        (rid, db.now_iso())).fetchall()
    return ok(locks=[{"path": r["path"], "username": r["username"], "display_name": r["display_name"] or r["username"],
                      "user_id": r["user_id"], "expires_at": r["expires_at"], "mine": r["user_id"] == g.user["id"]} for r in rows])


@app.route("/api/repos/<int:rid>/locks", methods=["POST"])
@login_required
def acquire_lock(rid):
    repo, acc = load_repo(rid, "write")
    path = storage.normalize_path(body().get("path"))
    require(bool(path), "缺少 path")
    now = db.now_iso()
    expires = (datetime.now(timezone.utc) + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    lock = g.db.execute("SELECT l.*, u.username, u.display_name FROM locks l JOIN users u ON u.id=l.user_id WHERE l.repo_id=? AND l.path=?", (rid, path)).fetchone()
    if lock and lock["expires_at"] > now and lock["user_id"] != g.user["id"] and not g.user["is_admin"]:
        raise ApiError(409, "文件正被 %s 编辑，请稍后再试" % (lock["display_name"] or lock["username"]),
                       lock={"username": lock["username"], "expires_at": lock["expires_at"]})
    g.db.execute(
        "INSERT INTO locks(repo_id,path,user_id,expires_at,created_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(repo_id,path) DO UPDATE SET user_id=excluded.user_id, expires_at=excluded.expires_at, created_at=excluded.created_at",
        (rid, path, g.user["id"], expires, now))
    g.db.commit()
    return ok(path=path, expires_at=expires)


@app.route("/api/repos/<int:rid>/locks", methods=["DELETE"])
@login_required
def release_lock(rid):
    repo, acc = load_repo(rid, "write")
    path = storage.normalize_path(request.args.get("path") or "")
    lock = g.db.execute("SELECT * FROM locks WHERE repo_id=? AND path=?", (rid, path)).fetchone()
    if lock and (lock["user_id"] == g.user["id"] or acc["admin"]):
        g.db.execute("DELETE FROM locks WHERE id=?", (lock["id"],))
        g.db.commit()
    return ok()


# ------------------------------------------------------------------ 分支、标签、搜索

@app.route("/api/repos/<int:rid>/branches")
@login_required
def list_branches(rid):
    repo, acc = load_repo(rid, "view")
    rows = g.db.execute("SELECT * FROM branches WHERE repo_id=? ORDER BY name", (rid,)).fetchall()
    out = []
    for b in rows:
        c = repo_logic.get_commit(g.db, rid, b["head_sha"]) if b["head_sha"] else None
        out.append({"name": b["name"], "head_sha": b["head_sha"], "updated_at": b["updated_at"],
                    "is_default": b["name"] == repo["default_branch"],
                    "commit": {"sha": c["sha"], "short": c["sha"][:8], "message": c["message"], "author_name": c["author_name"],
                               "created_at": c["created_at"]} if c else None})
    return ok(branches=out)


@app.route("/api/repos/<int:rid>/branches", methods=["POST"])
@login_required
def create_branch(rid):
    repo, acc = load_repo(rid, "write")
    d = body()
    name = normalize_branch_name(d.get("name"))
    require(repo_logic.get_branch(g.db, rid, name) is None, "分支已存在")
    from_ref = (d.get("from") or "").strip()
    sha = resolve_ref_or_400(repo, from_ref) if from_ref else (repo_logic.get_branch(g.db, rid, repo["default_branch"])["head_sha"])
    repo_logic.set_branch_head(g.db, rid, name, sha)
    g.db.commit()
    log_action("branch.create", rid, "创建分支 %s（起点 %s）" % (name, (sha or "")[:8]))
    return ok(name=name, head_sha=sha)


@app.route("/api/repos/<int:rid>/branches/<path:name>", methods=["DELETE"])
@login_required
def delete_branch(rid, name):
    repo, acc = load_repo(rid, "write")
    require(name != repo["default_branch"], "不能删除默认分支")
    b = repo_logic.get_branch(g.db, rid, name)
    require(b is not None, "分支不存在", 404)
    g.db.execute("DELETE FROM branches WHERE id=?", (b["id"],))
    g.db.commit()
    log_action("branch.delete", rid, "删除分支 %s" % name)
    return ok()


@app.route("/api/repos/<int:rid>/tags", methods=["POST"])
@login_required
def create_tag(rid):
    repo, acc = load_repo(rid, "write")
    d = body()
    name = (d.get("name") or "").strip()
    require(re.match(r"^[A-Za-z0-9\u4e00-\u9fa5][A-Za-z0-9\u4e00-\u9fa5._-]{0,39}$", name or "") is not None, "标签名不合法（1-40 位中英文、数字、点、下划线、连字符）")
    require(g.db.execute("SELECT 1 FROM tags WHERE repo_id=? AND name=?", (rid, name)).fetchone() is None, "标签已存在")
    sha = resolve_ref_or_400(repo, d.get("commit") or d.get("ref") or "")
    g.db.execute("INSERT INTO tags(repo_id,name,commit_sha,message,created_by,created_at) VALUES(?,?,?,?,?,?)",
                 (rid, name, sha, storage.clean_text(d.get("message"), 200), g.user["id"], db.now_iso()))
    g.db.commit()
    log_action("tag.create", rid, "创建标签 %s → %s" % (name, sha[:8]))
    return ok(name=name, commit_sha=sha)


@app.route("/api/repos/<int:rid>/tags/<name>", methods=["DELETE"])
@login_required
def delete_tag(rid, name):
    repo, acc = load_repo(rid, "admin")
    cur = g.db.execute("DELETE FROM tags WHERE repo_id=? AND name=?", (rid, name))
    require(cur.rowcount > 0, "标签不存在", 404)
    g.db.commit()
    log_action("tag.delete", rid, "删除标签 %s" % name)
    return ok()


@app.route("/api/repos/<int:rid>/search")
@login_required
def repo_search(rid):
    repo, acc = load_repo(rid, "view")
    name = (request.args.get("name") or "").strip().lower()
    fmt = (request.args.get("format") or "").strip()
    author = (request.args.get("author") or "").strip().lower()
    since = (request.args.get("since") or "").strip()
    until = (request.args.get("until") or "").strip()
    sha = resolve_ref_or_400(repo, request.args.get("ref") or "")
    files = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, sha))
    candidates = {}
    for p, v in files.items():
        f = parsers.detect_format(p)
        if name and name not in p.lower():
            continue
        if fmt and f != fmt:
            continue
        candidates[p] = {"path": p, "is_dir": False}
    latest = repo_logic.latest_changes(g.db, rid, sha, candidates)
    results = []
    for p, v in candidates.items():
        c = latest.get(p)
        if author:
            if not c or author not in (c["author_name"] or "").lower():
                continue
        if since or until:
            if not c:
                continue
            day = c["created_at"][:10]
            if since and day < since:
                continue
            if until and day > until:
                continue
        f = parsers.detect_format(p)
        results.append({"name": os.path.basename(p), "path": p, "type": "file", "size": files[p]["size"], "hash": files[p]["hash"],
                        "format": f, "label": parsers.format_label(f),
                        "last_commit": {"sha": c["sha"], "short": c["sha"][:8], "message": c["message"], "author_name": c["author_name"],
                                        "created_at": c["created_at"]} if c else None})
    results.sort(key=lambda x: (x["last_commit"] or {}).get("created_at", ""), reverse=True)
    return ok(entries=results, total=len(results), ref=sha)


# ------------------------------------------------------------------ 评论

@app.route("/api/repos/<int:rid>/comments")
@login_required
def list_comments(rid):
    repo, acc = load_repo(rid, "view")
    ttype = request.args.get("target_type") or ""
    tid = request.args.get("target_id") or ""
    require(ttype in ("commit", "file", "pr"), "target_type 不合法")
    rows = g.db.execute(
        "SELECT c.*, u.username, u.display_name FROM comments c JOIN users u ON u.id=c.author_id WHERE c.repo_id=? AND c.target_type=? AND c.target_id=? ORDER BY c.id",
        (rid, ttype, tid)).fetchall()
    return ok(comments=[{"id": r["id"], "body": r["body"], "author_id": r["author_id"], "username": r["username"],
                         "display_name": r["display_name"] or r["username"], "created_at": r["created_at"]} for r in rows])


@app.route("/api/repos/<int:rid>/comments", methods=["POST"])
@login_required
def add_comment(rid):
    repo, acc = load_repo(rid, "view")
    d = body()
    ttype, tid = d.get("target_type") or "", str(d.get("target_id") or "")
    text = storage.clean_text(d.get("body"), 1000)
    require(ttype in ("commit", "file"), "target_type 不合法")
    require(bool(text), "评论内容不能为空")
    g.db.execute("INSERT INTO comments(repo_id,target_type,target_id,author_id,body,created_at) VALUES(?,?,?,?,?,?)",
                 (rid, ttype, tid, g.user["id"], text, db.now_iso()))
    g.db.commit()
    # 通知被评论内容的作者
    notify_uid = None
    link = "/#/repos/%d" % rid
    if ttype == "commit":
        c = repo_logic.get_commit(g.db, rid, tid)
        if c:
            notify_uid = c["author_id"]
            link = "/#/repos/%d/commit/%s" % (rid, c["sha"])
    else:
        b = repo_logic.get_branch(g.db, rid, repo["default_branch"])
        hist = repo_logic.commit_line(g.db, rid, b["head_sha"], path=tid, limit=1) if b and b["head_sha"] else []
        if hist:
            notify_uid = hist[0]["author_id"]
        link = "/#/repos/%d/file?path=%s" % (rid, quote(tid))
    if notify_uid and notify_uid != g.user["id"]:
        storage.notify(g.db, [notify_uid], "comment", "%s 评论了你的内容" % g.user["username"], text[:80], link)
        g.db.commit()
    log_action("comment.create", rid, "对 %s %s 发表评论" % (ttype, tid[:40]))
    return ok()


# ------------------------------------------------------------------ 合并请求（PR / MR）

def pr_to_dict(conn, row):
    author = auth.get_user(conn, row["author_id"])
    src = repo_logic.get_branch(conn, row["repo_id"], row["source_branch"])
    tgt = repo_logic.get_branch(conn, row["repo_id"], row["target_branch"])
    d = dict(row)
    d["author_name"] = author["username"] if author else "unknown"
    d["author_display"] = (author["display_name"] or author["username"]) if author else "unknown"
    d["source_head"] = src["head_sha"] if src else None
    d["target_head"] = tgt["head_sha"] if tgt else None
    if row["status"] == "open" and src and tgt and src["head_sha"] and tgt["head_sha"]:
        base = repo_logic.merge_base(conn, row["repo_id"], tgt["head_sha"], src["head_sha"])
        base_sha = base or ""
        changes = repo_logic.diff_manifests(repo_logic.commit_manifest(conn, repo_logic.get_commit(conn, row["repo_id"], base)),
                                            repo_logic.commit_manifest(conn, repo_logic.get_commit(conn, row["repo_id"], src["head_sha"])))
        d["base_sha"] = base
        d["file_count"] = len(changes)
        d["files_preview"] = [{"path": c["path"], "status": c["status"], "label": c["label"]} for c in changes[:30]]
        d["changes_summary"] = {"added": sum(1 for x in changes if x["status"] == "A"), "removed": sum(1 for x in changes if x["status"] == "D"),
                                "modified": sum(1 for x in changes if x["status"] == "M")}
    return d


def repo_reviewer_ids(repo):
    """仓库管理员（审核人）用户 ID 列表。"""
    ids = set()
    if repo["owner_type"] == "user":
        ids.add(repo["owner_id"])
    else:
        for r in g.db.execute("SELECT user_id FROM org_members WHERE org_id=? AND role IN ('owner','admin')", (repo["owner_id"],)).fetchall():
            ids.add(r["user_id"])
    for r in g.db.execute("SELECT user_id FROM repo_members WHERE repo_id=? AND role='admin'", (repo["id"],)).fetchall():
        ids.add(r["user_id"])
    for r in g.db.execute("SELECT id FROM users WHERE is_admin=1").fetchall():
        ids.add(r["id"])
    return list(ids)


@app.route("/api/repos/<int:rid>/pulls")
@login_required
def list_pulls(rid):
    repo, acc = load_repo(rid, "view")
    status = request.args.get("status") or ""
    sql = "SELECT * FROM pull_requests WHERE repo_id=?"
    args = [rid]
    if status in ("open", "merged", "rejected", "closed"):
        sql += " AND status=?"
        args.append(status)
    sql += " ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, id DESC"
    rows = g.db.execute(sql, args).fetchall()
    out = []
    for r in rows:
        a = auth.get_user(g.db, r["author_id"])
        out.append({"id": r["id"], "title": r["title"], "description": r["description"], "source_branch": r["source_branch"],
                    "target_branch": r["target_branch"], "status": r["status"], "author_name": a["username"] if a else "unknown",
                    "created_at": r["created_at"], "updated_at": r["updated_at"], "merged_at": r["merged_at"], "merge_sha": r["merge_sha"]})
    return ok(pulls=out)


@app.route("/api/repos/<int:rid>/pulls", methods=["POST"])
@login_required
def create_pull(rid):
    repo, acc = load_repo(rid, "write")
    d = body()
    title = storage.clean_text(d.get("title"), 120)
    require(bool(title), "请填写合并请求标题")
    src_name = normalize_branch_name(d.get("source_branch"))
    tgt_name = normalize_branch_name(d.get("target_branch") or repo["default_branch"])
    require(src_name != tgt_name, "源分支与目标分支不能相同")
    src = repo_logic.get_branch(g.db, rid, src_name)
    tgt = repo_logic.get_branch(g.db, rid, tgt_name)
    require(src is not None and tgt is not None, "分支不存在", 404)
    require(bool(src["head_sha"]) and bool(tgt["head_sha"]), "分支还没有提交，无法发起合并请求")
    require(src["head_sha"] != tgt["head_sha"], "两个分支内容相同，无需合并")
    now = db.now_iso()
    cur = g.db.execute(
        "INSERT INTO pull_requests(repo_id,title,description,source_branch,target_branch,author_id,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (rid, title, storage.clean_text(d.get("description"), 2000), src_name, tgt_name, g.user["id"], "open", now, now))
    pid = cur.lastrowid
    g.db.commit()
    reviewers = [u for u in repo_reviewer_ids(repo) if u != g.user["id"]]
    storage.notify(g.db, reviewers, "pr", "新的合并请求 #%d：%s" % (pid, title), "%s 请求将 %s 合并到 %s" % (g.user["username"], src_name, tgt_name),
                   "/#/repos/%d/pulls/%d" % (rid, pid))
    g.db.commit()
    log_action("pr.create", rid, "发起合并请求 #%d：%s → %s" % (pid, src_name, tgt_name))
    return ok(pull_id=pid)


@app.route("/api/repos/<int:rid>/pulls/<int:pid>")
@login_required
def pull_detail(rid, pid):
    repo, acc = load_repo(rid, "view")
    row = g.db.execute("SELECT * FROM pull_requests WHERE id=? AND repo_id=?", (pid, rid)).fetchone()
    require(row is not None, "合并请求不存在", 404)
    d = pr_to_dict(g.db, row)
    events = g.db.execute("SELECT e.*, u.username, u.display_name FROM pr_events e JOIN users u ON u.id=e.author_id WHERE e.pr_id=? ORDER BY e.id", (pid,)).fetchall()
    d["events"] = [{"id": e["id"], "kind": e["kind"], "body": e["body"], "author_name": e["username"],
                    "author_display": e["display_name"] or e["username"], "created_at": e["created_at"]} for e in events]
    d["can_review"] = acc["admin"] and row["status"] == "open"
    d["can_merge"] = acc["admin"] and row["status"] == "open"
    d["is_author"] = row["author_id"] == g.user["id"]
    d["approved"] = any(e["kind"] == "approve" for e in events)
    d["rejected"] = any(e["kind"] == "reject" for e in events)
    merged_by = auth.get_user(g.db, row["merged_by"]) if row["merged_by"] else None
    d["merged_by_name"] = merged_by["username"] if merged_by else None
    return ok(pull=d)


@app.route("/api/repos/<int:rid>/pulls/<int:pid>/events", methods=["POST"])
@login_required
def add_pull_event(rid, pid):
    repo, acc = load_repo(rid, "view")
    row = g.db.execute("SELECT * FROM pull_requests WHERE id=? AND repo_id=?", (pid, rid)).fetchone()
    require(row is not None, "合并请求不存在", 404)
    require(row["status"] == "open", "该合并请求已结束")
    d = body()
    kind = d.get("kind") or "comment"
    require(kind in ("comment", "approve", "reject"), "事件类型不合法")
    text = storage.clean_text(d.get("body"), 1000)
    if kind in ("approve", "reject"):
        require(acc["admin"], "只有仓库管理员可以审核", 403)
        if kind == "reject":
            require(bool(text), "驳回时请填写修改意见")
    else:
        require(bool(text), "评论内容不能为空")
    g.db.execute("INSERT INTO pr_events(pr_id,author_id,kind,body,created_at) VALUES(?,?,?,?,?)", (pid, g.user["id"], kind, text, db.now_iso()))
    now = db.now_iso()
    if kind == "reject":
        g.db.execute("UPDATE pull_requests SET status='rejected', review_note=?, updated_at=? WHERE id=?", (text, now, pid))
    elif kind == "approve":
        g.db.execute("UPDATE pull_requests SET review_note=?, updated_at=? WHERE id=?", (text or "审核通过", now, pid))
    else:
        g.db.execute("UPDATE pull_requests SET updated_at=? WHERE id=?", (now, pid))
    g.db.commit()
    title = {"approve": "合并请求 #%d 已通过审核" % pid, "reject": "合并请求 #%d 被驳回" % pid, "comment": "%s 评论了合并请求 #%d" % (g.user["username"], pid)}[kind]
    receivers = [row["author_id"]] + repo_reviewer_ids(repo)
    storage.notify(g.db, [u for u in receivers if u != g.user["id"]], "pr", title, text[:100] or row["title"], "/#/repos/%d/pulls/%d" % (rid, pid))
    g.db.commit()
    log_action("pr.review.%s" % kind, rid, "合并请求 #%d：%s" % (pid, kind))
    return ok()


@app.route("/api/repos/<int:rid>/pulls/<int:pid>/merge", methods=["POST"])
@login_required
def merge_pull(rid, pid):
    repo, acc = load_repo(rid, "view")
    require(acc["admin"], "只有仓库管理员可以合并", 403)
    row = g.db.execute("SELECT * FROM pull_requests WHERE id=? AND repo_id=?", (pid, rid)).fetchone()
    require(row is not None, "合并请求不存在", 404)
    require(row["status"] == "open", "该合并请求已结束，不能重复合并")
    approved = g.db.execute("SELECT 1 FROM pr_events WHERE pr_id=? AND kind='approve' LIMIT 1", (pid,)).fetchone()
    require(approved is not None, "合并请求尚未通过管理员审核，请先审核通过后再合并")
    src = repo_logic.get_branch(g.db, rid, row["source_branch"])
    tgt = repo_logic.get_branch(g.db, rid, row["target_branch"])
    require(src is not None and tgt is not None, "分支不存在", 404)
    require(bool(src["head_sha"]) and bool(tgt["head_sha"]), "分支无提交")
    tgt_sha, src_sha = tgt["head_sha"], src["head_sha"]
    require(tgt_sha != src_sha, "目标分支已包含源分支的全部内容")
    base = repo_logic.merge_base(g.db, rid, tgt_sha, src_sha)
    base_m = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, base))
    ours_m = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, tgt_sha))
    theirs_m = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, src_sha))
    merged, conflicts = repo_logic.three_way_merge(base_m, ours_m, theirs_m)
    if conflicts:
        raise ApiError(409, "存在 %d 个冲突文件，无法自动合并，请先在源分支解决冲突" % len(conflicts),
                       conflicts=[c["path"] for c in conflicts])
    message = storage.clean_text(body().get("message"), 200) or ("合并请求 #%d：%s" % (pid, row["title"]))
    c = repo_logic.make_commit(g.db, rid, merged, message, g.user["id"], g.user["username"], parent_sha=tgt_sha, parent2_sha=src_sha)
    repo_logic.set_branch_head(g.db, rid, row["target_branch"], c["sha"])
    now = db.now_iso()
    g.db.execute("UPDATE pull_requests SET status='merged', merged_by=?, merged_at=?, merge_sha=?, updated_at=? WHERE id=?",
                 (g.user["id"], now, c["sha"], now, pid))
    g.db.execute("INSERT INTO pr_events(pr_id,author_id,kind,body,created_at) VALUES(?,?,?,?,?)",
                 (pid, g.user["id"], "merge", "已合并到 %s，生成提交 %s" % (row["target_branch"], c["sha"][:8]), now))
    g.db.commit()
    storage.notify(g.db, [row["author_id"]], "pr", "合并请求 #%d 已合并" % pid, row["title"], "/#/repos/%d/pulls/%d" % (rid, pid))
    g.db.commit()
    log_action("pr.merge", rid, "合并请求 #%d：%s → %s，合并提交 %s" % (pid, row["source_branch"], row["target_branch"], c["sha"][:8]))
    return ok(merge_sha=c["sha"], pull_id=pid)


@app.route("/api/repos/<int:rid>/pulls/<int:pid>/close", methods=["POST"])
@login_required
def close_pull(rid, pid):
    repo, acc = load_repo(rid, "view")
    row = g.db.execute("SELECT * FROM pull_requests WHERE id=? AND repo_id=?", (pid, rid)).fetchone()
    require(row is not None, "合并请求不存在", 404)
    require(row["author_id"] == g.user["id"] or acc["admin"], "只有发起人或管理员可以关闭", 403)
    require(row["status"] == "open", "该合并请求已结束")
    g.db.execute("UPDATE pull_requests SET status='closed', updated_at=? WHERE id=?", (db.now_iso(), pid))
    g.db.commit()
    log_action("pr.close", rid, "关闭合并请求 #%d" % pid)
    return ok()


# ------------------------------------------------------------------ 通知

@app.route("/api/notifications")
@login_required
def list_notifications():
    unread_only = request.args.get("unread") == "1"
    sql = "SELECT * FROM notifications WHERE user_id=?"
    if unread_only:
        sql += " AND is_read=0"
    sql += " ORDER BY id DESC LIMIT 100"
    rows = g.db.execute(sql, (g.user["id"],)).fetchall()
    unread = g.db.execute("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND is_read=0", (g.user["id"],)).fetchone()["c"]
    return ok(notifications=[dict(r) for r in rows], unread=unread)


@app.route("/api/notifications/read", methods=["POST"])
@login_required
def read_notifications():
    d = body()
    ids = d.get("ids")
    if ids:
        for i in ids[:200]:
            g.db.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (i, g.user["id"]))
    else:
        g.db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (g.user["id"],))
    g.db.commit()
    return ok()


# ------------------------------------------------------------------ 分享链接

@app.route("/api/repos/<int:rid>/shares")
@login_required
def list_shares(rid):
    repo, acc = load_repo(rid, "admin")
    rows = g.db.execute("SELECT s.*, u.username AS created_by_name FROM share_links s LEFT JOIN users u ON u.id=s.created_by WHERE s.repo_id=? ORDER BY s.id DESC", (rid,)).fetchall()
    return ok(shares=[{"id": r["id"], "token": r["token"], "path": r["path"], "permission": r["permission"], "expires_at": r["expires_at"],
                       "revoked": bool(r["revoked"]), "created_at": r["created_at"], "created_by_name": r["created_by_name"],
                       "url": "/share/" + r["token"]} for r in rows])


@app.route("/api/repos/<int:rid>/shares", methods=["POST"])
@login_required
def create_share(rid):
    repo, acc = load_repo(rid, "admin")
    d = body()
    path = storage.normalize_path(d.get("path")) if d.get("path") else None
    if path:
        b = repo_logic.get_branch(g.db, rid, repo["default_branch"])
        files = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, b["head_sha"])) if b and b["head_sha"] else {}
        require(path in files, "文件不存在：%s" % path, 404)
    permission = d.get("permission") or "read"
    require(permission in ("read", "download"), "权限只能是 read（仅在线查看）或 download（允许下载）")
    days = d.get("expires_days")
    expires_at = None
    if days not in (None, "", 0, "0"):
        try:
            days = int(days)
        except ValueError:
            raise ApiError(400, "有效期天数不合法")
        require(0 < days <= 3650, "有效期需在 1-3650 天之间")
        expires_at = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    token = secrets.token_urlsafe(16)
    cur = g.db.execute("INSERT INTO share_links(token,repo_id,path,permission,expires_at,created_by,created_at) VALUES(?,?,?,?,?,?,?)",
                       (token, rid, path, permission, expires_at, g.user["id"], db.now_iso()))
    g.db.commit()
    log_action("share.create", rid, "创建分享链接：%s（权限 %s，%s）" % (path or "整个仓库", permission, ("有效期至 " + expires_at) if expires_at else "永久有效"))
    return ok(id=cur.lastrowid, token=token, url="/share/" + token, path=path, permission=permission, expires_at=expires_at)


@app.route("/api/shares/<int:sid>", methods=["DELETE"])
@login_required
def revoke_share(sid):
    s = g.db.execute("SELECT * FROM share_links WHERE id=?", (sid,)).fetchone()
    require(s is not None, "分享链接不存在", 404)
    repo = g.db.execute("SELECT * FROM repos WHERE id=?", (s["repo_id"],)).fetchone()
    acc = auth.repo_access(g.db, repo, g.user)
    require(acc["admin"] or s["created_by"] == g.user["id"], "无权撤销该分享链接", 403)
    g.db.execute("UPDATE share_links SET revoked=1 WHERE id=?", (sid,))
    g.db.commit()
    log_action("share.revoke", s["repo_id"], "撤销分享链接 #%d" % sid)
    return ok()


def resolve_share(token):
    s = g.db.execute("SELECT * FROM share_links WHERE token=?", (token,)).fetchone()
    require(s is not None and not s["revoked"], "分享链接不存在或已被撤销", 404)
    require(not s["expires_at"] or s["expires_at"] > db.now_iso(), "分享链接已过期", 410)
    repo = g.db.execute("SELECT * FROM repos WHERE id=? AND deleted_at IS NULL", (s["repo_id"],)).fetchone()
    require(repo is not None, "仓库不存在", 404)
    return s, repo


def share_head(repo):
    b = repo_logic.get_branch(g.db, repo["id"], repo["default_branch"])
    if not b or not b["head_sha"]:
        return None, {}
    c = repo_logic.get_commit(g.db, repo["id"], b["head_sha"])
    return c, repo_logic.commit_manifest(g.db, c)


@app.route("/api/share/<token>")
def share_info(token):
    s, repo = resolve_share(token)
    commit, files = share_head(repo)
    owner = owner_name(g.db, repo)
    base = {"repo": {"id": repo["id"], "name": repo["name"], "description": repo["description"], "owner_name": owner},
            "permission": s["permission"], "expires_at": s["expires_at"], "path": s["path"], "created_at": s["created_at"],
            "commit": {"sha": commit["sha"], "short": commit["sha"][:8], "message": commit["message"], "author_name": commit["author_name"],
                       "created_at": commit["created_at"]} if commit else None}
    if s["path"]:
        entry = files.get(s["path"])
        require(entry is not None, "分享的文件已被删除", 404)
        data = storage.read_object(g.db, entry["hash"])
        fmt = parsers.detect_format(s["path"])
        pv = parsers.parse_preview(fmt, data, s["path"])
        base.update({"file": {"path": s["path"], "name": os.path.basename(s["path"]), "size": entry["size"], "hash": entry["hash"],
                              "format": fmt, "label": pv["label"], "kind": pv["kind"], "diff_kind": parsers.diff_kind(fmt),
                              "meta": pv["meta"], "preview": pv["preview"], "error": pv["error"]}})
    return ok(**base)


@app.route("/api/share/<token>/tree")
def share_tree(token):
    s, repo = resolve_share(token)
    require(not s["path"], "该链接只分享单个文件", 400)
    path = storage.normalize_path(request.args.get("path") or "")
    commit, files = share_head(repo)
    require(commit is not None, "仓库暂无内容", 404)
    prefix = (path + "/") if path else ""
    dirs, entries = set(), []
    for p, v in files.items():
        if prefix and not p.startswith(prefix):
            continue
        rest = p[len(prefix):]
        if "/" in rest:
            dirs.add(rest.split("/", 1)[0])
        elif rest:
            fmt = parsers.detect_format(rest)
            entries.append({"name": rest, "path": p, "type": "file", "size": v["size"], "hash": v["hash"], "format": fmt,
                            "label": parsers.format_label(fmt)})
    out = [{"name": d, "path": (prefix + d), "type": "dir"} for d in sorted(dirs)] + sorted(entries, key=lambda x: x["name"].lower())
    return ok(entries=out, path=path)


@app.route("/api/share/<token>/file")
def share_file(token):
    s, repo = resolve_share(token)
    path = s["path"] or storage.normalize_path(request.args.get("path") or "")
    require(bool(path), "缺少 path 参数")
    commit, files = share_head(repo)
    require(commit is not None, "仓库暂无内容", 404)
    entry = files.get(path)
    require(entry is not None, "文件不存在", 404)
    data = storage.read_object(g.db, entry["hash"])
    fmt = parsers.detect_format(path)
    pv = parsers.parse_preview(fmt, data, path)
    return ok(path=path, name=os.path.basename(path), size=entry["size"], hash=entry["hash"], format=fmt, label=pv["label"],
              kind=pv["kind"], diff_kind=parsers.diff_kind(fmt), meta=pv["meta"], preview=pv["preview"], parse_error=pv["error"],
              permission=s["permission"], expires_at=s["expires_at"],
              commit={"sha": commit["sha"], "short": commit["sha"][:8], "message": commit["message"], "author_name": commit["author_name"],
                      "created_at": commit["created_at"]})


@app.route("/api/share/<token>/blob")
def share_blob(token):
    s, repo = resolve_share(token)
    path = s["path"] or storage.normalize_path(request.args.get("path") or "")
    require(bool(path), "缺少 path 参数")
    download = request.args.get("download") == "1"
    if download and s["permission"] != "download":
        raise ApiError(403, "该分享链接仅允许在线查看，未开放下载")
    commit, files = share_head(repo)
    entry = files.get(path) if commit else None
    require(entry is not None, "文件不存在", 404)
    data = storage.read_object(g.db, entry["hash"])
    require(data is not None, "文件对象缺失", 500)
    fmt = parsers.detect_format(path)
    mime, name = mime_for(fmt, path)
    resp = send_file(io.BytesIO(data), mimetype=mime, as_attachment=download, download_name=name, max_age=0)
    resp.headers["Content-Disposition"] = resp.headers.get("Content-Disposition", "inline").replace("inline", "inline") if not download else resp.headers["Content-Disposition"]
    return resp


# ------------------------------------------------------------------ 同步协议（桌面客户端）

@app.route("/api/repos/<int:rid>/sync/refs")
@login_required
def sync_refs(rid):
    repo, acc = load_repo(rid, "view")
    rows = g.db.execute("SELECT name, head_sha FROM branches WHERE repo_id=?", (rid,)).fetchall()
    tags = g.db.execute("SELECT name, commit_sha FROM tags WHERE repo_id=?", (rid,)).fetchall()
    return ok(repo={"id": repo["id"], "name": repo["name"], "default_branch": repo["default_branch"],
                    "owner_name": owner_name(g.db, repo), "visibility": repo["visibility"]},
              branches={r["name"]: r["head_sha"] for r in rows}, tags={t["name"]: t["commit_sha"] for t in tags})


@app.route("/api/repos/<int:rid>/sync/commit/<sha>")
@login_required
def sync_commit(rid, sha):
    repo, acc = load_repo(rid, "view")
    c = repo_logic.get_commit(g.db, rid, sha)
    require(c is not None, "提交不存在", 404)
    return ok(commit={"sha": c["sha"], "parent_sha": c["parent_sha"], "parent2_sha": c["parent2_sha"],
                      "manifest_hash": c["manifest_hash"], "message": c["message"], "author_name": c["author_name"],
                      "created_at": c["created_at"]})


@app.route("/api/repos/<int:rid>/objects/check", methods=["POST"])
@login_required
def objects_check(rid):
    repo, acc = load_repo(rid, "view")
    hashes = body().get("hashes") or []
    require(isinstance(hashes, list) and len(hashes) <= 5000, "hashes 列表不合法")
    missing = []
    for h in hashes:
        if not isinstance(h, str) or not storage.HASH_RE.match(h) or not storage.has_object(g.db, h) or not os.path.exists(storage.obj_path(h)):
            missing.append(h)
    return ok(missing=missing)


@app.route("/api/repos/<int:rid>/objects/status/<hash>")
@login_required
def object_status(rid, hash):
    repo, acc = load_repo(rid, "view")
    require(storage.HASH_RE.match(hash) is not None, "哈希格式不合法")
    row = g.db.execute("SELECT size FROM objects WHERE hash=?", (hash,)).fetchone()
    exists = row is not None and os.path.exists(storage.obj_path(hash))
    received = 0
    tmp = os.path.join(db.TMP_DIR, hash + ".part")
    if not exists and os.path.exists(tmp):
        received = os.path.getsize(tmp)
    return ok(exists=exists, size=row["size"] if exists else received, received=received)


_upload_guard = threading.Lock()
_upload_locks = {}


def upload_lock(h):
    with _upload_guard:
        if h not in _upload_locks:
            _upload_locks[h] = threading.Lock()
        return _upload_locks[h]


@app.route("/api/repos/<int:rid>/objects/upload", methods=["POST"])
@login_required
def object_upload(rid):
    repo, acc = load_repo(rid, "write")
    h = request.args.get("hash", "")
    require(storage.HASH_RE.match(h) is not None, "哈希格式不合法")
    try:
        size = int(request.args.get("size", "0"))
        offset = int(request.args.get("offset", "0"))
    except ValueError:
        raise ApiError(400, "size / offset 不合法")
    require(0 < size <= 2 * 1024 * 1024 * 1024, "对象大小不合法（最大 2GB）")
    chunk = request.get_data(cache=False)
    existing = g.db.execute("SELECT size FROM objects WHERE hash=?", (h,)).fetchone()
    if existing and os.path.exists(storage.obj_path(h)):
        return ok(exists=True, complete=True, received=existing["size"], size=existing["size"])
    with upload_lock(h):
        g.db.execute("BEGIN IMMEDIATE")
        try:
            tmp = os.path.join(db.TMP_DIR, h + ".part")
            cur = os.path.getsize(tmp) if os.path.exists(tmp) else 0
            if offset != cur:
                g.db.rollback()
                return ok(exists=False, complete=False, received=cur, size=size, resync=True)
            if cur + len(chunk) > size:
                g.db.rollback()
                raise ApiError(400, "接收数据超过对象声明大小")
            if chunk:
                with open(tmp, "ab") as f:
                    f.write(chunk)
            new = cur + len(chunk)
            if new == size:
                hasher = hashlib.sha256()
                with open(tmp, "rb") as f:
                    for block in iter(lambda: f.read(1024 * 1024), b""):
                        hasher.update(block)
                if hasher.hexdigest() != h:
                    safe_unlink(tmp)
                    g.db.execute("DELETE FROM upload_sessions WHERE repo_id=? AND hash=?", (rid, h))
                    g.db.commit()
                    raise ApiError(422, "内容哈希校验失败，对象可能已损坏", received=0)
                storage.register_object_file(g.db, h, size, tmp)
                g.db.execute("INSERT INTO upload_sessions(repo_id,hash,size,received,user_id,updated_at) VALUES(?,?,?,?,?,?) "
                             "ON CONFLICT(repo_id,hash) DO UPDATE SET received=excluded.received, updated_at=excluded.updated_at",
                             (rid, h, size, size, g.user["id"], db.now_iso()))
                g.db.commit()
                return ok(exists=False, complete=True, received=new, size=size)
            g.db.execute("INSERT INTO upload_sessions(repo_id,hash,size,received,user_id,updated_at) VALUES(?,?,?,?,?,?) "
                         "ON CONFLICT(repo_id,hash) DO UPDATE SET size=excluded.size, received=excluded.received, updated_at=excluded.updated_at",
                         (rid, h, size, new, g.user["id"], db.now_iso()))
            g.db.commit()
            return ok(exists=False, complete=False, received=new, size=size)
        except ApiError:
            raise
        except Exception:
            g.db.rollback()
            raise


@app.route("/api/repos/<int:rid>/objects/<hash>")
@login_required
def object_download(rid, hash):
    repo, acc = load_repo(rid, "view")
    require(storage.HASH_RE.match(hash) is not None, "哈希格式不合法")
    require(storage.has_object(g.db, hash) is not None, "对象不存在", 404)
    path = storage.obj_path(hash)
    require(os.path.exists(path), "对象文件缺失", 404)
    size = os.path.getsize(path)
    rng = request.headers.get("Range")
    start, end = 0, size - 1
    status = 200
    if rng and rng.startswith("bytes="):
        m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
                end = size - 1
            if start >= size or start > end:
                return Response(status=416, headers={"Content-Range": "bytes */%d" % size})
            end = min(end, size - 1)
            status = 206
    length = end - start + 1

    def generate():
        with open(path, "rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                block = f.read(min(256 * 1024, remaining))
                if not block:
                    break
                remaining -= len(block)
                yield block

    resp = Response(generate(), status=status, mimetype="application/octet-stream", direct_passthrough=True)
    resp.headers["Content-Length"] = str(length)
    resp.headers["Accept-Ranges"] = "bytes"
    if status == 206:
        resp.headers["Content-Range"] = "bytes %d-%d/%d" % (start, end, size)
    return resp


@app.route("/api/repos/<int:rid>/push", methods=["POST"])
@login_required
def sync_push(rid):
    repo, acc = load_repo(rid, "write")
    d = body()
    branch_name = normalize_branch_name(d.get("branch") or repo["default_branch"])
    commits = d.get("commits") or []
    require(isinstance(commits, list) and len(commits) <= 500, "提交列表不合法")
    branch = repo_logic.get_branch(g.db, rid, branch_name)
    old_head = branch["head_sha"] if branch else None
    head = old_head
    pushed = 0
    try:
        g.db.execute("BEGIN IMMEDIATE")
        for c in commits:
            sha = c.get("sha") or ""
            parent = c.get("parent_sha") or None
            parent2 = c.get("parent2_sha") or None
            manifest_hash = c.get("manifest_hash") or ""
            message = c.get("message") or ""
            author_name = c.get("author_name") or ""
            created_at = c.get("created_at") or ""
            require(re.match(r"^[0-9a-f]{40}$", sha) is not None, "提交标识格式不合法")
            require(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", created_at) is not None, "提交时间格式不合法")
            require(storage.HASH_RE.match(manifest_hash) is not None, "清单哈希格式不合法")
            require(author_name == g.user["username"], "提交作者必须与当前登录用户一致")
            expected = storage.compute_commit_sha(parent, parent2, manifest_hash, author_name, created_at, message)
            require(expected == sha, "提交 %s 的校验和不匹配" % sha[:8])
            require(not repo_logic.get_commit(g.db, rid, sha), "提交 %s 已存在于仓库" % sha[:8])
            # 提交必须按“父先子后”的顺序推送：父提交需已在仓库中（或为本批次先前插入的提交）
            if parent is not None:
                require(repo_logic.get_commit(g.db, rid, parent) is not None, "父提交 %s 不存在（提交需按从旧到新的顺序推送）" % parent[:8])
            if parent2 is not None:
                require(repo_logic.get_commit(g.db, rid, parent2) is not None, "合并提交的第二父提交 %s 不存在" % parent2[:8])
            manifest = storage.load_manifest(g.db, manifest_hash)
            require(manifest is not None, "清单对象缺失：%s" % manifest_hash[:8])
            for p, v in manifest.items():
                require(isinstance(v, dict) and storage.HASH_RE.match(v.get("hash") or "") is not None, "清单内容不合法")
                require(storage.has_object(g.db, v["hash"]) and os.path.exists(storage.obj_path(v["hash"])),
                        "文件对象缺失：%s（%s）" % (v["hash"][:8], p))
                require(storage.get_object_size(g.db, v["hash"]) == v.get("size"), "对象大小与清单不一致：%s" % p)
            g.db.execute(
                "INSERT INTO commits(repo_id,sha,parent_sha,parent2_sha,manifest_hash,author_id,author_name,message,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (rid, sha, parent, parent2, manifest_hash, g.user["id"], author_name, message, created_at))
            head = sha
            pushed += 1
        if pushed == 0:
            g.db.rollback()
            return ok(head=old_head, commits=0, message="没有需要推送的提交")
        # 快进校验：推送完成后的新分支头必须包含原分支头作为祖先（普通提交 / 合并提交均适用）
        if old_head is not None and not repo_logic.is_ancestor(g.db, rid, old_head, head):
            raise ApiError(409, "非快进推送：远程分支 %s 上有本地尚未同步的提交，请先拉取合并后再推送" % branch_name,
                           reason="non-fast-forward", remote_head=old_head)
        repo_logic.set_branch_head(g.db, rid, branch_name, head)
        storage.audit(g.db, g.user, "push", repo_id=rid,
                      detail="推送 %d 个提交到 %s，分支头 %s" % (pushed, branch_name, head[:8]), ip=client_ip())
        for u in repo_reviewer_ids(repo):
            if u != g.user["id"]:
                storage.notify(g.db, [u], "push", "%s 推送了 %d 个新提交" % (g.user["username"], pushed),
                               "%s @ %s：%s" % (repo["name"], branch_name, commits[-1].get("message", "")[:80]), "/#/repos/%d/commits" % rid)
        g.db.commit()
        return ok(head=head, commits=pushed, head_commit=repo_logic.serialize_commit(repo_logic.get_commit(g.db, rid, head)))
    except ApiError:
        g.db.rollback()
        raise
    except Exception:
        g.db.rollback()
        raise


# ------------------------------------------------------------------ 管理员后台

def admin_stats():
    c = g.db
    users = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
    repos_active = c.execute("SELECT COUNT(*) n FROM repos WHERE deleted_at IS NULL").fetchone()["n"]
    repos_deleted = c.execute("SELECT COUNT(*) n FROM repos WHERE deleted_at IS NOT NULL").fetchone()["n"]
    commits = c.execute("SELECT COUNT(*) n FROM commits").fetchone()["n"]
    objects = c.execute("SELECT COUNT(*) n, COALESCE(SUM(size),0) s FROM objects").fetchone()
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    active_users = c.execute("SELECT COUNT(DISTINCT user_id) n FROM audit_logs WHERE created_at>=? AND user_id IS NOT NULL", (week_ago,)).fetchone()["n"]
    commits_7d = c.execute("SELECT COUNT(*) n FROM commits WHERE created_at>=?", (week_ago,)).fetchone()["n"]
    pushes_7d = c.execute("SELECT COUNT(*) n FROM audit_logs WHERE action='push' AND created_at>=?", (week_ago,)).fetchone()["n"]
    disk = storage.dir_size(db.OBJECTS_DIR)
    # 逻辑总量：所有提交快照引用的文件大小之和；去重节省 = 逻辑总量 - 实际对象占用
    logical = 0
    commits_by_repo = defaultdict(int)
    for row in c.execute("SELECT repo_id FROM commits").fetchall():
        commits_by_repo[row["repo_id"]] += 1
    # 预先加载清单对象大小，避免逐条解析
    man_size = dict((r["hash"], r["size"]) for r in c.execute("SELECT hash,size FROM objects").fetchall())
    seen_man = {}
    dedup_logical = 0

    def man_bytes(mh):
        if mh not in seen_man:
            m = storage.load_manifest(c, mh)
            seen_man[mh] = sum(v.get("size", 0) for v in (m or {}).values())
        return seen_man[mh]

    for r in c.execute("SELECT manifest_hash FROM commits").fetchall():
        dedup_logical += man_bytes(r["manifest_hash"])
    saved = max(0, dedup_logical - objects["s"])
    # 格式分布与仓库占用（按默认分支当前快照）
    fmt_count = defaultdict(int)
    fmt_bytes = defaultdict(int)
    repo_usage = []
    for repo in c.execute("SELECT * FROM repos WHERE deleted_at IS NULL").fetchall():
        b = repo_logic.get_branch(c, repo["id"], repo["default_branch"])
        files = {}
        if b and b["head_sha"]:
            ct = repo_logic.get_commit(c, repo["id"], b["head_sha"])
            files = repo_logic.commit_manifest(c, ct)
        total = 0
        for p, v in files.items():
            f = parsers.detect_format(p)
            fmt_count[f] += 1
            fmt_bytes[f] += v.get("size", 0)
            total += v.get("size", 0)
        repo_usage.append({"id": repo["id"], "name": repo["name"], "owner_name": owner_name(c, repo), "size": total,
                           "files": len(files), "commits": commits_by_repo.get(repo["id"], 0), "visibility": repo["visibility"]})
    repo_usage.sort(key=lambda x: x["size"], reverse=True)
    recent = c.execute("SELECT co.sha, co.message, co.author_name, co.created_at, co.repo_id, r.name AS repo_name FROM commits co JOIN repos r ON r.id=co.repo_id ORDER BY co.created_at DESC, co.id DESC LIMIT 10").fetchall()
    backups = c.execute("SELECT * FROM backups ORDER BY id DESC LIMIT 5").fetchall()
    return {
        "users": users, "repos_active": repos_active, "repos_deleted": repos_deleted, "commits": commits,
        "objects": objects["n"], "storage_logical": objects["s"], "storage_disk": disk, "dedup_saved": saved,
        "active_users_7d": active_users, "commits_7d": commits_7d, "pushes_7d": pushes_7d,
        "formats": [{"format": k, "label": parsers.format_label(k), "count": fmt_count[k], "bytes": fmt_bytes[k]} for k in sorted(fmt_count, key=lambda x: -fmt_count[x])],
        "repo_usage": repo_usage[:10],
        "recent_commits": [{"sha": r["sha"], "short": r["sha"][:8], "message": r["message"], "author_name": r["author_name"],
                            "created_at": r["created_at"], "repo_id": r["repo_id"], "repo_name": r["repo_name"]} for r in recent],
        "backups": [{"name": b["name"], "size": b["size"], "note": b["note"], "created_at": b["created_at"]} for b in backups],
        "backup_interval_hours": float(db.get_setting(c, "backup_interval_hours", backup.DEFAULT_BACKUP_INTERVAL_HOURS)),
        "last_backup_at": db.get_setting(c, "last_backup_at"),
    }


@app.route("/api/admin/stats")
@admin_required
def admin_stats_route():
    return ok(stats=admin_stats())


@app.route("/api/admin/system")
@admin_required
def admin_system():
    return ok(version=APP_VERSION, client_version=CLIENT_VERSION, uptime=int(time.time() - STARTED_AT),
              started_at=datetime.fromtimestamp(STARTED_AT).strftime("%Y-%m-%d %H:%M:%S"),
              db_size=os.path.getsize(db.DB_PATH) if os.path.exists(db.DB_PATH) else 0,
              disk=storage.dir_size(db.OBJECTS_DIR), data_dir=db.DATA_DIR,
              backup_interval_hours=float(db.get_setting(g.db, "backup_interval_hours", backup.DEFAULT_BACKUP_INTERVAL_HOURS)),
              last_backup_at=db.get_setting(g.db, "last_backup_at"), time=db.now_iso())


@app.route("/api/admin/settings", methods=["PUT"])
@admin_required
def admin_update_settings():
    d = body()
    if "backup_interval_hours" in d:
        try:
            hours = float(d["backup_interval_hours"])
        except (TypeError, ValueError):
            raise ApiError(400, "备份间隔不合法")
        require(0 < hours <= 24 * 30, "备份间隔需在 0-720 小时之间")
        db.set_setting(g.db, "backup_interval_hours", hours)
    log_action("admin.settings", detail="更新系统设置")
    return ok()


@app.route("/api/admin/users")
@admin_required
def admin_users():
    q = (request.args.get("q") or "").strip()
    sql = ("SELECT u.*, (SELECT COUNT(*) FROM repos r WHERE r.owner_type='user' AND r.owner_id=u.id AND r.deleted_at IS NULL) AS repo_count, "
           "(SELECT COUNT(*) FROM commits c WHERE c.author_id=u.id) AS commit_count FROM users u")
    args = []
    if q:
        sql += " WHERE u.username LIKE ? OR u.display_name LIKE ?"
        args += ["%" + q + "%", "%" + q + "%"]
    sql += " ORDER BY u.id"
    rows = g.db.execute(sql, args).fetchall()
    return ok(users=[{"id": r["id"], "username": r["username"], "display_name": r["display_name"] or r["username"], "email": r["email"],
                      "is_admin": bool(r["is_admin"]), "created_at": r["created_at"], "last_login_at": r["last_login_at"],
                      "repo_count": r["repo_count"], "commit_count": r["commit_count"]} for r in rows])


@app.route("/api/admin/users/<int:uid>", methods=["PUT"])
@admin_required
def admin_update_user(uid):
    u = auth.get_user(g.db, uid)
    require(u is not None, "用户不存在", 404)
    d = body()
    if "is_admin" in d:
        val = 1 if d["is_admin"] else 0
        if u["id"] == g.user["id"] and not val:
            raise ApiError(400, "不能取消自己的管理员权限")
        if not val:
            n = g.db.execute("SELECT COUNT(*) c FROM users WHERE is_admin=1").fetchone()["c"]
            require(n > 1, "系统至少需要保留一名管理员")
        g.db.execute("UPDATE users SET is_admin=? WHERE id=?", (val, uid))
    if d.get("reset_password"):
        err = auth.validate_password(d["reset_password"])
        require(err is None, err or "密码不合法")
        salt = auth.new_salt()
        g.db.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?", (auth.hash_password(d["reset_password"], salt), salt, uid))
        g.db.execute("UPDATE tokens SET revoked=1 WHERE user_id=?", (uid,))
    g.db.commit()
    log_action("admin.user.update", detail="更新用户 %s 的管理属性" % u["username"])
    return ok()


@app.route("/api/admin/repos")
@admin_required
def admin_repos():
    rows = g.db.execute("SELECT * FROM repos ORDER BY (deleted_at IS NOT NULL), updated_at DESC").fetchall()
    out = []
    for r in rows:
        d = repo_summary(g.db, r)
        d["deleted"] = bool(r["deleted_at"])
        out.append(d)
    return ok(repos=out)


@app.route("/api/admin/repos/<int:rid>/purge", methods=["DELETE"])
@admin_required
def admin_purge_repo(rid):
    repo = g.db.execute("SELECT * FROM repos WHERE id=?", (rid,)).fetchone()
    require(repo is not None, "仓库不存在", 404)
    backup.purge_repo_rows(g.db, rid)
    g.db.commit()
    log_action("admin.repo.purge", None, "管理员彻底删除仓库 %s (#%d)" % (repo["name"], rid))
    return ok()


@app.route("/api/admin/logs")
@admin_required
def admin_logs():
    action = (request.args.get("action") or "").strip()
    username = (request.args.get("username") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(200, max(1, request.args.get("per_page", 50, type=int)))
    where, args = [], []
    if action:
        where.append("action LIKE ?")
        args.append(action + "%")
    if username:
        where.append("username LIKE ?")
        args.append("%" + username + "%")
    w = (" WHERE " + " AND ".join(where)) if where else ""
    total = g.db.execute("SELECT COUNT(*) c FROM audit_logs" + w, args).fetchone()["c"]
    rows = g.db.execute("SELECT * FROM audit_logs" + w + " ORDER BY id DESC LIMIT ? OFFSET ?", args + [per_page, (page - 1) * per_page]).fetchall()
    actions = [r["action"] for r in g.db.execute("SELECT DISTINCT action FROM audit_logs ORDER BY action").fetchall()]
    return ok(logs=[dict(r) for r in rows], total=total, page=page, per_page=per_page, actions=actions)


@app.route("/api/admin/gc", methods=["POST"])
@admin_required
def admin_gc():
    referenced = set()
    man_cache = {}
    for c in g.db.execute("SELECT manifest_hash FROM commits").fetchall():
        mh = c["manifest_hash"]
        referenced.add(mh)
        if mh not in man_cache:
            man_cache[mh] = storage.load_manifest(g.db, mh) or {}
        for v in man_cache[mh].values():
            referenced.add(v["hash"])
    removed, freed = 0, 0
    for o in g.db.execute("SELECT hash, size FROM objects").fetchall():
        if o["hash"] not in referenced:
            g.db.execute("DELETE FROM objects WHERE hash=?", (o["hash"],))
            safe_unlink(storage.obj_path(o["hash"]))
            removed += 1
            freed += o["size"]
    # 清理未完成的临时上传
    for fn in os.listdir(db.TMP_DIR):
        if fn.endswith(".part"):
            safe_unlink(os.path.join(db.TMP_DIR, fn))
    g.db.execute("DELETE FROM upload_sessions WHERE hash NOT IN (SELECT hash FROM objects)")
    g.db.commit()
    log_action("admin.gc", detail="回收孤立对象 %d 个，释放 %d 字节" % (removed, freed))
    return ok(removed=removed, freed=freed)


@app.route("/api/admin/backups")
@admin_required
def admin_backups():
    rows = g.db.execute("SELECT * FROM backups ORDER BY id DESC").fetchall()
    return ok(backups=[dict(r) for r in rows], interval_hours=float(db.get_setting(g.db, "backup_interval_hours", backup.DEFAULT_BACKUP_INTERVAL_HOURS)),
              last_backup_at=db.get_setting(g.db, "last_backup_at"))


@app.route("/api/admin/backup", methods=["POST"])
@admin_required
def admin_create_backup():
    note = storage.clean_text(body().get("note"), 100) or "手动备份"
    row = backup.create_backup(g.db, note)
    log_action("admin.backup", detail="创建备份 %s（%d 字节）" % (row["name"], row["size"]))
    return ok(backup={"name": row["name"], "size": row["size"], "note": row["note"], "created_at": row["created_at"]})


@app.route("/api/admin/restore", methods=["POST"])
@admin_required
def admin_restore():
    name = body().get("name") or ""
    try:
        backup.restore_backup(g.db, name)
    except FileNotFoundError as e:
        raise ApiError(404, str(e))
    except Exception as e:
        raise ApiError(400, "恢复失败：%s" % str(e)[:160])
    storage.audit(g.db, g.user, "admin.restore", detail="从备份 %s 恢复数据库" % os.path.basename(name), ip=client_ip())
    g.db.commit()
    return ok(message="已从备份恢复：%s" % os.path.basename(name))


# ------------------------------------------------------------------ 桌面客户端版本与下载

@app.route("/api/client/version")
def client_version():
    exe = os.path.join(DESKTOP_DIR, "dist", "DocHubClient.exe")
    return ok(version=CLIENT_VERSION, download_url="/api/client/download", available=os.path.exists(exe),
              notes="支持克隆、初始化、文件监控、暂存提交、推送、拉取、冲突处理、断点续传与自动更新检查。")


@app.route("/api/client/download")
def client_download():
    exe = os.path.join(DESKTOP_DIR, "dist", "DocHubClient.exe")
    if not os.path.exists(exe):
        raise ApiError(404, "客户端安装包尚未构建，请先运行 desktop/build.bat")
    return send_file(exe, as_attachment=True, download_name="DocHubClient-%s.exe" % CLIENT_VERSION)


def start_background():
    backup.BackupScheduler().start()


if __name__ == "__main__":
    db.init_db()
    start_background()
    port = int(os.environ.get("DOCHUB_PORT", "8686"))
    host = os.environ.get("DOCHUB_HOST", "0.0.0.0")
    print("DocHub 服务启动：http://127.0.0.1:%d  数据目录：%s" % (port, db.DATA_DIR))
    app.run(host=host, port=port, threaded=True, debug=False, use_reloader=False)
