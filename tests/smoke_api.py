# -*- coding: utf-8 -*-
"""冒烟测试：快速走通主要后端接口，发现明显缺陷。"""
import base64
import os
import sys
import uuid

import requests

sys.path.insert(0, os.path.dirname(__file__))
import fixtures

BASE = os.environ.get("DOCHUB_URL", "http://127.0.0.1:8686")


def call(method, path, token=None, **kw):
    h = kw.pop("headers", {})
    if token:
        h["Authorization"] = "Bearer " + token
    r = requests.request(method, BASE + path, headers=h, **kw)
    try:
        data = r.json()
    except ValueError:
        data = r.text
    if r.status_code >= 400:
        print("!! %s %s -> %d: %s" % (method, path, r.status_code, str(data)[:300]))
    return r.status_code, data


def main():
    suffix = uuid.uuid4().hex[:6]
    st, d = call("POST", "/api/auth/register", json={"username": "zhangwei_" + suffix, "password": "DocHub@2026", "display_name": "张伟"})
    assert st == 200, d
    tok = d["token"]
    print("register ok, user:", d["user"]["username"], "admin:", d["user"]["is_admin"])

    st, d = call("POST", "/api/repos", tok, json={"name": "course_" + suffix, "description": "冒烟测试仓库", "visibility": "private", "init_readme": False})
    assert st == 200, d
    rid = d["repo"]["id"]
    print("repo created", rid)

    # 上传 v1 文件
    files = fixtures.all_files(1)
    multipart = [("files", (os.path.basename(p), data, "application/octet-stream")) for p, data in files.items()]
    # 按目录分组上传
    groups = {}
    for p, data in files.items():
        dname, fname = os.path.split(p)
        groups.setdefault(dname, []).append(("files", (fname, data, "application/octet-stream")))
    commits = []
    for dname, flist in groups.items():
        st, d = call("POST", "/api/repos/%d/upload" % rid, tok, data={"dir": dname, "message": "上传 %s（初版）" % (dname or "根目录")}, files=flist)
        assert st == 200, d
        commits.append(d["commit"])
    print("uploaded v1 groups:", len(commits))
    head1 = commits[-1]["sha"]

    # 列出树
    st, d = call("GET", "/api/repos/%d/tree" % rid, tok)
    assert st == 200 and len(d["entries"]) >= 5, d
    print("tree entries:", [(e["name"], e["type"]) for e in d["entries"]])

    # 预览每种格式
    for p in files:
        st, d = call("GET", "/api/repos/%d/file" % rid, tok, params={"path": p})
        if st != 200:
            print("preview fail", p, d)
            continue
        print("preview %-36s kind=%-8s meta=%s err=%s" % (p, d["kind"], str(d["meta"])[:70], d["parse_error"]))

    # v2 提交：覆盖 changed 文件 + 新增文件
    files2 = fixtures.all_files(2)
    changed = [p for p in files2 if p in files and files2[p] != files[p]]
    added = [p for p in files2 if p not in files]
    print("changed:", [os.path.basename(p) for p in changed], "added:", added)
    changes = [{"op": "put", "path": p, "content_base64": base64.b64encode(files2[p]).decode()} for p in changed + added]
    st, d = call("POST", "/api/repos/%d/commit" % rid, tok, json={"branch": "main", "message": "更新文档到第二版", "changes": changes})
    assert st == 200, d
    head2 = d["commit"]["sha"]
    print("commit v2:", head2[:8])

    # 对比
    st, d = call("GET", "/api/repos/%d/compare" % rid, tok, params={"base": head1, "head": head2})
    assert st == 200, d
    print("compare stats:", d["stats"])
    for f in d["files"]:
        if f["status"] == "M":
            df = f.get("diff", {})
            print("  diff %-30s kind=%-7s engine=%-10s stats=%s err=%s" % (os.path.basename(f["path"]), f["kind"], df.get("engine"), str(df.get("stats"))[:60], df.get("error")))
        else:
            print("  %s %s preview_kind=%s" % (f["status"], f["path"], (f.get("preview") or {}).get("format")))

    # 提交详情 / 历史 / 文件历史
    st, d = call("GET", "/api/repos/%d/commits/%s" % (rid, head2), tok)
    assert st == 200
    print("commit detail stats:", d["commit"]["stats"])
    st, d = call("GET", "/api/repos/%d/file-history" % rid, tok, params={"path": "说明文档/课程设计备注.txt"})
    print("file history:", len(d["history"]))
    st, d = call("GET", "/api/repos/%d/search" % rid, tok, params={"format": "xlsx"})
    print("search xlsx:", d.get("total"))

    # 标签、分支、回滚
    st, d = call("POST", "/api/repos/%d/tags" % rid, tok, json={"name": "v1.0", "commit": head1, "message": "第一版"})
    print("tag:", st, d.get("name"))
    st, d = call("POST", "/api/repos/%d/branches" % rid, tok, json={"name": "feature/edit", "from": head2})
    print("branch:", st, d.get("name"))
    st, d = call("POST", "/api/repos/%d/rollback" % rid, tok, json={"commit": head1, "message": "回滚冒烟"})
    print("rollback:", st, (d.get("commit") or {}).get("sha", d))

    # 通知/管理员统计/备份
    st, d = call("GET", "/api/notifications", tok)
    print("notifications:", d.get("unread"))
    st, d = call("GET", "/api/admin/stats", tok)
    print("admin stats:", st, {k: v for k, v in (d.get("stats") or {}).items() if k in ("users", "repos_active", "commits", "objects", "dedup_saved")} if st == 200 else d)
    st, d = call("POST", "/api/admin/backup", tok, json={"note": "冒烟测试备份"})
    print("backup:", st, d.get("backup", {}).get("name") if st == 200 else d)
    print("SMOKE DONE")


if __name__ == "__main__":
    main()
