# -*- coding: utf-8 -*-
"""测试与演示用样例文档生成器：docx / xlsx / pptx / pdf / png / svg / txt / md / csv 等各版本内容。"""
import io


def make_docx(v=1):
    import docx
    from docx.shared import Pt

    doc = docx.Document()
    doc.core_properties.title = "民航文档版本管理平台设计报告"
    doc.core_properties.author = "张伟"
    doc.add_heading("DocHub 文档版本管理系统设计报告", level=0)
    doc.add_paragraph("一、项目背景")
    doc.add_paragraph(
        "随着高校与民航企事业单位办公文档数量不断增长，Word、Excel、PowerPoint 等二进制文档的版本追溯、"
        "差异比对与多人协作日益困难。传统的网盘只能保存文件，无法回答“改了什么、谁改的、为什么改”三个问题。")
    doc.add_paragraph(
        "本课题设计并实现了一个类 GitHub 的多格式文档共享与版本管理系统 DocHub，"
        "由 B/S 架构的 Web 平台、C/S 架构的桌面客户端以及统一的后端服务与内容寻址存储层组成。" if v == 1 else
        "本课题设计并实现了一个类 GitHub 的多格式文档共享与版本管理系统 DocHub，"
        "由 B/S 架构的 Web 平台、C/S 架构的桌面客户端以及统一的后端服务与内容寻址存储层组成，"
        "支持文字的段落级比对、表格的单元格级比对以及演示文稿的逐页比对。")
    doc.add_paragraph("二、核心难点")
    for text in (["Word、Excel、PPT 无法直接做行级文本比对", "推送与拉取的数据一致性与并发冲突处理", "版本存储的空间占用与回溯能力"] if v == 1 else
                 ["Word、Excel、PPT 无法直接做行级文本比对，需要抽取结构化模型后再比对",
                  "推送与拉取的数据一致性与并发冲突处理，采用三路合并与租约锁",
                  "版本存储的空间占用与回溯能力，采用 SHA-256 内容寻址与清单去重"]):
        p = doc.add_paragraph(text, style="List Bullet")
        for run in p.runs:
            run.font.size = Pt(11)
    doc.add_paragraph("三、进度安排")
    t = doc.add_table(rows=5, cols=3)
    t.style = "Table Grid"
    header = ["阶段", "时间", "主要任务"]
    rows = [["需求分析", "第 1 周", "调研与用例分析"],
            ["系统设计", "第 2 周", "版本模型与数据库设计"],
            ["编码实现", "第 3-4 周", "后端、Web 与桌面客户端开发" if v == 1 else "后端、Web 与桌面客户端开发、冲突处理"],
            ["测试答辩", "第 5 周", "测试与总结"]]
    if v == 2:
        rows[2][1] = "第 3-5 周"
    for c, h in enumerate(header):
        t.cell(0, c).text = h
    for r, row in enumerate(rows, start=1):
        for c, val in enumerate(row):
            t.cell(r, c).text = val
    doc.add_paragraph("四、结论" if v == 1 else "四、结论与展望")
    doc.add_paragraph("系统完成了提交、推送、拉取、冲突处理的完整闭环，能够满足多格式文档的版本管理与协作需求。")
    if v == 2:
        doc.add_paragraph("后续可引入细粒度权限审计与全文检索，进一步提升系统的实用性。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_xlsx(v=1):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "实验成绩"
    headers = ["学号", "姓名", "平时成绩", "实验成绩", "期末成绩", "总评"]
    ws.append(headers)
    for c in range(1, 7):
        cell = ws.cell(row=1, column=c)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDEBF7")
    data = [["2023001", "张伟", 88, 92, 85],
            ["2023002", "李娜", 90, 86, 91],
            ["2023003", "王强", 78, 82, 76],
            ["2023004", "陈静", 92, 95, 90],
            ["2023005", "刘洋", 75, 71, 80]]
    if v == 2:
        data[1][3] = 91          # 李娜 实验成绩 86 → 91
        data[1][2] = 89
        data[2][4] = 81          # 王强 期末 76 → 81
        data.append(["2023006", "赵敏", 86, 88, 84])
    for row in data:
        ws.append(row)
    for r in range(2, ws.max_row + 1):
        ws.cell(row=r, column=6, value="=ROUND(C%d*0.2+D%d*0.4+E%d*0.4,1)" % (r, r, r))
    if v == 2:
        ws2 = wb.create_sheet("统计")
        ws2.append(["指标", "数值"])
        ws2.append(["平均实验成绩", "=ROUND(AVERAGE('实验成绩'!D2:D7),1)"])
        ws2.append(["最高总评", "=MAX('实验成绩'!F2:F7)"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_pptx(v=1):
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text = "类 GitHub 的多格式文档共享与版本管理系统"
    s1.placeholders[1].text = "开题汇报\n答辩人：张伟" + ("" if v == 1 else "\n指导教师：李老师")
    slides = [
        ("研究背景与意义", ["办公文档版本追溯困难", "二进制格式无法直接行级比对", "多人协作易产生冲突覆盖"]),
        ("系统总体架构", ["B/S 架构 Web 平台：仓库浏览、在线预览、差异对比", "C/S 架构桌面客户端：本地同步、暂存提交、冲突处理", "统一后端与内容寻址存储层"]),
        ("核心技术方案", ["SHA-256 内容哈希存储，相同内容自动去重" if v == 1 else "SHA-256 内容哈希存储，相同内容自动去重并统计节省空间",
                          "Word 段落级、Excel 单元格级、PPT 幻灯片级比对", "三路合并与租约锁并发控制"]),
        ("进度安排", ["第 1 周：需求分析与用例建模", "第 2 周：版本模型与数据库设计", "第 3-4 周：系统编码实现" if v == 1 else "第 3-5 周：系统编码与冲突处理实现", "第 5 周：测试与答辩准备"]),
    ]
    for title, bullets in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        tf = s.placeholders[1].text_frame
        tf.text = bullets[0]
        for b in bullets[1:]:
            tf.add_paragraph().text = b
    if v == 2:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = "预期成果"
        tf = s.placeholders[1].text_frame
        tf.text = "支持 9 类文档格式的在线预览"
        for b in ["完成 Web 端与桌面端完整闭环", "提供可复现的测试记录与部署文档"]:
            tf.add_paragraph().text = b
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def make_pdf(v=1):
    import pymupdf

    doc = pymupdf.open()
    pages = [
        ("DocHub 平台使用手册", "DocHub 是一个类 GitHub 的多格式文档共享与版本管理平台。本文档介绍仓库、提交、分支、合并请求与桌面客户端的使用方法。"),
        ("第一章 快速开始", "注册账号并登录后，可以在首页创建文档仓库。仓库支持公开、内部可见与仅限指定成员三种可见性。上传文件后系统自动生成第一个提交记录。" if v == 1 else
         "注册账号并登录后，可以在首页创建文档仓库。仓库支持公开、内部可见与仅限指定成员三种可见性。上传文件后系统自动生成第一个提交记录。也可以使用桌面客户端克隆仓库到本地目录进行同步。"),
        ("第二章 版本与对比", "每次文件变更都会形成一次提交。选择任意两个历史版本即可发起对比，文本文件按行比对，Word 按段落，Excel 按单元格，PPT 按幻灯片。"),
    ]
    for title, body in pages:
        page = doc.new_page()
        page.insert_text((60, 70), title, fontname="china-s", fontsize=18)
        # 自动换行写入正文
        rect = pymupdf.Rect(60, 100, 520, 760)
        page.insert_textbox(rect, body, fontname="china-s", fontsize=11, lineheight=1.6)
    if v == 2:
        page = doc.new_page()
        page.insert_text((60, 70), "第三章 桌面客户端", fontname="china-s", fontsize=18)
        page.insert_textbox(pymupdf.Rect(60, 100, 520, 760),
                            "桌面客户端支持克隆远程仓库、将本地已有文件夹初始化为受管目录、自动识别文件变化、勾选暂存并提交、推送与拉取、冲突处理以及大文件断点续传。新版本文档补充了冲突处理章节。",
                            fontname="china-s", fontsize=11, lineheight=1.6)
    data = doc.tobytes()
    doc.close()
    return data


def make_png(v=1):
    """用 Pillow 生成系统架构示意图（两个版本第二层模块不同）。"""
    from PIL import Image, ImageDraw

    W, H = 960, 560
    img = Image.new("RGB", (W, H), "#f4f7fb")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 64], fill="#1f3a5f")
    d.text((28, 22), "DocHub  System Architecture" + ("  v1.0" if v == 1 else "  v2.0"), fill="#ffffff")
    layers = [
        ("Web Platform (B/S)", ["Repo Browser", "Online Preview", "Diff Compare", "Pull Request", "Admin Console"], "#2f6fb0"),
        ("Desktop Client (C/S)", ["Clone / Init", "File Watcher", "Stage & Commit", "Push / Pull", "Conflict Resolve" if v == 1 else "Conflict Resolve + Resume Upload"], "#2a9d8f"),
        ("Backend Service", ["REST API", "Auth & RBAC", "Sync Protocol", "Diff Engine", "Lease Lock"], "#e9a23b"),
        ("Storage", ["SQLite Metadata", "Content-Addressed Objects", "SHA-256 Dedup", "Backup & Restore"], "#7a5195"),
    ]
    y = 92
    for title, items, color in layers:
        d.rounded_rectangle([36, y, W - 36, y + 96], radius=10, fill="#ffffff", outline=color, width=3)
        d.text((52, y + 14), title, fill=color)
        x = 52
        for it in items:
            w = max(118, 13 * len(it) + 26)
            d.rounded_rectangle([x, y + 44, x + w, y + 78], radius=6, fill=color)
            d.text((x + 10, y + 54), it, fill="#ffffff")
            x += w + 10
        y += 110
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_svg(v=1):
    color = "#2f6fb0" if v == 1 else "#2a9d8f"
    extra = "" if v == 1 else '<rect x="330" y="140" width="140" height="46" rx="8" fill="#e9a23b"/><text x="345" y="168" fill="#fff" font-size="13">Conflict Resolve</text>'
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="520" height="220" viewBox="0 0 520 220">'
            '<rect width="520" height="220" fill="#f4f7fb"/>'
            '<rect x="24" y="24" width="150" height="46" rx="8" fill="%s"/><text x="42" y="52" fill="#fff" font-size="14">Web Client</text>'
            '<rect x="24" y="140" width="150" height="46" rx="8" fill="%s"/><text x="42" y="168" fill="#fff" font-size="14">Desktop Client</text>'
            '<rect x="240" y="80" width="140" height="46" rx="8" fill="#7a5195"/><text x="258" y="108" fill="#fff" font-size="14">DocHub Server</text>'
            '%s'
            '<line x1="174" y1="47" x2="240" y2="95" stroke="#6b7a90" stroke-width="2"/>'
            '<line x1="174" y1="163" x2="240" y2="112" stroke="#6b7a90" stroke-width="2"/>'
            '</svg>' % (color, color, extra)).encode("utf-8")


