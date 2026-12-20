# -*- coding: utf-8 -*-
"""DocHub 运行截图脚本（Playwright + 本机 Chrome）。

用法（演示服务 8686 已启动并填充演示数据后）：
    python -X utf8 take_screenshots.py
输出：docs/screenshots/*.png
"""
import json
import os
import sys
import urllib.parse

from playwright.sync_api import sync_playwright

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS_DIR)
BASE = os.environ.get("DOCHUB_URL", "http://127.0.0.1:8686").rstrip("/")
SEED = json.load(open(os.path.join(ROOT, "docs", "demo_seed.json"), encoding="utf-8"))
OUT = os.path.join(ROOT, "docs", "screenshots")
os.makedirs(OUT, exist_ok=True)
Q = urllib.parse.quote
DONE = []


def shot(page, name, full=False):
    path = os.path.join(OUT, name + ".png")
    page.wait_for_timeout(350)
    page.screenshot(path=path, full_page=full)
    DONE.append(name)
    print("  [shot] %s.png" % name)


def settle(page, ms=800):
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    page.wait_for_timeout(ms)


def goto(page, hash_route, ms=800):
    page.goto(BASE + "/#" + hash_route, wait_until="domcontentloaded")
    settle(page, ms)


def login_ui(page, username="zhangwei"):
    page.goto(BASE + "/#/login", wait_until="domcontentloaded")
    settle(page, 500)
    page.fill("#f-username", username)
    page.fill("#f-password", "DocHub@2026")
    page.click("#auth-submit")
    page.wait_for_timeout(1300)
    settle(page, 500)


