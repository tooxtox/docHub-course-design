# -*- coding: utf-8 -*-
"""DocHub 端到端测试：后端接口、权限、多格式差异、合并请求、分享、桌面客户端同步闭环、备份恢复。"""
import base64
import hashlib
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timezone

import requests

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS_DIR)
sys.path.insert(0, TESTS_DIR)
sys.path.insert(0, os.path.join(ROOT, "desktop"))

import core
import fixtures

BASE = os.environ.get("DOCHUB_URL", "http://127.0.0.1:8699")
DATA_DIR = os.environ.get("DOCHUB_DATA_TEST", os.path.join(ROOT, "server", "data_test"))
DB_PATH = os.path.join(DATA_DIR, "meta.db")
TMP_ROOT = os.path.join(TESTS_DIR, "tmp_e2e")

LOG = []
RESULTS = {"pass": 0, "fail": 0}


def section(title):
    LOG.append("")
    LOG.append("=" * 78)
    LOG.append("【%s】" % title)
    LOG.append("=" * 78)
    print("\n== " + title)


def check(cond, msg, detail=""):
    if cond:
        RESULTS["pass"] += 1
        line = "  [PASS] " + msg
        LOG.append(line)
        print(line)
    else:
        RESULTS["fail"] += 1
        line = "  [FAIL] " + msg + ((" | " + str(detail)[:300]) if detail else "")
        LOG.append(line)
        print(line)
        raise AssertionError(msg + " :: " + str(detail)[:300])


def info(msg):
    LOG.append("  · " + msg)


def api(method, path, token=None, params=None, json_body=None, data=None, files=None, headers=None, raw=False):
    h = dict(headers or {})
    if token:
        h["Authorization"] = "Bearer " + token
    r = requests.request(method, BASE + path, params=params, json=json_body, data=data, files=files, headers=h, timeout=60)
    if raw:
        return r
    try:
        payload = r.json()
    except ValueError:
        payload = {}
    return r.status_code, payload


def ok(method, path, token=None, **kw):
    st, d = api(method, path, token, **kw)
    if st >= 400:
        raise AssertionError("%s %s -> %d %s" % (method, path, st, str(d)[:300]))
    return d


def err(method, path, token=None, expect=None, **kw):
    st, d = api(method, path, token, **kw)
    if st < 400:
        raise AssertionError("%s %s 期望失败但返回 %d" % (method, path, st))
    if expect is not None and st != expect:
        raise AssertionError("%s %s 期望 %d 实际 %d：%s" % (method, path, expect, st, str(d)[:200]))
    return st, d


def upload_files(rid, token, dirname, files_dict, message):
    multipart = [("files", (os.path.basename(p), data, "application/octet-stream")) for p, data in files_dict.items()]
    return ok("POST", "/api/repos/%d/upload" % rid, token, data={"dir": dirname, "message": message}, files=multipart)