README_V1 = """# DocHub 课程文档仓库

本仓库用于存放《程序设计综合实践》课程的设计文档、演示文稿与测试数据。

## 目录结构

- `教学文档/`：课程设计报告（Word）
- `数据统计/`：实验成绩表（Excel）
- `演示文稿/`：开题汇报（PowerPoint）
- `说明文档/`：Markdown、TXT、CSV、PDF
- `图片素材/`：架构图与流程图

## 使用说明

所有修改请通过提交（commit）完成，重要版本请打标签。
"""

README_V2 = README_V1 + """
## 协作规范

1. 成员在独立分支上修改文档后发起合并请求；
2. 由仓库管理员审核通过后合并入 `main` 分支；
3. 二进制文档按完整快照保存，相同内容自动去重。
"""

NOTES_V1 = """课程设计说明文档

一、本仓库包含的文档类型：Word、Excel、PowerPoint、PDF、Markdown、TXT、CSV、PNG、SVG。
二、每个文件的新增、修改、删除都会生成一条提交记录。
三、Word 文档支持段落级差异比对，Excel 支持单元格级比对，PPT 支持幻灯片级比对。
"""
NOTES_V2 = NOTES_V1 + """四、桌面客户端支持文件变化监控、暂存区提交、推送、拉取与冲突处理。
五、大文件上传支持断点续传与失败重试。
"""


