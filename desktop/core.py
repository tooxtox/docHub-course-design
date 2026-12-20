# -*- coding: utf-8 -*-
"""DocHub 桌面客户端核心库（不依赖 GUI）：本地仓库、文件监控、暂存提交、推送、拉取、三方合并、冲突处理、断点续传。"""
import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timezone

import requests

APP_VERSION = "1.0.0"
CHUNK_SIZE = 256 * 1024          # 上传分块大小
MAX_RETRIES = 3
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".dochub")
IGNORED_NAMES = {".docgit", "Thumbs.db", ".DS_Store", "desktop.ini"}


class ApiError(Exception):
    def __init__(self, status, message, data=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.data = data or {}


class NetworkError(Exception):
    pass


class SyncConflict(Exception):
    """push 时发现远程分支有本地未包含的提交。"""
    def __init__(self, message, remote_head=None, reason="non-fast-forward"):
        super().__init__(message)
        self.remote_head = remote_head or ""
        self.reason = reason


# ------------------------------------------------------------------ 全局设置

def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_settings():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    p = os.path.join(CONFIG_DIR, "settings.json")
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"server": "http://127.0.0.1:8686", "token": "", "username": "", "display_name": "", "cache_dir": ""}


def save_settings(s):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(os.path.join(CONFIG_DIR, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


# ------------------------------------------------------------------ HTTP 封装

def api_call(server, method, path, token=None, json_body=None, params=None, data=None, headers=None, timeout=30,
             stream=False, raw=False):
    url = server.rstrip("/") + path
    h = dict(headers or {})
    if token:
        h["Authorization"] = "Bearer " + token
    try:
        resp = requests.request(method, url, json=json_body, params=params, data=data, headers=h, timeout=timeout, stream=stream)
    except requests.RequestException as e:
        raise NetworkError("无法连接服务器：%s" % str(e)[:120])
    if raw:
        return resp
    try:
        payload = resp.json()
    except ValueError:
        payload = {}
    if resp.status_code >= 400:
        raise ApiError(resp.status_code, payload.get("error") or ("请求失败（%d）" % resp.status_code), payload)
    return payload


def login(server, username, password):
    server = server.rstrip("/")
    r = api_call(server, "POST", "/api/auth/login", json_body={"username": username, "password": password})
    return r["token"], r["user"]


def login_with_token(server, token):
    server = server.rstrip("/")
    r = api_call(server, "GET", "/api/me", token=token)
    return r["user"]


def register(server, username, password, display_name=""):
    server = server.rstrip("/")
    r = api_call(server, "POST", "/api/auth/register", json_body={"username": username, "password": password, "display_name": display_name or username})
    return r["token"], r["user"]


def list_remote_repos(server, token):
    return api_call(server, "GET", "/api/repos", token=token, params={"scope": "all"})["repos"]


def create_remote_repo(server, token, name, description="", visibility="private", init_readme=True):
    return api_call(server, "POST", "/api/repos", token=token,
                    json_body={"name": name, "description": description, "visibility": visibility, "init_readme": init_readme})["repo"]


def check_client_update(server):
    """自动检查更新：比较服务端发布的客户端版本号。"""
    try:
        info = api_call(server.rstrip("/"), "GET", "/api/client/version", timeout=8)
    except Exception as e:
        return {"available": False, "error": str(e)}
    remote = info.get("version") or "0"
    newer = _ver_tuple(remote) > _ver_tuple(APP_VERSION)
    return {"available": newer, "remote_version": remote, "current_version": APP_VERSION,
            "download_url": (server.rstrip("/") + info.get("download_url", "")), "notes": info.get("notes", ""),
            "exe_ready": info.get("available", False)}


def _ver_tuple(v):
    out = []
    for part in str(v).split("."):
        try:
            out.append(int(part))
        except ValueError:
            out.append(0)
    return tuple(out + [0] * (3 - len(out)))


# ------------------------------------------------------------------ 本地仓库对象层

class Repo:
    """一个受管本地仓库目录。元数据位于 <dir>/.docgit 下。"""

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.dotgit = os.path.join(self.path, ".docgit")
        self.objects_dir = os.path.join(self.dotgit, "objects")
        self.commits_dir = os.path.join(self.dotgit, "commits")
        self.config = self._read_json("config.json", {})
        self.state = self._read_json("state.json", {"head": None, "remote_head": None})
        self._mtime_cache = self._read_json("mtime_cache.json", {})
        self._cache_dirty = False

    # ---- 基础读写
    def _read_json(self, name, default):
        p = os.path.join(self.dotgit, name)
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return default
        return default

    def _write_json(self, name, obj):
        os.makedirs(self.dotgit, exist_ok=True)
        p = os.path.join(self.dotgit, name)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)

    def _write_json_atomic(self, name, obj):
        self._write_json(name, obj)

    def save_state(self):
        self._write_json("state.json", self.state)

    def save_config(self):
        self._write_json("config.json", self.config)

    def flush_mtime_cache(self):
        if self._cache_dirty:
            self._write_json("mtime_cache.json", self._mtime_cache)
            self._cache_dirty = False

    @property
    def server(self):
        return self.config.get("server", "")

    @property
    def repo_id(self):
        return self.config.get("repo_id")

    @property
    def branch(self):
        return self.config.get("branch") or "main"

    # ---- 本地对象库（内容寻址）
    def obj_path(self, h):
        return os.path.join(self.objects_dir, h[:2], h)

    def has_object(self, h):
        return os.path.exists(self.obj_path(h))

    def put_object(self, data):
        h = hashlib.sha256(data).hexdigest()
        p = self.obj_path(h)
        if not os.path.exists(p):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp%d" % os.getpid()
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, p)
        return h, len(data)

    def get_object(self, h):
        p = self.obj_path(h)
        if not os.path.exists(p):
            return None
        with open(p, "rb") as f:
            return f.read()

    # ---- 清单
    def put_manifest(self, files):
        clean = {p: {"hash": v["hash"], "size": int(v["size"])} for p, v in sorted(files.items())}
        data = json.dumps({"files": clean, "version": 1}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        h, _ = self.put_object(data)
        return h

    def get_manifest(self, manifest_hash):
        if not manifest_hash:
            return {}
        raw = self.get_object(manifest_hash)
        if raw is None:
            return None
        return json.loads(raw.decode("utf-8"))["files"]

    # ---- 提交
    def commit_path(self, sha):
        return os.path.join(self.commits_dir, sha + ".json")

    def get_commit(self, sha):
        if not sha:
            return None
        p = self.commit_path(sha)
        if not os.path.exists(p):
            return None
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
        return None

    def save_commit(self, c):
        os.makedirs(self.commits_dir, exist_ok=True)
        self._write_json(os.path.join("commits", c["sha"] + ".json"), c)

    def head_commit(self):
        return self.get_commit(self.state.get("head"))

    def head_manifest(self):
        c = self.head_commit()
        if not c:
            return {}
        return self.get_manifest(c["manifest_hash"]) or {}

    def create_commit(self, files, message, author_name, parent_sha=None, parent2_sha=None, created_at=None, sha=None):
        manifest_hash = self.put_manifest(files)
        created_at = created_at or now_iso()
        if not sha:
            payload = "\n".join([parent_sha or "", parent2_sha or "", manifest_hash, author_name, created_at, message or ""])
            sha = hashlib.sha1(payload.encode("utf-8")).hexdigest()
        c = {"sha": sha, "parent_sha": parent_sha, "parent2_sha": parent2_sha, "manifest_hash": manifest_hash,
             "message": message or "", "author_name": author_name, "created_at": created_at}
        self.save_commit(c)
        return c

    def commit_manifest(self, c):
        if not c:
            return {}
        return self.get_manifest(c["manifest_hash"]) or {}

    # ---- 祖先 / 合并基（基于本地已有的提交记录）
    def ancestry(self, sha):
        out = set()
        stack = [sha] if sha else []
        while stack:
            s = stack.pop()
            if not s or s in out:
                continue
            c = self.get_commit(s)
            if not c:
                continue
            out.add(s)
            if c.get("parent_sha"):
                stack.append(c["parent_sha"])
            if c.get("parent2_sha"):
                stack.append(c["parent2_sha"])
        return out

    def is_ancestor(self, anc, sha):
        if not anc:
            return True
        if not sha:
            return False
        return anc == sha or anc in self.ancestry(sha)

    def merge_base(self, sha1, sha2):
        if not sha1 or not sha2:
            return None
        anc1 = self.ancestry(sha1)
        queue, seen = [sha2], set()
        while queue:
            nxt = []
            for s in queue:
                if s in seen:
                    continue
                seen.add(s)
                if s in anc1:
                    return s
                c = self.get_commit(s)
                if not c:
                    continue
                if c.get("parent_sha"):
                    nxt.append(c["parent_sha"])
                if c.get("parent2_sha"):
                    nxt.append(c["parent2_sha"])
            queue = nxt
        return None

    def count_between(self, anc, sha):
        """anc 到 sha 之间的提交数（沿第一父链）。"""
        n, cur, seen = 0, sha, set()
        while cur and cur != anc and cur not in seen:
            seen.add(cur)
            n += 1
            c = self.get_commit(cur)
            if not c:
                break
            cur = c.get("parent_sha")
        return n

    def local_history(self, limit=100):
        out, cur, seen = [], self.state.get("head"), set()
        while cur and cur not in seen and len(out) < limit:
            seen.add(cur)
            c = self.get_commit(cur)
            if not c:
                break
            out.append(c)
            cur = c.get("parent_sha")
        return out

    # ---- 工作区扫描
    def _hash_file(self, full, rel):
        st = os.stat(full)
        key = [st.st_mtime_ns, st.st_size]
        cached = self._mtime_cache.get(rel)
        if cached and cached[0] == key[0] and cached[1] == key[1]:
            return cached[2], st.st_size
        h = hashlib.sha256()
        with open(full, "rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
        digest = h.hexdigest()
        self._mtime_cache[rel] = [key[0], key[1], digest]
        self._cache_dirty = True
        return digest, st.st_size

    def work_files(self):
        """扫描工作目录，返回 {相对路径: (sha256, size)} 与 {相对路径: 绝对路径}。"""
        result, full_map = {}, {}
        for root, dirs, files in os.walk(self.path):
            dirs[:] = [d for d in dirs if d not in IGNORED_NAMES]
            for fn in files:
                if fn in IGNORED_NAMES or fn.endswith(".tmp") or fn.endswith(".local-conflict"):
                    continue
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, self.path).replace("\\", "/")
                try:
                    digest, size = self._hash_file(full, rel)
                except OSError:
                    continue
                result[rel], full_map[rel] = (digest, size), full
        return result, full_map

    def scan_changes(self):
        """对比 HEAD 清单与工作区，返回 [{path, status:'A'|'M'|'D', size}]。"""
        head = self.head_manifest()
        work, _ = self.work_files()
        out = []
        for p in sorted(set(head) | set(work)):
            hh = (head.get(p) or {}).get("hash")
            wh = work.get(p, (None, 0))[0]
            if hh == wh:
                continue
            status = "A" if hh is None else ("D" if wh is None else "M")
            size = work.get(p, (None, (head.get(p) or {}).get("size", 0)))[1]
            out.append({"path": p, "status": status, "size": size})
        return out


# ------------------------------------------------------------------ 仓库发现

def find_repo(path):
    """在给定目录或其上级查找受管仓库根目录。"""
    path = os.path.abspath(path)
    cur = path
    while True:
        if os.path.isdir(os.path.join(cur, ".docgit")):
            return Repo(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


# ------------------------------------------------------------------ 克隆 / 初始化

def _fetch_commit(repo, sha, token, progress=None):
    """确保某提交及其清单、全部 blob 已在本地；递归拉取父提交。返回提交记录。"""
    c = repo.get_commit(sha)
    if c:
        return c
    data = api_call(repo.server, "GET", "/api/repos/%d/sync/commit/%s" % (repo.repo_id, sha), token=token)["commit"]
    repo.save_commit(data)
    _ensure_object(repo, data["manifest_hash"], token, progress)
    manifest = repo.get_manifest(data["manifest_hash"]) or {}
    for p, v in manifest.items():
        _ensure_object(repo, v["hash"], token, progress)
    for parent in (data.get("parent_sha"), data.get("parent2_sha")):
        if parent and not repo.get_commit(parent):
            try:
                _fetch_commit(repo, parent, token, progress)
            except ApiError as e:
                if e.status != 404:
                    raise
    return data


def _ensure_object(repo, h, token, progress=None, _retries=MAX_RETRIES):
    """下载对象（含断点续传与失败重试）。"""
    final = repo.obj_path(h)
    if os.path.exists(final):
        return
    os.makedirs(os.path.dirname(final), exist_ok=True)
    part = final + ".part"
    last_err = None
    for attempt in range(_retries + 1):
        try:
            offset = os.path.getsize(part) if os.path.exists(part) else 0
            headers = {"Authorization": "Bearer " + token}
            if offset > 0:
                headers["Range"] = "bytes=%d-" % offset
            url = "%s/api/repos/%d/objects/%s" % (repo.server.rstrip("/"), repo.repo_id, h)
            with requests.get(url, headers=headers, stream=True, timeout=60) as r:
                if r.status_code == 416:
                    # 本地已有完整数据，或需从头开始
                    os.remove(part)
                    continue
                if r.status_code >= 400:
                    raise ApiError(r.status_code, "下载对象失败：HTTP %d" % r.status_code)
                mode = "ab" if (offset > 0 and r.status_code == 206) else "wb"
                if progress:
                    progress("下载对象 %s…" % h[:8])
                with open(part, mode) as f:
                    for block in r.iter_content(128 * 1024):
                        if block:
                            f.write(block)
            # 校验完整性
            hasher = hashlib.sha256()
            with open(part, "rb") as f:
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    hasher.update(block)
            if hasher.hexdigest() != h:
                os.remove(part)
                last_err = "对象 %s 校验失败" % h[:8]
                continue
            os.replace(part, final)
            return
        except (requests.RequestException, NetworkError, OSError) as e:
            last_err = str(e)
            time.sleep(0.4 * (attempt + 1))
    raise NetworkError("对象 %s 下载失败：%s" % (h[:8], last_err))


def _prune_empty_dirs(root, d):
    root = os.path.abspath(root)
    d = os.path.abspath(d)
    while d.startswith(root) and d != root:
        try:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
            else:
                break
        except OSError:
            break
        d = os.path.dirname(d)


def clone(server, repo_id, dest, token, branch=None, progress=None, user=None):
    """克隆远程仓库到本地目录。"""
    server = server.rstrip("/")
    dest = os.path.abspath(dest)
    if os.path.exists(dest) and os.listdir(dest) and not os.path.isdir(os.path.join(dest, ".docgit")):
        raise ValueError("目标目录非空：%s" % dest)
    refs = api_call(server, "GET", "/api/repos/%d/sync/refs" % repo_id, token=token)
    branch = branch or refs["repo"]["default_branch"]
    os.makedirs(os.path.join(dest, ".docgit"), exist_ok=True)
    repo = Repo(dest)
    repo.config = {"repo_id": repo_id, "name": refs["repo"]["name"], "owner": refs["repo"]["owner_name"],
                   "branch": branch, "server": server, "user": user or "", "created_at": now_iso()}
    repo.save_config()
    remote_head = refs["branches"].get(branch)
    repo.state = {"head": None, "remote_head": None}
    if remote_head:
        if progress:
            progress("正在拉取提交与文件对象…")
        head = _fetch_commit(repo, remote_head, token, progress)
        manifest = repo.commit_manifest(head)
        _apply_manifest_to_workdir(repo, manifest, {}, delete_missing=False)
        repo.state = {"head": remote_head, "remote_head": remote_head, "last_sync_at": now_iso()}
    else:
        repo.state = {"head": None, "remote_head": None, "last_sync_at": now_iso()}
    repo.save_state()
    repo.flush_mtime_cache()
    return repo


def init_repo(server, repo_id, directory, token, branch=None, progress=None, user=None):
    """把本地已有文件夹初始化为受管目录并绑定远程仓库（不覆盖本地文件）。"""
    server = server.rstrip("/")
    directory = os.path.abspath(directory)
    if os.path.isdir(os.path.join(directory, ".docgit")):
        raise ValueError("该目录已经是受管仓库")
    os.makedirs(directory, exist_ok=True)
    refs = api_call(server, "GET", "/api/repos/%d/sync/refs" % repo_id, token=token)
    branch = branch or refs["repo"]["default_branch"]
    os.makedirs(os.path.join(directory, ".docgit"), exist_ok=True)
    repo = Repo(directory)
    repo.config = {"repo_id": repo_id, "name": refs["repo"]["name"], "owner": refs["repo"]["owner_name"],
                   "branch": branch, "server": server, "user": user or "", "created_at": now_iso()}
    repo.save_config()
    remote_head = refs["branches"].get(branch)
    repo.state = {"head": None, "remote_head": None}
    if remote_head:
        _fetch_commit(repo, remote_head, token, progress)
        manifest = repo.commit_manifest(repo.get_commit(remote_head))
        # 补全本地缺失的远程文件；本地已存在的文件一律保留（随后作为修改展示）
        for pth, v in manifest.items():
            full = os.path.join(directory, pth.replace("/", os.sep))
            if not os.path.exists(full):
                data = repo.get_object(v["hash"])
                if data is not None:
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    with open(full, "wb") as fh:
                        fh.write(data)
        repo.state = {"head": remote_head, "remote_head": remote_head, "last_sync_at": now_iso()}
    else:
        repo.state = {"head": None, "remote_head": remote_head, "last_sync_at": now_iso()}
    repo.save_state()
    repo.flush_mtime_cache()
    return repo


# ------------------------------------------------------------------ 暂存区与本地提交

def commit_selected(repo, paths, message, author_name):
    """把勾选的文件（暂存区）按当前工作区内容生成一次本地提交。"""
    paths = [p.replace("\\", "/") for p in paths]
    if not paths:
        raise ValueError("请先勾选要提交的文件")
    message = (message or "").strip()
    if not message:
        raise ValueError("请填写提交说明")
    changes = {c["path"]: c for c in repo.scan_changes()}
    target = [p for p in paths if p in changes]
    if not target:
        raise ValueError("勾选的文件相对当前版本没有变化")
    files = dict(repo.head_manifest())
    _, full_map = repo.work_files()
    for p in target:
        ch = changes[p]
        if ch["status"] == "D":
            files.pop(p, None)
        else:
            full = full_map.get(p)
            if not full or not os.path.exists(full):
                continue
            with open(full, "rb") as f:
                data = f.read()
            h, size = repo.put_object(data)
            files[p] = {"hash": h, "size": size}
    parent = repo.state.get("head")
    parent_commit = repo.head_commit()
    if parent_commit and files == repo.commit_manifest(parent_commit):
        raise ValueError("所选内容与当前版本一致，没有产生变更")
    c = repo.create_commit(files, message, author_name, parent_sha=parent)
    repo.state["head"] = c["sha"]
    repo.save_state()
    return c


# ------------------------------------------------------------------ 断点续传上传

def _upload_object(repo, h, data, token, progress=None, on_fail_once=False):
    """分块上传对象；支持从服务器已接收的偏移处续传，失败自动重试。"""
    rid = repo.repo_id
    server = repo.server
    size = len(data)
    status = api_call(server, "GET", "/api/repos/%d/objects/status/%s" % (rid, h), token=token)
    if status.get("exists"):
        return
    offset = int(status.get("received") or 0)
    attempts = 0
    injected = False
    while offset < size:
        chunk = data[offset:offset + CHUNK_SIZE]
        try:
            params = {"hash": h, "offset": offset, "size": size}
            r = api_call(server, "POST", "/api/repos/%d/objects/upload" % rid, token=token, params=params,
                         data=chunk, headers={"Content-Type": "application/octet-stream"}, timeout=60)
            if r.get("complete"):
                return
            if r.get("resync"):
                offset = int(r.get("received") or 0)
            else:
                offset = int(r.get("received") or (offset + len(chunk)))
            if progress:
                progress("上传 %s  %d%%" % (h[:8], int(offset * 100 / max(1, size))))
            if on_fail_once and not injected and offset > 0 and offset < size:
                # 测试钩子：模拟网络中断，验证下一次请求能从断点继续
                injected = True
                raise requests.ConnectionError("simulated network drop")
        except requests.RequestException as e:
            attempts += 1
            if attempts > MAX_RETRIES:
                raise NetworkError("上传对象 %s 失败：%s" % (h[:8], str(e)[:80]))
            time.sleep(0.3 * attempts)
            st = api_call(server, "GET", "/api/repos/%d/objects/status/%s" % (rid, h), token=token)
            if st.get("exists"):
                return
            offset = int(st.get("received") or 0)
    return


def push(repo, token, author_name=None, progress=None, on_fail_once=False):
    """推送本地领先的提交到服务器；若远程已有新提交则抛出 SyncConflict。"""
    rid = repo.repo_id
    refs = api_call(repo.server, "GET", "/api/repos/%d/sync/refs" % rid, token=token)
    remote_head = refs["branches"].get(repo.branch)
    local_head = repo.state.get("head")
    if not local_head:
        return {"pushed": 0, "head": remote_head, "message": "没有可推送的提交"}
    if local_head == remote_head:
        repo.state["remote_head"] = remote_head
        repo.save_state()
        return {"pushed": 0, "head": local_head, "message": "已是最新，无需推送"}
    # 远程分支头必须已被本地包含（是 local_head 的祖先），否则需先 pull
    if remote_head is not None and not repo.get_commit(remote_head):
        raise SyncConflict("远程分支 %s 上有本地尚未同步的提交，请先拉取" % repo.branch, remote_head=remote_head)
    if remote_head is not None and not repo.is_ancestor(remote_head, local_head):
        raise SyncConflict("本地与远程已分叉，请先拉取并合并", remote_head=remote_head)
    # 收集需要推送的提交：本地可达但远程不可达的提交，按父先子后的拓扑顺序排列
    remote_anc = repo.ancestry(remote_head) if remote_head else set()
    commits, visited = [], set()

    def _visit(sha):
        if not sha or sha in visited or sha in remote_anc:
            return
        c = repo.get_commit(sha)
        if not c:
            raise SyncConflict("本地缺少提交记录 %s，请先拉取" % sha[:8], remote_head=remote_head or "")
        visited.add(sha)
        for p in (c.get("parent_sha"), c.get("parent2_sha")):
            if p and p not in remote_anc:
                _visit(p)
        commits.append(c)

    _visit(local_head)
    if not commits:
        repo.state["remote_head"] = remote_head
        repo.save_state()
        return {"pushed": 0, "head": local_head, "message": "已是最新，无需推送"}
    # 收集对象：提交清单 + 清单引用的全部 blob
    needed = []
    seen_obj = set()
    for c in commits:
        for h in [c["manifest_hash"]] + [v["hash"] for v in (repo.get_manifest(c["manifest_hash"]) or {}).values()]:
            if h not in seen_obj and not repo.has_object(h):
                raise NetworkError("本地对象缺失：%s" % h[:8])
            if h not in seen_obj:
                seen_obj.add(h)
                needed.append(h)
    missing = api_call(repo.server, "POST", "/api/repos/%d/objects/check" % rid, token=token, json_body={"hashes": needed})["missing"]
    if progress:
        progress("需要上传 %d 个对象…" % len(missing))
    for i, h in enumerate(missing):
        data = repo.get_object(h)
        if data is None:
            raise NetworkError("本地对象缺失：%s" % h[:8])
        _upload_object(repo, h, data, token, progress, on_fail_once=on_fail_once)
        if progress:
            progress("已上传 %d/%d 个对象" % (i + 1, len(missing)))
    payload = {"branch": repo.branch, "commits": commits}
    try:
        r = api_call(repo.server, "POST", "/api/repos/%d/push" % rid, token=token, json_body=payload, timeout=60)
    except ApiError as e:
        if e.status == 409 and e.data.get("reason") == "non-fast-forward":
            raise SyncConflict(e.message, remote_head=e.data.get("remote_head"))
        raise
    repo.state["remote_head"] = r["head"]
    repo.state["last_sync_at"] = now_iso()
    repo.save_state()
    return {"pushed": r.get("commits", len(commits)), "head": r["head"], "message": "已推送 %d 个提交" % r.get("commits", len(commits))}


# ------------------------------------------------------------------ 拉取、合并与冲突处理

def _three_way(base, ours, theirs):
    merged, conflicts = {}, []
    for p in sorted(set(base) | set(ours) | set(theirs)):
        b = (base.get(p) or {}).get("hash")
        o = (ours.get(p) or {}).get("hash")
        t = (theirs.get(p) or {}).get("hash")
        if o == t:
            if o:
                merged[p] = ours[p]
        elif o == b:
            if t:
                merged[p] = theirs[p]
        elif t == b:
            if o:
                merged[p] = ours[p]
        else:
            conflicts.append({"path": p, "base_hash": b, "ours_hash": o, "theirs_hash": t})
            if o:
                merged[p] = ours[p]
            else:
                merged[p] = theirs[p]
    return merged, conflicts


def fetch_remote_state(repo, token):
    """获取远程分支头并更新本地记录的 remote_head。返回远程头 SHA。"""
    refs = api_call(repo.server, "GET", "/api/repos/%d/sync/refs" % repo.repo_id, token=token)
    if repo.branch not in refs["branches"]:
        raise ApiError(404, "远程仓库不存在分支 %s" % repo.branch)
    remote_head = refs["branches"][repo.branch]
    repo.state["remote_head"] = remote_head
    repo.save_state()
    return remote_head


def pull(repo, token, progress=None):
    """拉取远程更新。

    返回 dict：
      {'result': 'up-to-date' | 'ahead' | 'behind' | 'fast-forward' | 'merged' | 'conflict', ...}
    发生冲突时不改动工作区与 HEAD，返回 conflict 描述，交给 resolve_conflicts() 处理。
    """
    remote_head = fetch_remote_state(repo, token)
    local_head = repo.state.get("head")
    if not remote_head:
        return {"result": "up-to-date", "head": local_head}
    if local_head == remote_head:
        return {"result": "up-to-date", "head": local_head}
    if progress:
        progress("正在获取远程提交…")
    _fetch_commit(repo, remote_head, token, progress)
    if not local_head:
        remote_m = repo.commit_manifest(repo.get_commit(remote_head))
        _apply_manifest_to_workdir(repo, remote_m, {}, delete_missing=False)
        repo.state["head"] = remote_head
        repo.state["remote_head"] = remote_head
        repo.save_state()
        return {"result": "fast-forward", "head": remote_head, "applied": len(remote_m), "ahead": 0, "behind": 0}
    ours_m = repo.head_manifest()
    theirs_m = repo.commit_manifest(repo.get_commit(remote_head))
    dirty = {c["path"]: c for c in repo.scan_changes()}

    if repo.is_ancestor(local_head, remote_head):
        # 本地落后且没有本地新提交：快进
        changed = [p for p in set(ours_m) | set(theirs_m) if (ours_m.get(p) or {}).get("hash") != (theirs_m.get(p) or {}).get("hash")]
        files = []
        for p in sorted(changed):
            if p in dirty:
                files.append({"path": p, "reason": "dirty-vs-remote", "ours_hash": (ours_m.get(p) or {}).get("hash"),
                              "theirs_hash": (theirs_m.get(p) or {}).get("hash"), "base_hash": (ours_m.get(p) or {}).get("hash"),
                              "dirty_status": dirty[p]["status"]})
        if files:
            return {"result": "conflict", "type": "ff", "remote_head": remote_head, "local_head": local_head, "files": files}
        applied = _apply_manifest_to_workdir(repo, theirs_m, ours_m)
        repo.state["head"] = remote_head
        repo.state["remote_head"] = remote_head
        repo.state["last_sync_at"] = now_iso()
        repo.save_state()
        repo.flush_mtime_cache()
        return {"result": "fast-forward", "head": remote_head, "applied": len(applied), "ahead": 0, "behind": 0}

    if repo.is_ancestor(remote_head, local_head):
        return {"result": "ahead", "head": local_head, "remote_head": remote_head,
                "ahead": len(repo.ancestry(local_head) - repo.ancestry(remote_head)), "behind": 0}

    # 分叉：需要三方合并
    base_sha = repo.merge_base(local_head, remote_head)
    base_m = repo.commit_manifest(repo.get_commit(base_sha)) if base_sha else {}
    merged, conflicts = _three_way(base_m, ours_m, theirs_m)
    conflict_map = {c["path"]: c for c in conflicts}
    changed_remote = {p for p in set(base_m) | set(theirs_m) if (base_m.get(p) or {}).get("hash") != (theirs_m.get(p) or {}).get("hash")}
    files = []
    for c in conflicts:
        reason = "both-modified"
        o, t, b = c["ours_hash"], c["theirs_hash"], c["base_hash"]
        if o is None and t is not None:
            reason = "modify-delete"      # 本地删除、远程修改
        elif o is not None and t is None:
            reason = "delete-modify"      # 本地修改、远程删除
        elif b is None:
            reason = "both-added"
        files.append(dict(c, reason=reason))
    # 未提交的本地修改与远程改动重叠，也视为冲突
    for p in sorted(changed_remote & set(dirty)):
        if p in conflict_map:
            continue
        files.append({"path": p, "reason": "dirty-vs-remote", "ours_hash": (ours_m.get(p) or {}).get("hash"),
                      "theirs_hash": (theirs_m.get(p) or {}).get("hash"), "base_hash": (base_m.get(p) or {}).get("hash"),
                      "dirty_status": dirty[p]["status"]})
    if files:
        return {"result": "conflict", "type": "merge", "remote_head": remote_head, "local_head": local_head,
                "base": base_sha, "files": files, "_merged": merged}
    # 无冲突：自动生成合并提交
    merge_c = _finalize_merge(repo, merged, local_head, remote_head, repo.config.get("user"))
    return {"result": "merged", "head": merge_c["sha"], "applied": len(changed_remote), "conflicts": [],
            "ahead": 1, "behind": 0}


def _finalize_merge(repo, merged_manifest, local_head, remote_head, author_name=None):
    ours_m = repo.head_manifest()
    _apply_manifest_to_workdir(repo, merged_manifest, ours_m)
    author = author_name or repo.config.get("user") or ""
    if not author:
        last = repo.head_commit()
        author = last["author_name"] if last else "unknown"
    c = repo.create_commit(merged_manifest, "合并远程分支 %s 的更新" % repo.branch, author,
                           parent_sha=local_head, parent2_sha=remote_head)
    repo.state["head"] = c["sha"]
    repo.state["remote_head"] = remote_head
    repo.state["last_sync_at"] = now_iso()
    repo.save_state()
    repo.flush_mtime_cache()
    return c


def resolve_conflicts(repo, conflict, decisions, author_name):
    """按用户选择处理拉取冲突。decisions: {path: 'local' | 'remote' | 'manual'}

    - local ：保留本地内容（已提交的本地版本进入合并清单；未提交的本地修改保持为工作区修改）
    - remote：采用远程版本
    - manual：把远程版本写入正式文件、本地版本另存为 <文件名>.local-conflict，供人工合并后重新提交
    """
    rtype = conflict.get("type")
    local_head = repo.state.get("head")
    remote_head = conflict["remote_head"]
    ours_m = repo.head_manifest()
    theirs_m = repo.commit_manifest(repo.get_commit(remote_head))
    missing = [f["path"] for f in conflict["files"] if decisions.get(f["path"]) not in ("local", "remote", "manual")]
    if missing:
        raise ValueError("以下冲突文件尚未选择处理方式：%s" % "、".join(missing))

    def full_of(p):
        return os.path.join(repo.path, p.replace("/", os.sep))

    def write_theirs(p):
        th = (theirs_m.get(p) or {}).get("hash")
        full = full_of(p)
        if th is None:
            if os.path.exists(full):
                os.remove(full)
                _prune_empty_dirs(repo.path, os.path.dirname(full))
            return None
        data = repo.get_object(th)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as fh:
            fh.write(data)
        return th

    def save_local_copy(p, from_disk=False):
        """人工合并：把本地版本另存为 .local-conflict，返回另存后的相对路径。"""
        full = full_of(p)
        copy_path = full + ".local-conflict"
        data = None
        if from_disk and os.path.exists(full):
            with open(full, "rb") as fh:
                data = fh.read()
        else:
            oh = (ours_m.get(p) or {}).get("hash")
            data = repo.get_object(oh) if oh else None
        if data is None:
            return None
        os.makedirs(os.path.dirname(copy_path), exist_ok=True)
        with open(copy_path, "wb") as fh:
            fh.write(data)
        return os.path.relpath(copy_path, repo.path).replace("\\", "/")

    if rtype == "ff":
        # 快进但工作区有未提交修改与远程冲突：不产生合并提交，只推进追踪头并让选择生效
        for f in conflict["files"]:
            p, d = f["path"], decisions[f["path"]]
            if d == "local":
                continue  # 工作区文件保持本地内容，之后显示为“已修改”
            if d == "remote":
                write_theirs(p)
            elif d == "manual":
                save_local_copy(p, from_disk=True)
                write_theirs(p)
        applied = _apply_manifest_to_workdir(repo, theirs_m, ours_m, skip=set(decisions.keys()))
        repo.state["head"] = remote_head
        repo.state["remote_head"] = remote_head
        repo.state["last_sync_at"] = now_iso()
        repo.save_state()
        repo.flush_mtime_cache()
        return {"result": "resolved", "head": remote_head, "merge": False, "files": conflict["files"], "applied": len(applied),
                "manual_copies": [f["path"] + ".local-conflict" for f in conflict["files"] if decisions[f["path"]] == "manual"]}

    # merge 类型：重建合并清单，应用用户决策
    base_sha = conflict.get("base")
    base_m = repo.commit_manifest(repo.get_commit(base_sha)) if base_sha else {}
    merged, _ = _three_way(base_m, ours_m, theirs_m)
    manual_copies = []
    for f in conflict["files"]:
        p, d = f["path"], decisions[f["path"]]
        is_dirty = f.get("reason") == "dirty-vs-remote"
        full = full_of(p)
        oh = (ours_m.get(p) or {}).get("hash")
        if d == "local":
            if is_dirty:
                # 保留工作区里尚未提交的本地修改，清单保持本地已提交版本
                if oh is not None:
                    merged[p] = ours_m[p]
                else:
                    merged.pop(p, None)
            elif oh is not None:
                merged[p] = ours_m[p]
                data = repo.get_object(oh)
                if data is not None:
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    with open(full, "wb") as fh:
                        fh.write(data)
            else:
                merged.pop(p, None)
                if os.path.exists(full):
                    os.remove(full)
        elif d == "remote":
            th = write_theirs(p)
            if th is not None:
                merged[p] = {"hash": th, "size": len(repo.get_object(th) or b"")}
            else:
                merged.pop(p, None)
        elif d == "manual":
            copy_rel = save_local_copy(p, from_disk=is_dirty)
            if copy_rel:
                manual_copies.append(copy_rel)
            th = write_theirs(p)
            if th is not None:
                merged[p] = {"hash": th, "size": len(repo.get_object(th) or b"")}
            else:
                merged.pop(p, None)
    c = _finalize_merge(repo, merged, local_head, remote_head, author_name)
    return {"result": "resolved", "head": c["sha"], "merge": True, "files": conflict["files"], "manual_copies": manual_copies}


def _apply_manifest_to_workdir(repo, target_manifest, base_manifest, delete_missing=True, skip=None):
    """把工作区从 base 清单更新为 target 清单（只改动有差异的文件）；skip 中的路径保持不变。"""
    skip = skip or set()
    changed = []
    for p in sorted(set(base_manifest) | set(target_manifest)):
        if p in skip:
            continue
        bh = (base_manifest.get(p) or {}).get("hash")
        th = (target_manifest.get(p) or {}).get("hash")
        if bh == th:
            continue
        full = os.path.join(repo.path, p.replace("/", os.sep))
        if th is None:
            if delete_missing and os.path.exists(full):
                os.remove(full)
                _prune_empty_dirs(repo.path, os.path.dirname(full))
            changed.append(p)
        else:
            data = repo.get_object(th)
            if data is None:
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(data)
            try:
                st = os.stat(full)
                repo._mtime_cache[p] = [st.st_mtime_ns, st.st_size, th]
                repo._cache_dirty = True
            except OSError:
                pass
            changed.append(p)
    return changed


def sync_status(repo, token=None, fetch=False):
    """返回同步状态：{'state': synced|ahead|behind|diverged|no-commits, 'ahead': n, 'behind': n, 'head', 'remote_head'}"""
    if fetch and token:
        try:
            fetch_remote_state(repo, token)
        except Exception:
            pass
    h, r = repo.state.get("head"), repo.state.get("remote_head")
    res = {"head": h, "remote_head": r, "state": "synced", "ahead": 0, "behind": 0}
    if not h and not r:
        res["state"] = "empty"
        return res
    if h == r:
        return res
    # 领先 / 落后数量：各自可达而对方不可达的提交数（兼容合并提交的双父图）
    if h and r and repo.is_ancestor(r, h):
        res["state"] = "ahead"
        res["ahead"] = len(repo.ancestry(h) - repo.ancestry(r))
    elif h and r and repo.is_ancestor(h, r):
        res["state"] = "behind"
        res["behind"] = len(repo.ancestry(r) - repo.ancestry(h))
    elif not r:
        res["state"] = "ahead"
        res["ahead"] = len(repo.ancestry(h))
    else:
        res["state"] = "diverged"
    return res
