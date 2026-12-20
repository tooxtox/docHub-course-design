# -*- coding: utf-8 -*-
"""多格式文档统一解析接口：格式识别、内容抽取、元数据提取与预览结构生成。"""
import csv
import datetime as _dt
import io
import os
import re

FORMAT_BY_EXT = {
    ".docx": "docx", ".doc": "doc",
    ".xlsx": "xlsx", ".xls": "xls",
    ".pptx": "pptx", ".ppt": "ppt",
    ".txt": "txt", ".md": "markdown", ".markdown": "markdown",
    ".csv": "csv", ".tsv": "csv",
    ".pdf": "pdf",
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image",
    ".bmp": "image", ".webp": "image", ".svg": "image",
}

FORMAT_LABEL = {
    "docx": "Word 文档", "doc": "Word 97-2003 文档",
    "xlsx": "Excel 工作簿", "xls": "Excel 97-2003 工作簿",
    "pptx": "PowerPoint 演示文稿", "ppt": "PowerPoint 97-2003 演示文稿",
    "txt": "纯文本", "markdown": "Markdown", "csv": "CSV 表格",
    "pdf": "PDF 文档", "image": "图片", "binary": "二进制文件",
}

TEXT_FORMATS = ("txt", "markdown")
LEGACY_FORMATS = ("doc", "xls", "ppt")

MAX_TEXT_PREVIEW = 200 * 1024      # 文本预览最多 200KB
MAX_LINES = 4000                    # 文本预览最多 4000 行
MAX_XLSX_SHEETS = 8
MAX_XLSX_ROWS = 200
MAX_XLSX_COLS = 40
MAX_SLIDES = 60


def detect_format(path):
    """根据扩展名识别文档格式；未知返回 binary。"""
    ext = os.path.splitext(path or "")[1].lower()
    return FORMAT_BY_EXT.get(ext, "binary")


def format_label(fmt):
    return FORMAT_LABEL.get(fmt, "未知格式")


def diff_kind(fmt):
    """该格式采用哪种差异比对策略。"""
    if fmt in TEXT_FORMATS:
        return "text"
    if fmt == "csv":
        return "csv"
    if fmt == "docx":
        return "docx"
    if fmt == "xlsx":
        return "xlsx"
    if fmt == "pptx":
        return "pptx"
    return "binary"


def decode_text(data):
    """按常见编码依次尝试解码文本。"""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


def _cell_str(v):
    if v is None:
        return ""
    if isinstance(v, (_dt.datetime, _dt.date, _dt.time)):
        return v.isoformat(sep=" ") if isinstance(v, _dt.datetime) else v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _strings_from_legacy(data):
    """从旧版 OLE 二进制（doc/xls/ppt）中粗略抽取可见字符串，用于提示性预览。"""
    out = []
    try:
        # ASCII 可打印串
        for m in re.finditer(rb"[\x20-\x7e]{4,}", data):
            s = m.group().decode("ascii", errors="ignore").strip()
            if len(s) >= 4 and not s.startswith("Microsoft") and not s.startswith("Root Entry"):
                out.append(s)
        # UTF-16LE 连续字符（含中文）
        for m in re.finditer(rb"(?:[\x20-\x7e]\x00|[\x00-\xff][\x4e-\x9f]){4,}", data):
            try:
                s = m.group().decode("utf-16le", errors="ignore").strip()
            except Exception:
                continue
            if len(s) >= 3 and any(ch.isalnum() or "\u4e00" <= ch <= "\u9fff" for ch in s):
                out.append(s)
    except Exception:
        pass
    # 去重并限制条数
    seen, res = set(), []
    for s in out:
        key = s[:80]
        if key not in seen:
            seen.add(key)
            res.append(s[:300])
        if len(res) >= 120:
            break
    return res


def _plain_text_preview(text):
    lines = text.splitlines()
    total_lines = len(lines)
    total_chars = len(text)
    truncated = False
    if len(text) > MAX_TEXT_PREVIEW:
        text = text[:MAX_TEXT_PREVIEW]
        truncated = True
    lines = text.splitlines()[:MAX_LINES]
    return {
        "format": "text",
        "total_lines": total_lines,
        "total_chars": total_chars,
        "truncated": truncated,
        "lines": lines,
    }


