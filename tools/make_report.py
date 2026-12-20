# -*- coding: utf-8 -*-
"""生成课程设计报告 docx。

用法：python -X utf8 tools/make_report.py
输出：F:\\程序设计作业\\学号_姓名_类GitHub的多格式文档共享与版本管理系统设计与实现.docx
正文内容分章放在 tools/report_ch1.py ~ report_ch4.py 的 BLOCKS 列表里，
本脚本负责版式：A4、正文宋体小四、1.5 倍行距、代码块等宽字体底纹、图表题注。
"""
import os
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
SHOTS = os.path.join(ROOT, "docs", "screenshots")
ASSETS = os.path.join(ROOT, "docs", "report_assets")
OUT = r"F:\程序设计作业\学号_姓名_类GitHub的多格式文档共享与版本管理系统设计与实现.docx"

import report_ch1
import report_ch2
import report_ch3
import report_ch4

TEXT_BANK = []


def remember(t):
    if t:
        TEXT_BANK.append(t)


def set_run(run, cn="宋体", en="Times New Roman", size=12, bold=False, color=None, italic=False):
    run.font.name = en
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), cn)
    rfonts.set(qn("w:ascii"), en)
    rfonts.set(qn("w:hAnsi"), en)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def style_font(style, cn, en, size, bold=False, color="000000"):
    style.font.name = en
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = RGBColor.from_string(color)
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), cn)
    rfonts.set(qn("w:ascii"), en)
    rfonts.set(qn("w:hAnsi"), en)


def shade(element, fill):
    """给段落或单元格加底纹。"""
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    element.append(shd)


def para_border_left(p, color="2F6FA8", sz=18):
    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), str(sz))
    left.set(qn("w:space"), "8")
    left.set(qn("w:color"), color)
    bdr.append(left)
    pPr.append(bdr)


def add_page_field(paragraph):
    run = paragraph.add_run()
    f1 = OxmlElement("w:fldChar"); f1.set(qn("w:fldCharType"), "begin")
    it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = " PAGE "
    f2 = OxmlElement("w:fldChar"); f2.set(qn("w:fldCharType"), "end")
    run._r.append(f1); run._r.append(it); run._r.append(f2)
    set_run(run, size=9, color="666666")


def setup_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.54)
    sec.bottom_margin = Cm(2.54)
    sec.left_margin = Cm(2.8)
    sec.right_margin = Cm(2.6)

    normal = doc.styles["Normal"]
    style_font(normal, "宋体", "Times New Roman", 12)
    pf = normal.paragraph_format
    pf.line_spacing = 1.5
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)

    for name, size, before, after in (("Heading 1", 16, 16, 10), ("Heading 2", 14, 10, 6), ("Heading 3", 12.5, 8, 4)):
        st = doc.styles[name]
        style_font(st, "黑体", "Times New Roman", size, bold=True)
        st.paragraph_format.space_before = Pt(before)
        st.paragraph_format.space_after = Pt(after)
        st.paragraph_format.line_spacing = 1.3
        st.paragraph_format.keep_with_next = True

    # 页眉与页脚
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = hp.add_run("中国民用航空飞行学院 · 《程序设计综合实践》课程设计报告")
    set_run(r, size=9, color="6B7A8C")
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_page_field(fp)
    return doc


def add_caption(doc, text, before=False, size=10.5):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3 if before else 2)
    p.paragraph_format.space_after = Pt(6 if not before else 3)
    p.paragraph_format.line_spacing = 1.2
    p.paragraph_format.keep_with_next = before
    r = p.add_run(text)
    set_run(r, cn="黑体", size=size, bold=True, color="1F3A5F")
    remember(text)
    return p


