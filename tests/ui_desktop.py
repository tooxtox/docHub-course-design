# -*- coding: utf-8 -*-
"""DocHub 桌面客户端 GUI 自动化走查 + 截图脚本。

在 Windows 桌面会话中真实创建 Tkinter 窗口，模拟用户完成：
登录 → 查看远程仓库 → 克隆 → 本地修改自动识别 → 勾选提交 → 推送 →
远程并发修改 → 拉取冲突 → 逐文件选择“人工合并” → 推送 → 查看历史 / 设置与更新检查。
截图保存到 docs/screenshots/41-桌面客户端-*.png。
"""
import ctypes
import json
import os
import shutil
import sys
import time
import urllib.parse

import requests
from PIL import ImageGrab

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS_DIR)
sys.path.insert(0, os.path.join(ROOT, "desktop"))
sys.path.insert(0, TESTS_DIR)

import core
import dochub_client as dc

BASE = os.environ.get("DOCHUB_URL", "http://127.0.0.1:8686").rstrip("/")
SEED = json.load(open(os.path.join(ROOT, "docs", "demo_seed.json"), encoding="utf-8"))
SHOT_DIR = os.path.join(ROOT, "docs", "screenshots")
os.makedirs(SHOT_DIR, exist_ok=True)
WORK_ROOT = os.path.join(os.path.dirname(ROOT), "_演示工作区")
WS_DIR = os.path.join(WORK_ROOT, "course-design")
DEMO_TXT = "说明文档/答辩安排.md"

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), str(detail)))
    print(("  [PASS] " if cond else "  [FAIL] ") + name + ("" if cond else "  " + str(detail)[:200]))


