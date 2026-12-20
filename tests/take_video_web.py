# -*- coding: utf-8 -*-
"""录制 Web 端演示视频（Playwright 录屏 + 字幕时间轴）。

对独立的视频演示服务（默认 127.0.0.1:8697，已用 seed_demo.py 填充数据）执行一遍
登录 → 仓库 → 多格式预览 → 版本对比 → 合并请求审核合并 → 后台 → 分享页 的演示操作。
输出：
  docs/video_raw/web.webm        原始录屏
  docs/video_raw/web.srt         字幕文件（按实际视频时长缩放时间轴）
  docs/video_raw/web_marks.json  字幕与时间轴
"""
import json
import os
import sys
import time
import urllib.parse

from playwright.sync_api import sync_playwright

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS_DIR)
BASE = os.environ.get("DOCHUB_URL", "http://127.0.0.1:8697").rstrip("/")
SEED = json.load(open(os.environ.get("DOCHUB_SEED_FILE") or os.path.join(ROOT, "docs", "demo_seed_video.json"), encoding="utf-8"))
RAW = os.path.join(ROOT, "docs", "video_raw")
os.makedirs(RAW, exist_ok=True)
Q = urllib.parse.quote

MARKS = []
T0 = 0.0


def mark(caption):
    MARKS.append((round(time.time() - T0, 2), caption))
    print("  [mark %5.1fs] %s" % (MARKS[-1][0], caption))


def settle(page, ms=800):
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    page.wait_for_timeout(ms)


