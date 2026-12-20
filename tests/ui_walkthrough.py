# -*- coding: utf-8 -*-
"""DocHub Web 前端浏览器走查（Playwright + 本机 Chrome）。

逐页打开主要页面，收集控制台异常、页面异常与失败请求，并核对页面关键内容。
发现问题的页面会截图保存到 tests/tmp_ui/ 便于定位。
"""
import json
import os
import sys
import time
import urllib.parse

from playwright.sync_api import sync_playwright

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS_DIR)
BASE = os.environ.get("DOCHUB_URL", "http://127.0.0.1:8686").rstrip("/")
SEED = json.load(open(os.path.join(ROOT, "docs", "demo_seed.json"), encoding="utf-8"))
SHOT_DIR = os.path.join(TESTS_DIR, "tmp_ui")
os.makedirs(SHOT_DIR, exist_ok=True)

FAILS = []
ERRORS = []
CHECKS = [0]


def check(name, cond, detail=""):
    CHECKS[0] += 1
    if not cond:
        FAILS.append((name, detail))
        print("  [FAIL] %s  %s" % (name, str(detail)[:200]))


class Watcher:
    ignore_admin_403 = False
    ignore_share_404 = False

    def __init__(self, page, label):
        self.page = page
        self.label = label
        self.errors = []
        self._h_console = lambda msg: self._console(msg)
        self._h_pageerr = lambda e: self._add("pageerror", str(e))
        self._h_resp = lambda resp: self._response(resp)
        page.on("console", self._h_console)
        page.on("pageerror", self._h_pageerr)
        page.on("response", self._h_resp)

    def detach(self):
        try:
            self.page.remove_listener("console", self._h_console)
            self.page.remove_listener("pageerror", self._h_pageerr)
            self.page.remove_listener("response", self._h_resp)
        except Exception:
            pass

    def _add(self, kind, text):
        self.errors.append((self.label, kind, text))
        ERRORS.append((self.label, kind, text))

    def _console(self, msg):
        if msg.type == "error" and not msg.text.startswith("Failed to load resource"):
            self._add("console", msg.text[:300])

    def _response(self, resp):
        if resp.status >= 400:
            url = resp.url
            if self.ignore_admin_403 and resp.status == 403 and "/api/admin/" in url:
                return
            if self.ignore_share_404 and "/api/share/" in url:
                return
            if "/api/" in url:
                self._add("http%d" % resp.status, url.replace(BASE, "")[:200])


def settle(page, ms=700):
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    page.wait_for_timeout(ms)


def visit(page, label, route, expects, selectors=None, shot_on_fail=True):
    w = Watcher(page, label)
    page.goto(BASE + "/#" + route, wait_until="domcontentloaded")
    settle(page)
    # 路由渲染是异步串行队列，轮询等待目标内容出现，避免上一页残留文本造成误判
    deadline = time.time() + 5.0
    text = page.inner_text("#app")
    while time.time() < deadline and not all(exp in text for exp in expects):
        page.wait_for_timeout(150)
        text = page.inner_text("#app")
    ok = True
    for exp in expects:
        if exp not in text:
            check("%s 包含「%s」" % (label, exp), False, text[:200].replace("\n", " | "))
            ok = False
            break
    if ok and selectors:
        for sel in selectors:
            if page.query_selector(sel) is None:
                check("%s 存在元素 %s" % (label, sel), False, "未找到选择器")
                ok = False
                break
    if not ok:
        if shot_on_fail:
            try:
                page.screenshot(path=os.path.join(SHOT_DIR, label.replace("/", "_") + ".png"))
            except Exception:
                pass
    else:
        check(label + " 渲染正常", True)
    if w.errors:
        for e in w.errors:
            check("%s 无控制台/接口错误" % label, False, "%s %s" % (e[1], e[2]))
    elif ok:
        check("%s 无控制台/接口错误" % label, True)
    w.detach()