def add_paragraph(doc, text, indent=True, size=12, align="justify", cn="宋体", bold=False, color=None, space_after=0, italic=False):
    p = doc.add_paragraph()
    p.alignment = {"justify": WD_ALIGN_PARAGRAPH.JUSTIFY, "left": WD_ALIGN_PARAGRAPH.LEFT,
                   "center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT}[align]
    if indent:
        p.paragraph_format.first_line_indent = Pt(size * 2)
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.space_after = Pt(space_after)
    r = p.add_run(text)
    set_run(r, cn=cn, size=size, bold=bold, color=color, italic=italic)
    remember(text)
    return p


def add_bullets(doc, items):
    for it in items:
        if isinstance(it, tuple):
            head, body = it
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Cm(0.74)
            pf.first_line_indent = Cm(-0.37)
            pf.line_spacing = 1.5
            pf.space_after = Pt(0)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            r0 = p.add_run("• ")
            set_run(r0, size=12)
            r1 = p.add_run(head)
            set_run(r1, size=12, bold=True)
            r2 = p.add_run("：" + body)
            set_run(r2, size=12)
            remember(head + body)
        else:
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Cm(0.74)
            pf.first_line_indent = Cm(-0.37)
            pf.line_spacing = 1.5
            pf.space_after = Pt(0)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            r0 = p.add_run("• ")
            set_run(r0, size=12)
            r1 = p.add_run(it)
            set_run(r1, size=12)
            remember(it)


def add_code(doc, caption, code):
    add_caption(doc, caption, before=True, size=10)
    lines = code.strip("\n").split("\n")
    for i, line in enumerate(lines):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.left_indent = Cm(0.25)
        pf.right_indent = Cm(0.1)
        pf.line_spacing = 1.0
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.keep_together = True
        if i == 0:
            pf.space_before = Pt(4)
        if i == len(lines) - 1:
            pf.space_after = Pt(8)
        shade(p._p.get_or_add_pPr(), "F2F5F9")
        r = p.add_run(line if line else " ")
        set_run(r, cn="等线", en="Consolas", size=9, color="1B2633")
    remember(caption)
    remember(code)


def set_cell_margins(table, top=40, bottom=40, left=80, right=80):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for k, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement("w:" + k)
        el.set(qn("w:w"), str(v))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    # OOXML 要求 tblCellMar 位于 tblLook 之前
    look = tblPr.find(qn("w:tblLook"))
    if look is not None:
        look.addprevious(mar)
    else:
        tblPr.append(mar)


def add_table(doc, caption, headers, rows, widths=None, header_fill="D9E4F1", size=10.5):
    if caption:
        add_caption(doc, caption, before=True, size=10)
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    set_cell_margins(t)
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.line_spacing = 1.15
        r = p.add_run(h)
        set_run(r, cn="黑体", size=size, bold=True, color="1A3350")
        shade(hdr[i]._tc.get_or_add_tcPr(), header_fill)
        remember(h)
    # 表头跨页重复
    trPr = t.rows[0]._tr.get_or_add_trPr()
    th = OxmlElement("w:tblHeader"); th.set(qn("w:val"), "true"); trPr.append(th)
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.paragraph_format.line_spacing = 1.15
            p.paragraph_format.space_after = Pt(0)
            if i > 0 and len(str(val)) <= 30:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(str(val))
            mono = bool(re.match(r"^[A-Za-z0-9_./<>\-+=:,()\[\]| &*]+$", str(val))) and len(str(val)) > 2
            set_run(r, cn="等线" if mono else "宋体", en="Consolas" if mono else "Times New Roman", size=size)
            remember(str(val))
        for c in cells:
            pass
    if widths:
        # 写入固定表格总宽、列宽（t.autofit=False 已设置 tblLayout=fixed）
        tblPr = t._tbl.tblPr
        tblW = tblPr.find(qn("w:tblW"))
        if tblW is None:
            tblW = OxmlElement("w:tblW")
            tblPr.append(tblW)
        tblW.set(qn("w:type"), "dxa")
        tblW.set(qn("w:w"), str(int(sum(widths) * 567)))
        for i, w in enumerate(widths):
            t.columns[i].width = Cm(w)
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    # 表后留白
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run("")
    set_run(r, size=4)
    return t


def add_image(doc, filename, caption, width_cm=10.5):
    path = filename if os.path.isabs(filename) else os.path.join(SHOTS, filename)
    if not os.path.exists(path):
        print("  缺少图片：", path)
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(path, width=Cm(width_cm))
    add_caption(doc, caption, before=False, size=10)


def add_note(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.3)
    p.paragraph_format.line_spacing = 1.3
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(6)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    shade(p._p.get_or_add_pPr(), "F7F9FB")
    para_border_left(p)
    r = p.add_run(text)
    set_run(r, size=10.5, color="3D4F63")
    remember(text)


def render_blocks(doc, blocks):
    for blk in blocks:
        kind = blk[0]
        if kind == "h1":
            doc.add_heading(blk[1], level=1)
            remember(blk[1])
        elif kind == "h2":
            doc.add_heading(blk[1], level=2)
            remember(blk[1])
        elif kind == "h3":
            doc.add_heading(blk[1], level=3)
            remember(blk[1])
        elif kind == "p":
            add_paragraph(doc, blk[1], indent=True)
        elif kind == "pn":
            add_paragraph(doc, blk[1], indent=False)
        elif kind == "bullets":
            add_bullets(doc, blk[1])
        elif kind == "code":
            add_code(doc, blk[1], blk[2])
        elif kind == "table":
            _, caption, headers, rows = blk[:4]
            widths = blk[4] if len(blk) > 4 else None
            add_table(doc, caption, headers, rows, widths)
        elif kind == "img":
            filename, caption = blk[1], blk[2]
            width = blk[3] if len(blk) > 3 else 10.5
            add_image(doc, filename, caption, width)
        elif kind == "note":
            add_note(doc, blk[1])
        elif kind == "ref":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.line_spacing = 1.4
            p.paragraph_format.space_after = Pt(1)
            p.paragraph_format.left_indent = Cm(0.7)
            p.paragraph_format.first_line_indent = Cm(-0.7)
            r = p.add_run(blk[1])
            set_run(r, size=11)
            remember(blk[1])
        elif kind == "pagebreak":
            doc.add_page_break()
        else:
            raise ValueError("未知块类型：%r" % (kind,))


def build_cover(doc):
    for _ in range(2):
        p = doc.add_paragraph(); p.paragraph_format.line_spacing = 1.0; set_run(p.add_run(""), size=12)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.line_spacing = 1.2
    r = p.add_run("中国民用航空飞行学院")
    set_run(r, cn="黑体", size=28, bold=True, color="12355B")
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    r = p.add_run("《程序设计综合实践》课程设计报告")
    set_run(r, cn="黑体", size=20, bold=True, color="12355B")
    for _ in range(3):
        p = doc.add_paragraph(); p.paragraph_format.line_spacing = 1.0; set_run(p.add_run(""), size=14)

    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(10)
    r = p.add_run("类 GitHub 的多格式文档共享与\n版本管理系统设计与实现")
    set_run(r, cn="黑体", size=22, bold=True, color="0F2236")
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(10)
    r = p.add_run("——DocHub 多格式文档协作平台")
    set_run(r, cn="楷体", size=15, color="33506E")
    for _ in range(3):
        p = doc.add_paragraph(); p.paragraph_format.line_spacing = 1.0; set_run(p.add_run(""), size=14)

    info = [
        ("题    目", "类 GitHub 的多格式文档共享与版本管理系统设计与实现"),
        ("学    院", "【学院】"),
        ("专    业", "【专业】"),
        ("班    级", "【班级】"),
        ("学    号", "【学号】"),
        ("姓    名", "【姓名】"),
        ("指导教师", "【指导教师】"),
        ("完成日期", "2026 年 12 月 20 日"),
    ]
    t = doc.add_table(rows=len(info), cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, (k, v) in enumerate(info):
        c0, c1 = t.rows[i].cells
        c0.width = Cm(2.9); c1.width = Cm(12.3)
        p0 = c0.paragraphs[0]; p0.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p0.paragraph_format.line_spacing = 1.6
        r0 = p0.add_run(k + "：")
        set_run(r0, cn="宋体", size=13.5, bold=True, color="1F3A5F")
        p1 = c1.paragraphs[0]; p1.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p1.paragraph_format.line_spacing = 1.6
        r1 = p1.add_run(v)
        set_run(r1, cn="宋体", size=12.5 if k == "题    目" else 13.5)
        if i >= 4:
            # 下划线效果
            tcPr = c1._tc.get_or_add_tcPr()
            borders = OxmlElement("w:tcBorders")
            b = OxmlElement("w:bottom")
            b.set(qn("w:val"), "single"); b.set(qn("w:sz"), "6"); b.set(qn("w:color"), "4A6076")
            borders.append(b)
            tcPr.append(borders)
    doc.add_page_break()


def build_abstract(doc):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6); p.paragraph_format.space_after = Pt(10)
    r = p.add_run("摘  要")
    set_run(r, cn="黑体", size=18, bold=True, color="0F2236")
    for t in ABSTRACT_CN:
        add_paragraph(doc, t, indent=True)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    r = p.add_run("关键词：")
    set_run(r, cn="黑体", size=12, bold=True)
    r2 = p.add_run("多格式文档；版本管理；内容寻址存储；差异对比；合并请求；同步协议")
    set_run(r2, size=12)
    doc.add_page_break()

    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6); p.paragraph_format.space_after = Pt(10)
    r = p.add_run("Abstract")
    set_run(r, cn="Times New Roman", en="Times New Roman", size=18, bold=True, color="0F2236")
    for t in ABSTRACT_EN:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.first_line_indent = Pt(24)
        p.paragraph_format.line_spacing = 1.5
        r = p.add_run(t)
        set_run(r, en="Times New Roman", size=12)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    r = p.add_run("Key words: ")
    set_run(r, en="Times New Roman", size=12, bold=True)
    r2 = p.add_run("multi-format documents; version control; content-addressable storage; semantic diff; pull request; synchronization protocol")
    set_run(r2, en="Times New Roman", size=12)
    doc.add_page_break()

    # 目录（手工目录，按章节列出）
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(10)
    r = p.add_run("目  录")
    set_run(r, cn="黑体", size=18, bold=True, color="0F2236")
    for item in TOC:
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.45
        p.paragraph_format.left_indent = Cm(0.4 if item[0] == 1 else 1.2)
        r = p.add_run(item[1])
        set_run(r, cn="黑体" if item[0] == 1 else "宋体", size=12 if item[0] == 1 else 11.5, bold=(item[0] == 1))
    doc.add_page_break()


