# -*- coding: utf-8 -*-
"""生成课程报告用的系统总体架构图（docs/report_assets/arch.png）。"""
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "docs", "report_assets")
FONT_B = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_R = r"C:\Windows\Fonts\msyh.ttc"


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)


def center_text(d, box, text, f, fill="#1b2a3a"):
    x0, y0, x1, y1 = box
    w = d.textlength(text, font=f)
    bbox = d.textbbox((0, 0), text, font=f)
    h = bbox[3] - bbox[1]
    d.text(((x0 + x1 - w) / 2, (y0 + y1 - h) / 2 - bbox[1]), text, font=f, fill=fill)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    W, H = 1500, 880
    img = Image.new("RGB", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)

    def layer(y, h, title, color, bg):
        d.rounded_rectangle([40, y, W - 40, y + h], radius=14, fill=bg, outline=color, width=2)
        tf = font(20, True)
        tw = d.textlength(title, font=tf)
        d.rounded_rectangle([56, y + 12, 56 + tw + 34, y + 46], radius=8, fill=color)
        center_text(d, (56, y + 12, 56 + tw + 34, y + 46), title, tf, "#ffffff")

    def box(x0, y0, x1, y1, title, subs=None, fill="#ffffff", outline="#8aa4bd", tcol="#15283c", scol="#4a6076", sfont=14):
        d.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=fill, outline=outline, width=2)
        if subs:
            if isinstance(subs, str):
                subs = [subs]
            n = len(subs)
            body_h = y1 - y0
            ty0 = y0 + 10
            ty1 = ty0 + 34
            center_text(d, (x0, ty0, x1, ty1), title, font(18, True), tcol)
            rest = y1 - ty1 - 8
            lh = rest / max(1, n)
            for i, s in enumerate(subs):
                center_text(d, (x0 + 4, ty1 + i * lh, x1 - 4, ty1 + (i + 1) * lh), s, font(sfont), scol)
        else:
            center_text(d, (x0, y0, x1, y1), title, font(18, True), tcol)

    def arrow(y0, y1, label):
        cx = W // 2
        d.line([(cx, y0), (cx, y1 - 12)], fill="#3f6d98", width=4)
        d.polygon([(cx - 10, y1 - 14), (cx + 10, y1 - 14), (cx, y1)], fill="#3f6d98")
        f = font(15)
        tw = d.textlength(label, font=f)
        d.rounded_rectangle([cx + 14, (y0 + y1) // 2 - 13, cx + 14 + tw + 24, (y0 + y1) // 2 + 13], radius=8, fill="#eef4fa", outline="#c2d4e6")
        d.text((cx + 26, (y0 + y1) // 2 - 10), label, font=f, fill="#2c4a66")

    center_text(d, (0, 14, W, 52), "DocHub 系统总体架构（B/S + 桌面客户端双端共享同一套服务端与同步协议）", font(26, True), "#0f2236")

    # 客户端层
    layer(66, 166, "客户端层", "#2f6fa8", "#f2f7fc")
    box(90, 126, 680, 214, "Web 前端（原生 JS 单页应用）", ["登录 / 仓库树 / 多格式预览 / 在线编辑 / 对比 / PR / 组织 / 后台 / 只读分享页"], outline="#5b8fbd")
    box(820, 126, 1410, 214, "桌面客户端 DocHubClient.exe（Tkinter + core.py）", ["克隆 / 初始化绑定 / 2 秒扫描 / 暂存提交 / 推送 / 拉取 / 冲突处理 / 历史 / 检查更新"], outline="#5b8fbd")
    arrow(236, 288, "HTTPS / HTTP · JSON REST 接口 · Bearer Token · 分块对象传输（256KB）· Range 206 · 同步协议")

    # 服务端层
    layer(292, 306, "服务端  server/app.py（Flask）", "#1f8a70", "#f1faf6")
    mods = [
        ("认证与权限", "auth.py\n注册/登录/令牌\nPBKDF2 口令\n组织·仓库角色"),
        ("仓库与版本", "repo_logic.py\n分支/标签/提交DAG\n三方合并\n回滚/回收站"),
        ("多格式解析", "parsers.py\ndocx/xlsx/pptx\npdf/csv/md/txt\n图片/旧版降级"),
        ("差异引擎", "diffing.py\n行级/单元格\n段落级/逐页\n基本信息"),
        ("协作与分享", "合并请求/评论\n审核与合并\n通知中心\n分享链接/租约锁"),
        ("同步与对象", "storage.py\n对象校验/上传\nRange 下载\npush/pull 校验"),
        ("后台与运维", "backup.py\n统计/用户/日志\nGC 垃圾回收\n备份恢复/定时"),
    ]
    n = len(mods)
    gap = 14
    bw = (W - 140 - gap * (n - 1)) / n
    for i, (t, s) in enumerate(mods):
        x0 = 70 + i * (bw + gap)
        d.rounded_rectangle([x0, 352, x0 + bw, 576], radius=10, fill="#ffffff", outline="#57a88f", width=2)
        d.rounded_rectangle([x0, 352, x0 + bw, 392], radius=10, fill="#1f8a70")
        center_text(d, (x0, 352, x0 + bw, 392), t, font(17, True), "#ffffff")
        yy = 408
        for j, ln in enumerate(s.split("\n")):
            f = font(15, True) if j == 0 else font(13)
            w = d.textlength(ln, font=f)
            d.text((x0 + (bw - w) / 2, yy), ln, font=f, fill=("#1c5b4a" if j == 0 else "#40625a"))
            yy += 35
    arrow(602, 652, "sqlite3 访问（meta.db，WAL 模式）· 文件读写（objects/ 与 backups/）")

    # 数据层
    layer(656, 196, "数据层", "#8a5a1f", "#fdf8f0")
    box(80, 716, 560, 838, "SQLite 元数据库 meta.db", ["20 张表：用户/令牌/组织/仓库/分支/提交", "标签/PR/评论/通知/分享/锁/审计/会话/备份"], outline="#bd8d4e", sfont=13)
    box(590, 716, 1080, 838, "内容寻址对象库 objects/<前2位>/<sha256>", ["文件内容对象 + 规范 JSON 清单对象", "相同内容仅存一份（SHA-256 自动去重）"], outline="#bd8d4e", sfont=13)
    box(1110, 716, 1420, 838, "备份目录 backups/*.zip", ["数据库在线备份 + 全部对象", "与清单打包，可一键恢复"], outline="#bd8d4e", sfont=13)

    p = os.path.join(OUT_DIR, "arch.png")
    img.save(p)
    print("已生成", p)


if __name__ == "__main__":
    main()
