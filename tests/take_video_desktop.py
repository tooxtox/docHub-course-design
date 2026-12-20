# -*- coding: utf-8 -*-
"""录制桌面客户端演示视频（ffmpeg gdigrab 区域录屏 + Tkinter 真实操作）。

对独立的视频演示服务（默认 127.0.0.1:8697）完成：
登录 → 远程仓库 → 克隆 → 自动扫描本地修改 → 勾选暂存提交 → 推送 → 提交历史 →
远程并发修改 → 推送被拒绝 → 拉取冲突 → 逐文件选择“人工合并” → 合并提交推送 → 检查更新。
输出：
  docs/video_raw/desktop_raw.mkv   原始录屏（只截取客户端窗口区域 1200x780）
  docs/video_raw/desk.srt          字幕
  docs/video_raw/desk_marks.json   时间轴
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk

import requests

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS_DIR)
sys.path.insert(0, os.path.join(ROOT, "desktop"))
import core
import dochub_client as dc

BASE = os.environ.get("DOCHUB_URL", "http://127.0.0.1:8697").rstrip("/")
SEED = json.load(open(os.environ.get("DOCHUB_SEED_FILE") or os.path.join(ROOT, "docs", "demo_seed_video.json"), encoding="utf-8"))
RAW = os.path.join(ROOT, "docs", "video_raw")
os.makedirs(RAW, exist_ok=True)
WORK_ROOT = os.path.join(os.path.dirname(ROOT), "_演示工作区")
WS_DIR = os.path.join(WORK_ROOT, "course-design-video")
DEMO_TXT = "说明文档/答辩安排.md"
WIN_X, WIN_Y, WIN_W, WIN_H = 40, 30, 1200, 780
MARKS = []


def mark(caption):
    MARKS.append((round(time.time() - T0, 2), caption))
    print("  [mark %5.1fs] %s" % (MARKS[-1][0], caption))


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
    with open(os.path.join(RAW, "desk.srt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(os.path.join(RAW, "desk_marks.json"), "w", encoding="utf-8") as f:
        json.dump({"elapsed": elapsed, "actual": actual_duration, "scale": scale,
                   "marks": [{"t": t, "caption": c} for t, c in scaled]}, f, ensure_ascii=False, indent=2)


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
        time.sleep(0.02)
    return cond() if cond is not None else True


def wait_idle(app, timeout=30.0):
    return pump(app, lambda: not app.busy and not app._scanning, timeout)


def type_text(app, var, text, delay=0.045):
    cur = ""
    for ch in text:
        cur += ch
        var.set(cur)
        pump(app, None, delay)


def api(method, path, token=None, json_body=None):
    h = {"Authorization": "Bearer " + token} if token else {}
    r = requests.request(method, BASE + path, json=json_body, headers=h, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError("%s %s -> %d %s" % (method, path, r.status_code, r.text[:200]))
    return r.json()


def main():
    global T0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    if os.path.isdir(WS_DIR):
        shutil.rmtree(WS_DIR)
    os.makedirs(WORK_ROOT, exist_ok=True)
    s = core.load_settings()
    # 必须显式指向视频演示服务，否则会沿用上次保存的服务器地址
    s.update({"server": BASE, "last_workspace": "", "recent": [], "cache_dir": WORK_ROOT})
    core.save_settings(s)

    app = dc.DocHubApp()
    app.var_server.set(BASE)
    app.geometry("%dx%d+%d+%d" % (WIN_W, WIN_H, WIN_X, WIN_Y))
    app.attributes("-topmost", True)

    def fake_info(title, msg, parent=None, **k):
        """不阻塞的提示框：显示在窗口内并自动关闭，便于录屏。"""
        dlg = tk.Toplevel(app)
        dlg.title(title)
        dlg.configure(bg="#ffffff")
        dlg.transient(app)
        dlg.attributes("-topmost", True)
        body = tk.Frame(dlg, bg="#ffffff")
        body.pack(padx=20, pady=14, fill="both", expand=True)
        tk.Label(body, text=title, bg="#ffffff", fg=dc.C["text"], font=dc.F(12, True)).pack(anchor="w")
        tk.Label(body, text=msg, bg="#ffffff", fg=dc.C["text2"], font=dc.F(9), justify="left", wraplength=470).pack(anchor="w", pady=(6, 10))
        dc.DocHubApp.mk_btn(app, body, "知道了", dlg.destroy, "primary", size=9).pack(side="right")
        body.bind("<Button-1>", lambda e: None)
        dlg.update_idletasks()
        w = max(520, min(620, dlg.winfo_reqwidth() + 20))
        h = dlg.winfo_reqheight() + 8
        dlg.geometry("%dx%d+%d+%d" % (w, h, WIN_X + (WIN_W - w) // 2, WIN_Y + 210))
        dlg.after(4200, lambda: dlg.winfo_exists() and dlg.destroy())
    dc.messagebox.showinfo = fake_info
    dc.messagebox.showerror = fake_info
    dc.messagebox.showwarning = fake_info

    pump(app, None, 0.8)

    # ---- 开始录屏（只截取客户端窗口所在区域）
    raw = os.path.join(RAW, "desktop_raw.mkv")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "gdigrab", "-framerate", "15",
           "-offset_x", str(WIN_X), "-offset_y", str(WIN_Y), "-video_size", "%dx%d" % (WIN_W, WIN_H),
           "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", raw]
    rec = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    T0 = time.time()
    pump(app, None, 0.8)

    # 1. 登录
    mark("桌面客户端演示：账号密码（或访问令牌）登录")
    pump(app, None, 1.3)
    type_text(app, app.var_user, "zhangwei")
    type_text(app, app.var_pwd, "DocHub@2026")
    pump(app, None, 0.6)
    app.btn_login.invoke()
    ok = pump(app, lambda: app.user is not None and hasattr(app, "repos_tree") and app.repos_tree is not None and not app.busy, 20)
    pump(app, lambda: app.repos_tree is not None and len(app.repos_tree.get_children()) > 0 and not app.busy, 15)
    wait_idle(app)
    pump(app, None, 2.0)
    mark("一、远程仓库列表：克隆到本地、初始化本地文件夹并绑定、或新建仓库")
    pump(app, None, 2.6)

    # 2. 克隆
    repo_info = next(r for r in app.remote_repos if r["id"] == SEED["repo_course_design"]["id"])
    app._do_clone(repo_info, WS_DIR)
    pump(app, lambda: app.repo is not None and not app.busy, 30)
    pump(app, lambda: app.ws_state_lbl.cget("text").startswith("● 已同步"), 15)
    wait_idle(app)
    pump(app, None, 1.4)
    mark("二、克隆 course-design：完整历史与 13 个多格式文档已就位，状态“已同步”")
    pump(app, None, 2.6)

    # 3. 本地修改 → 自动扫描
    full_new = os.path.join(WS_DIR, DEMO_TXT.replace("/", os.sep))
    os.makedirs(os.path.dirname(full_new), exist_ok=True)
    with open(full_new, "w", encoding="utf-8") as f:
        f.write("# 答辩安排\n\n- 答辩时间：2026 年 12 月 27 日\n- 答辩地点：实验楼 A305\n- 演示流程：Web 平台演示 → 桌面客户端同步（提交、推送、冲突处理）\n- 准备材料：课程报告、演示视频、测试记录与代码压缩包\n")
    with open(os.path.join(WS_DIR, "说明文档", "课程设计备注.txt"), "a", encoding="utf-8") as f:
        f.write("\n九、答辩准备：2026 年 12 月 27 日，演示 Web 平台与桌面客户端完整协作流程。\n")
    pump(app, lambda: len(app.changes) == 2, 8)
    pump(app, None, 1.2)
    mark("三、工作目录自动扫描（每 2 秒）：识别新增 A 与修改 M，点击行即可勾选")
    pump(app, None, 2.6)

    # 4. 勾选 + 提交说明 → 暂存提交
    app._check_all(True)
    pump(app, None, 0.5)
    type_text(app, app.msg_var, "桌面客户端：添加答辩安排并补充课程设计备注", 0.03)
    pump(app, None, 0.5)
    mark("四、勾选要提交的文件并填写提交说明：只提交所选内容（暂存区机制）")
    pump(app, None, 2.0)
    app.btn_commit.invoke()
    pump(app, lambda: not app.busy and len(app.changes) == 0, 20)
    pump(app, lambda: app.ws_state_lbl.cget("text").startswith("↑ 本地领先"), 12)
    pump(app, None, 1.2)
    mark("五、已生成本地提交，状态变为“本地领先 1 个提交，待推送”")
    pump(app, None, 2.2)

    # 5. 推送
    app.do_push()
    pump(app, lambda: not app.busy and app.ws_state_lbl.cget("text").startswith("● 已同步"), 25)
    pump(app, None, 1.2)
    mark("六、推送：内容寻址分块上传对象，服务器快进校验通过，状态回到“已同步”")
    pump(app, None, 2.4)

    # 6. 提交历史
    app.show_view("history")
    wait_idle(app)
    pump(app, None, 1.0)
    mark("七、提交历史：本地提交与合并提交（双父 DAG）清晰可查")
    pump(app, None, 2.8)
    app.show_view("workspace")
    wait_idle(app)
    pump(app, None, 1.0)

    # 7. 并发冲突：远程修改 + 本地修改同一文件
    rtok = requests.post(BASE + "/api/auth/login", json={"username": "lina", "password": "DocHub@2026"}, timeout=20).json()["token"]
    remote_content = "# 答辩安排（李娜修订版）\n\n- 答辩时间：2026 年 12 月 27 日 上午 9:00\n- 答辩地点：实验楼 A305\n- 流程：个人汇报 8 分钟 + 演示 7 分钟 + 提问 5 分钟\n- 请提前一天提交课程报告与演示视频\n"
    api("POST", "/api/repos/%d/commit" % SEED["repo_course_design"]["id"], rtok, json_body={
        "branch": "main", "message": "李娜修订答辩安排（时间与流程）",
        "changes": [{"op": "put", "path": DEMO_TXT, "content_text": remote_content}]})
    with open(full_new, "a", encoding="utf-8") as f:
        f.write("- 备注：答辩 PPT 统一使用 16:9 宽屏模板。\n")
    pump(app, lambda: len(app.changes) == 1, 8)
    app.checked = {DEMO_TXT}
    app.toggle_check(DEMO_TXT)
    app.toggle_check(DEMO_TXT)
    type_text(app, app.msg_var, "桌面客户端：补充答辩 PPT 模板备注", 0.035)
    pump(app, None, 0.6)
    mark("八、本地再次修改并提交；此时李娜已在服务器上修改了同一文件")
    pump(app, None, 1.8)
    app.btn_commit.invoke()
    pump(app, lambda: not app.busy and len(app.changes) == 0, 15)
    pump(app, None, 0.7)
    app.do_push()
    pump(app, lambda: not app.busy and any(isinstance(w, tk.Toplevel) and w.title() == "推送被拒绝" for w in app.winfo_children()), 20)
    pump(app, None, 1.0)
    mark("九、并发保护：远程已有新提交，推送被服务器以非快进拒绝（409）")
    pump(app, None, 3.6)

    # 8. 拉取 → 冲突对话框
    app.do_pull()
    pump(app, lambda: not app.busy and any(isinstance(w, dc.ConflictDialog) for w in app.winfo_children()), 20)
    dlg = next((w for w in app.winfo_children() if isinstance(w, dc.ConflictDialog)), None)
    if dlg is None:
        raise RuntimeError("未出现拉取冲突处理对话框：请确认客户端连接的是 %s 且已重新填充视频演示数据" % BASE)
    pump(app, None, 1.2)
    mark("十、拉取检测到冲突：同一文件双方均有修改，可逐文件选择 保留本地 / 采用远程 / 人工合并")
    pump(app, None, 3.0)
    dlg.vars[DEMO_TXT].set("人工合并")
    pump(app, None, 1.2)
    dlg.confirm()
    pump(app, lambda: not app.busy and not any(isinstance(w, dc.ConflictDialog) for w in app.winfo_children()), 20)
    pump(app, None, 1.4)
    mark("十一、人工合并：远程版本写入正式文件，本地版本另存为 .local-conflict，并生成双父合并提交")
    pump(app, None, 4.4)

    pump(app, lambda: app.ws_state_lbl.cget("text").startswith("↑ 本地领先"), 12)
    pump(app, None, 1.4)
    app.do_push()
    pump(app, lambda: not app.busy and app.ws_state_lbl.cget("text").startswith("● 已同步"), 25)
    pump(app, None, 1.2)
    mark("十二、推送合并提交：双父提交合入远程 main，本地与服务器重新同步")
    pump(app, None, 2.6)

    # 9. 设置与更新
    app.show_view("settings")
    wait_idle(app)
    pump(app, None, 0.8)
    app.check_update()
    pump(app, lambda: not app.busy and ("最新版本" in app.upd_lbl.cget("text") or "发现新版本" in app.upd_lbl.cget("text")), 15)
    pump(app, None, 1.2)
    mark("十三、设置与更新：查看账号与本地工作目录，一键检查客户端新版本")
    pump(app, None, 2.8)
    mark("桌面客户端演示完毕：克隆 → 自动扫描 → 暂存提交 → 推送 → 冲突处理 → 合并推送")
    pump(app, None, 2.2)

    # 校验：视频演示服务上的 main 头必须是本次桌面端推送的双父合并提交
    rid = SEED["repo_course_design"]["id"]
    refs = api("GET", "/api/repos/%d/sync/refs" % rid, rtok)
    head_sha = refs["branches"]["main"]
    head_commit = api("GET", "/api/repos/%d/commits/%s" % (rid, head_sha), rtok)["commit"]
    if not head_commit.get("parent2_sha"):
        raise RuntimeError("远程 main 头 %s 不是双父合并提交，冲突演示未完成" % head_sha[:8])
    print("校验通过：远程 main 头 %s 为双父合并提交（父 %s / %s）" % (
        head_commit["short"], head_commit["parent_sha"][:8], head_commit["parent2_sha"][:8]))

    elapsed = time.time() - T0
    try:
        rec.stdin.write(b"q")
        rec.stdin.flush()
        rec.wait(timeout=20)
    except Exception:
        rec.kill()
    app._closing = True
    try:
        app.destroy()
    except Exception:
        pass

    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", raw],
                         capture_output=True, text=True).stdout.strip()
    actual = float(dur or elapsed)
    write_srt(actual, elapsed)
    print("桌面录屏完成：%s（实际 %.1fs，脚本计时 %.1fs，%d 条字幕）" % (raw, actual, elapsed, len(MARKS)))


if __name__ == "__main__":
    main()