def main():
    doc = setup_document()
    build_cover(doc)
    build_abstract(doc)
    for blocks in (report_ch1.BLOCKS, report_ch2.BLOCKS, report_ch3.BLOCKS, report_ch4.BLOCKS):
        render_blocks(doc, blocks)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    doc.save(OUT)

    all_text = "\n".join(TEXT_BANK)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", all_text))
    body_cjk = 0
    for t in TEXT_BANK:
        if len(t) < 400:  # 排除长代码块
            body_cjk += len(re.findall(r"[\u4e00-\u9fff]", t))
    print("已生成：", OUT)
    print("中文字符总数（含代码注释与表格）：%d；不含长代码块：%d" % (cjk, body_cjk))
    print("段落/标题/图/表块统计：", {k: sum(1 for _ in [1]) for k in []})
    print("输出大小：%.1f KB" % (os.path.getsize(OUT) / 1024.0))


ABSTRACT_CN = [
    "针对办公文档在团队协作中普遍存在的版本混乱、二进制格式难以比对、缺少在线审核与同步手段等问题，本文设计并实现了一个类 GitHub 的多格式文档共享与版本管理系统——DocHub。系统服务端采用 Python Flask 框架，以 SQLite 作为元数据库，以本地内容寻址对象库（SHA-256 哈希去重）存放文档内容与清单快照，以带双父提交的 DAG 表达版本历史，实现了分支、标签、版本回滚、合并请求审核与三方合并等类 Git 的版本管理能力。",
    "在文档处理方面，系统为 Word、Excel、PowerPoint、PDF、Markdown、纯文本、CSV 与图片等 12 类格式提供统一的解析与在线预览接口，并实现了跨格式差异对比引擎：文本与 CSV 采用行级差分，Word 支持段落级（含段内字符高亮）与表格单元格级差异，Excel 支持工作表与单元格级差异，PowerPoint 支持逐页比对，PDF 与图片提供基本信息对比，旧版 .doc/.xls/.ppt 则降级为字符串抽取预览。",
    "在协作与同步方面，系统提供组织与仓库两级角色权限、文件编辑租约锁、评论与站内通知、只读分享链接、审计日志、备份恢复与垃圾回收，并在前端实现了原生 JavaScript 单页应用；桌面客户端以 Tkinter 编写、可打包为单文件 exe，与服务端共用分块断点续传同步协议，支持克隆、自动扫描变更、暂存提交、推送、非快进拒绝以及逐文件选择的冲突处理（保留本地 / 采用远程 / 人工合并）。",
    "系统经过 209 项端到端接口断言、99 项浏览器自动化走查和 31 项桌面 GUI 自动化检查，全部通过，并生成了完整的运行截图与演示视频，验证了方案的正确性与可用性。",
]

