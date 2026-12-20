# -*- coding: utf-8 -*-
"""合成演示视频：片头卡 + Web 录屏（带字幕）+ 桌面录屏（带字幕）+ 片尾卡。

输入：docs/video_raw/{web.webm, web.srt, desktop_raw.mkv, desk.srt}
输出：docs/video_raw/seg_*.mp4，最终 F:\\程序设计作业\\DocHub-演示视频.mp4
"""
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "docs", "video_raw")
OUT = os.path.join(os.path.dirname(ROOT), "DocHub-演示视频.mp4")
W, H = 1440, 900
FONT_B = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_R = r"C:\Windows\Fonts\msyh.ttc"
STYLE = ("FontName=Microsoft YaHei,FontSize=16,PrimaryColour=&H00FFFFFF,"
         "OutlineColour=&H101820,BackColour=&H99000000,BorderStyle=3,"
         "Outline=1,Shadow=0,MarginV=26,MarginL=40,MarginR=40,Alignment=2")


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)


def gradient_bg():
    img = Image.new("RGB", (W, H), (11, 22, 40))
    px = img.load()
    for y in range(H):
        t = y / (H - 1)
        for x in range(0, W, 2):
            # 左上深蓝 -> 右下青蓝的柔和渐变
            u = x / (W - 1)
            r = int(11 + 10 * (1 - t) + 4 * u)
            g = int(26 + 34 * t + 18 * u)
            b = int(52 + 58 * t + 26 * u)
            px[x, y] = (r, g, b)
            if x + 1 < W:
                px[x + 1, y] = (r, g, b)
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([W - 520, -260, W + 220, 420], fill=(30, 120, 170))
    gd.ellipse([-360, H - 380, 380, H + 260], fill=(24, 78, 130))
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    img = Image.blend(img, glow, 0.42)
    # 细网格纹理
    d = ImageDraw.Draw(img, "RGBA")
    for x in range(0, W, 48):
        d.line([(x, 0), (x, H)], fill=(255, 255, 255, 8))
    for y in range(0, H, 48):
        d.line([(0, y), (W, y)], fill=(255, 255, 255, 8))
    return img


def brand_mark(img, cx, cy, r=46):
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([cx - r, cy - r, cx + r, cy + r], radius=20, fill=(45, 140, 220, 255))
    d.rounded_rectangle([cx - r + 6, cy - r + 6, cx + r - 6, cy + r - 6], radius=16, outline=(255, 255, 255, 90), width=2)
    # 简化的文档折角图标
    d.rounded_rectangle([cx - 18, cy - 24, cx + 18, cy + 24], radius=6, fill=(255, 255, 255, 245))
    for i in range(3):
        y = cy - 8 + i * 12
        d.line([(cx - 9, y), (cx + 9 - (8 if i == 2 else 0), y)], fill=(45, 140, 220, 255), width=4)


def make_title(path):
    img = gradient_bg()
    brand_mark(img, W // 2, 210, 52)
    d = ImageDraw.Draw(img)
    t = "DocHub"
    f = font(96, True)
    tw = d.textlength(t, font=f)
    d.text(((W - tw) / 2, 292), t, font=f, fill=(255, 255, 255))
    sub = "类 GitHub 的多格式文档共享与版本管理系统"
    f2 = font(36)
    d.text(((W - d.textlength(sub, font=f2)) / 2, 428), sub, font=f2, fill=(210, 232, 250))
    line = "Web 平台  ·  桌面客户端  ·  多格式在线预览  ·  跨格式差异对比  ·  版本同步"
    f3 = font(22)
    d.text(((W - d.textlength(line, font=f3)) / 2, 496), line, font=f3, fill=(150, 190, 225))
    d.line([(W // 2 - 200, 560), (W // 2 + 200, 560)], fill=(80, 130, 180), width=1)
    foot = "《程序设计综合实践》课程设计演示"
    f4 = font(24)
    d.text(((W - d.textlength(foot, font=f4)) / 2, 588), foot, font=f4, fill=(170, 200, 228))
    img.save(path)


def make_end(path):
    img = gradient_bg()
    brand_mark(img, W // 2, 170, 46)
    d = ImageDraw.Draw(img)
    t = "谢谢观看"
    f = font(80, True)
    d.text(((W - d.textlength(t, font=f)) / 2, 246), t, font=f, fill=(255, 255, 255))
    sub = "DocHub —— 类 GitHub 的多格式文档共享与版本管理系统"
    f2 = font(28)
    d.text(((W - d.textlength(sub, font=f2)) / 2, 368), sub, font=f2, fill=(200, 226, 248))
    items = [
        "多格式文档：Word / Excel / PPT / PDF / Markdown / 文本 / CSV / 图片",
        "版本管理：内容寻址存储、提交 DAG、标签、回滚与三方合并",
        "协作共享：合并请求审核、评论通知、租约锁、只读分享链接、备份恢复",
        "双端同步：Web 平台 + 桌面客户端（克隆 / 暂存提交 / 推送 / 冲突处理）",
    ]
    f3 = font(24)
    y = 470
    for it in items:
        tw = d.textlength(it, font=f3)
        x0 = (W - tw) / 2
        d.ellipse([x0 - 26, y + 10, x0 - 14, y + 22], fill=(86, 171, 240))
        d.text((x0, y), it, font=f3, fill=(214, 232, 248))
        y += 56
    img.save(path)


def run(cmd):
    print(">>", " ".join(cmd[:6]), "...")
    r = subprocess.run(cmd, cwd=RAW)
    if r.returncode != 0:
        raise SystemExit("ffmpeg 失败：%d" % r.returncode)


def main():
    os.makedirs(RAW, exist_ok=True)
    title_png = os.path.join(RAW, "card_title.png")
    end_png = os.path.join(RAW, "card_end.png")
    make_title(title_png)
    make_end(end_png)

    segs = []
    # 片头 4.5s
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-loop", "1", "-t", "4.5", "-i", "card_title.png",
         "-vf", "scale=%d:%d,fps=25,format=yuv420p" % (W, H), "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "seg_0_title.mp4"])
    segs.append("seg_0_title.mp4")
    # Web 段
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", "web.webm",
         "-vf", "scale=%d:%d:flags=lanczos,fps=25,subtitles=web.srt:force_style='%s',format=yuv420p" % (W, H, STYLE),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "seg_1_web.mp4"])
    segs.append("seg_1_web.mp4")
    # 桌面段（1200x780 等比缩放后上下左右补边）
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", "desktop_raw.mkv",
         "-vf", "scale=%d:%d:force_original_aspect_ratio=decrease:flags=lanczos,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=0x0b1628,fps=25,subtitles=desk.srt:force_style='%s',format=yuv420p" % (W, H, W, H, STYLE),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "seg_2_desktop.mp4"])
    segs.append("seg_2_desktop.mp4")
    # 片尾 5s
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-loop", "1", "-t", "5", "-i", "card_end.png",
         "-vf", "scale=%d:%d,fps=25,format=yuv420p" % (W, H), "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "seg_3_end.mp4"])
    segs.append("seg_3_end.mp4")

    with open(os.path.join(RAW, "concat.txt"), "w", encoding="utf-8") as f:
        for s in segs:
            f.write("file '%s'\n" % s)
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt",
         "-c", "copy", "-movflags", "+faststart", OUT])
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", OUT],
                         capture_output=True, text=True).stdout.strip()
    print("合成完成：%s（%.1f 秒）" % (OUT, float(dur or 0)))


if __name__ == "__main__":
    main()