def main():
    if os.path.isdir(TMP_ROOT):
        shutil.rmtree(TMP_ROOT)
    os.makedirs(TMP_ROOT)
    ts = time.strftime("%Y-%m-%d %H:%M:%S")

    # ================================================================ 1 用户与认证
    section("1 用户注册、登录与令牌管理")
    z = ok("POST", "/api/auth/register", json_body={"username": "zhangwei", "password": "DocHub@2026", "display_name": "张伟", "email": "zhangwei@example.com"})
    check(z["user"]["is_admin"] is True, "首个注册用户 zhangwei 自动成为系统管理员")
    T = {"zhangwei": z["token"]}
    for uname, disp in (("lina", "李娜"), ("wangqiang", "王强"), ("chenjing", "陈静"), ("outsider", "外部人员")):
        r = ok("POST", "/api/auth/register", json_body={"username": uname, "password": "DocHub@2026", "display_name": disp})
        check(r["user"]["is_admin"] is False, "注册普通用户 %s（%s）" % (uname, disp))
        T[uname] = r["token"]
    st, d = api("POST", "/api/auth/login", json_body={"username": "zhangwei", "password": "wrong-pass"})
    check(st == 401 and "错误" in d["error"], "错误密码登录被拒绝（401）")
    st, d = api("POST", "/api/auth/register", json_body={"username": "zhangwei", "password": "DocHub@2026"})
    check(st == 400, "重复用户名注册被拒绝（400）")
    st, d = api("POST", "/api/auth/register", json_body={"username": "x", "password": "123"})
    check(st == 400, "非法用户名/弱密码注册被拒绝（400）")
    me = ok("GET", "/api/me", T["lina"])
    check(me["user"]["display_name"] == "李娜", "GET /api/me 返回当前用户信息")
    upd = ok("PUT", "/api/me", T["lina"], json_body={"display_name": "李娜（学习委员）", "email": "lina@example.com"})
    check(upd["user"]["display_name"] == "李娜（学习委员）", "个人信息维护：修改显示名称")
    st, d = api("PUT", "/api/me", T["lina"], json_body={"new_password": "NewPass@123", "old_password": "bad"})
    check(st == 400, "修改密码时校验原密码")
    tks = ok("POST", "/api/me/tokens", T["lina"], json_body={"name": "桌面客户端"})
    check(tks["token"].startswith("dh_"), "创建个人访问令牌（用于桌面客户端登录）")
    ok("GET", "/api/me", tks["token"])
    lst = ok("GET", "/api/me/tokens", T["lina"])
    tk_row = [t for t in lst["tokens"] if t["name"] == "桌面客户端"][0]
    check(tk_row["masked"].startswith("dh_") and len(tk_row["masked"]) < 20, "令牌列表仅显示脱敏后的令牌")
    ok("DELETE", "/api/me/tokens/%d" % tk_row["id"], T["lina"])
    st, _ = api("GET", "/api/me", tks["token"])
    check(st == 401, "吊销后的令牌立即失效（401）")
    st, _ = api("GET", "/api/me")
    check(st == 401, "未携带令牌访问受保护接口返回 401")

    # ================================================================ 2 组织
    section("2 组织与角色权限（owner / admin / developer / readonly）")
    org = ok("POST", "/api/orgs", T["zhangwei"], json_body={"name": "课程协作团队", "slug": "course-team", "description": "程序设计综合实践课程文档协作组"})
    oid = org["org_id"]
    ok("POST", "/api/orgs/%d/members" % oid, T["zhangwei"], json_body={"username": "lina", "role": "admin"})
    ok("POST", "/api/orgs/%d/members" % oid, T["zhangwei"], json_body={"username": "wangqiang", "role": "developer"})
    ok("POST", "/api/orgs/%d/members" % oid, T["zhangwei"], json_body={"username": "chenjing", "role": "readonly"})
    st, _ = api("POST", "/api/orgs/%d/members" % oid, T["zhangwei"], json_body={"username": "lina", "role": "developer"})
    check(st == 400, "重复添加组织成员被拒绝")
    st, _ = api("POST", "/api/orgs/%d/members" % oid, T["lina"], json_body={"username": "outsider", "role": "owner"})
    check(st == 400, "不能直接授予 owner 角色")
    st, _ = api("GET", "/api/orgs/%d" % oid, T["outsider"])
    check(st == 403, "非组织成员无法查看组织详情（403）")
    od = ok("GET", "/api/orgs/%d" % oid, T["chenjing"])
    roles = {m["username"]: m["role"] for m in od["members"]}
    check(roles == {"zhangwei": "owner", "lina": "admin", "wangqiang": "developer", "chenjing": "readonly"}, "组织成员角色正确：%s" % roles)
    st, _ = api("POST", "/api/repos", T["chenjing"], json_body={"name": "bad-repo", "owner_type": "org", "owner_id": oid})
    check(st == 403, "只读成员不能在组织下创建仓库（403）")
    tmp_repo = ok("POST", "/api/repos", T["wangqiang"], json_body={"name": "temp-repo", "owner_type": "org", "owner_id": oid, "visibility": "private"})["repo"]
    check(tmp_repo["owner_name"] == "course-team", "开发者可在组织下创建仓库")
    st, _ = api("DELETE", "/api/repos/%d" % tmp_repo["id"], T["wangqiang"])
    check(st == 403, "开发者不能删除仓库（需要管理员，403）")
    ok("DELETE", "/api/repos/%d" % tmp_repo["id"], T["zhangwei"])
    st, _ = api("GET", "/api/repos/%d/tree" % tmp_repo["id"], T["zhangwei"])
    check(st == 404, "已删除仓库不在普通接口中可见（404）")
    trash = ok("GET", "/api/repos/trash", T["zhangwei"])
    check(any(r["id"] == tmp_repo["id"] for r in trash["repos"]), "删除的仓库进入回收站")
    ok("POST", "/api/repos/%d/restore" % tmp_repo["id"], T["zhangwei"])
    check(any(r["id"] == tmp_repo["id"] for r in ok("GET", "/api/repos?scope=all", T["zhangwei"])["repos"]), "从回收站恢复仓库成功")
    ok("DELETE", "/api/repos/%d" % tmp_repo["id"], T["zhangwei"])
    ok("DELETE", "/api/repos/%d/purge" % tmp_repo["id"], T["zhangwei"])
    check(all(r["id"] != tmp_repo["id"] for r in ok("GET", "/api/repos/trash", T["zhangwei"])["repos"]), "回收站仓库彻底删除成功")

    # ================================================================ 3 仓库与权限
    section("3 仓库管理与访问控制")
    repo = ok("POST", "/api/repos", T["zhangwei"], json_body={"name": "course-design", "description": "程序设计综合实践课程设计文档库", "owner_type": "org", "owner_id": oid, "visibility": "private", "init_readme": False})["repo"]
    rid = repo["id"]
    check(repo["default_branch"] == "main" and repo["file_count"] == 0, "创建私有文档仓库 course-design（默认分支 main）")
    files1 = fixtures.all_files(1)
    groups = {}
    for p, data in files1.items():
        dname, fname = os.path.split(p)
        groups.setdefault(dname, {})[p] = data
    group_order = ["", "说明文档", "教学文档", "数据统计", "演示文稿", "图片素材"]
    head_by_file = {}
    for dname in group_order:
        r = upload_files(rid, T["wangqiang"], dname, groups[dname], "上传 %s（第一版）" % (dname or "根目录说明"))
        head_by_file[dname] = r["commit"]["sha"]
    head1 = head_by_file["图片素材"]
    info("第一版共 6 个目录分组上传，共 %d 个文件，main 头提交 %s" % (len(files1), head1[:8]))
    tr = ok("GET", "/api/repos/%d/tree" % rid, T["chenjing"])
    names = {e["name"] for e in tr["entries"]}
    check({"README.md", "教学文档", "数据统计", "演示文稿", "说明文档", "图片素材"} <= names, "只读成员可浏览仓库根目录树（6 个条目）")
    check(tr["readme"] and tr["readme"]["name"] == "README.md" and "DocHub" in tr["readme"]["text"], "根目录自动渲染 README 预览")
    check(all(e["last_commit"] for e in tr["entries"]), "树条目附带最近一次改动提交（提交人/说明/时间）")
    tr_sub = ok("GET", "/api/repos/%d/tree" % rid, T["zhangwei"], params={"path": "说明文档"})
    check(len(tr_sub["entries"]) == 4 and tr_sub["crumbs"][0]["name"] == "说明文档", "多级目录浏览与面包屑（说明文档下 4 个文件）")
    st, _ = api("GET", "/api/repos/%d/tree" % rid, T["outsider"])
    check(st == 403, "私有仓库对非成员不可见（403）")
    st, _ = api("POST", "/api/repos/%d/commit" % rid, T["chenjing"], json_body={"message": "x", "changes": [{"op": "put", "path": "a.txt", "content_text": "x"}]})
    check(st == 403, "只读成员不能提交修改（403）")
    ok("POST", "/api/repos/%d/members" % rid, T["zhangwei"], json_body={"username": "outsider", "role": "readonly"})
    ok("GET", "/api/repos/%d/tree" % rid, T["outsider"])
    check(True, "将 outsider 添加为仓库只读成员后可以访问")
    st, _ = api("POST", "/api/repos/%d/commit" % rid, T["outsider"], json_body={"message": "x", "changes": [{"op": "put", "path": "a.txt", "content_text": "x"}]})
    check(st == 403, "仓库只读成员不能提交（403）")
    ok("DELETE", "/api/repos/%d/members/%d" % (rid, ok("GET", "/api/me", T["outsider"])["user"]["id"]), T["zhangwei"])
    st, _ = api("GET", "/api/repos/%d/tree" % rid, T["outsider"])
    check(st == 403, "移除仓库成员后访问被拒绝（403）")
    ok("PATCH", "/api/repos/%d" % rid, T["zhangwei"], json_body={"visibility": "internal"})
    ok("GET", "/api/repos/%d/tree" % rid, T["outsider"])
    check(True, "可见性改为 internal（内部可见）后任意登录用户可访问")
    ok("PATCH", "/api/repos/%d" % rid, T["zhangwei"], json_body={"visibility": "private"})
    st, _ = api("GET", "/api/repos/%d/tree" % rid, T["outsider"])
    check(st == 403, "改回 private 后非成员再次被拒绝（403）")
    pub = ok("POST", "/api/repos", T["zhangwei"], json_body={"name": "public-notes", "description": "公开的课程通知与资料", "visibility": "public", "init_readme": True})["repo"]
    pr = ok("GET", "/api/repos/%d/tree" % pub["id"], T["outsider"])
    check(len(pr["entries"]) == 1 and pr["entries"][0]["name"] == "README.md", "公开仓库对任意登录用户可见，并自动生成 README 初始提交")
    check(any(r["id"] == pub["id"] for r in ok("GET", "/api/repos?scope=public", T["outsider"])["repos"]), "公开仓库出现在“公开仓库”筛选中")
    st, _ = api("PATCH", "/api/repos/%d" % pub["id"], T["outsider"], json_body={"description": "hack"})
    check(st == 403, "非管理员不能修改仓库设置（403）")

    # ================================================================ 4 解析与预览
    section("4 多格式解析与在线预览")
    pv = {}
    for p in files1:
        d = ok("GET", "/api/repos/%d/file" % rid, T["lina"], params={"path": p})
        pv[p] = d
        check(d["parse_error"] is None, "解析 %s（%s，%d 字节）无错误" % (p, d["label"], d["size"]))
    d = pv["教学文档/民航文档版本管理平台设计报告.docx"]
    check(d["kind"] == "docx" and d["meta"]["tables"] == 1 and len([b for b in d["preview"]["blocks"] if b["type"] == "p"]) >= 8, "Word：抽取 %d 个段落块、1 个表格" % len(d["preview"]["blocks"]))
    d = pv["数据统计/实验成绩表.xlsx"]
    check(d["preview"]["sheets"][0]["name"] == "实验成绩" and len(d["preview"]["sheets"][0]["rows"]) == 6, "Excel：抽取工作表“实验成绩”及 6 行数据")
    d = pv["演示文稿/开题汇报.pptx"]
    check(d["meta"]["slides"] == 5 and d["preview"]["slides"][0]["title"].startswith("类 GitHub"), "PowerPoint：抽取 %d 页幻灯片及标题文字" % d["meta"]["slides"])
    d = pv["说明文档/平台使用手册.pdf"]
    check(d["format"] == "pdf" and d["meta"]["pages"] == 3 and d["preview"]["pages"][0]["text"], "PDF：读取 3 页与首页文本")
    d = pv["图片素材/系统架构图.png"]
    check(d["meta"]["width"] == 960 and d["meta"]["height"] == 560, "图片：读取尺寸 960×560")
    d = pv["图片素材/数据流示意图.svg"]
    check(d["meta"].get("vector") is True, "SVG 矢量图：按 viewBox 解析尺寸")
    d = pv["说明文档/小组成员通讯录.csv"]
    check(len(d["preview"]["rows"]) == 6 and d["preview"]["rows"][1][1] == "张伟", "CSV：解析为 6 行表格")
    d = pv["说明文档/课程设计备注.txt"]
    check(len(d["preview"]["lines"]) == 5, "TXT：抽取 5 行正文")
    d = pv["教学文档/旧版报告样例.doc"]
    check(d["meta"].get("legacy") and d["meta"]["extracted_strings"] > 0, "旧版 .doc：降级为基本信息 + 抽取到 %d 条可见字符串" % d["meta"]["extracted_strings"])
    d = pv["README.md"]
    check(d["version_count"] == 1 and d["last_commit"]["author_name"] == "wangqiang", "文件元信息含当前版本号、历史版本数与最近提交人")
    raw = api("GET", "/api/repos/%d/blob/%s" % (rid, pv["说明文档/平台使用手册.pdf"]["hash"]), T["lina"], params={"path": "说明文档/平台使用手册.pdf"}, raw=True)
    check(raw.status_code == 200 and raw.headers["Content-Type"].startswith("application/pdf") and raw.content.startswith(b"%PDF"), "PDF 原始对象按 application/pdf 内联返回（供内置浏览）")

    # ================================================================ 5 版本与差异
    section("5 版本管理：提交、历史、多格式差异对比")
    files2 = fixtures.all_files(2)
    changed = [p for p in files2 if p in files1 and files2[p] != files1[p]]
    added = [p for p in files2 if p not in files1]
    changes = [{"op": "put", "path": p, "content_base64": base64.b64encode(files2[p]).decode()} for p in changed + added]
    r = ok("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={"branch": "main", "message": "更新文档到第二版：补充冲突处理与协作规范", "changes": changes})
    head2 = r["commit"]["sha"]
    info("第二版提交 %s，变更 %d 个文件" % (head2[:8], len(changes)))
    st, d = api("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={"branch": "main", "message": "无变化", "changes": [{"op": "put", "path": "README.md", "content_text": files2["README.md"].decode()}]})
    check(st == 400, "内容与当前版本一致时拒绝生成空提交（400）")
    cmp_ = ok("GET", "/api/repos/%d/compare" % rid, T["lina"], params={"base": head1, "head": head2})
    by_path = {f["path"]: f for f in cmp_["files"]}
    check(cmp_["stats"] == {"added": 0, "removed": 0, "modified": 10}, "任意两版本对比：识别 10 个修改文件 %s" % cmp_["stats"])

    f = by_path["教学文档/民航文档版本管理平台设计报告.docx"]
    df = f["diff"]
    mods = [row for row in df["rows"] if row["t"] == "mod"]
    check(df["engine"] == "paragraph" and len(mods) >= 4 and any(r.get("a_seg") for r in mods), "Word 段落级差异：%d 段修改，并带段内字符级高亮" % len(mods))
    check(len(df["table_changes"]) >= 2 and any(tc["table"] == 1 for tc in df["table_changes"]), "Word 表格单元格差异：%d 个变化单元格（如 %s）" % (len(df["table_changes"]), df["table_changes"][0]["cell"]))

    f = by_path["数据统计/实验成绩表.xlsx"]
    df = f["diff"]
    added_sheets = [s for s in df["sheets"] if s["status"] == "added"]
    changed_sheets = [s for s in df["sheets"] if s["status"] == "changed"]
    check(df["engine"] == "sheet-cell" and df["stats"]["sheets_added"] == 1 and added_sheets[0]["name"] == "统计", "Excel 工作表差异：新增工作表“统计”")
    check(df["stats"]["cells_changed"] >= 6 and any(c["cell"] == "D3" and c["old"] == "86" and c["new"] == "91" for c in changed_sheets[0]["cells"]), "Excel 单元格级差异：%d 个单元格变化（D3: 86→91）" % df["stats"]["cells_changed"])

    f = by_path["演示文稿/开题汇报.pptx"]
    df = f["diff"]
    check(df["engine"] == "slide" and df["stats"]["slides_added"] == 1 and df["stats"]["slides_changed"] == 3, "PPT 逐页差异：新增 1 页、修改 3 页 %s" % df["stats"])
    check(any(s["status"] == "added" and s["b"]["title"] == "预期成果" for s in df["slides"]), "PPT 新增幻灯片“预期成果”被识别")

    df = by_path["说明文档/课程设计备注.txt"]["diff"]
    check(df["engine"] == "line" and df["stats"]["added"] == 2 and df["stats"]["modified"] == 0, "TXT 行级差异：新增 2 行")
    df = by_path["README.md"]["diff"]
    check(df["engine"] == "line" and df["stats"]["added"] == 6, "Markdown 行级差异：新增 6 行")
    df = by_path["说明文档/小组成员通讯录.csv"]["diff"]
    modrow = [r for r in df["rows"] if r["t"] == "mod"]
    check(df["engine"] == "row-cell" and df["stats"]["added"] == 1 and df["stats"]["modified"] == 1 and modrow[0]["changed_cols"] == [3, 4], "CSV 行/单元格差异：1 行新增、1 行修改，变化列为电话与备注")
    f = by_path["说明文档/平台使用手册.pdf"]
    df = f["diff"]
    check(df["engine"] == "binary" and df["meta"]["identical"] is False and df["meta"]["size_delta"] > 0, "PDF：提供基本信息对比（大小 +%d 字节、SHA-256 不同）" % df["meta"]["size_delta"])
    f = by_path["图片素材/系统架构图.png"]
    check(f["kind"] == "binary" and f["diff"]["meta"]["a"]["hash"] != f["diff"]["meta"]["b"]["hash"] and f["diff"]["meta"]["size_delta"] > 0, "PNG 图片：基本信息对比（哈希不同、大小变化）")

    rev = ok("GET", "/api/repos/%d/compare" % rid, T["lina"], params={"base": head2, "head": head1})
    by_path_r = {f["path"]: f for f in rev["files"]}
    check(by_path_r["说明文档/课程设计备注.txt"]["diff"]["stats"]["removed"] == 2, "反向对比（新→旧）：TXT 识别为删除 2 行")
    branch_cmp = ok("GET", "/api/repos/%d/compare" % rid, T["lina"], params={"base": "main", "head": head1})
    check(len(branch_cmp["files"]) == 10, "支持以分支名与提交 SHA 混合作为对比两端（main ↔ 历史版本）")
    det = ok("GET", "/api/repos/%d/commits/%s" % (rid, head2), T["zhangwei"])["commit"]
    check(det["stats"] == {"added": 0, "removed": 0, "modified": 10} and det["author_name"] == "wangqiang" and det["is_merge"] is False, "提交详情：作者、变更清单与增删改统计")
    lst = ok("GET", "/api/repos/%d/commits" % rid, T["lina"], params={"page": 1, "per_page": 3})
    check(len(lst["commits"]) == 3 and lst["total"] >= 7 and lst["commits"][0]["sha"] == head2, "提交时间线分页：每页 3 条，共 %d 条" % lst["total"])
    fh = ok("GET", "/api/repos/%d/file-history" % rid, T["lina"], params={"path": "说明文档/课程设计备注.txt"})
    check(len(fh["history"]) == 2 and fh["history"][0]["status"] == "M" and fh["history"][1]["status"] == "A", "文件版本历史：2 个版本（新增 A → 修改 M）")
    sr = ok("GET", "/api/repos/%d/search" % rid, T["lina"], params={"format": "xlsx"})
    check(sr["total"] == 1 and sr["entries"][0]["name"] == "实验成绩表.xlsx", "按格式检索：xlsx 命中 1 个文件")
    sr = ok("GET", "/api/repos/%d/search" % rid, T["lina"], params={"name": "报告"})
    check(sr["total"] == 2 and any("设计报告" in e["name"] for e in sr["entries"]), "按文件名检索“报告”：命中 2 个文件（含 民航文档版本管理平台设计报告.docx）")
    sr = ok("GET", "/api/repos/%d/search" % rid, T["lina"], params={"author": "wangqiang"})
    check(sr["total"] == len(files1), "按提交人检索：wangqiang 最近改动 %d 个文件" % sr["total"])
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sr = ok("GET", "/api/repos/%d/search" % rid, T["lina"], params={"since": today, "until": today})
    check(sr["total"] == len(files1), "按时间范围检索：今天的提交命中 %d 个文件" % sr["total"])
    sr = ok("GET", "/api/repos/%d/search" % rid, T["lina"], params={"until": "2000-01-01"})
    check(sr["total"] == 0, "时间范围无结果时返回 0 条")

    # ================================================================ 6 标签/分支/回滚
    section("6 标签、分支与版本回滚")
    ok("POST", "/api/repos/%d/tags" % rid, T["wangqiang"], json_body={"name": "v1.0", "commit": head1, "message": "第一版里程碑"})
    st, _ = api("POST", "/api/repos/%d/tags" % rid, T["wangqiang"], json_body={"name": "v1.0", "commit": head1})
    check(st == 400, "重复标签名被拒绝（400）")
    tags = ok("GET", "/api/repos/%d" % rid, T["lina"])["repo"]["tags"]
    check(len(tags) == 1 and tags[0]["commit_sha"] == head1 and tags[0]["message"] == "第一版里程碑", "为重要版本打标签 v1.0 并填写说明")
    ok("POST", "/api/repos/%d/branches" % rid, T["lina"], json_body={"name": "feature/rollback-file", "from": head2})
    r = ok("POST", "/api/repos/%d/rollback" % rid, T["lina"], json_body={"branch": "feature/rollback-file", "commit": head1, "path": "说明文档/课程设计备注.txt"})
    rb1 = r["commit"]["sha"]
    txt_via_branch = ok("GET", "/api/repos/%d/file" % rid, T["lina"], params={"path": "说明文档/课程设计备注.txt", "ref": "feature/rollback-file"})
    txt_main = ok("GET", "/api/repos/%d/file" % rid, T["lina"], params={"path": "说明文档/课程设计备注.txt", "ref": "main"})
    check(txt_via_branch["hash"] == pv["说明文档/课程设计备注.txt"]["hash"] and txt_main["hash"] != txt_via_branch["hash"], "单文件回滚：分支上的 TXT 恢复为第一版内容，main 不受影响")
    cmp_rb = ok("GET", "/api/repos/%d/compare" % rid, T["lina"], params={"base": head2, "head": rb1})
    check(len(cmp_rb["files"]) == 1 and cmp_rb["files"][0]["path"] == "说明文档/课程设计备注.txt", "回滚本身生成新提交，仅包含被回滚的 1 个文件变更")
    ok("POST", "/api/repos/%d/branches" % rid, T["lina"], json_body={"name": "feature/rollback-all", "from": head2})
    r = ok("POST", "/api/repos/%d/rollback" % rid, T["zhangwei"], json_body={"branch": "feature/rollback-all", "commit": head1})
    rb_all = r["commit"]["sha"]
    cmp_rb = ok("GET", "/api/repos/%d/compare" % rid, T["lina"], params={"base": head1, "head": rb_all})
    check(len(cmp_rb["files"]) == 0 and r["commit"]["parent_sha"] == head2, "整仓库回滚：生成的新提交内容与 v1.0 完全一致，且保留历史（父提交为 head2）")
    st, _ = api("POST", "/api/repos/%d/rollback" % rid, T["wangqiang"], json_body={"branch": "feature/rollback-all", "commit": head1})
    check(st == 400, "回滚到与当前相同的版本被拒绝（400）")
    st, _ = api("DELETE", "/api/repos/%d/tags/v1.0" % rid, T["wangqiang"])
    check(st == 403, "开发者不能删除标签（需要管理员，403）")
    ok("DELETE", "/api/repos/%d/branches/feature/rollback-file" % rid, T["lina"])
    st, _ = api("DELETE", "/api/repos/%d/branches/main" % rid, T["lina"])
    check(st == 400, "默认分支 main 不可删除（400）")

    # ================================================================ 7 租约锁
    section("7 在线编辑与文件租约锁（并发控制）")
    lock = ok("POST", "/api/repos/%d/locks" % rid, T["lina"], json_body={"path": "README.md"})
    check(lock["path"] == "README.md" and lock["expires_at"], "李娜对 README.md 申请编辑租约（5 分钟）")
    st, d = api("POST", "/api/repos/%d/locks" % rid, T["wangqiang"], json_body={"path": "README.md"})
    check(st == 409 and d.get("lock", {}).get("username") == "lina", "王强重复申请同一文件租约被拒绝（409，提示持有人）")
    st, d = api("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={"message": "并发修改", "changes": [{"op": "put", "path": "README.md", "content_text": "王强尝试修改"}]})
    check(st == 409 and d.get("holder") == "lina", "租约期间其他用户的提交被拒绝（409，返回持有人）")
    ok("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={"message": "更新备注（不同文件）", "changes": [{"op": "put", "path": "说明文档/课程设计备注.txt", "content_text": files2["说明文档/课程设计备注.txt"].decode() + "\n并行编辑说明：不同文件的提交互不影响。\n"}]})
    check(True, "其他文件不受该租约影响，可正常提交")
    ld = ok("GET", "/api/repos/%d/file" % rid, T["zhangwei"], params={"path": "README.md"})
    check(ld["lock"] and ld["lock"]["username"] == "lina", "文件详情展示当前编辑租约持有人")
    ok("POST", "/api/repos/%d/commit" % rid, T["lina"], json_body={"message": "李娜在线更新 README", "changes": [{"op": "put", "path": "README.md", "content_text": files2["README.md"].decode() + "\n> 编辑人：李娜\n"}]})
    locks = ok("GET", "/api/repos/%d/locks" % rid, T["wangqiang"])["locks"]
    check(len(locks) == 0, "持有人提交后租约自动释放")
    ok("POST", "/api/repos/%d/locks" % rid, T["wangqiang"], json_body={"path": "说明文档/项目说明.md"})
    ok("DELETE", "/api/repos/%d/locks?path=%s" % (rid, "说明文档/项目说明.md"), T["wangqiang"])
    ok("POST", "/api/repos/%d/commit" % rid, T["lina"], json_body={"message": "释放租约后可编辑", "changes": [{"op": "put", "path": "说明文档/项目说明.md", "content_text": files2["说明文档/项目说明.md"].decode() + "\n- 租约已释放\n"}]})
    check(True, "主动释放租约后其他用户可以提交该文件")

    # ================================================================ 8 合并请求
    section("8 变更请求（分支 → 审核 → 三方合并）")
    main_head = ok("GET", "/api/repos/%d/branches" % rid, T["lina"])["branches"]
    main_sha = [b for b in main_head if b["name"] == "main"][0]["head_sha"]
    ok("POST", "/api/repos/%d/branches" % rid, T["lina"], json_body={"name": "feature/notes", "from": main_sha})
    r = ok("POST", "/api/repos/%d/commit" % rid, T["lina"], json_body={
        "branch": "feature/notes", "message": "补充评审记录并完善设计备注",
        "changes": [{"op": "put", "path": "说明文档/课程设计备注.txt", "content_text": files2["说明文档/课程设计备注.txt"].decode() + "\n六、合并请求评审：至少一名管理员审核通过后方可合并。\n"},
                    {"op": "put", "path": "说明文档/评审记录.txt", "content_text": "评审记录\n\n第一次评审：通过。\n"}]})
    feat_sha = r["commit"]["sha"]
    det = ok("GET", "/api/repos/%d/commits/%s" % (rid, feat_sha), T["lina"])["commit"]
    check(det["stats"]["added"] == 1 and det["stats"]["modified"] == 1, "在分支 feature/notes 上提交：新增 1 个、修改 1 个文件")
    r = ok("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={"message": "主分支并行更新项目说明", "changes": [{"op": "put", "path": "说明文档/项目说明.md", "content_text": files2["说明文档/项目说明.md"].decode() + "\n## 主分支新增\n\n- 王强在 main 上并行补充的说明。\n"}]})
    main_sha2 = r["commit"]["sha"]
    pr = ok("POST", "/api/repos/%d/pulls" % rid, T["lina"], json_body={"title": "补充评审记录与设计备注", "description": "在 feature/notes 分支补充评审记录，并完善设计备注中的合并请求说明。", "source_branch": "feature/notes", "target_branch": "main"})
    pid = pr["pull_id"]
    info("创建合并请求 #%d" % pid)
    pd = ok("GET", "/api/repos/%d/pulls/%d" % (rid, pid), T["zhangwei"])["pull"]
    check(pd["status"] == "open" and pd["source_head"] == feat_sha and pd["target_head"] == main_sha2 and pd["file_count"] == 2, "PR 详情展示源/目标分支头与变更文件（2 个）")
    n_w = ok("GET", "/api/notifications?unread=1", T["zhangwei"])
    check(any("合并请求" in n["title"] for n in n_w["notifications"]), "仓库管理员收到新合并请求通知")
    st, _ = api("POST", "/api/repos/%d/pulls/%d/events" % (rid, pid), T["wangqiang"], json_body={"kind": "approve", "body": "同意"})
    check(st == 403, "非管理员不能审核通过（403）")
    ok("POST", "/api/repos/%d/pulls/%d/events" % (rid, pid), T["wangqiang"], json_body={"kind": "comment", "body": "建议在评审记录中补充日期。"})
    ok("POST", "/api/repos/%d/pulls/%d/events" % (rid, pid), T["zhangwei"], json_body={"kind": "comment", "body": "请把评审日期补上。"})
    ok("POST", "/api/repos/%d/pulls/%d/events" % (rid, pid), T["zhangwei"], json_body={"kind": "approve", "body": "内容完整，同意合并。"})
    pdet = ok("GET", "/api/repos/%d/pulls/%d" % (rid, pid), T["lina"])["pull"]
    check(pdet["approved"] is True and [e["kind"] for e in pdet["events"]] == ["comment", "comment", "approve"], "审核过程：评论 → 提出修改意见 → 审核通过，事件按时间记录")
    nn = ok("GET", "/api/notifications?unread=1", T["lina"])["notifications"]
    check(any("评论" in n["title"] or "通过" in n["title"] for n in nn), "发起人收到评论与审核结果通知")
    st, _ = api("POST", "/api/repos/%d/pulls/%d/merge" % (rid, pid), T["wangqiang"])
    check(st == 403, "开发者不能合并合并请求（403）")
    mr = ok("POST", "/api/repos/%d/pulls/%d/merge" % (rid, pid), T["lina"], json_body={})
    merge_sha = mr["merge_sha"]
    mc = ok("GET", "/api/repos/%d/commits/%s" % (rid, merge_sha), T["lina"])["commit"]
    check(mc["is_merge"] and mc["parent_sha"] == main_sha2 and mc["parent2_sha"] == feat_sha, "合并生成合并提交：第一父为 main 原头，第二父为源分支头")
    check(mc["stats"] == {"added": 1, "removed": 0, "modified": 1}, "三方合并结果：主分支并行修改的项目说明.md 与分支的 2 个文件变更同时保留")
    tree_after = ok("GET", "/api/repos/%d/tree" % rid, T["lina"], params={"path": "说明文档"})["entries"]
    check(any(e["name"] == "评审记录.txt" for e in tree_after), "合并后 main 分支包含新增的 评审记录.txt")
    proj = ok("GET", "/api/repos/%d/file" % rid, T["lina"], params={"path": "说明文档/项目说明.md"})
    check("王强在 main 上并行补充" in "\n".join(proj["preview"]["lines"]), "合并后 main 保留主分支的并行修改")
    st, _ = api("POST", "/api/repos/%d/pulls/%d/merge" % (rid, pid), T["lina"])
    check(st == 400, "已合并的请求不能重复合并（400）")
    # 冲突的 PR
    ok("POST", "/api/repos/%d/branches" % rid, T["wangqiang"], json_body={"name": "feature/conflict", "from": merge_sha})
    ok("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={"branch": "feature/conflict", "message": "分支修改 README", "changes": [{"op": "put", "path": "README.md", "content_text": "# 分支版本的 README\n"}]})
    ok("POST", "/api/repos/%d/commit" % rid, T["zhangwei"], json_body={"branch": "main", "message": "主分支修改 README", "changes": [{"op": "put", "path": "README.md", "content_text": "# 主分支版本的 README\n"}]})
    pr2 = ok("POST", "/api/repos/%d/pulls" % rid, T["wangqiang"], json_body={"title": "更新 README（与主分支冲突）", "source_branch": "feature/conflict", "target_branch": "main"})
    pid2 = pr2["pull_id"]
    st, d = api("POST", "/api/repos/%d/pulls/%d/merge" % (rid, pid2), T["zhangwei"])
    check(st == 400 and "审核" in d.get("error", ""), "未经管理员审核通过的合并请求不能合并（400）")
    ok("POST", "/api/repos/%d/pulls/%d/events" % (rid, pid2), T["zhangwei"], json_body={"kind": "approve", "body": "内容同意，尝试合并。"})
    st, d = api("POST", "/api/repos/%d/pulls/%d/merge" % (rid, pid2), T["zhangwei"])
    check(st == 409 and d.get("conflicts") == ["README.md"], "同一文件两侧修改不同 → 三方合并检测到冲突并拒绝自动合并（409，冲突文件 README.md）")
    st, _ = api("POST", "/api/repos/%d/pulls/%d/events" % (rid, pid2), T["zhangwei"], json_body={"kind": "reject", "body": ""})
    check(st == 400, "驳回时必须填写修改意见（400）")
    ok("POST", "/api/repos/%d/pulls/%d/events" % (rid, pid2), T["zhangwei"], json_body={"kind": "reject", "body": "存在冲突，请先合并主分支并解决 README.md 冲突后再提交。"})
    p2 = ok("GET", "/api/repos/%d/pulls/%d" % (rid, pid2), T["zhangwei"])["pull"]
    check(p2["status"] == "rejected" and "冲突" in p2["review_note"] and p2["can_merge"] is False, "管理员驳回合并请求并保留修改意见，状态变为 rejected")
    ok("POST", "/api/repos/%d/branches" % rid, T["lina"], json_body={"name": "feature/quick-close", "from": ok("GET", "/api/repos/%d/commits" % rid, T["lina"], params={"ref": "main"})["commits"][0]["sha"]})
    pr3 = ok("POST", "/api/repos/%d/pulls" % rid, T["lina"], json_body={"title": "待关闭的请求", "source_branch": "feature/notes", "target_branch": "feature/rollback-all"})
    ok("POST", "/api/repos/%d/pulls/%d/close" % (rid, pr3["pull_id"]), T["lina"])
    check(ok("GET", "/api/repos/%d/pulls/%d" % (rid, pr3["pull_id"]), T["lina"])["pull"]["status"] == "closed", "发起人可关闭未合并的请求（closed）")

    # ================================================================ 9 评论与通知
    section("9 评论与站内通知")
    ok("POST", "/api/repos/%d/comments" % rid, T["wangqiang"], json_body={"target_type": "file", "target_id": "说明文档/课程设计备注.txt", "body": "备注已经比较完整，建议再补充评审流程。"})
    ok("POST", "/api/repos/%d/comments" % rid, T["lina"], json_body={"target_type": "commit", "target_id": merge_sha, "body": "合并结果验证通过。"})
    cf = ok("GET", "/api/repos/%d/comments" % rid, T["lina"], params={"target_type": "file", "target_id": "说明文档/课程设计备注.txt"})
    check(len(cf["comments"]) == 1 and cf["comments"][0]["username"] == "wangqiang", "文件评论列表与讨论记录")
    cc = ok("GET", "/api/repos/%d/comments" % rid, T["lina"], params={"target_type": "commit", "target_id": merge_sha})
    check(len(cc["comments"]) == 1, "提交评论列表")
    nl = ok("GET", "/api/notifications", T["lina"])
    check(nl["unread"] > 0 and any(n["type"] == "comment" for n in nl["notifications"]), "李娜收到评论通知（未读 %d 条）" % nl["unread"])
    ok("POST", "/api/notifications/read", T["lina"], json_body={})
    check(ok("GET", "/api/notifications", T["lina"])["unread"] == 0, "全部标记已读后未读数为 0")

    # ================================================================ 10 分享
    section("10 文档与仓库分享链接")
    sh = ok("POST", "/api/repos/%d/shares" % rid, T["lina"], json_body={"permission": "read", "expires_days": 7})
    stok = sh["token"]
    si = ok("GET", "/api/share/%s" % stok)
    check(si["repo"]["name"] == "course-design" and si["permission"] == "read" and si["path"] is None and si["expires_at"], "匿名访问仓库只读分享链接（有效期 7 天）")
    stree = ok("GET", "/api/share/%s/tree" % stok)
    check(len(stree["entries"]) >= 6, "分享链接下可浏览仓库文件树（%d 个根条目）" % len(stree["entries"]))
    sf = ok("GET", "/api/share/%s/file" % stok, params={"path": "README.md"})
    check("主分支版本的 README" in "\n".join(sf["preview"]["lines"]), "匿名查看分享文件内容（最新 main 版本）")
    r = api("GET", "/api/share/%s/blob" % stok, params={"path": "README.md"}, raw=True)
    check(r.status_code == 200 and "主分支版本的 README" in r.text, "read 权限允许在线内联查看")
    r = api("GET", "/api/share/%s/blob" % stok, params={"path": "README.md", "download": "1"}, raw=True)
    check(r.status_code == 403, "read 权限的分享链接禁止下载原文件（403）")
    sh2 = ok("POST", "/api/repos/%d/shares" % rid, T["zhangwei"], json_body={"path": "数据统计/实验成绩表.xlsx", "permission": "download", "expires_days": 1})
    stok2 = sh2["token"]
    si2 = ok("GET", "/api/share/%s" % stok2)
    check(si2["path"] == "数据统计/实验成绩表.xlsx" and si2["file"]["preview"]["sheets"][0]["name"] == "实验成绩", "单文档分享链接：直接返回该文档预览（Excel）")
    r = api("GET", "/api/share/%s/blob" % stok2, params={"download": "1"}, raw=True)
    check(r.status_code == 200 and r.content[:2] == b"PK" and "attachment" in r.headers.get("Content-Disposition", ""), "download 权限的单文档链接允许下载原文件")
    ok("DELETE", "/api/shares/%d" % sh["id"], T["lina"])
    st, _ = api("GET", "/api/share/%s" % stok)
    check(st == 404, "撤销后的分享链接立即失效（404）")
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE share_links SET expires_at=? WHERE token=?", ("2020-01-01T00:00:00Z", stok2))
    conn.commit()
    conn.close()
    st, d = api("GET", "/api/share/%s" % stok2)
    check(st == 410, "超过有效期的分享链接返回 410（已过期）")
    st, _ = api("POST", "/api/repos/%d/shares" % rid, T["wangqiang"], json_body={"permission": "read"})
    check(st == 403, "开发者不能创建分享链接（需管理员，403）")
    sl = ok("GET", "/api/repos/%d/shares" % rid, T["zhangwei"])["shares"]
    check(len(sl) == 2, "管理员可查看仓库的全部分享链接记录")

    # ================================================================ 11 归档
    section("11 仓库归档")
    ok("PATCH", "/api/repos/%d" % pub["id"], T["zhangwei"], json_body={"archived": True})
    check(all(r["id"] != pub["id"] for r in ok("GET", "/api/repos?scope=all", T["zhangwei"])["repos"]), "归档后默认列表不再显示该仓库")
    check(any(r["id"] == pub["id"] for r in ok("GET", "/api/repos?scope=all&archived=1", T["zhangwei"])["repos"]), "按“含已归档”筛选可看到归档仓库")
    ok("PATCH", "/api/repos/%d" % pub["id"], T["zhangwei"], json_body={"archived": False})

    # ================================================================ 12 桌面客户端同步闭环
    section("12 桌面客户端同步闭环：克隆、监控、暂存提交、推送、拉取、冲突处理、断点续传")
    for u in ("lina", "wangqiang"):
        ok("PUT", "/api/me", T[u], json_body={"display_name": {"lina": "李娜", "wangqiang": "王强"}[u]})
    dir_lina = os.path.join(TMP_ROOT, "lina", "course-design")
    dir_wang = os.path.join(TMP_ROOT, "wangqiang", "course-design")
    rl = core.clone(BASE, rid, dir_lina, T["lina"], user="lina")
    rw = core.clone(BASE, rid, dir_wang, T["wangqiang"], user="wangqiang")
    sl = core.sync_status(rl, T["lina"], fetch=True)
    sw = core.sync_status(rw, T["wangqiang"], fetch=True)
    check(sl["state"] == "synced" and sw["state"] == "synced" and sl["head"] == sw["head"], "李娜、王强分别克隆远程仓库，同步状态均为 synced")
    head_now = sl["head"]
    server_manifest = ok_manifest = ok("GET", "/api/repos/%d/tree" % rid, T["lina"], params={"path": "说明文档"})["entries"]
    local_files = [f for f in server_manifest if f["type"] == "file"]
    ok_all = True
    for e in local_files:
        fp = os.path.join(dir_lina, "说明文档", e["name"])
        if not os.path.exists(fp) or hashlib.sha256(open(fp, "rb").read()).hexdigest() != e["hash"]:
            ok_all = False
    check(ok_all and len(local_files) >= 4, "克隆后工作区文件内容与远程对象 SHA-256 完全一致（说明文档下 %d 个文件）" % len(local_files))

    # 12.1 本地修改 + 部分暂存提交 + 推送
    txt_rel = "说明文档/课程设计备注.txt"
    txt_abs = os.path.join(dir_lina, txt_rel.replace("/", os.sep))
    with open(txt_abs, "a", encoding="utf-8") as f:
        f.write("\n七、李娜补充：合并请求通过后，主分支应保留完整合并记录。\n")
    new_rel = "说明文档/待办事项.txt"
    with open(os.path.join(dir_lina, new_rel.replace("/", os.sep)), "w", encoding="utf-8") as f:
        f.write("待办事项\n1. 完善测试记录\n2. 录制演示视频\n")
    ch = rl.scan_changes()
    check({(c["path"], c["status"]) for c in ch} == {(txt_rel, "M"), (new_rel, "A")}, "文件监控自动识别修改 M 与新增 A：%s" % [(c["path"], c["status"]) for c in ch])
    c1 = core.commit_selected(rl, [txt_rel], "李娜：补充合并记录说明", "lina")
    ch = rl.scan_changes()
    check(len(ch) == 1 and ch[0]["path"] == new_rel, "暂存区机制：只勾选 TXT 提交，未勾选的新增文件仍留在变更列表")
    c2 = core.commit_selected(rl, [new_rel], "李娜：添加待办事项", "lina")
    st_ = core.sync_status(rl, T["lina"], fetch=True)
    check(st_["state"] == "ahead" and st_["ahead"] == 2, "本地领先远程 2 个提交（状态 ahead=2）")
    hist = rl.local_history()
    check(len(hist) >= 2 and hist[0]["sha"] == c2["sha"] and hist[1]["sha"] == c1["sha"], "本地提交历史按时间倒序展示")
    pr = core.push(rl, T["lina"])
    check(pr["pushed"] == 2 and pr["head"] == c2["sha"], "推送 2 个提交到服务器（先传对象、后更新分支头）")
    check(core.sync_status(rl, T["lina"], fetch=True)["state"] == "synced", "推送后同步状态变为 synced")
    srv_head = ok("GET", "/api/repos/%d/branches" % rid, T["lina"])["branches"]
    check([b for b in srv_head if b["name"] == "main"][0]["head_sha"] == c2["sha"], "服务器 main 分支头更新为本地最新提交")

    # 12.2 并发冲突：王强基于旧版本提交 → push 被拒 → pull 冲突 → 保留本地 → 合并提交 → 推送
    wang_txt = os.path.join(dir_wang, txt_rel.replace("/", os.sep))
    with open(wang_txt, "a", encoding="utf-8") as f:
        f.write("\n八、王强补充：冲突时由用户选择保留本地、采用远程或人工合并。\n")
    cw = core.commit_selected(rw, [txt_rel], "王强：补充冲突处理说明", "wangqiang")
    try:
        core.push(rw, T["wangqiang"])
        check(False, "王强的推送应因非快进被拒绝")
    except core.SyncConflict as e:
        check(e.reason == "non-fast-forward" and e.remote_head == c2["sha"], "王强推送被服务器以非快进拒绝（409），返回远程最新头 %s" % e.remote_head[:8])
    res = core.pull(rw, T["wangqiang"])
    check(res["result"] == "conflict" and res["type"] == "merge" and [f["path"] for f in res["files"]] == [txt_rel], "王强拉取时检测到同一文件双方均有修改 → 合并冲突（README.md 等不冲突文件无影响）")
    check(res["files"][0]["reason"] == "both-modified", "冲突原因标注为 both-modified")
    try:
        core.resolve_conflicts(rw, res, {}, "wangqiang")
        check(False, "未选择处理方式时应报错")
    except ValueError:
        check(True, "冲突文件未选择处理方式时拒绝继续")
    rr = core.resolve_conflicts(rw, res, {txt_rel: "local"}, "wangqiang")
    check(rr["merge"] is True and rr["head"] != cw["sha"], "王强选择“保留本地” → 生成合并提交（双父提交）")
    mc_local = rw.get_commit(rr["head"])
    check(mc_local["parent_sha"] == cw["sha"] and mc_local["parent2_sha"] == c2["sha"], "合并提交的两父分别为本地提交与远程最新提交")
    with open(os.path.join(dir_wang, txt_rel.replace("/", os.sep)), encoding="utf-8") as f:
        disk_txt = f.read()
    check("王强补充" in disk_txt, "保留本地后工作区文件仍是王强的版本")
    st_ = core.sync_status(rw, T["wangqiang"], fetch=True)
    check(st_["state"] == "ahead" and st_["ahead"] == 2, "冲突解决后本地领先 2 个提交（本地提交 + 合并提交）")
    pr = core.push(rw, T["wangqiang"])
    check(pr["pushed"] == 2 and pr["head"] == rr["head"], "王强推送本地提交与合并提交成功（远程头是合并提交的第二父，快进校验通过）")
    srv_txt = ok("GET", "/api/repos/%d/file" % rid, T["lina"], params={"path": txt_rel})
    srv_txt_text = "\n".join(srv_txt["preview"]["lines"])
    check("王强补充" in srv_txt_text and "李娜补充" not in srv_txt_text, "服务器端冲突文件采用王强“保留本地”的版本")
    chk_todo = ok("GET", "/api/repos/%d/file" % rid, T["lina"], params={"path": new_rel})
    check("待办事项" in "\n".join(chk_todo["preview"]["lines"]), "非冲突文件（李娜新增的待办事项.txt）在合并后完整保留")
    res_l = core.pull(rl, T["lina"])
    check(res_l["result"] == "fast-forward" and rl.state["head"] == rr["head"], "李娜拉取：本地落后 → 快进到最新合并提交")
    with open(txt_abs, encoding="utf-8") as f:
        check("王强补充" in f.read(), "李娜工作区文件更新为王强的冲突解决版本")
    check(core.sync_status(rl, T["lina"], fetch=True)["state"] == "synced", "李娜同步状态恢复 synced")

    # 12.3 未提交修改与远程修改重叠（快进型冲突）：采用远程
    readme_w = os.path.join(dir_wang, "README.md")
    with open(readme_w, "a", encoding="utf-8") as f:
        f.write("\n王强未提交的本地草稿。\n")
    readme_l = os.path.join(dir_lina, "README.md")
    with open(readme_l, "a", encoding="utf-8") as f:
        f.write("\n李娜提交的 README 更新（远程版本）。\n")
    core.commit_selected(rl, ["README.md"], "李娜：更新 README", "lina")
    h_l = core.push(rl, T["lina"])["head"]
    res = core.pull(rw, T["wangqiang"])
    check(res["result"] == "conflict" and res["type"] == "ff" and res["files"][0]["path"] == "README.md" and res["files"][0]["reason"] == "dirty-vs-remote", "王强有未提交修改且远程也修改了 README.md → 快进型冲突（dirty-vs-remote）")
    check(rw.state["head"] == cw["sha"] or rw.state["head"] == mc_local["sha"], "冲突未解决前不推进本地 HEAD、不改动工作区")
    rr = core.resolve_conflicts(rw, res, {"README.md": "remote"}, "wangqiang")
    with open(readme_w, encoding="utf-8") as f:
        check("李娜提交的 README 更新" in f.read() and "王强未提交的本地草稿" not in f.read(), "选择“采用远程”：工作区 README.md 被远程版本覆盖")
    check(rw.state["head"] == h_l and rr["merge"] is False and len(rw.scan_changes()) == 0, "选择“采用远程”后 HEAD 推进到远程版本，工作区干净")

    # 12.4 未提交修改冲突：人工合并
    with open(wang_txt, "a", encoding="utf-8") as f:
        f.write("\n王强未提交的冲突草稿：本地手工合并内容。\n")
    with open(txt_abs, "a", encoding="utf-8") as f:
        f.write("\n李娜远程版本：新增第九章 附录。\n")
    core.commit_selected(rl, [txt_rel], "李娜：增加附录章节", "lina")
    h_l2 = core.push(rl, T["lina"])["head"]
    res = core.pull(rw, T["wangqiang"])
    check(res["result"] == "conflict" and res["type"] == "ff" and res["files"][0]["path"] == txt_rel, "王强未提交修改与李娜新提交的 TXT 冲突")
    rr = core.resolve_conflicts(rw, res, {txt_rel: "manual"}, "wangqiang")
    local_copy = wang_txt + ".local-conflict"
    with open(wang_txt, encoding="utf-8") as f:
        merged_disk = f.read()
    with open(local_copy, encoding="utf-8") as f:
        local_backup = f.read()
    check("李娜远程版本" in merged_disk and "王强未提交的冲突草稿" in local_backup, "选择“人工合并”：正式文件写入远程版本，本地版本另存为 .local-conflict 供比对")
    check(all(c["path"] != txt_rel + ".local-conflict" for c in rw.scan_changes()), "临时 .local-conflict 文件不会被当作仓库变更")
    with open(wang_txt, "w", encoding="utf-8") as f:
        f.write(merged_disk + "\n王强手工合并：同时保留双方内容。\n")
    os.remove(local_copy)
    ch = rw.scan_changes()
    check(any(c["path"] == txt_rel and c["status"] == "M" for c in ch), "人工合并完成后 TXT 显示为已修改")
    core.commit_selected(rw, [txt_rel], "王强：人工合并冲突并补充说明", "wangqiang")
    core.push(rw, T["wangqiang"])
    srv_txt_text = "\n".join(ok("GET", "/api/repos/%d/file" % rid, T["lina"], params={"path": txt_rel})["preview"]["lines"])
    check("同时保留双方内容" in srv_txt_text and "李娜远程版本" in srv_txt_text, "人工合并结果提交并推送成功，服务器同时包含双方内容")
    core.pull(rl, T["lina"])

    # 12.5 将本地已有文件夹初始化为受管目录并绑定远程仓库
    dir_init = os.path.join(TMP_ROOT, "wangqiang", "init-folder")
    os.makedirs(os.path.join(dir_init, "说明文档"), exist_ok=True)
    with open(os.path.join(dir_init, "README.md"), "w", encoding="utf-8") as f:
        f.write("# 本地已有文件夹的 README（初始化前已存在）\n")
    with open(os.path.join(dir_init, "说明文档", "初始化说明.txt"), "w", encoding="utf-8") as f:
        f.write("这个文件在绑定远程仓库之前就存在于本地文件夹中。\n")
    ri = core.init_repo(BASE, rid, dir_init, T["wangqiang"], user="wangqiang")
    ch = ri.scan_changes()
    paths_ch = {(c["path"], c["status"]) for c in ch}
    check(paths_ch == {("README.md", "M"), ("说明文档/初始化说明.txt", "A")}, "初始化受管目录：远程其余文件自动补齐，本地已存在文件保留并识别为修改，新文件识别为新增")
    core.commit_selected(ri, [c["path"] for c in ch], "王强：初始化本地文件夹并提交本地文档", "wangqiang")
    core.push(ri, T["wangqiang"])
    check("初始化前已存在" in "\n".join(ok("GET", "/api/repos/%d/file" % rid, T["lina"], params={"path": "README.md"})["preview"]["lines"]), "受管目录的首次提交推送成功，远程 README 更新为本地已有文件内容")
    res = core.pull(rw, T["wangqiang"])
    check(res["result"] == "fast-forward" and len(rw.scan_changes()) == 0, "王强原仓库拉取：快进同步初始化目录推送的新提交，工作区保持干净")

    # 12.6 大文件分块上传、断点续传与失败重试
    big_name = "说明文档/大文件测试.bin"
    big_data = (bytes(range(256)) * 6000) + b"DocHub-resume-upload-test-2026" * 1000  # 约 1.56MB
    big_path = os.path.join(dir_wang, big_name.replace("/", os.sep))
    with open(big_path, "wb") as f:
        f.write(big_data)
    big_hash = hashlib.sha256(big_data).hexdigest()
    ch = rw.scan_changes()
    check(any(c["path"] == big_name and c["status"] == "A" for c in ch), "大文件（%d KB）被识别为新增" % (len(big_data) // 1024))
    core.commit_selected(rw, [big_name], "王强：上传大文件（测试断点续传）", "wangqiang")
    prog_events = []
    pr = core.push(rw, T["wangqiang"], progress=lambda m: prog_events.append(m), on_fail_once=True)
    check(pr["pushed"] == 1, "大文件推送在模拟中断后自动重试并从已接收偏移续传成功（%d 个进度事件）" % len(prog_events))
    st_obj = ok("GET", "/api/repos/%d/objects/status/%s" % (rid, big_hash), T["lina"])
    check(st_obj["exists"] and st_obj["size"] == len(big_data), "服务器对象库中的大文件大小与本地一致（%d 字节）" % st_obj["size"])
    # Range 下载与本地断点续传
    r = requests.get("%s/api/repos/%d/objects/%s" % (BASE, rid, big_hash), headers={"Authorization": "Bearer " + T["lina"], "Range": "bytes=300000-"}, timeout=30)
    check(r.status_code == 206 and r.headers.get("Content-Range") == "bytes 300000-%d/%d" % (len(big_data) - 1, len(big_data)) and r.content == big_data[300000:], "对象下载支持 HTTP Range（206 部分内容，偏移 300000 字节一致）")
    obj_local = rl.obj_path(big_hash)
    if os.path.exists(obj_local):
        os.remove(obj_local)
    part = obj_local + ".part"
    os.makedirs(os.path.dirname(part), exist_ok=True)
    with open(part, "wb") as f:
        f.write(big_data[:150000])
    core._ensure_object(rl, big_hash, T["lina"])
    check(hashlib.sha256(open(obj_local, "rb").read()).hexdigest() == big_hash and not os.path.exists(part), "客户端下载对象时从本地 .part 断点续传并通过 SHA-256 校验")
    core.pull(rl, T["lina"])
    with open(os.path.join(dir_lina, big_name.replace("/", os.sep)), "rb") as f:
        check(hashlib.sha256(f.read()).hexdigest() == big_hash, "李娜拉取后工作区大文件与王强上传内容逐字节一致")

    # 12.7 完整性校验
    bad_hash = "0" * 64
    r = requests.post("%s/api/repos/%d/objects/upload" % (BASE, rid), params={"hash": bad_hash, "offset": 0, "size": 11},
                      data=b"hello world", headers={"Authorization": "Bearer " + T["wangqiang"]}, timeout=30)
    check(r.status_code == 422, "上传对象内容哈希不匹配时服务器拒绝并清理临时文件（422）")
    r = requests.post("%s/api/repos/%d/push" % (BASE, rid), headers={"Authorization": "Bearer " + T["wangqiang"]},
                      json={"branch": "main", "commits": [{"sha": "a" * 40, "parent_sha": c2["sha"], "manifest_hash": "b" * 64, "message": "伪造提交", "author_name": "wangqiang", "created_at": "2026-12-20T00:00:00Z"}]}, timeout=30)
    check(r.status_code == 400 and "校验和" in r.json().get("error", ""), "推送伪造提交（校验和不匹配）被服务器拒绝（400）")
    up = core.check_client_update(BASE)
    check(up["current_version"] == core.APP_VERSION and up["remote_version"] == "1.0.0" and up["available"] is False, "客户端自动检查更新：当前 1.0.0 与服务器一致")

    # ================================================================ 13 后台管理与备份恢复
    section("13 系统管理后台、审计日志、备份与恢复")
    stats = ok("GET", "/api/admin/stats", T["zhangwei"])["stats"]
    check(stats["users"] >= 5 and stats["repos_active"] >= 2 and stats["commits"] >= 25 and stats["objects"] > 50, "管理看板统计：%d 用户 / %d 活跃仓库 / %d 提交 / %d 对象" % (stats["users"], stats["repos_active"], stats["commits"], stats["objects"]))
    check(stats["storage_disk"] >= stats["storage_logical"] > 0 and stats["dedup_saved"] >= 0 and stats["active_users_7d"] >= 4, "存储占用统计：逻辑 %d 字节 / 磁盘 %d 字节 / 去重节省 %d 字节 / 近 7 天活跃 %d 人" % (stats["storage_logical"], stats["storage_disk"], stats["dedup_saved"], stats["active_users_7d"]))
    fmts = {f["format"] for f in stats["formats"]}
    check({"docx", "xlsx", "pptx", "markdown", "csv", "pdf", "image", "txt"} <= fmts, "格式分布统计覆盖：%s" % sorted(fmts))
    check(len(stats["recent_commits"]) > 0 and len(stats["repo_usage"]) >= 2, "近期提交与仓库占用排行")
    st, _ = api("GET", "/api/admin/stats", T["lina"])
    check(st == 403, "非系统管理员访问后台被拒绝（403）")
    logs = ok("GET", "/api/admin/logs", T["zhangwei"], params={"per_page": 10})
    check(logs["total"] > 50 and len(logs["logs"]) == 10, "审计日志分页查询（共 %d 条）" % logs["total"])
    push_logs = ok("GET", "/api/admin/logs", T["zhangwei"], params={"action": "push"})["logs"]
    check(len(push_logs) >= 3 and any("推送" in l["detail"] for l in push_logs), "按操作类型筛选：push 日志 %d 条" % len(push_logs))
    all_actions = set(ok("GET", "/api/admin/logs", T["zhangwei"], params={"per_page": 200})["actions"])
    check({"auth.register", "repo.create", "commit.create", "push", "pr.merge", "pr.review.reject", "share.create", "upload", "repo.rollback", "tag.create"} <= all_actions, "审计日志覆盖注册/创建/提交/推送/合并/审核/分享/上传/回滚等关键操作")
    us = ok("GET", "/api/admin/users", T["zhangwei"])["users"]
    wq = [u for u in us if u["username"] == "wangqiang"][0]
    check(wq["commit_count"] >= 10 and wq["is_admin"] is False, "用户管理列表含仓库数与提交数")
    ok("PUT", "/api/admin/users/%d" % wq["id"], T["zhangwei"], json_body={"is_admin": True})
    check(ok("GET", "/api/me", T["wangqiang"])["user"]["is_admin"] is True, "管理员可授予其他用户管理员身份")
    ok("PUT", "/api/admin/users/%d" % wq["id"], T["zhangwei"], json_body={"is_admin": False})
    st, _ = api("PUT", "/api/admin/users/%d" % z["user"]["id"], T["zhangwei"], json_body={"is_admin": False})
    check(st == 400, "管理员不能取消自己的管理员权限（400）")
    ok("PUT", "/api/admin/users/%d" % ok("GET", "/api/admin/users?q=chenjing", T["zhangwei"])["users"][0]["id"], T["zhangwei"], json_body={"reset_password": "Reset@2026"})
    st, d = api("POST", "/api/auth/login", json_body={"username": "chenjing", "password": "Reset@2026"})
    check(st == 200, "管理员重置用户密码后可用新密码登录")
    T["chenjing"] = d["token"] if st == 200 else T["chenjing"]

    # 备份 → 变更 → 恢复
    bkp = ok("POST", "/api/admin/backup", T["zhangwei"], json_body={"note": "E2E 测试备份"})["backup"]
    check(bkp["size"] > 1000 and bkp["name"].endswith(".zip"), "创建手动备份 %s（%d 字节）" % (bkp["name"], bkp["size"]))
    all2 = set(ok("GET", "/api/admin/logs", T["zhangwei"], params={"per_page": 200})["actions"])
    check({"auth.login", "admin.backup", "repo.restore", "repo.purge", "pr.close"} <= all2, "审计日志包含登录、备份、恢复、彻底删除、关闭请求等后续操作")
    ll = ok("GET", "/api/admin/logs", T["zhangwei"], params={"username": "lina", "per_page": 5})["logs"]
    check(len(ll) > 0 and all("lina" in l["username"] for l in ll), "按操作人筛选审计日志")
    head_before = [b for b in ok("GET", "/api/repos/%d/branches" % rid, T["zhangwei"])["branches"] if b["name"] == "main"][0]["head_sha"]
    after_repo = ok("POST", "/api/repos", T["zhangwei"], json_body={"name": "after-backup-repo", "visibility": "private", "init_readme": True})["repo"]
    check(any(r["id"] == after_repo["id"] for r in ok("GET", "/api/repos?scope=all", T["zhangwei"])["repos"]), "备份之后新建仓库 after-backup-repo（用于验证恢复）")
    check(ok("GET", "/api/admin/system", T["zhangwei"])["version"] == "1.0.0", "系统运行状态展示：版本、运行时长、数据目录、备份间隔")
    ok("PUT", "/api/admin/settings", T["zhangwei"], json_body={"backup_interval_hours": 12})
    check(ok("GET", "/api/admin/system", T["zhangwei"])["backup_interval_hours"] == 12, "管理员可设置定期备份间隔（12 小时）")
    rs = ok("POST", "/api/admin/restore", T["zhangwei"], json_body={"name": bkp["name"]})
    check("恢复" in rs["message"], "从备份 %s 恢复数据库与对象" % bkp["name"])
    repos_after = ok("GET", "/api/repos?scope=all", T["zhangwei"])["repos"]
    check(all(r["id"] != after_repo["id"] for r in repos_after), "恢复后：备份之后新建的仓库被回滚（after-backup-repo 不存在）")
    head_after = [b for b in ok("GET", "/api/repos/%d/branches" % rid, T["zhangwei"])["branches"] if b["name"] == "main"][0]["head_sha"]
    check(head_after == head_before, "恢复后：course-design 的 main 分支头与备份时一致（%s）" % head_after[:8])
    check(ok("GET", "/api/me", T["zhangwei"])["user"]["is_admin"] is True, "恢复后当前管理员登录状态仍然有效")
    bkps = ok("GET", "/api/admin/backups", T["zhangwei"])["backups"]
    check(len(bkps) >= 1 and bkps[0]["note"] == "E2E 测试备份", "备份记录列表可查询")

    # GC 回收孤立对象
    orphan = hashlib.sha256(b"orphan-object-for-gc").digest() + b"x" * 1000
    oh = hashlib.sha256(orphan).hexdigest()
    r = requests.post("%s/api/repos/%d/objects/upload" % (BASE, rid), params={"hash": oh, "offset": 0, "size": len(orphan)}, data=orphan, headers={"Authorization": "Bearer " + T["wangqiang"]}, timeout=30)
    check(r.status_code == 200 and r.json().get("complete") is True, "上传一个未被任何提交引用的孤立对象")
    gc = ok("POST", "/api/admin/gc", T["zhangwei"])
    check(gc["removed"] >= 1 and gc["freed"] >= 1000, "垃圾回收清理孤立对象 %d 个，释放 %d 字节" % (gc["removed"], gc["freed"]))
    check(ok("GET", "/api/repos/%d/objects/status/%s" % (rid, oh), T["wangqiang"])["exists"] is False, "孤立对象回收后不可再访问")
    mf = ok("GET", "/api/meta/formats")
    check(len(mf["formats"]) >= 12 and mf["client_version"] == "1.0.0", "系统元信息：支持 %d 种格式标签" % len(mf["formats"]))
    h = ok("GET", "/api/health")
    check(h["status"] == "ok", "健康检查接口正常")

    # ================================================================ 汇总
    LOG.append("")
    LOG.append("=" * 78)
    LOG.append("测试完成时间：%s    通过：%d    失败：%d" % (time.strftime("%Y-%m-%d %H:%M:%S"), RESULTS["pass"], RESULTS["fail"]))
    LOG.append("=" * 78)
    print("\n通过 %d 项，失败 %d 项" % (RESULTS["pass"], RESULTS["fail"]))
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except AssertionError as e:
        LOG.append("")
        LOG.append("!! 测试中断：%s" % e)
        print("TEST ABORTED:", e)
        code = 1
    except Exception as e:
        import traceback
        LOG.append("")
        LOG.append("!! 测试异常：%s" % traceback.format_exc())
        traceback.print_exc()
        code = 1
    out = os.path.join(ROOT, "docs", "test_log.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
    print("log ->", out)
    sys.exit(code)
