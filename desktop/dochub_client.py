# -*- coding: utf-8 -*-
"""DocHub 桌面客户端（Tkinter GUI）。

功能：
  · 账号密码 / 个人访问令牌登录，记住服务器地址与会话
  · 远程仓库列表：克隆到本地、把已有文件夹初始化并绑定远程仓库、新建远程仓库
  · 工作区：自动扫描本地变更（新增 / 修改 / 删除），勾选文件暂存并生成本地提交
  · 推送 / 拉取：非快进保护、远程更新自动合并、冲突逐文件选择处理方式（保留本地 / 采用远程 / 人工合并）
  · 本地提交历史、同步状态、操作日志
  · 设置与更新检查

依赖标准库 tkinter 与 requests；全部同步逻辑复用同目录 core.py（端到端测试直接验证的模块）。
"""
import os
import queue
import sys
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core

APP_TITLE = "DocHub 桌面客户端"
APP_VERSION = getattr(core, "APP_VERSION", "1.0.0")

# ---------------- 配色（与 Web 端设计系统一致） ----------------
C = {
    "bg": "#f3f5f9", "surface": "#ffffff", "surface2": "#f8fafc", "border": "#e4e9f2",
    "text": "#0f1b2d", "text2": "#334155", "muted": "#64748b", "faint": "#94a3b8",
    "primary": "#2563eb", "primary_d": "#1d4ed8", "primary_50": "#eff6ff",
    "navy": "#0b1628", "navy2": "#13233c", "navy_hi": "#1d3a63",
    "green": "#16a34a", "green_bg": "#dcfce7", "amber": "#b45309", "amber_bg": "#fef3c7",
    "red": "#b91c1c", "red_bg": "#fee2e2", "blue": "#1d4ed8", "blue_bg": "#dbeafe",
    "purple": "#6d28d9",
}
FONT = "Microsoft YaHei UI"


def F(size=10, bold=False):
    return (FONT, size, "bold" if bold else "normal")


STATE_TXT = {
    "synced": ("已同步", C["green"]),
    "ahead": ("本地领先", C["amber"]),
    "behind": ("落后远程", C["blue"]),
    "diverged": ("与远程分叉", C["red"]),
    "empty": ("空仓库", C["muted"]),
}
STATUS_STYLE = {"A": ("新增", C["green"]), "M": ("修改", C["amber"]), "D": ("删除", C["red"])}
CONFLICT_REASON = {
    "both-modified": "双方均修改了该文件",
    "delete-modify": "本地修改、远程删除",
    "modify-delete": "本地删除、远程修改",
    "both-added": "双方各自新增了同名文件",
    "dirty-vs-remote": "本地未提交的修改与远程更新重叠",
}
DECISION_TXT = {"local": "保留本地", "remote": "采用远程", "manual": "人工合并"}
VIS_TXT = {"private": "私有", "internal": "内部可见", "public": "公开"}


def human_size(n):
    n = float(n or 0)
    if n < 1024:
        return "%d B" % n
    if n < 1024 * 1024:
        return "%.1f KB" % (n / 1024)
    return "%.2f MB" % (n / 1024 / 1024)


class DocHubApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1200x780")
        self.minsize(1060, 700)
        self.configure(bg=C["bg"])
        self._q = queue.Queue()
        self.settings = core.load_settings()
        for k in ("server", "token", "username", "display_name", "cache_dir", "recent", "last_workspace"):
            self.settings.setdefault(k if k not in ("recent", "last_workspace") else k, "" if k != "recent" else [])
        if not self.settings.get("cache_dir"):
            self.settings["cache_dir"] = os.path.join(os.path.expanduser("~"), "DocHubWorkspaces")
        if not isinstance(self.settings.get("recent"), list):
            self.settings["recent"] = []

        self.server = self.settings.get("server") or "http://127.0.0.1:8686"
        self.token = ""
        self.user = None
        self.repo = None
        self.changes = []
        self.checked = set()
        self.remote_repos = []
        self.busy = False
        self._scanning = False
        self._closing = False
        self.views = {}
        self.nav_btns = {}
        self.status_lbl = None
        self.prog = None
        self.ws_title = None
        self.ws_sub = None
        self.ws_state_lbl = None
        self.login_err = None
        self.log_text = None
        self.ws_tree = None
        self.repos_tree = None
        self.local_tree = None
        self.hist_tree = None

        self._init_style()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(40, self._poll_queue)
        self.after(2000, self._auto_tick)
        self.show_login()

    # ============================================================ 基础设施
    def _init_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("DH.Treeview", background="#ffffff", fieldbackground="#ffffff", foreground=C["text"],
                     rowheight=31, borderwidth=0, font=F(10))
        st.map("DH.Treeview", background=[("selected", "#dbeafe")], foreground=[("selected", C["text"])])
        st.configure("DH.Treeview.Heading", background="#eef2f7", foreground=C["text2"], relief="flat",
                     font=F(9, True), padding=(8, 6))
        st.map("DH.Treeview.Heading", background=[("active", "#e2e8f0")])
        st.configure("DH.Horizontal.TProgressbar", troughcolor="#e2e8f0", background=C["primary"],
                     borderwidth=0, lightcolor=C["primary"], darkcolor=C["primary"])
        st.configure("DH.TCombobox", fieldbackground="#ffffff", background="#ffffff", padding=4)

    def post(self, fn):
        self._q.put(fn)

    def _poll_queue(self):
        try:
            for _ in range(50):
                fn = self._q.get_nowait()
                try:
                    fn()
                except Exception:
                    pass
        except queue.Empty:
            pass
        if not self._closing:
            self.after(40, self._poll_queue)

    def run_async(self, fn, on_ok=None, on_err=None, busy_text="处理中…", progress=None):
        """在后台线程执行 fn，完成后回到主线程调用回调。"""
        if self.busy:
            self.log("当前有操作正在进行，请稍候…")
            return
        self.busy = True
        self._set_busy(True, busy_text)
        if progress:
            def prog(msg):
                self.post(lambda m=msg: self._progress_msg(m))
            progress_cb = prog
        else:
            progress_cb = None
        def worker():
            res, err = None, None
            try:
                res = fn(progress_cb) if progress else fn()
            except Exception as e:  # noqa
                err = e
            def done():
                self.busy = False
                self._set_busy(False)
                if err is not None:
                    if on_err:
                        on_err(err)
                    else:
                        self.handle_error(err)
                elif on_ok:
                    on_ok(res)
            self.post(done)
        threading.Thread(target=worker, daemon=True).start()

    def _set_status(self, text, color=None):
        try:
            if self.status_lbl is not None and self.status_lbl.winfo_exists():
                self.status_lbl.config(text=text, fg=color or C["muted"])
        except tk.TclError:
            pass

    def _set_busy(self, on, text=""):
        if on:
            self._set_status("⏳ " + text, C["primary_d"])
            try:
                if self.prog is not None and self.prog.winfo_exists():
                    self.prog.pack(side="right", padx=14)
                    self.prog.start(12)
            except tk.TclError:
                pass
        else:
            try:
                if self.prog is not None and self.prog.winfo_exists():
                    self.prog.stop()
                    self.prog.pack_forget()
            except tk.TclError:
                pass
            self._set_status("就绪", C["muted"])

    def _progress_msg(self, msg):
        self._set_status("⏳ " + msg, C["primary_d"])

    def handle_error(self, e):
        msg = str(e)
        if isinstance(e, core.SyncConflict):
            self.log("✗ 推送被拒绝：" + msg)
            messagebox.showinfo("推送被拒绝", msg + "\n\n请先点击“拉取”合并远程更新，再重新推送。", parent=self)
            self.refresh_status()
            return
        if isinstance(e, core.NetworkError):
            self.log("✗ 网络错误：" + msg)
            messagebox.showerror("网络错误", msg, parent=self)
            return
        if isinstance(e, core.ApiError):
            self.log("✗ 服务器返回错误：" + msg)
            messagebox.showerror("操作失败", msg, parent=self)
            return
        self.log("✗ 操作失败：" + msg)
        messagebox.showerror("操作失败", msg, parent=self)

    def log(self, msg):
        if self.log_text is None:
            return
        try:
            ts = time.strftime("%H:%M:%S")
            self.log_text.configure(state="normal")
            self.log_text.insert("end", "[%s] %s\n" % (ts, msg))
            lines = int(self.log_text.index("end-1c").split(".")[0])
            if lines > 400:
                self.log_text.delete("1.0", "%d.0" % (lines - 300))
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        except tk.TclError:
            pass

    # ---------------- 控件工厂 ----------------
    def mk_btn(self, parent, text, cmd, kind="default", size=10, **kw):
        pal = {
            "primary": ("#2563eb", "#ffffff", "#1d4ed8"),
            "default": ("#ffffff", C["text"], "#eef2f7"),
            "soft": ("#eff6ff", C["primary_d"], "#dbeafe"),
            "danger": ("#fef2f2", C["red"], "#fee2e2"),
            "ghost": (C["bg"], C["text2"], "#e2e8f0"),
        }[kind]
        bg, fg, active = pal
        kw.setdefault("highlightthickness", 1 if kind == "default" else 0)
        kw.setdefault("highlightbackground", "#cbd5e1")
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=active, activeforeground=fg,
                         relief="flat", bd=0, font=F(size, kind == "primary"), padx=13, pady=6, cursor="hand2", **kw)

    def mk_entry(self, parent, textvariable=None, width=30, show=None):
        return tk.Entry(parent, textvariable=textvariable, width=width, font=F(10), relief="flat", bg="#ffffff",
                        fg=C["text"], insertbackground=C["text"], highlightthickness=1, highlightbackground="#cbd5e1",
                        highlightcolor=C["primary"], show=show or "")

    def mk_card(self, parent, **kw):
        return tk.Frame(parent, bg=C["surface"], highlightthickness=1, highlightbackground=C["border"], **kw)

    def mk_tree(self, parent, columns, headings, widths, height=8, show="headings", extra_col=None):
        """创建带滚动条的 Treeview，返回 (容器, tree)。extra_col 为 '#0' 列宽度（显示复选框）。"""
        wrap = tk.Frame(parent, bg=C["surface"])
        if extra_col:
            cols = ("sel",) + columns
            tree = ttk.Treeview(wrap, columns=cols, show=show, height=height, style="DH.Treeview", selectmode="browse")
            tree.heading("#0", text="")
            tree.column("#0", width=extra_col, minwidth=extra_col, stretch=False, anchor="center")
            tree.heading("sel", text="选择")
            tree.column("sel", width=0, minwidth=0, stretch=False)
        else:
            tree = ttk.Treeview(wrap, columns=columns, show=show, height=height, style="DH.Treeview", selectmode="browse")
        for key, text, w in zip(columns, headings, widths):
            tree.heading(key, text=text, anchor="w")
            tree.column(key, width=w, minwidth=40, anchor="w", stretch=(key == columns[-1]))
        ys = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        return wrap, tree

    # ============================================================ 登录界面
    def show_login(self):
        for w in self.winfo_children():
            w.destroy()
        self.repo = None
        self.token = ""
        self.user = None
        self.views = {}
        self.status_lbl = None
        self.prog = None
        self.ws_title = None
        self.ws_sub = None
        self.ws_state_lbl = None
        self.login_err = None
        self.log_text = None
        self.ws_tree = None
        self.repos_tree = None
        self.local_tree = None
        self.hist_tree = None

        wrap = tk.Frame(self, bg=C["navy"])
        wrap.pack(fill="both", expand=True)
        left = tk.Frame(wrap, bg=C["navy"], width=470)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = tk.Frame(wrap, bg="#ffffff")
        right.pack(side="right", fill="both", expand=True)

        # 左侧品牌区
        pad = tk.Frame(left, bg=C["navy"])
        pad.pack(fill="both", expand=True, padx=42, pady=38)
        brand = tk.Frame(pad, bg=C["navy"])
        brand.pack(anchor="w")
        tk.Label(brand, text="D", bg=C["primary"], fg="#ffffff", font=("Segoe UI", 15, "bold"), width=2, pady=2).pack(side="left")
        bt = tk.Frame(brand, bg=C["navy"])
        bt.pack(side="left", padx=10)
        tk.Label(bt, text="DocHub", bg=C["navy"], fg="#ffffff", font=("Segoe UI", 17, "bold")).pack(anchor="w")
        tk.Label(bt, text="DOCS · VERSION · SHARE", bg=C["navy"], fg="#7f93b0", font=("Segoe UI", 8)).pack(anchor="w")

        tk.Label(pad, text="桌面客户端", bg=C["navy"], fg="#38bdf8", font=F(11, True)).pack(anchor="w", pady=(46, 4))
        tk.Label(pad, text="本地同步，像管理代码\n一样管理办公文档", bg=C["navy"], fg="#ffffff", font=F(21, True), justify="left").pack(anchor="w")
        tk.Label(pad, text="与 Web 平台共用同一服务器和内容寻址存储协议，\n在本地目录中完成文档的版本管理与协作。", bg=C["navy"], fg="#9fb3d1", font=F(10), justify="left").pack(anchor="w", pady=(12, 22))
        feats = [
            ("本地目录自动监控", "新增、修改、删除文件实时识别，勾选后暂存提交"),
            ("推送与拉取", "非快进推送自动拒绝；远程更新无冲突时自动三方合并"),
            ("冲突逐文件处理", "保留本地 / 采用远程 / 人工合并（另存 .local-conflict）"),
            ("大文件断点续传", "256 KB 分块上传，失败自动从服务器已接收偏移续传"),
        ]
        for title, desc in feats:
            row = tk.Frame(pad, bg=C["navy2"], highlightthickness=1, highlightbackground="#1e3556")
            row.pack(fill="x", pady=5)
            tk.Label(row, text="●", bg=C["navy2"], fg="#38bdf8", font=F(9)).pack(side="left", padx=(12, 8), pady=9)
            tf = tk.Frame(row, bg=C["navy2"])
            tf.pack(side="left", fill="x", expand=True, pady=8)
            tk.Label(tf, text=title, bg=C["navy2"], fg="#ffffff", font=F(10, True)).pack(anchor="w")
            tk.Label(tf, text=desc, bg=C["navy2"], fg="#8fa6c6", font=F(9), wraplength=340, justify="left").pack(anchor="w")
        tk.Label(pad, text="程序设计综合实践 · 课程结课项目 · v%s" % APP_VERSION, bg=C["navy"], fg="#5f7697", font=F(9)).pack(side="bottom", anchor="w")

        # 右侧登录表单
        form = tk.Frame(right, bg="#ffffff")
        form.place(relx=0.5, rely=0.48, anchor="center")
        tk.Label(form, text="登录 DocHub", bg="#ffffff", fg=C["text"], font=F(20, True)).pack(anchor="w")
        tk.Label(form, text="使用服务器账号登录，或粘贴个人访问令牌", bg="#ffffff", fg=C["muted"], font=F(10)).pack(anchor="w", pady=(4, 18))

        self.var_server = tk.StringVar(value=self.server)
        self.var_user = tk.StringVar(value=self.settings.get("username") or "")
        self.var_pwd = tk.StringVar()
        self.var_token = tk.StringVar()
        tk.Label(form, text="服务器地址", bg="#ffffff", fg=C["text2"], font=F(9, True)).pack(anchor="w")
        self.mk_entry(form, self.var_server, width=40).pack(anchor="w", ipady=6, pady=(4, 12))
        tk.Label(form, text="用户名", bg="#ffffff", fg=C["text2"], font=F(9, True)).pack(anchor="w")
        self.mk_entry(form, self.var_user, width=40).pack(anchor="w", ipady=6, pady=(4, 12))
        tk.Label(form, text="密码", bg="#ffffff", fg=C["text2"], font=F(9, True)).pack(anchor="w")
        pwd_e = self.mk_entry(form, self.var_pwd, width=40, show="●")
        pwd_e.pack(anchor="w", ipady=6, pady=(4, 6))
        self.login_err = tk.Label(form, text="", bg="#ffffff", fg=C["red"], font=F(9), wraplength=360, justify="left")
        self.login_err.pack(anchor="w")
        self.btn_login = self.mk_btn(form, "登  录", lambda: self.do_login(False), "primary")
        self.btn_login.configure(font=F(11, True), pady=9)
        self.btn_login.pack(fill="x", pady=(6, 16))

        div = tk.Frame(form, bg="#ffffff")
        div.pack(fill="x", pady=(0, 12))
        tk.Frame(div, bg=C["border"], height=1).pack(side="left", fill="x", expand=True, pady=6)
        tk.Label(div, text="  或使用个人访问令牌  ", bg="#ffffff", fg=C["muted"], font=F(9)).pack(side="left")
        tk.Frame(div, bg=C["border"], height=1).pack(side="left", fill="x", expand=True, pady=6)
        self.mk_entry(form, self.var_token, width=40).pack(anchor="w", ipady=6, pady=(0, 8))
        self.mk_btn(form, "使用令牌登录", lambda: self.do_login(True), "default").pack(fill="x")
        tk.Label(form, text="演示账号：zhangwei / lina / wangqiang / chenjing，密码 DocHub@2026", bg="#ffffff", fg=C["faint"], font=F(9)).pack(anchor="w", pady=(16, 0))

        for e in (pwd_e,):
            e.bind("<Return>", lambda ev: self.do_login(False))
        self.after(120, lambda: pwd_e.focus_set() if not self.var_user.get() else None)

    def do_login(self, use_token):
        server = self.var_server.get().strip().rstrip("/")
        if not server.lower().startswith("http"):
            self.login_err.config(text="服务器地址需以 http:// 或 https:// 开头")
            return
        if use_token:
            tok = self.var_token.get().strip()
            if not tok:
                self.login_err.config(text="请粘贴个人访问令牌")
                return
            self.login_err.config(text="")
            self.btn_login.configure(state="disabled")
            self._login_start()
            self.run_async(lambda: ("token", core.login_with_token(server, tok), tok),
                           on_ok=lambda r: self._login_done(server, r[2], r[1]),
                           on_err=lambda e: self._login_fail(server, e), busy_text="正在验证令牌…")
        else:
            u, p = self.var_user.get().strip(), self.var_pwd.get()
            if not u or not p:
                self.login_err.config(text="请输入用户名和密码")
                return
            self.login_err.config(text="")
            self._login_start()
            self.run_async(lambda: ("pwd",) + tuple(core.login(server, u, p)),
                           on_ok=lambda r: self._login_done(server, r[1], r[2]),
                           on_err=lambda e: self._login_fail(server, e), busy_text="正在登录…")

    def _login_start(self):
        self.login_err.config(text="")

    def _login_fail(self, server, e):
        try:
            if self.login_err is not None and self.login_err.winfo_exists():
                msg = str(e)
                if isinstance(e, core.NetworkError):
                    msg = "无法连接服务器，请确认服务已启动：\n" + msg
                self.login_err.config(text="登录失败：" + msg)
        except tk.TclError:
            pass

    def _login_done(self, server, token, user):
        self.server = server
        self.token = token
        self.user = user
        self.settings.update({
            "server": server, "token": token, "username": user.get("username", ""),
            "display_name": user.get("display_name", "") or user.get("username", ""),
        })
        core.save_settings(self.settings)
        self.build_shell()

    # ============================================================ 主界面外壳
    def build_shell(self):
        for w in self.winfo_children():
            w.destroy()
        self.views = {}
        self.log_text = None
        self.status_lbl = None
        self.prog = None
        self.ws_title = None
        self.ws_sub = None
        self.ws_state_lbl = None
        self.login_err = None
        self.ws_tree = None
        self.repos_tree = None
        self.local_tree = None
        self.hist_tree = None

        root = tk.Frame(self, bg=C["bg"])
        root.pack(fill="both", expand=True)
        side = tk.Frame(root, bg=C["navy"], width=216)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        content = tk.Frame(root, bg=C["bg"])
        content.pack(side="right", fill="both", expand=True)

        # ---- 侧边栏
        brand = tk.Frame(side, bg=C["navy"])
        brand.pack(fill="x", padx=16, pady=(18, 16))
        tk.Label(brand, text="D", bg=C["primary"], fg="#ffffff", font=("Segoe UI", 14, "bold"), width=2, pady=2).pack(side="left")
        bt = tk.Frame(brand, bg=C["navy"])
        bt.pack(side="left", padx=9)
        tk.Label(bt, text="DocHub", bg=C["navy"], fg="#ffffff", font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(bt, text="DESKTOP CLIENT", bg=C["navy"], fg="#6f84a3", font=("Segoe UI", 7)).pack(anchor="w")

        tk.Label(side, text="工作台", bg=C["navy"], fg="#6b7f9e", font=F(8)).pack(anchor="w", padx=20, pady=(6, 4))
        nav_items = [("workspace", "▣  工作区"), ("repos", "☁  远程仓库"), ("history", "◷  提交历史"), ("settings", "⚙  设置与更新")]
        for key, label in nav_items:
            b = tk.Button(side, text=label, command=lambda k=key: self.show_view(k), bg=C["navy"], fg="#cbd5e1",
                          activebackground=C["navy_hi"], activeforeground="#ffffff", relief="flat", bd=0,
                          anchor="w", padx=20, pady=9, font=F(10), cursor="hand2")
            b.pack(fill="x", padx=8, pady=1)
            self.nav_btns[key] = b

        foot = tk.Frame(side, bg=C["navy"])
        foot.pack(side="bottom", fill="x", padx=8, pady=10)
        user_card = tk.Frame(foot, bg=C["navy2"], highlightthickness=1, highlightbackground="#1e3556")
        user_card.pack(fill="x", pady=(0, 6))
        disp = self.user.get("display_name") or self.user.get("username") or "?"
        av = tk.Label(user_card, text=disp[:1], bg=C["primary"], fg="#ffffff", font=F(11, True), width=3, pady=4)
        av.pack(side="left", padx=(8, 8), pady=8)
        uf = tk.Frame(user_card, bg=C["navy2"])
        uf.pack(side="left", fill="x", expand=True)
        tk.Label(uf, text=disp, bg=C["navy2"], fg="#ffffff", font=F(10, True)).pack(anchor="w")
        tk.Label(uf, text=("@%s" % self.user.get("username", "")) + (" · 管理员" if self.user.get("is_admin") else ""),
                 bg=C["navy2"], fg="#8aa0c0", font=F(8)).pack(anchor="w")
        lb = tk.Button(foot, text="退出登录", command=self.do_logout, bg=C["navy"], fg="#9fb3d1", activebackground=C["navy_hi"],
                       activeforeground="#ffffff", relief="flat", bd=0, anchor="w", padx=14, pady=6, font=F(9), cursor="hand2")
        lb.pack(fill="x")

        # ---- 内容区
        self.view_host = tk.Frame(content, bg=C["bg"])
        self.view_host.pack(fill="both", expand=True)
        status_bar = tk.Frame(content, bg="#eef2f7", height=30)
        status_bar.pack(side="bottom", fill="x")
        status_bar.pack_propagate(False)
        self.status_lbl = tk.Label(status_bar, text="就绪", bg="#eef2f7", fg=C["muted"], font=F(9))
        self.status_lbl.pack(side="left", padx=14)
        self.prog = ttk.Progressbar(status_bar, style="DH.Horizontal.TProgressbar", mode="indeterminate", length=160)
        tk.Label(status_bar, text="服务器：%s" % self.server, bg="#eef2f7", fg=C["faint"], font=F(9)).pack(side="right", padx=14)

        builders = {
            "workspace": self._build_workspace_view,
            "repos": self._build_repos_view,
            "history": self._build_history_view,
            "settings": self._build_settings_view,
        }
        for key, fn in builders.items():
            frame = tk.Frame(self.view_host, bg=C["bg"])
            fn(frame)
            self.views[key] = frame

        # 上次打开的工作区：自动恢复
        opened = False
        last = self.settings.get("last_workspace") or ""
        if last and os.path.isdir(os.path.join(last, ".docgit")):
            try:
                self.repo = core.Repo(last)
                opened = True
            except Exception:
                self.repo = None
        if opened:
            self.show_view("workspace")
            self._apply_repo_header()
            self.refresh_status()
            self.refresh_changes(manual=False)
            self.refresh_history()
            self.log("已恢复上次工作区：%s" % self.repo.path)
        else:
            self.show_view("repos")

    def _style_nav(self, active):
        for key, b in self.nav_btns.items():
            if key == active:
                b.configure(bg=C["navy_hi"], fg="#ffffff", font=F(10, True))
            else:
                b.configure(bg=C["navy"], fg="#cbd5e1", font=F(10))

    def show_view(self, key):
        if key == "workspace" and not self.repo:
            key = "repos"
        self._style_nav(key)
        for k, frame in self.views.items():
            frame.pack_forget()
        self.views[key].pack(fill="both", expand=True, padx=24, pady=(18, 12))
        if key == "repos":
            self.refresh_remote_repos()
            self._render_local_workspaces()
        elif key == "history":
            self.refresh_history()
        elif key == "settings":
            self._refresh_settings_view()

    def do_logout(self):
        if self.busy:
            return
        self._remember_repo()
        self.settings["token"] = ""
        core.save_settings(self.settings)
        self.show_login()

    def _remember_repo(self):
        if self.repo:
            try:
                self.repo.flush_mtime_cache()
                self.repo.save_state()
            except Exception:
                pass

    def _on_close(self):
        self._closing = True
        self._remember_repo()
        core.save_settings(self.settings)
        self.destroy()

    # ============================================================ 视图：远程仓库
    def _build_repos_view(self, parent):
        head = tk.Frame(parent, bg=C["bg"])
        head.pack(fill="x")
        tk.Label(head, text="远程仓库", bg=C["bg"], fg=C["text"], font=F(17, True)).pack(anchor="w")
        tk.Label(head, text="从服务器克隆文档仓库到本地，或把已有文件夹初始化并绑定到远程仓库，开始本地同步。",
                 bg=C["bg"], fg=C["muted"], font=F(10)).pack(anchor="w", pady=(3, 12))
        bar = tk.Frame(parent, bg=C["bg"])
        bar.pack(fill="x", pady=(0, 10))
        self.mk_btn(bar, "⟳ 刷新", self.refresh_remote_repos, "default").pack(side="left")
        self.mk_btn(bar, "＋ 新建远程仓库", self.new_remote_dialog, "default").pack(side="left", padx=8)
        self.mk_btn(bar, "↓ 克隆所选到本地…", self.clone_selected, "primary").pack(side="left")
        self.mk_btn(bar, "⇄ 初始化本地文件夹并绑定…", self.init_selected, "default").pack(side="left", padx=8)
        self.repo_hint = tk.Label(bar, text="", bg=C["bg"], fg=C["muted"], font=F(9))
        self.repo_hint.pack(side="left", padx=10)

        card = self.mk_card(parent)
        card.pack(fill="both", expand=True)
        wrap, self.repos_tree = self.mk_tree(
            card, ("owner", "name", "vis", "desc"), ("归属", "仓库", "可见性", "描述"),
            (130, 190, 80, 420), height=9)
        self.repos_tree.configure(displaycolumns=("owner", "name", "vis", "desc"))
        wrap.pack(fill="both", expand=True, padx=1, pady=1)
        self.repos_tree.bind("<Double-1>", lambda e: self.clone_selected())
        tk.Label(card, text="双击仓库或点击“克隆所选到本地”将默认分支完整克隆到本机；只读成员可克隆但无法推送。",
                 bg=C["surface"], fg=C["faint"], font=F(9)).pack(anchor="w", padx=12, pady=(0, 8))

        tk.Label(parent, text="本地工作区", bg=C["bg"], fg=C["text"], font=F(13, True)).pack(anchor="w", pady=(16, 6))
        bar2 = tk.Frame(parent, bg=C["bg"])
        bar2.pack(fill="x", pady=(0, 8))
        self.mk_btn(bar2, "打开所选工作区", self.open_selected_local, "primary").pack(side="left")
        self.mk_btn(bar2, "移出记录", self.remove_selected_local, "default").pack(side="left", padx=8)
        self.mk_btn(bar2, "工作目录…", self.open_cache_dir, "ghost").pack(side="left")
        card2 = self.mk_card(parent)
        card2.pack(fill="x")
        wrap2, self.local_tree = self.mk_tree(card2, ("name", "branch", "path"), ("仓库", "分支", "本地目录"),
                                              (210, 110, 520), height=4)
        wrap2.pack(fill="x", padx=1, pady=1)
        self.local_tree.bind("<Double-1>", lambda e: self.open_selected_local())

    def refresh_remote_repos(self):
        if not self.token:
            return
        self.repo_hint.config(text="加载中…")

        def work():
            return core.list_remote_repos(self.server, self.token)

        def done(repos):
            self.remote_repos = repos
            tree = self.repos_tree
            if tree is None:
                return
            tree.delete(*tree.get_children())
            for r in repos:
                tree.insert("", "end", iid=str(r["id"]),
                            values=("%s/%s" % (r.get("owner_name", ""), ""), r["name"], VIS_TXT.get(r.get("visibility"), r.get("visibility")),
                                    r.get("description") or ""))
                # 归属列：owner_name / 组织或个人
                tree.set(str(r["id"]), "owner", r.get("owner_name") or "")
            self.repo_hint.config(text="共 %d 个可见仓库" % len(repos))
        def fail(e):
            self.repo_hint.config(text="加载失败")
            self.handle_error(e)
        self.run_async(work, on_ok=done, on_err=fail, busy_text="正在加载远程仓库…")

    def _selected_remote(self):
        sel = self.repos_tree.selection() if self.repos_tree is not None else ()
        if not sel:
            messagebox.showinfo("提示", "请先在列表中选择一个远程仓库。", parent=self)
            return None
        rid = int(sel[0])
        for r in self.remote_repos:
            if r["id"] == rid:
                return r
        return None

    def clone_selected(self):
        r = self._selected_remote()
        if not r:
            return
        default_dest = os.path.join(self.settings["cache_dir"], r["name"])
        dlg = tk.Toplevel(self)
        dlg.title("克隆远程仓库")
        dlg.configure(bg="#ffffff")
        dlg.resizable(False, False)
        dlg.transient(self)
        body = tk.Frame(dlg, bg="#ffffff")
        body.pack(padx=22, pady=18)
        tk.Label(body, text="克隆 %s / %s" % (r.get("owner_name", ""), r["name"]), bg="#ffffff", fg=C["text"], font=F(14, True)).pack(anchor="w")
        tk.Label(body, text="将远程仓库默认分支的完整历史与全部文件下载到你选择的本地目录。", bg="#ffffff", fg=C["muted"], font=F(9)).pack(anchor="w", pady=(4, 14))
        var_dest = tk.StringVar(value=default_dest)
        row = tk.Frame(body, bg="#ffffff")
        row.pack(fill="x")
        self.mk_entry(row, var_dest, width=44).pack(side="left", ipady=6)
        def browse():
            d = filedialog.askdirectory(parent=dlg, title="选择克隆到的目录", initialdir=self.settings["cache_dir"] if os.path.isdir(self.settings["cache_dir"]) else os.path.expanduser("~"))
            if d:
                var_dest.set(d)
        self.mk_btn(row, "浏览…", browse, "default").pack(side="left", padx=8)
        err = tk.Label(body, text="", bg="#ffffff", fg=C["red"], font=F(9))
        err.pack(anchor="w", pady=(8, 0))
        btns = tk.Frame(body, bg="#ffffff")
        btns.pack(fill="x", pady=(12, 0))
        def go():
            dest = var_dest.get().strip()
            if not dest:
                err.config(text="请选择目标目录")
                return
            if os.path.exists(dest) and os.listdir(dest) and not os.path.isdir(os.path.join(dest, ".docgit")):
                err.config(text="目标目录非空且不是 DocHub 工作区，请换一个空目录")
                return
            dlg.destroy()
            self._do_clone(r, dest)
        self.mk_btn(btns, "开始克隆", go, "primary").pack(side="right")
        self.mk_btn(btns, "取消", dlg.destroy, "default").pack(side="right", padx=8)
        dlg.update_idletasks()
        dlg.geometry("+%d+%d" % (self.winfo_rootx() + 220, self.winfo_rooty() + 190))
        dlg.grab_set()

    def _do_clone(self, r, dest):
        server, token, user = self.server, self.token, self.user.get("username", "")

        def work(progress=None):
            return core.clone(server, r["id"], dest, token, progress=progress, user=user)
        def done(repo):
            self.log("克隆完成：%s → %s" % (r["name"], repo.path))
            self.open_workspace(repo)
            messagebox.showinfo("克隆完成", "仓库已克隆到：\n%s" % repo.path, parent=self)
        self.run_async(work, on_ok=done, busy_text="正在克隆 %s …" % r["name"], progress=True)

    def init_selected(self):
        r = self._selected_remote()
        if not r:
            return
        dlg = tk.Toplevel(self)
        dlg.title("初始化本地文件夹并绑定")
        dlg.configure(bg="#ffffff")
        dlg.resizable(False, False)
        dlg.transient(self)
        body = tk.Frame(dlg, bg="#ffffff")
        body.pack(padx=22, pady=18)
        tk.Label(body, text="绑定 %s / %s" % (r.get("owner_name", ""), r["name"]), bg="#ffffff", fg=C["text"], font=F(14, True)).pack(anchor="w")
        tk.Label(body, text="保留所选文件夹中已有的文件（随后显示为本地修改），并补全远程仓库中缺失的文件。\n适合先在本机写好了文档、再上传到 DocHub 的场景。",
                 bg="#ffffff", fg=C["muted"], font=F(9), justify="left").pack(anchor="w", pady=(4, 14))
        var_dir = tk.StringVar(value="")
        row = tk.Frame(body, bg="#ffffff")
        row.pack(fill="x")
        self.mk_entry(row, var_dir, width=44).pack(side="left", ipady=6)
        def browse():
            d = filedialog.askdirectory(parent=dlg, title="选择已有文档的文件夹")
            if d:
                var_dir.set(d)
        self.mk_btn(row, "浏览…", browse, "default").pack(side="left", padx=8)
        err = tk.Label(body, text="", bg="#ffffff", fg=C["red"], font=F(9))
        err.pack(anchor="w", pady=(8, 0))
        btns = tk.Frame(body, bg="#ffffff")
        btns.pack(fill="x", pady=(12, 0))
        def go():
            d = var_dir.get().strip()
            if not d:
                err.config(text="请选择本地文件夹")
                return
            if os.path.isdir(os.path.join(d, ".docgit")):
                err.config(text="该目录已经是受管工作区，可直接在“本地工作区”中打开")
                return
            dlg.destroy()
            self._do_init(r, d)
        self.mk_btn(btns, "开始绑定", go, "primary").pack(side="right")
        self.mk_btn(btns, "取消", dlg.destroy, "default").pack(side="right", padx=8)
        dlg.update_idletasks()
        dlg.geometry("+%d+%d" % (self.winfo_rootx() + 220, self.winfo_rooty() + 190))
        dlg.grab_set()

    def _do_init(self, r, directory):
        server, token, user = self.server, self.token, self.user.get("username", "")

        def work(progress=None):
            return core.init_repo(server, r["id"], directory, token, progress=progress, user=user)
        def done(repo):
            self.log("已绑定远程仓库 %s 到本地目录 %s" % (r["name"], repo.path))
            self.open_workspace(repo)
            err = self.repo.scan_changes() if self.repo else []
            msg = "本地文件夹已绑定到远程仓库：\n%s" % repo.path
            if err:
                msg += "\n\n检测到 %d 个本地文件与远程版本不同，已显示在“工作区变更”中，勾选后可提交并推送。" % len(err)
            messagebox.showinfo("绑定完成", msg, parent=self)
        self.run_async(work, on_ok=done, busy_text="正在初始化工作区…", progress=True)

    def new_remote_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("新建远程仓库")
        dlg.configure(bg="#ffffff")
        dlg.resizable(False, False)
        dlg.transient(self)
        body = tk.Frame(dlg, bg="#ffffff")
        body.pack(padx=22, pady=18)
        tk.Label(body, text="新建远程文档仓库", bg="#ffffff", fg=C["text"], font=F(14, True)).pack(anchor="w")
        tk.Label(body, text="新仓库创建在你个人的名下，默认分支为 main。", bg="#ffffff", fg=C["muted"], font=F(9)).pack(anchor="w", pady=(4, 14))
        var_name, var_desc, var_vis = tk.StringVar(), tk.StringVar(), tk.StringVar(value="private")
        var_readme = tk.BooleanVar(value=True)
        tk.Label(body, text="仓库名称 *", bg="#ffffff", fg=C["text2"], font=F(9, True)).pack(anchor="w")
        self.mk_entry(body, var_name, width=44).pack(anchor="w", ipady=6, pady=(3, 10))
        tk.Label(body, text="仓库描述", bg="#ffffff", fg=C["text2"], font=F(9, True)).pack(anchor="w")
        self.mk_entry(body, var_desc, width=44).pack(anchor="w", ipady=6, pady=(3, 10))
        tk.Label(body, text="可见性", bg="#ffffff", fg=C["text2"], font=F(9, True)).pack(anchor="w")
        vis = ttk.Combobox(body, textvariable=var_vis, values=["private（私有）", "internal（内部可见）", "public（公开）"],
                           state="readonly", width=40, font=F(10))
        vis.current(0)
        vis.pack(anchor="w", pady=(3, 10), ipady=2)
        tk.Checkbutton(body, text="自动创建 README.md 并生成初始提交", variable=var_readme, bg="#ffffff", fg=C["text2"],
                       activebackground="#ffffff", font=F(9), highlightthickness=0).pack(anchor="w")
        err = tk.Label(body, text="", bg="#ffffff", fg=C["red"], font=F(9))
        err.pack(anchor="w", pady=(6, 0))
        btns = tk.Frame(body, bg="#ffffff")
        btns.pack(fill="x", pady=(10, 0))
        def go():
            name = var_name.get().strip()
            if not name:
                err.config(text="请输入仓库名称")
                return
            v = vis.get().split("（")[0]
            dlg.destroy()
            self.run_async(lambda: core.create_remote_repo(self.server, self.token, name, var_desc.get().strip(), v, bool(var_readme.get())),
                           on_ok=lambda r: (self.log("已新建远程仓库 %s" % r["name"]), self.refresh_remote_repos()),
                           busy_text="正在创建仓库…")
        self.mk_btn(btns, "创建仓库", go, "primary").pack(side="right")
        self.mk_btn(btns, "取消", dlg.destroy, "default").pack(side="right", padx=8)
        dlg.update_idletasks()
        dlg.geometry("+%d+%d" % (self.winfo_rootx() + 240, self.winfo_rooty() + 170))
        dlg.grab_set()

    def _render_local_workspaces(self):
        tree = self.local_tree
        if tree is None:
            return
        tree.delete(*tree.get_children())
        for i, it in enumerate(self.settings.get("recent", [])):
            if os.path.isdir(os.path.join(it.get("path", ""), ".docgit")):
                tree.insert("", "end", iid=str(i), values=(it.get("name") or os.path.basename(it.get("path", "")),
                                                           it.get("branch") or "main", it.get("path", "")))

    def open_selected_local(self):
        sel = self.local_tree.selection() if self.local_tree is not None else ()
        if not sel:
            messagebox.showinfo("提示", "请先选择一个本地工作区。", parent=self)
            return
        it = self.settings["recent"][int(sel[0])]
        if not os.path.isdir(os.path.join(it["path"], ".docgit")):
            messagebox.showerror("目录不存在", "本地工作区目录已不存在：\n%s" % it["path"], parent=self)
            return
        self.open_workspace(core.Repo(it["path"]))

    def remove_selected_local(self):
        sel = self.local_tree.selection() if self.local_tree is not None else ()
        if not sel:
            return
        idx = int(sel[0])
        it = self.settings["recent"][idx]
        if not messagebox.askyesno("移出记录", "仅从最近列表移除记录，不会删除本地文件：\n%s" % it["path"], parent=self):
            return
        self.settings["recent"].pop(idx)
        core.save_settings(self.settings)
        self._render_local_workspaces()

    def open_cache_dir(self):
        d = self.settings["cache_dir"]
        os.makedirs(d, exist_ok=True)
        try:
            os.startfile(d)  # noqa
        except Exception:
            webbrowser.open("file:///" + d.replace("\\", "/"))

    # ============================================================ 工作区打开与刷新
    def open_workspace(self, repo):
        self._remember_repo()
        self.repo = repo
        self.checked.clear()
        self.changes = []
        cfg = repo.config
        entry = {"path": repo.path, "name": "%s/%s" % (cfg.get("owner", ""), cfg.get("name", "")), "owner": cfg.get("owner", ""),
                 "repo_id": cfg.get("repo_id"), "branch": cfg.get("branch") or "main"}
        recent = [r for r in self.settings.get("recent", []) if r.get("path") != repo.path]
        recent.insert(0, entry)
        self.settings["recent"] = recent[:10]
        self.settings["last_workspace"] = repo.path
        core.save_settings(self.settings)
        self._apply_repo_header()
        self.show_view("workspace")
        self.refresh_status()
        self.refresh_changes(manual=False)
        self.refresh_history()

    def _apply_repo_header(self):
        if not self.repo or not hasattr(self, "ws_title"):
            return
        cfg = self.repo.config
        self.ws_title.config(text="%s / %s" % (cfg.get("owner", ""), cfg.get("name", "")))
        self.ws_sub.config(text="分支 %s   ·   本地目录 %s" % (cfg.get("branch") or "main", self.repo.path))

    def _build_workspace_view(self, parent):
        head = tk.Frame(parent, bg=C["bg"])
        head.pack(fill="x")
        left = tk.Frame(head, bg=C["bg"])
        left.pack(side="left", fill="x", expand=True)
        self.ws_title = tk.Label(left, text="工作区", bg=C["bg"], fg=C["text"], font=F(17, True))
        self.ws_title.pack(anchor="w")
        self.ws_sub = tk.Label(left, text="", bg=C["bg"], fg=C["muted"], font=F(9))
        self.ws_sub.pack(anchor="w", pady=(2, 0))
        self.ws_state_lbl = tk.Label(head, text="状态获取中…", bg=C["surface"], fg=C["muted"], font=F(10, True),
                                     highlightthickness=1, highlightbackground=C["border"], padx=12, pady=6)
        self.ws_state_lbl.pack(side="right", anchor="n", pady=(4, 0))

        bar = tk.Frame(parent, bg=C["bg"])
        bar.pack(fill="x", pady=(12, 10))
        self.mk_btn(bar, "⟳ 刷新", lambda: (self.refresh_changes(manual=True), self.refresh_status()), "default").pack(side="left")
        self.mk_btn(bar, "↓ 拉取", self.do_pull, "default").pack(side="left", padx=8)
        self.mk_btn(bar, "↑ 推送", self.do_push, "primary").pack(side="left")
        self.mk_btn(bar, "📁 打开文件夹", self._open_repo_folder, "ghost").pack(side="left", padx=8)
        self.mk_btn(bar, "关闭工作区", self.close_workspace, "ghost").pack(side="right")

        card = self.mk_card(parent)
        card.pack(fill="both", expand=True)
        hd = tk.Frame(card, bg=C["surface"])
        hd.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(hd, text="工作区变更", bg=C["surface"], fg=C["text"], font=F(11, True)).pack(side="left")
        tk.Label(hd, text="点击任意一行勾选 / 取消要提交的文件；工作目录每 2 秒自动扫描一次", bg=C["surface"], fg=C["faint"], font=F(9)).pack(side="left", padx=10)
        wrap = tk.Frame(card, bg=C["surface"])
        self.ws_tree = ttk.Treeview(wrap, columns=("status", "path", "size"), show="tree headings", height=10,
                                    style="DH.Treeview", selectmode="browse")
        self.ws_tree.heading("#0", text="选", anchor="center")
        self.ws_tree.column("#0", width=48, minwidth=48, stretch=False, anchor="center")
        for key, text, w, stretch in (("status", "状态", 70, False), ("path", "文件路径", 620, True), ("size", "大小", 90, False)):
            self.ws_tree.heading(key, text=text, anchor="w")
            self.ws_tree.column(key, width=w, minwidth=40, anchor="w", stretch=stretch)
        ws = ttk.Scrollbar(wrap, orient="vertical", command=self.ws_tree.yview)
        self.ws_tree.configure(yscrollcommand=ws.set)
        self.ws_tree.pack(side="left", fill="both", expand=True)
        ws.pack(side="right", fill="y")
        wrap.pack(fill="both", expand=True, padx=1, pady=(0, 2))
        self.ws_tree.bind("<Button-1>", self._on_ws_click)

        bar2 = tk.Frame(card, bg=C["surface"])
        bar2.pack(fill="x", padx=14, pady=(8, 4))
        self.mk_btn(bar2, "全选", lambda: self._check_all(True), "ghost", size=9).pack(side="left")
        self.mk_btn(bar2, "全不选", lambda: self._check_all(False), "ghost", size=9).pack(side="left", padx=6)
        self.ws_count = tk.Label(bar2, text="没有变更", bg=C["surface"], fg=C["muted"], font=F(9))
        self.ws_count.pack(side="left", padx=8)

        bar3 = tk.Frame(card, bg=C["surface"])
        bar3.pack(fill="x", padx=14, pady=(4, 12))
        tk.Label(bar3, text="提交说明", bg=C["surface"], fg=C["text2"], font=F(9, True)).pack(side="left", padx=(0, 8))
        self.msg_var = tk.StringVar()
        msg_e = self.mk_entry(bar3, self.msg_var, width=50)
        msg_e.pack(side="left", fill="x", expand=True, ipady=5)
        self.btn_commit = self.mk_btn(bar3, "✓ 提交所选", self.do_commit, "primary")
        self.btn_commit.pack(side="left", padx=(10, 0))

        tk.Label(parent, text="操作日志", bg=C["bg"], fg=C["text"], font=F(11, True)).pack(anchor="w", pady=(12, 4))
        log_card = tk.Frame(parent, bg="#0f1b2d", highlightthickness=1, highlightbackground="#1e3556")
        log_card.pack(fill="x")
        self.log_text = tk.Text(log_card, height=6, bg="#0f1b2d", fg="#cbd5e1", insertbackground="#cbd5e1", relief="flat",
                                font=("Consolas", 9), padx=10, pady=8, state="disabled", wrap="word")
        ls = ttk.Scrollbar(log_card, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=ls.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        ls.pack(side="right", fill="y")

    def close_workspace(self):
        if self.busy:
            return
        self._remember_repo()
        self.repo = None
        self.checked.clear()
        self.changes = []
        self.settings["last_workspace"] = ""
        core.save_settings(self.settings)
        self.show_view("repos")

    def _open_repo_folder(self):
        if self.repo and os.path.isdir(self.repo.path):
            try:
                os.startfile(self.repo.path)  # noqa
            except Exception:
                pass

    # ---------------- 变更列表 ----------------
    def refresh_changes(self, manual=False):
        if not self.repo:
            return
        repo = self.repo
        self._scanning = True

        def work():
            try:
                ch = repo.scan_changes()
            except Exception:
                ch = None
            self.post(lambda: self._apply_changes(ch, manual=manual))
        threading.Thread(target=work, daemon=True).start()

    def _apply_changes(self, ch, manual=False, quiet=False):
        self._scanning = False
        if ch is None or self.repo is None:
            return
        if self.ws_title is None or not self.ws_title.winfo_exists() or self.ws_tree is None:
            return
        self.changes = ch
        valid = {c["path"] for c in ch}
        self.checked &= valid
        tree = self.ws_tree
        tree.delete(*tree.get_children())
        for c in ch:
            mark = "☑" if c["path"] in self.checked else "☐"
            tree.insert("", "end", iid=c["path"], text=mark, values=(c["status"], c["path"], human_size(c["size"])))
        self._update_count()
        if manual:
            self.log("已刷新工作区：%d 个变更" % len(ch))

    def _update_count(self):
        n, total = len(self.checked), len(self.changes)
        if total == 0:
            self.ws_count.config(text="工作区干净，没有未提交的变更", fg=C["green"])
        else:
            self.ws_count.config(text="共 %d 个变更，已勾选 %d 个" % (total, n), fg=C["muted"])
        self.btn_commit.config(text="✓ 提交所选（%d）" % n if n else "✓ 提交所选")

    def _on_ws_click(self, event):
        tree = self.ws_tree
        if tree is None:
            return
        row = tree.identify_row(event.y)
        if not row:
            return
        self.toggle_check(row)
        return "break"

    def toggle_check(self, path):
        if path in self.checked:
            self.checked.discard(path)
            self.ws_tree.item(path, text="☐")
        else:
            self.checked.add(path)
            self.ws_tree.item(path, text="☑")
        self._update_count()

    def _check_all(self, on):
        for c in self.changes:
            p = c["path"]
            if on:
                self.checked.add(p)
            else:
                self.checked.discard(p)
            if self.ws_tree.exists(p):
                self.ws_tree.item(p, text="☑" if on else "☐")
        self._update_count()

    def _auto_tick(self):
        if not self._closing:
            if self.repo and not self.busy and not self._scanning and "workspace" in self.views and self.views["workspace"].winfo_ismapped():
                self.refresh_changes(manual=False)
            self.after(2000, self._auto_tick)

    # ---------------- 提交 / 推送 / 拉取 ----------------
    def do_commit(self):
        if not self.repo:
            return
        paths = [c["path"] for c in self.changes if c["path"] in self.checked]
        if not paths:
            messagebox.showinfo("提示", "请先勾选要提交的文件。\n（点击变更列表中的行即可勾选）", parent=self)
            return
        msg = self.msg_var.get().strip()
        if not msg:
            messagebox.showinfo("提示", "请填写提交说明，例如：更新课程设计报告第三版", parent=self)
            return
        repo, author = self.repo, self.user.get("username", "")
        def work():
            return core.commit_selected(repo, paths, msg, author)
        def done(c):
            self.log("已生成本地提交 %s：%s（%d 个文件）" % (c["sha"][:8], msg, len(paths)))
            self.checked.clear()
            self.msg_var.set("")
            self.refresh_changes(manual=False)
            self.refresh_status()
            self.refresh_history()
        self.run_async(work, on_ok=done, busy_text="正在生成本地提交…")

    def do_push(self):
        if not self.repo:
            return
        repo, token = self.repo, self.token
        def work(progress=None):
            return core.push(repo, token, progress=progress)
        def done(res):
            pushed = res.get("pushed", 0)
            if pushed:
                self.log("↑ " + res.get("message", "推送完成") + "，分支头 %s" % (res.get("head") or "")[:8])
            else:
                self.log("↑ " + res.get("message", "已是最新，无需推送"))
            self.refresh_status()
            self.refresh_history()
        self.run_async(work, on_ok=done, busy_text="正在推送提交与对象…", progress=True)

    def do_pull(self):
        if not self.repo:
            return
        repo, token = self.repo, self.token
        def work(progress=None):
            return core.pull(repo, token, progress=progress)
        self.run_async(work, on_ok=self._after_pull, busy_text="正在拉取远程更新…", progress=True)

    def _after_pull(self, res):
        r = res.get("result")
        if r == "up-to-date":
            self.log("↓ 已是最新版本，没有可拉取的更新")
        elif r == "ahead":
            self.log("↓ 本地领先远程 %d 个提交，没有可拉取的更新" % res.get("ahead", 0))
        elif r == "fast-forward":
            self.log("↓ 快进到最新提交 %s，更新 %d 个文件" % ((res.get("head") or "")[:8], res.get("applied", 0)))
        elif r == "merged":
            self.log("↓ 已自动合并远程更新，生成合并提交 %s，可点击“推送”上传" % (res.get("head") or "")[:8])
        elif r == "conflict":
            self.log("! 拉取检测到 %d 个冲突文件，请选择处理方式" % len(res.get("files", [])))
            self.refresh_status()
            ConflictDialog(self, res)
            return
        self.refresh_changes(manual=False)
        self.refresh_status()
        self.refresh_history()

    def refresh_status(self):
        if not self.repo:
            return
        repo, token = self.repo, self.token
        def work():
            try:
                st = core.sync_status(repo, token, fetch=True)
            except Exception:
                st = None
            if self.repo is repo and st is not None:
                self.post(lambda: self._apply_status(st))
        threading.Thread(target=work, daemon=True).start()

    def _apply_status(self, st):
        if self.ws_state_lbl is None or not self.ws_state_lbl.winfo_exists():
            return
        state = st.get("state", "synced")
        txt, color = STATE_TXT.get(state, (state, C["muted"]))
        if state == "ahead":
            txt = "↑ 本地领先 %d 个提交，待推送" % st.get("ahead", 0)
        elif state == "behind":
            txt = "↓ 落后远程 %d 个提交，建议拉取" % st.get("behind", 0)
        elif state == "diverged":
            txt = "≠ 与远程分叉，请拉取并合并"
        elif state == "synced":
            txt = "● 已同步" + ("  " + st["head"][:8] if st.get("head") else "")
        self.ws_state_lbl.config(text=txt, fg=color)
        if self.repo:
            cfg = self.repo.config
            self.ws_title.config(text="%s / %s" % (cfg.get("owner", ""), cfg.get("name", "")))

    # ============================================================ 视图：提交历史
    def _build_history_view(self, parent):
        head = tk.Frame(parent, bg=C["bg"])
        head.pack(fill="x")
        tk.Label(head, text="提交历史", bg=C["bg"], fg=C["text"], font=F(17, True)).pack(anchor="w")
        tk.Label(head, text="当前工作区的本地提交记录（含尚未推送的提交）；推送前可在此回顾每一步改动。",
                 bg=C["bg"], fg=C["muted"], font=F(10)).pack(anchor="w", pady=(3, 12))
        bar = tk.Frame(parent, bg=C["bg"])
        bar.pack(fill="x", pady=(0, 10))
        self.mk_btn(bar, "⟳ 刷新", self.refresh_history, "default").pack(side="left")
        self.hist_hint = tk.Label(bar, text="", bg=C["bg"], fg=C["muted"], font=F(9))
        self.hist_hint.pack(side="left", padx=10)
        card = self.mk_card(parent)
        card.pack(fill="both", expand=True)
        wrap, self.hist_tree = self.mk_tree(card, ("sha", "msg", "author", "parent", "time"),
                                             ("提交", "说明", "作者", "父提交", "时间"), (92, 420, 96, 160, 150), height=17)
        wrap.pack(fill="both", expand=True, padx=1, pady=1)

    def refresh_history(self):
        if not self.repo or self.hist_tree is None:
            return
        try:
            hist = self.repo.local_history(200)
        except Exception as e:
            self.hist_hint.config(text="读取失败：" + str(e))
            return
        tree = self.hist_tree
        tree.delete(*tree.get_children())
        for c in hist:
            parent = c.get("parent_sha") or "—"
            if c.get("parent2_sha"):
                parent = "%s + %s" % (parent[:7], c["parent2_sha"][:7])
            else:
                parent = parent[:8] if parent != "—" else "—"
            tree.insert("", "end", values=(c["sha"][:8], c.get("message", ""), c.get("author_name", ""), parent, (c.get("created_at") or "")[:19].replace("T", " ")))
        branching = "（含合并提交）" if any(c.get("parent2_sha") for c in hist) else ""
        self.hist_hint.config(text="共 %d 条本地提交%s · HEAD %s" % (len(hist), branching, (self.repo.state.get("head") or "—")[:8]))

    # ============================================================ 视图：设置与更新
    def _build_settings_view(self, parent):
        head = tk.Frame(parent, bg=C["bg"])
        head.pack(fill="x")
        tk.Label(head, text="设置与更新", bg=C["bg"], fg=C["text"], font=F(17, True)).pack(anchor="w")
        tk.Label(head, text="账号与服务器信息、客户端更新检查以及本地工作目录。", bg=C["bg"], fg=C["muted"], font=F(10)).pack(anchor="w", pady=(3, 12))

        card = self.mk_card(parent)
        card.pack(fill="x", pady=(0, 14))
        tk.Label(card, text="账号与服务器", bg=C["surface"], fg=C["text"], font=F(12, True)).pack(anchor="w", padx=18, pady=(14, 6))
        self.set_info = tk.Frame(card, bg=C["surface"])
        self.set_info.pack(fill="x", padx=18, pady=(0, 14))
        self._refresh_settings_view()

        card2 = self.mk_card(parent)
        card2.pack(fill="x", pady=(0, 14))
        tk.Label(card2, text="客户端更新", bg=C["surface"], fg=C["text"], font=F(12, True)).pack(anchor="w", padx=18, pady=(14, 6))
        row = tk.Frame(card2, bg=C["surface"])
        row.pack(fill="x", padx=18, pady=(0, 8))
        self.mk_btn(row, "检查更新", self.check_update, "primary").pack(side="left")
        self.btn_download = self.mk_btn(row, "下载新版本", self._open_download, "soft", state="disabled")
        self.btn_download.pack(side="left", padx=8)
        self.upd_lbl = tk.Label(card2, text="当前版本 v%s，点击“检查更新”与服务器发布的客户端版本比较。" % APP_VERSION,
                                bg=C["surface"], fg=C["muted"], font=F(9), justify="left", wraplength=820)
        self.upd_lbl.pack(anchor="w", padx=18, pady=(0, 14))

        card3 = self.mk_card(parent)
        card3.pack(fill="x")
        tk.Label(card3, text="关于 DocHub 桌面客户端", bg=C["surface"], fg=C["text"], font=F(12, True)).pack(anchor="w", padx=18, pady=(14, 6))
        about = ("本客户端与 Web 平台共用同一套同步协议：文档按 SHA-256 内容寻址分块上传（断点续传），提交以清单快照 + 双父合并 DAG 组织；\n"
                 "推送时由服务器做快进校验，拉取时本地做三方合并，冲突文件支持“保留本地 / 采用远程 / 人工合并（另存 .local-conflict）”。\n"
                 "工作区元数据保存在各目录的 .docgit 文件夹中；全局配置位于用户目录的 .dochub/settings.json。")
        tk.Label(card3, text=about, bg=C["surface"], fg=C["text2"], font=F(9), justify="left", wraplength=860).pack(anchor="w", padx=18, pady=(0, 10))
        self.cache_lbl = tk.Label(card3, text="", bg=C["surface"], fg=C["muted"], font=F(9))
        self.cache_lbl.pack(anchor="w", padx=18, pady=(0, 14))

    def _refresh_settings_view(self):
        if not hasattr(self, "set_info"):
            return
        for w in self.set_info.winfo_children():
            w.destroy()
        rows = [
            ("服务器地址", self.server),
            ("当前用户", "%s（@%s）%s" % (self.user.get("display_name") or "", self.user.get("username") or "", " · 系统管理员" if self.user.get("is_admin") else "")),
            ("访问令牌", (self.token[:10] + "…" if self.token else "（未登录）")),
            ("默认工作目录", self.settings.get("cache_dir", "")),
        ]
        for k, v in rows:
            r = tk.Frame(self.set_info, bg=C["surface"])
            r.pack(fill="x", pady=3)
            tk.Label(r, text=k, bg=C["surface"], fg=C["muted"], font=F(9), width=14, anchor="w").pack(side="left")
            tk.Label(r, text=v, bg=C["surface"], fg=C["text"], font=F(9)).pack(side="left")
        if hasattr(self, "cache_lbl"):
            cd = self.settings.get("cache_dir", "")
            n = 0
            if os.path.isdir(cd):
                n = len([x for x in os.listdir(cd) if os.path.isdir(os.path.join(cd, x))])
            self.cache_lbl.config(text="本地工作目录：%s（已有 %d 个子目录）" % (cd, n))

    def check_update(self):
        server = self.server
        def work():
            return core.check_client_update(server)
        def done(info):
            if info.get("error"):
                self.upd_lbl.config(text="检查更新失败：" + str(info["error"]), fg=C["red"])
                return
            if info.get("available"):
                self.upd_info = info
                extra = "（安装包已发布，可点击右侧按钮打开下载）" if info.get("exe_ready") else "（服务器尚未构建安装包）"
                self.upd_lbl.config(text="发现新版本 v%s（当前 v%s）%s\n%s" % (info.get("remote_version"), info.get("current_version"), extra, info.get("notes", "")), fg=C["primary_d"])
                self.btn_download.config(state="normal" if info.get("exe_ready") else "disabled")
            else:
                self.upd_info = None
                self.btn_download.config(state="disabled")
                self.upd_lbl.config(text="当前已是最新版本（v%s，服务器发布 v%s）。" % (info.get("current_version"), info.get("remote_version")), fg=C["green"])
        self.run_async(work, on_ok=done, busy_text="正在检查更新…")

    def _open_download(self):
        info = getattr(self, "upd_info", None)
        if info and info.get("download_url"):
            webbrowser.open(info["download_url"])


class ConflictDialog(tk.Toplevel):
    """拉取冲突处理对话框：逐文件选择 保留本地 / 采用远程 / 人工合并。"""

    def __init__(self, app, conflict):
        super().__init__(app)
        self.app = app
        self.conflict = conflict
        self.title("拉取冲突处理")
        self.configure(bg="#ffffff")
        self.transient(app)
        self.resizable(False, False)
        files = conflict.get("files", [])
        self.vars = {}

        body = tk.Frame(self, bg="#ffffff")
        body.pack(padx=22, pady=18)
        tk.Label(body, text="远程有新的提交，与本地修改冲突", bg="#ffffff", fg=C["text"], font=F(14, True)).pack(anchor="w")
        tk.Label(body, text="远程分支 %s 上有 %d 个文件与本地冲突。请为每个文件选择处理方式后点击“确认处理”；\n处理完成后会生成本地合并提交，可再推送到服务器。" % ((conflict.get("remote_head") or "")[:8], len(files)),
                 bg="#ffffff", fg=C["muted"], font=F(9), justify="left").pack(anchor="w", pady=(4, 12))

        table = tk.Frame(body, bg="#ffffff", highlightthickness=1, highlightbackground=C["border"])
        table.pack(fill="x")
        hdr = tk.Frame(table, bg="#eef2f7")
        hdr.pack(fill="x")
        for txt, w in (("冲突文件", 34), ("冲突原因", 26), ("处理方式", 16)):
            tk.Label(hdr, text=txt, bg="#eef2f7", fg=C["text2"], font=F(9, True), width=w, anchor="w").pack(side="left", padx=8, pady=5)
        for i, f in enumerate(files[:8]):
            r = tk.Frame(table, bg="#ffffff")
            r.pack(fill="x")
            hour = ("#ffffff" if i % 2 == 0 else "#f8fafc")
            r.configure(bg=hour)
            tk.Label(r, text=f["path"], bg=hour, fg=C["text"], font=F(9), width=34, anchor="w").pack(side="left", padx=8, pady=6)
            tk.Label(r, text=CONFLICT_REASON.get(f.get("reason"), f.get("reason", "")), bg=hour, fg=C["amber"], font=F(9), width=26, anchor="w").pack(side="left", padx=8, pady=6)
            var = tk.StringVar(value=DECISION_TXT["local"])
            cb = ttk.Combobox(r, textvariable=var, values=list(DECISION_TXT.values()), state="readonly", width=12, font=F(9))
            cb.pack(side="left", padx=8, pady=4)
            self.vars[f["path"]] = var
        if len(files) > 8:
            tk.Label(body, text="（仅显示前 8 个冲突文件，其余文件默认按“保留本地”处理）", bg="#ffffff", fg=C["faint"], font=F(9)).pack(anchor="w", pady=(4, 0))

        tip = ("处理方式说明：\n"
               "  · 保留本地：采用你这一侧的版本（本地未提交的修改会保留为工作区修改）；\n"
               "  · 采用远程：使用服务器上的版本覆盖本地；\n"
               "  · 人工合并：正式文件采用远程版本，本地版本另存为 <文件名>.local-conflict，供你手动合并后再提交。")
        tk.Label(body, text=tip, bg="#ffffff", fg=C["text2"], font=F(9), justify="left").pack(anchor="w", pady=(12, 0))

        btns = tk.Frame(body, bg="#ffffff")
        btns.pack(fill="x", pady=(14, 0))
        self.mk_btn = app.mk_btn
        self.mk_btn(btns, "确认处理", self.confirm, "primary").pack(side="right")
        self.mk_btn(btns, "取消本次拉取", self.destroy, "default").pack(side="right", padx=8)
        self.update_idletasks()
        w = min(860, self.winfo_reqwidth())
        self.geometry("%dx%d+%d+%d" % (w, self.winfo_reqheight(), app.winfo_rootx() + 150, app.winfo_rooty() + 150))
        self.grab_set()

    def confirm(self):
        rev = {v: k for k, v in DECISION_TXT.items()}
        decisions = {p: rev.get(var.get(), "local") for p, var in self.vars.items()}
        for f in self.conflict.get("files", []):
            decisions.setdefault(f["path"], "local")
        app, conflict = self.app, self.conflict
        repo, author = app.repo, app.user.get("username", "")
        self.destroy()
        def work():
            return core.resolve_conflicts(repo, conflict, decisions, author)
        def done(res):
            if res.get("merge"):
                app.log("冲突已处理，生成合并提交 %s，可点击“推送”上传" % (res.get("head") or "")[:8])
            else:
                app.log("冲突已处理，工作区已更新到远程最新版本")
            for cp in res.get("manual_copies", []):
                app.log("已另存本地副本：%s（请手动合并后提交）" % cp)
            if res.get("manual_copies"):
                messagebox.showinfo("人工合并提示",
                                    "远程版本已写入正式文件，你的本地版本已另存为：\n\n" + "\n".join(res["manual_copies"]) +
                                    "\n\n请手动合并这两个文件的内容，然后提交并推送。", parent=app)
            app.refresh_changes(manual=False)
            app.refresh_status()
            app.refresh_history()
        app.run_async(work, on_ok=done, busy_text="正在按所选方式处理冲突…")


def main():
    # 高分屏下保持界面清晰（Windows 8.1+）
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    app = DocHubApp()
    app.mainloop()


if __name__ == "__main__":
    main()