def goto(page, route, ms=900):
    page.goto(BASE + "/#" + route, wait_until="domcontentloaded")
    settle(page, ms)


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def write_srt(actual_duration, elapsed):
    scale = (actual_duration / elapsed) if elapsed > 0 else 1.0
    scaled = [(t * scale, c) for t, c in MARKS]
    lines = []
    for i, (t, c) in enumerate(scaled):
        start = max(0.0, t - 0.15)
        end = scaled[i + 1][0] - 0.05 if i + 1 < len(scaled) else actual_duration
        if end <= start:
            end = start + 1.0
        lines.append("%d\n%s --> %s\n%s\n" % (i + 1, srt_time(start), srt_time(end), c))
    with open(os.path.join(RAW, "web.srt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(os.path.join(RAW, "web_marks.json"), "w", encoding="utf-8") as f:
        json.dump({"elapsed": elapsed, "actual": actual_duration, "scale": scale,
                   "marks": [{"t": t, "caption": c} for t, c in scaled]}, f, ensure_ascii=False, indent=2)


def main():
    global T0
    rid = SEED["repo_course_design"]["id"]
    v1, v2 = SEED["repo_course_design"]["head_v1"], SEED["repo_course_design"]["head_v2"]
    pr2 = SEED["repo_course_design"]["prs"]["open_mergeable"]

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--force-device-scale-factor=1"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN",
                                  record_video_dir=RAW, record_video_size={"width": 1440, "height": 900})
        page = ctx.new_page()
        T0 = time.time()

        # 1. 登录
        page.goto(BASE + "/#/login", wait_until="domcontentloaded")
        settle(page, 1200)
        mark("DocHub 演示：类 GitHub 的多格式文档共享与版本管理平台")
        mark("一、登录（演示账号 zhangwei / DocHub@2026）")
        page.click("#f-username")
        page.type("#f-username", "zhangwei", delay=55)
        page.click("#f-password")
        page.type("#f-password", "DocHub@2026", delay=45)
        page.wait_for_timeout(700)
        page.click("#auth-submit")
        page.wait_for_selector(".hero", timeout=15000)
        settle(page, 1500)

        # 2. 总览 → 进入仓库
        mark("二、总览：可见仓库、组织、未读通知与新建仓库")
        page.wait_for_timeout(1200)
        page.click('.repo-card:has-text("course-design")')
        page.wait_for_selector("text=README.md", timeout=15000)
        settle(page, 1600)

        # 3. 文件树与目录
        mark("三、仓库文件树：多格式文档目录、最近提交与 README 预览")
        page.wait_for_timeout(1200)
        page.click('a:has-text("说明文档")')
        page.wait_for_selector("text=课程设计备注.txt", timeout=15000)
        settle(page, 1500)
        mark("目录浏览：面包屑、提交人与更新时间一目了然")
        page.wait_for_timeout(1300)

        # 4. Word 预览
        mark("四、Word 在线预览：段落、标题与表格按文档结构渲染")
        goto(page, "/repos/%d/file?path=%s" % (rid, Q("教学文档/民航文档版本管理平台设计报告.docx")), 1500)
        page.wait_for_timeout(1800)
        page.mouse.wheel(0, 260)
        page.wait_for_timeout(1300)
        page.mouse.wheel(0, -260)

        # 5. Excel 预览
        mark("五、Excel 在线预览：多工作表与行列数据渲染")
        goto(page, "/repos/%d/file?path=%s" % (rid, Q("数据统计/实验成绩表.xlsx")), 1500)
        page.wait_for_timeout(2000)

        # 6. PPT 预览
        mark("六、PowerPoint 在线预览：逐页渲染标题、要点与表格")
        goto(page, "/repos/%d/file?path=%s" % (rid, Q("演示文稿/开题汇报.pptx")), 1500)
        page.wait_for_timeout(1900)
        page.mouse.wheel(0, 300)
        page.wait_for_timeout(900)

        # 7. 版本对比：Word
        mark("七、跨格式差异对比：Word 段落级高亮 + 表格单元格新旧对照")
        goto(page, "/repos/%d/compare?base=%s&head=%s" % (rid, v1, v2), 1400)
        for path in ("教学文档/民航文档版本管理平台设计报告.docx",):
            loc = page.locator('.cmp-file[data-target="diff-%s"]' % Q(path, safe=""))
            if loc.count():
                loc.first.click()
                page.wait_for_timeout(1900)
        page.mouse.wheel(0, 240)
        page.wait_for_timeout(900)

        # 8. 对比：Excel
        mark("八、Excel 差异：新增工作表与单元格级高亮（如 D3：86 → 91）")
        loc = page.locator('.cmp-file[data-target="diff-%s"]' % Q("数据统计/实验成绩表.xlsx", safe=""))
        if loc.count():
            loc.first.click()
            page.wait_for_timeout(2100)
        page.mouse.wheel(0, 260)
        page.wait_for_timeout(1100)

        # 9. 对比：PPT
        mark("九、PPT 差异：逐页识别新增、修改页与页内文字变化")
        loc = page.locator('.cmp-file[data-target="diff-%s"]' % Q("演示文稿/开题汇报.pptx", safe=""))
        if loc.count():
            loc.first.click()
            page.wait_for_timeout(2200)
        page.mouse.wheel(0, 200)
        page.wait_for_timeout(1100)

        # 10. 合并请求列表
        mark("十、合并请求：分支修改后发起审核，管理员通过后三方合并")
        goto(page, "/repos/%d/pulls" % rid, 1400)
        page.wait_for_timeout(1300)
        page.click('a:has-text("开题汇报演示文稿新增")')
        page.wait_for_selector("#btn-merge", timeout=15000)
        settle(page, 1700)
        mark("十一、合并请求详情：评论与审核记录，已通过审核可以合并")
        page.wait_for_timeout(1300)
        page.mouse.wheel(0, 320)
        page.wait_for_timeout(1100)
        page.click("#btn-merge")
        page.wait_for_selector(".modal", timeout=6000)
        page.wait_for_timeout(1100)
        page.click(".modal [data-ok]")
        page.wait_for_selector(".alert-success", timeout=12000)
        settle(page, 1200)
        mark("十二、管理员确认合并：三方合并生成双父合并提交，状态变为已合并")
        page.wait_for_timeout(1900)

        # 11. 管理后台
        goto(page, "/admin?tab=overview", 1500)
        page.wait_for_timeout(1400)
        mark("十三、管理后台：用户 / 仓库 / 提交 / 对象存储统计、格式分布与去重节省")
        page.mouse.wheel(0, 420)
        page.wait_for_timeout(1300)
        page.mouse.wheel(0, 320)
        page.wait_for_timeout(1200)
        goto(page, "/admin?tab=logs", 1300)
        mark("十四、审计日志：全部关键操作可追溯，支持按类型与操作人筛选")
        page.wait_for_timeout(1600)

        # 12. 只读分享页
        goto(page, "/share/%s" % SEED["shares"]["repo_read"], 1400)
        mark("十五、只读分享：无需登录即可浏览目录与在线预览，有效期与下载权限由管理员控制")
        page.wait_for_timeout(1300)
        page.click('a:has-text("README.md")')
        page.wait_for_selector(".md", timeout=15000)
        settle(page, 1500)
        mark("分享页文件预览：仅开放阅读权限时，下载请求会被服务器拒绝（403）")
        page.wait_for_timeout(1500)
        goto(page, "/share/%s/file?path=%s" % (SEED["shares"]["repo_read"], Q("教学文档/民航文档版本管理平台设计报告.docx")), 1500)
        page.wait_for_timeout(1900)
        mark("演示完毕：感谢观看")
        page.wait_for_timeout(1500)

        elapsed = time.time() - T0
        video = page.video
        ctx.close()
        raw_path = video.path()
        target = os.path.join(RAW, "web.webm")
        if os.path.exists(target):
            os.remove(target)
        os.replace(raw_path, target)
        browser.close()

    # 用 ffprobe 取得视频实际时长并换算字幕时间轴
    import subprocess
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", target],
                         capture_output=True, text=True).stdout.strip()
    actual = float(dur or elapsed)
    write_srt(actual, elapsed)
    print("录制完成：%s（实际 %.1fs，脚本计时 %.1fs，%d 条字幕）" % (target, actual, elapsed, len(MARKS)))


if __name__ == "__main__":
    main()
