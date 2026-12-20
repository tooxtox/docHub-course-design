# -*- coding: utf-8 -*-
"""仓库核心逻辑：提交图、清单读取、三方合并、提交创建与差异清单。"""
import db
import parsers
import storage


def get_commit(conn, repo_id, sha):
    if not sha:
        return None
    return conn.execute("SELECT * FROM commits WHERE repo_id=? AND sha=?", (repo_id, sha)).fetchone()


def get_branch(conn, repo_id, name):
    return conn.execute("SELECT * FROM branches WHERE repo_id=? AND name=?", (repo_id, name)).fetchone()


def resolve_ref(conn, repo, ref):
    """把分支名 / 提交 SHA（可短前缀）/ 空值解析为提交 SHA。"""
    if not ref:
        b = get_branch(conn, repo["id"], repo["default_branch"])
        sha = b["head_sha"] if b else None
        if not sha:
            raise ValueError("仓库还没有任何提交")
        return sha
    b = get_branch(conn, repo["id"], ref)
    if b:
        if not b["head_sha"]:
            raise ValueError("分支 %s 还没有提交" % ref)
        return b["head_sha"]
    c = get_commit(conn, repo["id"], ref)
    if c:
        return c["sha"]
    rows = conn.execute("SELECT sha FROM commits WHERE repo_id=? AND sha LIKE ? LIMIT 2", (repo["id"], ref + "%")).fetchall()
    if len(rows) == 1:
        return rows[0]["sha"]
    raise ValueError("找不到引用：%s" % ref)


def commit_manifest(conn, commit):
    if commit is None:
        return {}
    return storage.load_manifest(conn, commit["manifest_hash"]) or {}


def ancestry(conn, repo_id, sha):
    """返回从 sha 出发（含自身）所有可达祖先提交的字典 {sha: row}。"""
    out = {}
    stack = [sha] if sha else []
    while stack:
        s = stack.pop()
        if not s or s in out:
            continue
        c = get_commit(conn, repo_id, s)
        if not c:
            continue
        out[s] = c
        if c["parent_sha"]:
            stack.append(c["parent_sha"])
        if c["parent2_sha"]:
            stack.append(c["parent2_sha"])
    return out


def is_ancestor(conn, repo_id, anc, sha):
    """anc 是否为 sha 的祖先（空 anc 视为根之前，恒为真）。"""
    if not anc:
        return True
    if not sha:
        return False
    if anc == sha:
        return True
    return anc in ancestry(conn, repo_id, sha)


def merge_base(conn, repo_id, sha1, sha2):
    """寻找两个提交的最近公共祖先（BFS 层序保证最近）。"""
    if not sha1 or not sha2:
        return None
    anc1 = set(ancestry(conn, repo_id, sha1).keys())
    queue = [sha2]
    seen = set()
    while queue:
        nxt = []
        for s in queue:
            if s in seen:
                continue
            seen.add(s)
            if s in anc1:
                return s
            c = get_commit(conn, repo_id, s)
            if not c:
                continue
            if c["parent_sha"]:
                nxt.append(c["parent_sha"])
            if c["parent2_sha"]:
                nxt.append(c["parent2_sha"])
        queue = nxt
    return None


def three_way_merge(base, ours, theirs):
    """三路合并清单：只有一侧改动则采用改动侧；两侧改动不同则记为冲突（暂取 ours）。"""
    merged, conflicts = {}, []
    paths = set(base) | set(ours) | set(theirs)
    for p in sorted(paths):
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
            conflicts.append({"path": p, "base": b, "ours": o, "theirs": t})
            if o:
                merged[p] = ours[p]
            else:
                merged[p] = theirs[p]
    return merged, conflicts


def diff_manifests(ma, mb):
    """比较两份清单，返回变更文件列表（A 新增 / D 删除 / M 修改）。"""
    out = []
    for p in sorted(set(ma) | set(mb)):
        a = ma.get(p)
        b = mb.get(p)
        ha = a["hash"] if a else None
        hb = b["hash"] if b else None
        if ha == hb:
            continue
        status = "A" if a is None else ("D" if b is None else "M")
        fmt = parsers.detect_format(p)
        out.append({
            "path": p,
            "status": status,
            "format": fmt,
            "label": parsers.format_label(fmt),
            "kind": parsers.diff_kind(fmt),
            "old_hash": ha,
            "new_hash": hb,
            "old_size": a["size"] if a else None,
            "new_size": b["size"] if b else None,
        })
    return out