def make_csv(v=1):
    lines = ["学号,姓名,班级,联系电话,备注",
             "2023001,张伟,计科2301,13800000001,班长",
             "2023002,李娜,计科2301,13800000002,",
             "2023003,王强,计科2302,13800000003,",
             "2023004,陈静,计科2302,13800000004,",
             "2023005,刘洋,计科2301,13800000005,"]
    if v == 2:
        lines[2] = "2023002,李娜,计科2301,13800000012,学习委员"
        lines.append("2023006,赵敏,计科2302,13800000006,新生")
    return ("\n".join(lines) + "\n").encode("utf-8")


def make_legacy(kind):
    """构造一个带可识别字符串的伪旧版 OLE 文件（.doc/.xls/.ppt），用于演示旧格式降级预览。"""
    title = {"doc": "旧版 Word 文档", "xls": "旧版 Excel 工作簿", "ppt": "旧版 PowerPoint 演示文稿"}[kind]
    ascii_part = ("%s - legacy binary sample created for DocHub demo. " % kind.upper() +
                  "This file cannot be parsed as OOXML; DocHub falls back to basic info and string hints.")
    raw = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # OLE 复合文档魔数
    raw += title.encode("utf-16le")
    raw += b"\x00\x00" + ascii_part.encode("ascii")
    raw += " 旧版格式仅保存完整快照，不提供细粒度差异比对。".encode("utf-16le")
    return raw


def all_files(v=1):
    """返回 {仓库内相对路径: bytes}；v=2 为修改后的版本。"""
    files = {
        "README.md": (README_V1 if v == 1 else README_V2).encode("utf-8"),
        "教学文档/民航文档版本管理平台设计报告.docx": make_docx(v),
        "教学文档/旧版报告样例.doc": make_legacy("doc"),
        "数据统计/实验成绩表.xlsx": make_xlsx(v),
        "数据统计/旧版成绩表样例.xls": make_legacy("xls"),
        "演示文稿/开题汇报.pptx": make_pptx(v),
        "演示文稿/旧版汇报样例.ppt": make_legacy("ppt"),
        "说明文档/项目说明.md": ("# 项目说明\n\nDocHub 是一个类 GitHub 的多格式文档共享与版本管理系统。\n\n## 特性\n\n- 内容哈希去重存储\n- 多格式在线预览" +
                               ("" if v == 1 else "\n- 跨格式差异对比") + "\n").encode("utf-8"),
        "说明文档/课程设计备注.txt": (NOTES_V1 if v == 1 else NOTES_V2).encode("utf-8"),
        "说明文档/小组成员通讯录.csv": make_csv(v),
        "说明文档/平台使用手册.pdf": make_pdf(v),
        "图片素材/系统架构图.png": make_png(v),
        "图片素材/数据流示意图.svg": make_svg(v),
    }
    return files