def main():
    q = urllib.parse.quote
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--force-device-scale-factor=1"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        page = ctx.new_page()

        # ---------------- 登录 ----------------
        print("== 登录与会话")
        check("匿名访问 #/dashboard 跳转到登录页", True)
        page.goto(BASE + "/#/dashboard", wait_until="domcontentloaded")
        settle(page, 500)
        check("未登录时被重定向到 #/login", page.url.endswith("#/login"), page.url)
        check("登录页展示演示账号说明", "DocHub@2026" in page.inner_text("#app"))
        page.fill("#f-username", "zhangwei")
        page.fill("#f-password", "DocHub@2026")
        page.click("#auth-submit")
        page.wait_for_timeout(1200)
        settle(page, 400)
        check("登录后进入总览页", page.url.endswith("#/dashboard"), page.url)
        check("总览页显示问候语与仓库卡片", "张伟" in page.inner_text("#app") and "course-design" in page.inner_text("#app"))

        # ---------------- 主要页面 ----------------
        print("== 总览 / 组织 / 仓库列表")
        visit(page, "dashboard", "/dashboard", ["course-design", "公开仓库"])
        visit(page, "dashboard-mine", "/dashboard?scope=mine", ["course-notes"])
        visit(page, "dashboard-public", "/dashboard?scope=public", ["course-notes"])
        visit(page, "orgs", "/orgs", ["课程协作团队"])
        visit(page, "org-detail", "/orgs/%d" % SEED["org_id"], ["课程协作团队", "成员与角色", "course-design"])

        print("== 仓库文件树与多格式预览")
        rid = SEED["repo_course_design"]["id"]
        visit(page, "repo-tree", "/repos/%d/tree" % rid, ["README.md", "教学文档", "数据统计", "演示文稿", "图片素材", "说明文档"])
        visit(page, "repo-tree-sub", "/repos/%d/tree?path=%s" % (rid, q("说明文档")), ["课程设计备注.txt", "项目说明.md", "平台使用手册.pdf", "小组成员通讯录.csv"])
        files = [
            ("README.md", ["DocHub", "快速开始"], None),
            ("教学文档/民航文档版本管理平台设计报告.docx", ["DocHub 文档版本管理系统设计报告", "一、项目背景"], None),
            ("数据统计/实验成绩表.xlsx", ["实验成绩"], [".sheet-table"]),
            ("演示文稿/开题汇报.pptx", ["开题汇报", "预期成果"], [".ppt-wrap .slide"]),
            ("说明文档/平台使用手册.pdf", ["查看抽取的文本"], ["iframe.pdf-frame"]),
            ("教学文档/旧版报告样例.doc", ["旧版二进制格式"], None),
            ("图片素材/系统架构图.png", ["系统架构图"], [".img-stage img"]),
            ("说明文档/小组成员通讯录.csv", ["学号", "张伟", "学习委员"], [".sheet-table"]),
            ("说明文档/课程设计备注.txt", ["课程设计备注"], None),
            ("说明文档/项目说明.md", ["项目说明"], None),
            ("演示文稿/旧版汇报样例.ppt", ["旧版二进制格式"], None),
            ("数据统计/旧版成绩表样例.xls", ["旧版二进制格式"], None),
            ("图片素材/数据流示意图.svg", [], [".img-stage img"]),
        ]
        for path, expects, sels in files:
            visit(page, "file-" + path.split("/")[-1], "/repos/%d/file?path=%s" % (rid, q(path)), expects, selectors=sels)

        print("== 编辑、提交历史、差异对比")
        visit(page, "repo-edit", "/repos/%d/edit?path=%s" % (rid, q("说明文档/课程设计备注.txt")), ["保存并提交", "课程设计备注"])
        visit(page, "repo-commits", "/repos/%d/commits" % rid, ["提交历史", "更新文档到第二版"])
        visit(page, "commit-detail", "/repos/%d/commit/%s" % (rid, SEED["repo_course_design"]["merge_sha"]), ["合并提交", "评审记录"])
        v1, v2 = SEED["repo_course_design"]["head_v1"], SEED["repo_course_design"]["head_v2"]
        visit(page, "compare-v1-v2", "/repos/%d/compare?base=%s&head=%s" % (rid, v1, v2),
              ["变更文件", "民航文档版本管理平台设计报告.docx", "实验成绩表.xlsx", "开题汇报.pptx", "课程设计备注.txt"])

        print("== 合并请求 / 分支 / 标签 / 设置")
        prs = SEED["repo_course_design"]["prs"]
        visit(page, "repo-pulls", "/repos/%d/pulls" % rid, ["补充评审记录与设计备注", "开题汇报演示文稿新增"])
        visit(page, "pr-merged", "/repos/%d/pulls/%d" % (rid, prs["merged"]), ["已合并", "内容完整，同意合并", "合并提交"])
        visit(page, "pr-open", "/repos/%d/pulls/%d" % (rid, prs["open_mergeable"]), ["待审核", "同意合并", "合并"])
        visit(page, "pr-conflict", "/repos/%d/pulls/%d" % (rid, prs["open_conflict"]), ["待审核", "README"])
        visit(page, "pr-closed", "/repos/%d/pulls/%d" % (rid, prs["closed"]), ["已关闭", "草稿"])
        visit(page, "branches", "/repos/%d/branches" % rid, ["feature/slides", "v1.0", "v2.0"])
        visit(page, "repo-settings", "/repos/%d/settings" % rid, ["基本信息", "仓库成员", "分享链接"])

        print("== 全局页面与个人设置")
        visit(page, "all-pulls", "/pulls", ["合并请求", "补充评审记录与设计备注"])
        visit(page, "notifications", "/notifications", ["通知"])
        visit(page, "trash", "/trash", ["回收站", "old-materials"])
        visit(page, "profile", "/profile", ["个人设置", "个人访问令牌"])

        print("== 管理后台")
        visit(page, "admin-overview", "/admin?tab=overview", ["运行总览", "文档格式分布", "系统运行状态", "仓库占用排行", "最近提交"])
        visit(page, "admin-users", "/admin?tab=users", ["用户列表", "张伟", "李娜", "陈静"])
        visit(page, "admin-repos", "/admin?tab=repos", ["全部仓库", "course-design", "old-materials"])
        visit(page, "admin-logs", "/admin?tab=logs", ["审计日志", "操作类型"])
        visit(page, "admin-backups", "/admin?tab=backups", ["备份与恢复", SEED["backup"], "回收孤立对象"])

        print("== 归档仓库与公开仓库")
        visit(page, "public-repo", "/repos/%d/tree" % SEED["repo_course_notes"]["id"], ["课程笔记", "README.md"])
        visit(page, "archived-repo", "/repos/%d/tree" % SEED["repo_thesis"]["id"], ["论文正文", "答辩材料", "已归档"])

        # 非管理员访问后台应显示无权限
        print("== 权限界面（只读成员 / 开发者）")
        ctx2 = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        p2 = ctx2.new_page()
        w2 = Watcher(p2, "chenjing")
        p2.goto(BASE + "/#/login", wait_until="domcontentloaded")
        settle(p2, 400)
        p2.fill("#f-username", "chenjing"); p2.fill("#f-password", "DocHub@2026"); p2.click("#auth-submit")
        p2.wait_for_timeout(1000)
        p2.goto(BASE + "/#/repos/%d/tree" % rid, wait_until="domcontentloaded")
        settle(p2)
        t = p2.inner_text("#app")
        check("只读成员可浏览私有仓库（组织成员）", "README.md" in t and "只读" in t and "上传文件" not in t, t[:160].replace("\n", " | "))
        w2.ignore_admin_403 = True
        p2.goto(BASE + "/#/admin?tab=overview", wait_until="domcontentloaded")
        settle(p2)
        check("非管理员访问管理后台显示无权限页", "没有访问权限" in p2.inner_text("#app"), p2.inner_text("#app")[:150].replace("\n", " | "))
        w2.ignore_admin_403 = False
        ctx2.close()

        # ---------------- 分享页（匿名） ----------------
        print("== 只读分享页（匿名上下文）")
        ctx3 = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        p3 = ctx3.new_page()
        w3 = Watcher(p3, "share")
        tok = SEED["shares"]["repo_read"]
        p3.goto(BASE + "/share/" + tok, wait_until="domcontentloaded")
        settle(p3)
        t = p3.inner_text("#app")
        check("仓库只读分享页（/share/<token>）展示目录", "DocHub 只读分享" in t and "README.md" in t, t[:200].replace("\n", " | "))
        check("只读分享页不显示登录后的侧边栏", p3.query_selector(".sidebar") is None)
        p3.goto(BASE + "/#/share/" + tok + "/file?path=" + q("教学文档/民航文档版本管理平台设计报告.docx"), wait_until="domcontentloaded")
        settle(p3)
        t = p3.inner_text("#app")
        check("分享页文件预览（docx）正常", "民航文档版本管理平台" in t and "仅在线查看" in t, t[:200].replace("\n", " | "))
        check("仅查看权限下不出现下载按钮", "下载文件" not in t)
        tokf = SEED["shares"]["file_download"]
        p3.goto(BASE + "/share/" + tokf, wait_until="domcontentloaded")
        settle(p3)
        t = p3.inner_text("#app")
        check("单文件分享页（xlsx）展示预览与下载按钮", "实验成绩表" in t and "下载文件" in t, t[:200].replace("\n", " | "))
        blob = p3.request.get(BASE + "/api/share/%s/blob?path=%s&download=1" % (tokf, q("数据统计/实验成绩表.xlsx")))
        check("可下载分享链接允许下载原文件", blob.status == 200 and len(blob.body()) > 1000, blob.status)
        blob2 = p3.request.get(BASE + "/api/share/%s/blob?path=%s&download=1" % (tok, q("README.md")))
        check("只读分享链接下载被拒绝（403）", blob2.status == 403, blob2.status)
        w3.ignore_share_404 = True
        p3.goto(BASE + "/#/share/not-exist-token", wait_until="domcontentloaded")
        settle(p3, 500)
        check("不存在的分享令牌显示错误提示", "分享链接不存在" in p3.inner_text("#app") or "加载失败" in p3.inner_text("#app"), p3.inner_text("#app")[:120])
        w3.detach()
        if w3.errors:
            for e in w3.errors:
                check("分享页无控制台/接口错误", False, "%s %s" % (e[1], e[2]))
        ctx3.close()

        browser.close()

    print("\n---------------- 走查结果 ----------------")
    print("检查项：%d，失败：%d，控制台/接口错误：%d" % (CHECKS[0], len(FAILS), len(ERRORS)))
    for name, detail in FAILS:
        print("  [FAIL] %s :: %s" % (name, str(detail)[:200]))
    seen = set()
    for label, kind, text in ERRORS:
        key = (kind, text)
        if key in seen:
            continue
        seen.add(key)
        print("  [ERR ] %s :: %s :: %s" % (label, kind, text[:220]))
    sys.exit(1 if FAILS or ERRORS else 0)


if __name__ == "__main__":
    main()