def make_commit(conn, repo_id, manifest_files, message, author_id, author_name,
                parent_sha=None, parent2_sha=None, created_at=None, sha=None):
    """写入清单对象并生成提交记录（不更新分支）。返回提交行。"""
    manifest_hash = storage.save_manifest(conn, manifest_files, commit=False)
    created_at = created_at or db.now_iso()
    message = message or ""
    if not sha:
        sha = storage.compute_commit_sha(parent_sha, parent2_sha, manifest_hash, author_name, created_at, message)
    existing = get_commit(conn, repo_id, sha)
    if existing:
        return existing
    conn.execute(
        "INSERT INTO commits(repo_id,sha,parent_sha,parent2_sha,manifest_hash,author_id,author_name,message,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (repo_id, sha, parent_sha, parent2_sha, manifest_hash, author_id, author_name, message, created_at),
    )
    return get_commit(conn, repo_id, sha)


def set_branch_head(conn, repo_id, name, sha, create=True):
    now = db.now_iso()
    b = get_branch(conn, repo_id, name)
    if b:
        conn.execute("UPDATE branches SET head_sha=?, updated_at=? WHERE id=?", (sha, now, b["id"]))
    elif create:
        conn.execute("INSERT INTO branches(repo_id,name,head_sha,updated_at) VALUES(?,?,?,?)", (repo_id, name, sha, now))
    conn.execute("UPDATE repos SET updated_at=? WHERE id=?", (now, repo_id))


def commit_line(conn, repo_id, head_sha, path=None, limit=200):
    """沿第一父提交回溯，返回提交列表（新→旧）。可按路径过滤（该路径内容相对父提交有变化）。"""
    out = []
    sha = head_sha
    seen = set()
    while sha and sha not in seen and len(out) < limit:
        seen.add(sha)
        c = get_commit(conn, repo_id, sha)
        if not c:
            break
        if path is not None:
            files = commit_manifest(conn, c)
            parent = get_commit(conn, repo_id, c["parent_sha"])
            pfiles = commit_manifest(conn, parent)
            if (files.get(path) or {}).get("hash") == (pfiles.get(path) or {}).get("hash"):
                sha = c["parent_sha"]
                continue
        out.append(c)
        sha = c["parent_sha"]
    return out


def latest_changes(conn, repo_id, head_sha, entry_paths):
    """为一批文件/目录找到最近一次改动它们的提交。entry_paths: {key: path, is_dir}"""
    result = {}
    pending = dict(entry_paths)
    sha = head_sha
    seen = set()
    # 缓存沿链的清单，避免重复解析
    manifests = {}

    def man(c):
        if c is None:
            return {}
        if c["sha"] not in manifests:
            manifests[c["sha"]] = commit_manifest(conn, c)
        return manifests[c["sha"]]

    while sha and pending and sha not in seen:
        seen.add(sha)
        c = get_commit(conn, repo_id, sha)
        if not c:
            break
        files = man(c)
        pfiles = man(get_commit(conn, repo_id, c["parent_sha"]))
        for key, info in list(pending.items()):
            p, is_dir = info["path"], info["is_dir"]
            if is_dir:
                prefix = p + "/"
                changed = False
                for fp in set(list(files.keys()) + list(pfiles.keys())):
                    if fp.startswith(prefix) and (files.get(fp) or {}).get("hash") != (pfiles.get(fp) or {}).get("hash"):
                        changed = True
                        break
            else:
                changed = (files.get(p) or {}).get("hash") != (pfiles.get(p) or {}).get("hash")
            if changed:
                result[key] = dict(c)
                del pending[key]
        sha = c["parent_sha"]
    return result


def serialize_commit(c, short=True):
    if not c:
        return None
    d = dict(c)
    d["short"] = (c["sha"] or "")[:8]
    d["parents"] = [p for p in (c["parent_sha"], c["parent2_sha"]) if p]
    d.pop("repo_id", None)
    return d