def main():
    rid = SEED["repo_course_design"]["id"]
    v1, v2 = SEED["repo_course_design"]["head_v1"], SEED["repo_course_design"]["head_v2"]
    prs = SEED["repo_course_design"]["prs"]

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1.5, locale="zh-CN")
        page = ctx.new_page()

        print("== 登录与总览")
        page.goto(BASE + "/#/login", wait_until="domcontentloaded")
        settle(page, 700)
        shot(page, "01-登录页")
        login_ui(page)
        shot(page, "02-总览页")
        goto(page, "/orgs/%d" % SEED["org_id"])
        shot(page, "03-组织与成员角色")
        goto(page, "/dashboard?scope=public")
        shot(page, "04-公开仓库筛选")

        print("== 仓库浏览与多格式预览")
        goto(page, "/repos/%d/tree" % rid, 1000)
        shot(page, "05-仓库文件树")
        goto(page, "/repos/%d/tree?path=%s" % (rid, Q("说明文档")))
        shot(page, "06-子目录与面包屑")
        previews = [
            ("教学文档/民航文档版本管理平台设计报告.docx", "07-Word文档预览"),
            ("数据统计/实验成绩表.xlsx", "08-Excel表格预览"),
            ("演示文稿/开题汇报.pptx", "09-PPT幻灯片预览"),
            ("说明文档/平台使用手册.pdf", "10-PDF预览"),
            ("教学文档/旧版报告样例.doc", "11-旧版格式降级预览"),
            ("图片素材/系统架构图.png", "12-图片预览"),
        ]
        for path, name in previews:
            goto(page, "/repos/%d/file?path=%s" % (rid, Q(path)), 1100)
            shot(page, name)
        goto(page, "/repos/%d/file?path=%s" % (rid, Q("说明文档/课程设计备注.txt")), 1000)
        shot(page, "13-文本文件与文件历史")
        goto(page, "/repos/%d/edit?path=%s" % (rid, Q("说明文档/课程设计备注.txt")), 1000)
        shot(page, "14-在线编辑与租约锁")

        print("== 版本对比")
        def compare_file(base, head, path, name):
            goto(page, "/repos/%d/compare?base=%s&head=%s" % (rid, base, head), 1000)
            if path:
                target = 'diff-' + Q(path, safe="")
                # JS encodeURIComponent 与 quote(safe='') 对中文/斜杠/点一致
                loc = page.locator('.cmp-file[data-target="%s"]' % target.replace('"', '\\"'))
                if loc.count():
                    loc.first.click()
                    page.wait_for_timeout(900)
                else:
                    print("  [warn] 未找到对比文件：%s" % path)
            shot(page, name)

        compare_file(v1, v2, "教学文档/民航文档版本管理平台设计报告.docx", "15-对比-Word段落与表格差异")
        compare_file(v1, v2, "数据统计/实验成绩表.xlsx", "16-对比-Excel单元格差异")
        compare_file(v1, v2, "演示文稿/开题汇报.pptx", "17-对比-PPT逐页差异")
        compare_file(v1, v2, "说明文档/课程设计备注.txt", "18-对比-文本行级差异")
        compare_file(v1, v2, "说明文档/平台使用手册.pdf", "19-对比-PDF基本信息差异")
        goto(page, "/repos/%d/compare?base=main&head=feature/slides" % rid, 1100)
        shot(page, "20-对比-分支与主分支差异")

        print("== 提交历史、合并请求、分支与设置")
        goto(page, "/repos/%d/commits" % rid, 1000)
        shot(page, "21-提交历史")
        goto(page, "/repos/%d/commit/%s" % (rid, SEED["repo_course_design"]["merge_sha"]), 1000)
        shot(page, "22-合并提交详情")
        goto(page, "/repos/%d/pulls" % rid, 1000)
        shot(page, "23-合并请求列表")
        goto(page, "/repos/%d/pulls/%d" % (rid, prs["merged"]), 1100)
        shot(page, "24-合并请求详情-已合并")
        goto(page, "/repos/%d/pulls/%d" % (rid, prs["open_mergeable"]), 1100)
        shot(page, "25-合并请求详情-待合并")
        goto(page, "/repos/%d/pulls/%d" % (rid, prs["open_conflict"]), 1100)
        shot(page, "26-合并请求详情-存在冲突")
        goto(page, "/repos/%d/branches" % rid, 1000)
        shot(page, "27-分支与标签")
        goto(page, "/repos/%d/settings" % rid, 1000)
        shot(page, "28-仓库设置与分享链接")
        goto(page, "/notifications", 1000)
        shot(page, "29-通知中心")
        goto(page, "/pulls", 1000)
        shot(page, "30-全局合并请求")
        goto(page, "/trash", 1000)
        shot(page, "31-回收站")
        goto(page, "/profile", 1000)
        shot(page, "32-个人设置与访问令牌")

        print("== 管理后台")
        goto(page, "/admin?tab=overview", 1200)
        shot(page, "33-后台-运行总览")
        goto(page, "/admin?tab=users", 1000)
        shot(page, "34-后台-用户管理")
        goto(page, "/admin?tab=repos", 1000)
        shot(page, "35-后台-仓库管理")
        goto(page, "/admin?tab=logs", 1000)
        shot(page, "36-后台-审计日志")
        goto(page, "/admin?tab=backups", 1000)
        shot(page, "37-后台-备份与维护")

        print("== 只读分享页")
        ctx2 = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1.5, locale="zh-CN")
        p2 = ctx2.new_page()
        p2.goto(BASE + "/share/" + SEED["shares"]["repo_read"], wait_until="domcontentloaded")
        settle(p2, 1000)
        shot(p2, "38-只读分享-目录浏览")
        p2.goto(BASE + "/#/share/" + SEED["shares"]["repo_read"] + "/file?path=" + Q("教学文档/民航文档版本管理平台设计报告.docx"), wait_until="domcontentloaded")
        settle(p2, 1200)
        shot(p2, "39-只读分享-文档预览")
        p2.goto(BASE + "/share/" + SEED["shares"]["file_download"], wait_until="domcontentloaded")
        settle(p2, 1100)
        shot(p2, "40-只读分享-单文件可下载")
        ctx2.close()

        ctx.close()
        browser.close()

    print("\n共生成 %d 张截图，目录：%s" % (len(DONE), OUT))


if __name__ == "__main__":
    main()