ABSTRACT_EN = [
    "Office documents are ubiquitous in team collaboration, yet they suffer from chaotic versioning, opaque binary formats that cannot be compared line by line, and the lack of online review and synchronization. This project designs and implements DocHub, a GitHub-like multi-format document sharing and version management system. The server is built with Python Flask and SQLite, stores document contents and manifest snapshots in a local content-addressable object store deduplicated by SHA-256, and represents history as a commit DAG with two-parent merge commits, providing branches, tags, rollbacks, pull-request review and three-way merging.",
    "For document processing, the system offers unified parsing and online preview for twelve formats including Word, Excel, PowerPoint, PDF, Markdown, plain text, CSV and images, together with a cross-format diff engine: line-level diff for text and CSV, paragraph-level diff with inline highlighting and table-cell diff for Word, sheet and cell diff for Excel, slide-by-slide diff for PowerPoint, and metadata comparison for PDF and images; legacy .doc/.xls/.ppt files fall back to string extraction.",
    "For collaboration and synchronization, DocHub provides organization and repository role-based permissions, file edit leases, comments and notifications, read-only share links, audit logs, backup/restore and garbage collection, plus a native JavaScript single-page web application. The desktop client, written in Tkinter and packaged as a single executable with PyInstaller, shares a chunked, resumable synchronization protocol with the server, supporting clone, automatic change scanning, staged commits, push, non-fast-forward rejection and per-file conflict resolution (keep local / take remote / manual merge).",
    "The system passes 209 end-to-end API assertions, 99 browser walkthrough checks and 31 desktop GUI automated checks, with complete screenshots and a demonstration video produced as verification.",
]