def _parse_docx(data):
    """用 python-docx 抽取段落与表格（保持文档顺序）。"""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = docx.Document(io.BytesIO(data))
    blocks = []
    para_count, table_count, heading_count = 0, 0, 0
    char_count = 0

    def add_para(p):
        nonlocal para_count, heading_count, char_count
        text = p.text or ""
        style = ""
        try:
            style = p.style.name or ""
        except Exception:
            pass
        is_heading = style.lower().startswith("heading") or style.startswith("标题") or style == "Title"
        if is_heading and text.strip():
            heading_count += 1
        if text.strip() or is_heading:
            blocks.append({"type": "p", "text": text, "heading": bool(is_heading and text.strip()), "style": style})
        para_count += 1
        char_count += len(text)

    for child in doc.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            add_para(Paragraph(child, doc))
        elif tag == "tbl":
            t = Table(child, doc)
            rows = []
            for r in t.rows[:60]:
                rows.append([c.text.strip().replace("\n", " / ")[:300] for c in r.cells[:20]])
            blocks.append({"type": "table", "rows": rows})
            table_count += 1

    cp = doc.core_properties
    meta = {
        "paragraphs": para_count,
        "tables": table_count,
        "headings": heading_count,
        "chars": char_count,
        "title": (cp.title or "").strip(),
        "author": (cp.author or "").strip(),
        "modified": cp.modified.isoformat(sep=" ") if cp.modified else "",
    }
    return {"format": "docx", "blocks": blocks[:500], "blocks_truncated": len(blocks) > 500}, meta


def _parse_xlsx(data):
    """用 openpyxl 只读模式抽取工作表名称、行列数据。"""
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheets = []
    total_rows = 0
    sheet_names = wb.sheetnames
    for name in sheet_names[:MAX_XLSX_SHEETS]:
        ws = wb[name]
        rows = []
        max_cols = 0
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= MAX_XLSX_ROWS:
                break
            vals = [_cell_str(v) for v in row[:MAX_XLSX_COLS]]
            while vals and vals[-1] == "":
                vals.pop()
            max_cols = max(max_cols, len(vals))
            rows.append(vals)
        while rows and not any(c != "" for c in rows[-1]):
            rows.pop()
        total_rows += len(rows)
        sheets.append({
            "name": name,
            "rows": rows,
            "row_count": max(len(rows), ws.max_row or 0),
            "col_count": max(max_cols, min(ws.max_column or 0, MAX_XLSX_COLS)),
            "truncated": bool((ws.max_row or 0) > MAX_XLSX_ROWS or (ws.max_column or 0) > MAX_XLSX_COLS),
        })
    wb.close()
    meta = {
        "sheets": len(sheet_names),
        "sheet_names": sheet_names,
        "rows_previewed": total_rows,
        "truncated": len(sheet_names) > MAX_XLSX_SHEETS,
    }
    return {"format": "xlsx", "sheets": sheets}, meta


def _parse_pptx(data):
    """用 python-pptx 抽取每页幻灯片的标题与文字。"""
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    slides = []
    total_chars = 0
    for idx, slide in enumerate(prs.slides):
        if idx >= MAX_SLIDES:
            break
        title = ""
        lines = []
        tables = []
        for shape in slide.shapes:
            try:
                if shape.has_text_frame:
                    txt = "\n".join(p.text for p in shape.text_frame.paragraphs).strip()
                    if not txt:
                        continue
                    if not title and getattr(shape, "is_title", False):
                        title = txt.replace("\n", " ")[:200]
                        continue
                    for ln in txt.split("\n"):
                        if ln.strip():
                            lines.append(ln.strip()[:500])
                    total_chars += len(txt)
                elif getattr(shape, "has_table", False):
                    trows = []
                    for r in shape.table.rows:
                        trows.append([c.text.strip()[:120] for c in r.cells[:8]])
                    tables.append(trows)
            except Exception:
                continue
        if not title:
            # 没有标题占位符时，取第一行文本作为标题
            title = (lines[0] if lines else "")[:200]
            if lines and lines[0] == title:
                lines = lines[1:]
        slides.append({"index": idx + 1, "title": title, "lines": lines, "tables": tables})
    slide_total = len(prs.slides._sldIdLst)
    meta = {
        "slides": slide_total,
        "slides_previewed": len(slides),
        "chars": total_chars,
        "truncated": slide_total > MAX_SLIDES,
    }
    return {"format": "pptx", "slides": slides}, meta


def _parse_pdf(data):
    """用 PyMuPDF 读取页数与每页前 3000 字文本。"""
    import pymupdf

    doc = pymupdf.open(stream=data, filetype="pdf")
    page_count = doc.page_count
    pages = []
    total_chars = 0
    for i in range(min(page_count, 5)):
        txt = doc[i].get_text("text") or ""
        total_chars += len(txt)
        pages.append({"page": i + 1, "text": txt[:3000]})
    metadata = doc.metadata or {}
    doc.close()
    meta = {
        "pages": page_count,
        "title": (metadata.get("title") or "").strip(),
        "author": (metadata.get("author") or "").strip(),
        "chars": total_chars,
        "encrypted": False,
    }
    return {"format": "pdf", "pages": pages, "pages_truncated": page_count > 5}, meta