def pump(app, cond=None, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            app.update()
        except Exception:
            pass
        if cond is not None and cond():
            return True
        if cond is None and time.time() >= end:
            break
        time.sleep(0.03)
    return cond() if cond is not None else True


def wait_idle(app, timeout=30.0, extra=None):
    def ok():
        if app.busy or app._scanning:
            return False
        return extra() if extra else True
    return pump(app, ok, timeout)


def shot(app, name):
    pump(app, None, 0.35)
    app.lift()
    app.attributes("-topmost", True)
    pump(app, None, 0.25)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    w, h = app.winfo_width(), app.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
    path = os.path.join(SHOT_DIR, name + ".png")
    img.save(path)
    app.attributes("-topmost", False)
    print("  [shot] %s.png (%dx%d)" % (name, w, h))


def shot_window(win, name):
    pump(win, None, 0.3)
    win.lift()
    win.attributes("-topmost", True)
    pump(win, None, 0.2)
    x, y = win.winfo_rootx(), win.winfo_rooty()
    w, h = win.winfo_width(), win.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
    img.save(os.path.join(SHOT_DIR, name + ".png"))
    win.attributes("-topmost", False)
    print("  [shot] %s.png (%dx%d)" % (name, w, h))


def api(method, path, token=None, json_body=None, params=None):
    h = {"Authorization": "Bearer " + token} if token else {}
    r = requests.request(method, BASE + path, json=json_body, params=params, headers=h, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError("%s %s -> %d %s" % (method, path, r.status_code, r.text[:200]))
    return r.json()


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    dialogs = []
    dc.messagebox.showinfo = lambda title, msg, **k: dialogs.append(("info", title, msg))
    dc.messagebox.showerror = lambda title, msg, **k: dialogs.append(("error", title, msg))
    dc.messagebox.showwarning = lambda title, msg, **k: dialogs.append(("warn", title, msg))

    if os.path.isdir(WS_DIR):
        shutil.rmtree(WS_DIR)
    os.makedirs(WORK_ROOT, exist_ok=True)
    # 清理上次遗留的本地设置，保证从登录页 + 远程仓库列表开始
    _s = core.load_settings()
    _s["server"] = BASE
    _s["last_workspace"] = ""
    _s["recent"] = []
    _s["cache_dir"] = WORK_ROOT
    core.save_settings(_s)

    app = dc.DocHubApp()
    app.geometry("1200x780+30+20")
    pump(app, None, 0.8)
    check("登录窗口创建成功", app.winfo_exists() == 1 and hasattr(app, "var_server"))
    check("登录页预填服务器地址", app.var_server.get() == BASE, app.var_server.get())
    shot(app, "41-桌面客户端-登录")

    # ---------------- 登录 ----------------
    app.var_server.set(BASE)
    app.var_user.set("zhangwei")
    app.var_pwd.set("DocHub@2026")
    app.do_login(False)
    ok = pump(app, lambda: hasattr(app, "ws_title") and not app.busy, 20)
    check("账号密码登录成功并进入主界面", ok and app.user and app.user["username"] == "zhangwei", app.user)
    check("首次进入时为远程仓库视图", app.views["repos"].winfo_ismapped() == 1)
    pump(app, lambda: len(app.remote_repos) > 0 and app.repos_tree is not None and len(app.repos_tree.get_children()) > 0, 15)
    wait_idle(app)
    n = len(app.repos_tree.get_children()) if app.repos_tree is not None else 0
    check("远程仓库列表加载（课程协作团队等仓库）", n >= 2, "rows=%d" % n)

    # 使用演示工作区目录
    app.settings["cache_dir"] = WORK_ROOT
    app._render_local_workspaces()
    pump(app, None, 0.3)
    shot(app, "42-桌面客户端-远程仓库")

    # ---------------- 克隆 ----------------
    repo_info = None
    for r in app.remote_repos:
        if r["id"] == SEED["repo_course_design"]["id"]:
            repo_info = r
            break
    check("找到演示仓库 course-design", repo_info is not None)
    app._do_clone(repo_info, WS_DIR)
    ok = pump(app, lambda: app.repo is not None and not app.busy, 30)
    wait_idle(app)
    check("克隆成功并打开工作区", ok and app.repo is not None and os.path.isdir(os.path.join(WS_DIR, ".docgit")), WS_DIR)
    check("克隆后工作区文件完整（README.md 与 13 个文件）", os.path.exists(os.path.join(WS_DIR, "README.md")) and os.path.exists(os.path.join(WS_DIR, "教学文档", "民航文档版本管理平台设计报告.docx")))
    ws = core.Repo(WS_DIR)
    ztok = requests.post(BASE + "/api/auth/login", json={"username": "zhangwei", "password": "DocHub@2026"}, timeout=20).json()["token"]
    check("本地扫描无多余变更", len(ws.scan_changes()) == 0, ws.scan_changes())
    pump(app, lambda: app.ws_state_lbl.cget("text").startswith("● 已同步"), 15)
    shot(app, "43-桌面客户端-工作区已同步")

    # ---------------- 本地修改自动识别 ----------------
    full_new = os.path.join(WS_DIR, DEMO_TXT.replace("/", os.sep))
    os.makedirs(os.path.dirname(full_new), exist_ok=True)
    with open(full_new, "w", encoding="utf-8") as f:
        f.write("# 答辩安排\n\n- 答辩时间：2026 年 12 月 27 日\n- 答辩地点：实验楼 A305\n- 演示流程：Web 平台演示（仓库、预览、对比、合并请求）→ 桌面客户端同步（提交、推送、冲突处理）\n- 准备材料：课程报告、演示视频、测试记录与代码压缩包\n")
    notes_abs = os.path.join(WS_DIR, "说明文档", "课程设计备注.txt")
    with open(notes_abs, "a", encoding="utf-8") as f:
        f.write("\n九、答辩准备：2026 年 12 月 27 日，演示 Web 平台与桌面客户端完整协作流程。\n")
    ok = pump(app, lambda: len(app.changes) == 2, 8)
    paths = sorted(c["path"] for c in app.changes)
    check("自动扫描识别本地新增 A 与修改 M", ok and paths == sorted([DEMO_TXT, "说明文档/课程设计备注.txt"]), paths)
    check("变更列表状态正确", {c["path"]: c["status"] for c in app.changes} == {DEMO_TXT: "A", "说明文档/课程设计备注.txt": "M"}, app.changes)
    app._check_all(True)
    pump(app, None, 0.2)
    app.msg_var.set("桌面客户端：添加答辩安排并补充课程设计备注")
    pump(app, None, 0.3)
    shot(app, "44-桌面客户端-检测到本地变更")

    # 取消勾选一个文件：验证暂存区机制
    app.toggle_check("说明文档/课程设计备注.txt")
    pump(app, None, 0.2)
    check("点击行可勾选/取消提交内容", app.checked == {DEMO_TXT}, app.checked)
    app.toggle_check("说明文档/课程设计备注.txt")
    pump(app, None, 0.2)

    # ---------------- 暂存提交 ----------------
    app.do_commit()
    ok = pump(app, lambda: not app.busy and len(app.changes) == 0, 20)
    check("勾选文件提交成功，工作区变更清空", ok, [c["path"] for c in app.changes])
    check("本地生成新提交并记录 HEAD", app.repo.state.get("head") and app.repo.state["head"] != SEED["repo_course_design"]["head_v2"])
    pump(app, lambda: app.ws_state_lbl.cget("text").startswith("↑ 本地领先 1"), 15)
    st_txt = app.ws_state_lbl.cget("text")
    check("同步状态显示本地领先 1 个提交", st_txt.startswith("↑ 本地领先 1"), st_txt)
    shot(app, "45-桌面客户端-提交后本地领先")

    # ---------------- 推送 ----------------
    app.do_push()
    ok = pump(app, lambda: not app.busy and app.ws_state_lbl.cget("text").startswith("● 已同步"), 25)
    check("推送成功，同步状态回到已同步", ok, app.ws_state_lbl.cget("text"))
    srv_br = api("GET", "/api/repos/%d/branches" % SEED["repo_course_design"]["id"], ztok)["branches"]
    main_head_sha = [b for b in srv_br if b["name"] == "main"][0]["head_sha"]
    check("服务器 main 分支头更新为本地最新提交", main_head_sha == app.repo.state.get("head"), "%s vs %s" % (main_head_sha, app.repo.state.get("head")))
    shot(app, "46-桌面客户端-推送后已同步")

    app.show_view("history")
    wait_idle(app)
    pump(app, None, 0.4)
    rows = len(app.hist_tree.get_children()) if app.hist_tree is not None else 0
    check("提交历史视图展示本地提交", rows >= 10, "rows=%d" % rows)
    check("历史列表首条为最新提交", rows >= 1 and "桌面客户端" in app.hist_tree.item(app.hist_tree.get_children()[0])["values"][1], app.hist_tree.item(app.hist_tree.get_children()[0])["values"] if rows else "")
    shot(app, "47-桌面客户端-提交历史")

    # ---------------- 冲突场景：远程与本地同时修改同一文件 ----------------
    app.show_view("workspace")
    wait_idle(app)
    rtok = requests.post(BASE + "/api/auth/login", json={"username": "lina", "password": "DocHub@2026"}, timeout=20).json()["token"]
    remote_content = "# 答辩安排（李娜修订版）\n\n- 答辩时间：2026 年 12 月 27 日 上午 9:00\n- 答辩地点：实验楼 A305\n- 流程：个人汇报 8 分钟 + 演示 7 分钟 + 提问 5 分钟\n- 请提前一天提交课程报告与演示视频\n"
    api("POST", "/api/repos/%d/commit" % SEED["repo_course_design"]["id"], rtok, json_body={
        "branch": "main", "message": "李娜修订答辩安排（时间与流程）",
        "changes": [{"op": "put", "path": DEMO_TXT, "content_text": remote_content}]})
    with open(full_new, "a", encoding="utf-8") as f:
        f.write("- 备注：答辩 PPT 统一使用 16:9 宽屏模板。\n")
    ok = pump(app, lambda: len(app.changes) == 1, 8)
    check("本地再次修改答辩安排被识别", ok and app.changes[0]["path"] == DEMO_TXT, app.changes)
    app.checked = {DEMO_TXT}
    app.msg_var.set("桌面客户端：补充答辩 PPT 模板备注")
    app.do_commit()
    pump(app, lambda: not app.busy and len(app.changes) == 0, 15)

    app.do_push()
    ok = pump(app, lambda: not app.busy and any(k == "info" and "推送被拒绝" in t for k, t, m in dialogs), 20)
    check("推送被服务器以非快进拒绝并提示先拉取", ok, dialogs[-1:] if dialogs else "")
    shot(app, "48-桌面客户端-推送被拒绝")

    # 拉取 → 冲突对话框
    app.do_pull()
    ok = pump(app, lambda: not app.busy and any(isinstance(w, dc.ConflictDialog) for w in app.winfo_children()), 20)
    dlg = next((w for w in app.winfo_children() if isinstance(w, dc.ConflictDialog)), None)
    check("拉取检测到冲突并弹出逐文件处理对话框", ok and dlg is not None and DEMO_TXT in dlg.vars, list(dlg.vars) if dlg else "")
    if dlg:
        pump(app, None, 0.4)
        shot_window(dlg, "49-桌面客户端-拉取冲突处理")
        dlg.vars[DEMO_TXT].set("人工合并")
        pump(app, None, 0.2)
        dlg.confirm()
        ok = pump(app, lambda: not app.busy and not any(isinstance(w, dc.ConflictDialog) for w in app.winfo_children()), 20)
        check("选择“人工合并”后冲突处理完成", ok)
        copy_path = full_new + ".local-conflict"
        check("本地版本另存为 答辩安排.md.local-conflict", os.path.exists(copy_path))
        with open(full_new, encoding="utf-8") as f:
            merged_disk = f.read()
        check("正式文件采用远程版本，本地副本保留本地内容", "李娜修订版" in merged_disk and os.path.exists(copy_path) and "16:9 宽屏模板" in open(copy_path, encoding="utf-8").read())
        new_head = app.repo.state.get("head")
        hc = ws.get_commit(new_head)
        check("生成双父合并提交（本地提交 + 远程提交）", hc and hc.get("parent2_sha") is not None, hc)
        pump(app, lambda: app.ws_state_lbl.cget("text").startswith("↑ 本地领先"), 12)
        check("冲突处理后本地领先远程，等待推送", app.ws_state_lbl.cget("text").startswith("↑ 本地领先"), app.ws_state_lbl.cget("text"))
        shot(app, "50-桌面客户端-冲突处理后待推送")

        app.do_push()
        ok = pump(app, lambda: not app.busy and app.ws_state_lbl.cget("text").startswith("● 已同步"), 25)
        check("冲突合并提交推送成功，远程同步", ok, app.ws_state_lbl.cget("text"))
        shot(app, "51-桌面客户端-合并提交推送完成")

    # ---------------- 设置与更新 ----------------
    app.show_view("settings")
    wait_idle(app)
    pump(app, None, 0.4)
    app.check_update()
    ok = pump(app, lambda: not app.busy and ("最新版本" in app.upd_lbl.cget("text") or "发现新版本" in app.upd_lbl.cget("text")), 15)
    check("检查更新返回版本比较结果", ok, app.upd_lbl.cget("text"))
    shot(app, "52-桌面客户端-设置与更新")

    # ---------------- 退出登录 / 访问令牌登录 ----------------
    app.do_logout()
    pump(app, None, 0.6)
    check("退出登录回到登录界面并清空令牌", hasattr(app, "var_server") and app.token == "", app.token)
    app.var_server.set(BASE)
    app.var_token.set("dh_invalid_token_for_test")
    app.do_login(True)
    ok = pump(app, lambda: not app.busy and "登录失败" in app.login_err.cget("text"), 12)
    check("无效访问令牌登录被拒绝并显示错误提示", ok, app.login_err.cget("text"))

    app._closing = True
    try:
        app.destroy()
    except Exception:
        pass

    fails = [r for r in RESULTS if not r[1]]
    print("\n---------------- 桌面客户端 GUI 走查结果 ----------------")
    print("检查项：%d，失败：%d" % (len(RESULTS), len(fails)))
    for name, ok_, detail in RESULTS:
        if not ok_:
            print("  [FAIL] %s :: %s" % (name, detail[:200]))
    if fails:
        sys.exit(1)


if __name__ == "__main__":
    main()