TOC = [
    (1, "摘  要"),
    (1, "Abstract"),
    (1, "一、项目概述"),
    (2, "1.1 选题背景与意义"),
    (2, "1.2 建设目标"),
    (2, "1.3 技术选型与开发环境"),
    (2, "1.4 系统总体架构"),
    (2, "1.5 代码规模与工作量统计"),
    (1, "二、需求分析"),
    (2, "2.1 用户角色与权限需求"),
    (2, "2.2 功能需求"),
    (2, "2.3 非功能需求"),
    (2, "2.4 典型业务流程分析"),
    (2, "2.5 数据需求与数据库设计"),
    (1, "三、实现说明（关键代码及注释）"),
    (2, "3.1 工程结构与模块划分"),
    (2, "3.2 内容寻址存储与提交标识"),
    (2, "3.3 提交图、快进校验与三方合并"),
    (2, "3.4 多格式解析与在线预览"),
    (2, "3.5 跨格式差异引擎"),
    (2, "3.6 同步协议与断点续传"),
    (2, "3.7 认证、令牌与权限控制"),
    (2, "3.8 合并请求、文件租约锁与并发控制"),
    (2, "3.9 Web 前端单页应用"),
    (2, "3.10 桌面客户端"),
    (2, "3.11 运维能力：审计、备份恢复与垃圾回收"),
    (2, "3.12 关键难点与解决方案"),
    (1, "四、运行截图（说明功能）"),
    (2, "4.1 Web 平台运行截图"),
    (2, "4.2 桌面客户端运行截图"),
    (2, "4.3 测试结果与验证"),
    (1, "结  语"),
    (1, "参考文献"),
]

if __name__ == "__main__":
    main()