def _parse_image(data, path=""):
    """用 Pillow 读取图片尺寸；SVG 用正则解析宽高。"""
    ext = os.path.splitext(path or "")[1].lower()
    if ext == ".svg" or data[:200].lstrip().startswith(b"<svg") or b"<svg" in data[:500]:
        text = data[:4000].decode("utf-8", errors="ignore")
        m = re.search(r'viewBox="([\d\.\s-]+)"', text)
        w = h = None
        if m:
            parts = m.group(1).split()
            if len(parts) == 4:
                w, h = parts[2], parts[3]
        meta = {"width": w, "height": h, "vector": True}
        return {"format": "image", "svg": True}, meta
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    meta = {"width": img.width, "height": img.height, "mode": img.mode}
    img.close()
    return {"format": "image"}, meta


def parse_preview(fmt, data, path=""):
    """统一入口：返回 {'format','kind','meta','preview'}；解析失败时降级为二进制信息。"""
    out = {"format": fmt, "label": format_label(fmt), "kind": diff_kind(fmt), "meta": {}, "preview": None, "error": None}
    size = len(data)
    out["meta"]["size"] = size
    out["meta"]["lines"] = 0
    try:
        if fmt in TEXT_FORMATS:
            text = decode_text(data)
            out["preview"] = _plain_text_preview(text)
            out["meta"]["lines"] = len(text.splitlines())
            out["meta"]["chars"] = len(text)
        elif fmt == "csv":
            text = decode_text(data)
            raw_lines = text.splitlines()
            out["meta"]["lines"] = len(raw_lines)
            out["meta"]["chars"] = len(text)
            rows = []
            try:
                dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
            except Exception:
                dialect = csv.excel
            for i, row in enumerate(csv.reader(io.StringIO(text), dialect)):
                if i >= MAX_XLSX_ROWS:
                    break
                rows.append([c[:300] for c in row[:MAX_XLSX_COLS]])
            out["preview"] = {"format": "csv", "rows": rows, "total_lines": len(raw_lines),
                              "truncated": len(raw_lines) > MAX_XLSX_ROWS}
        elif fmt == "docx":
            prev, meta = _parse_docx(data)
            out["preview"] = prev
            out["meta"].update(meta)
            out["meta"]["pages"] = max(1, round(meta.get("chars", 0) / 600)) if meta.get("chars") else 1
        elif fmt == "xlsx":
            prev, meta = _parse_xlsx(data)
            out["preview"] = prev
            out["meta"].update(meta)
        elif fmt == "pptx":
            prev, meta = _parse_pptx(data)
            out["preview"] = prev
            out["meta"].update(meta)
        elif fmt == "pdf":
            prev, meta = _parse_pdf(data)
            out["preview"] = prev
            out["meta"].update(meta)
        elif fmt == "image":
            prev, meta = _parse_image(data, path)
            out["preview"] = prev
            out["meta"].update(meta)
        elif fmt in LEGACY_FORMATS:
            strings = _strings_from_legacy(data)
            out["preview"] = {"format": "legacy", "strings": strings}
            out["meta"]["legacy"] = True
            out["meta"]["extracted_strings"] = len(strings)
        else:
            out["preview"] = {"format": "binary"}
    except Exception as e:  # 解析失败不影响下载与版本管理
        out["error"] = "解析失败：%s" % str(e)[:160]
        out["preview"] = {"format": "binary"}
    return out


def extract_diff_model(fmt, data):
    """为差异比对抽取结构化模型；无法细粒度比对时返回 None。"""
    if fmt in TEXT_FORMATS:
        return {"text": decode_text(data)}
    if fmt == "csv":
        prev = parse_preview("csv", data)
        return {"rows": prev["preview"]["rows"]}
    if fmt == "docx":
        prev, meta = _parse_docx(data)
        blocks = prev["blocks"]
        paras = [b["text"] for b in blocks if b["type"] == "p"]
        tables = [b["rows"] for b in blocks if b["type"] == "table"]
        return {"paragraphs": paras, "tables": tables, "meta": meta}
    if fmt == "xlsx":
        prev, meta = _parse_xlsx(data)
        return {"sheets": prev["sheets"], "meta": meta}
    if fmt == "pptx":
        prev, meta = _parse_pptx(data)
        return {"slides": prev["slides"], "meta": meta}
    if fmt == "pdf":
        try:
            prev, meta = _parse_pdf(data)
            return {"pages": prev["pages"], "meta": meta}
        except Exception:
            return None
    return None
