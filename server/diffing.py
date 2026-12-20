# -*- coding: utf-8 -*-
"""跨格式差异比对：文本行级、CSV/Excel 单元格级、Word 段落级、PPT 幻灯片级、二进制基本信息。"""
import difflib
import json
import re

import parsers

MAX_TEXT_LINES = 1200      # 单侧最多参与比对的文本行数
MAX_CELL_CHANGES = 400     # 表格最多列出的变化单元格数
MAX_TABLE_CHANGES = 300    # Word 表格最多列出的变化单元格数
MAX_INLINE_CHARS = 2500    # 段内字符级高亮的最大段落长度


def _clip_lines(lines, limit=MAX_TEXT_LINES):
    if len(lines) > limit:
        return lines[:limit], True
    return lines, False


def build_rows(a_lines, b_lines):
    """把两个行序列对齐成并排行：[{t:'eq'|'add'|'del'|'mod', an, bn, a, b}]。"""
    a_lines, ta = _clip_lines(a_lines)
    b_lines, tb = _clip_lines(b_lines)
    sm = difflib.SequenceMatcher(None, a_lines, b_lines, autojunk=False)
    rows = []
    stats = {"added": 0, "removed": 0, "modified": 0, "unchanged": 0}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                rows.append({"t": "eq", "an": i1 + k + 1, "bn": j1 + k + 1, "a": a_lines[i1 + k], "b": b_lines[j1 + k]})
                stats["unchanged"] += 1
        elif tag == "delete":
            for k in range(i1, i2):
                rows.append({"t": "del", "an": k + 1, "bn": None, "a": a_lines[k], "b": None})
                stats["removed"] += 1
        elif tag == "insert":
            for k in range(j1, j2):
                rows.append({"t": "add", "an": None, "bn": k + 1, "a": None, "b": b_lines[k]})
                stats["added"] += 1
        else:  # replace：能一一对应的标为 mod，多出来的标 add/del
            n = max(i2 - i1, j2 - j1)
            for k in range(n):
                ai = i1 + k if i1 + k < i2 else None
                bj = j1 + k if j1 + k < j2 else None
                if ai is not None and bj is not None:
                    rows.append({"t": "mod", "an": ai + 1, "bn": bj + 1, "a": a_lines[ai], "b": b_lines[bj]})
                    stats["modified"] += 1
                elif ai is not None:
                    rows.append({"t": "del", "an": ai + 1, "bn": None, "a": a_lines[ai], "b": None})
                    stats["removed"] += 1
                else:
                    rows.append({"t": "add", "an": None, "bn": bj + 1, "a": None, "b": b_lines[bj]})
                    stats["added"] += 1
    return rows, stats, (ta or tb)


def inline_segments(a, b):
    """对一对被修改的段落做字符级高亮，返回 (a段片段, b段片段)。"""
    a, b = a or "", b or ""
    if len(a) + len(b) > MAX_INLINE_CHARS:
        return [{"t": "del", "s": a}], [{"t": "add", "s": b}]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)

    def push(segs, t, s):
        if not s:
            return
        if segs and segs[-1]["t"] == t:
            segs[-1]["s"] += s
        else:
            segs.append({"t": t, "s": s})

    a_seg, b_seg = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            push(a_seg, "eq", a[i1:i2])
            push(b_seg, "eq", b[j1:j2])
        elif tag == "delete":
            push(a_seg, "del", a[i1:i2])
        elif tag == "insert":
            push(b_seg, "add", b[j1:j2])
        else:
            push(a_seg, "del", a[i1:i2])
            push(b_seg, "add", b[j1:j2])
    return a_seg, b_seg


def _meta_pair(hash_a, data_a, hash_b, data_b, fa, fb):
    return {
        "a": {"hash": hash_a, "size": len(data_a), "format": fa, "label": parsers.format_label(fa)},
        "b": {"hash": hash_b, "size": len(data_b), "format": fb, "label": parsers.format_label(fb)},
        "identical": hash_a == hash_b,
        "size_delta": len(data_b) - len(data_a),
    }


# ---------------- 文本 ----------------

def diff_text(hash_a, data_a, hash_b, data_b):
    a_lines = parsers.decode_text(data_a).splitlines()
    b_lines = parsers.decode_text(data_b).splitlines()
    rows, stats, truncated = build_rows(a_lines, b_lines)
    return {"engine": "line", "rows": rows, "stats": stats, "truncated": truncated,
            "a_total_lines": len(a_lines), "b_total_lines": len(b_lines)}


# ---------------- CSV ----------------

def diff_csv(hash_a, data_a, hash_b, data_b):
    a_rows = parsers.parse_preview("csv", data_a)["preview"]["rows"]
    b_rows = parsers.parse_preview("csv", data_b)["preview"]["rows"]
    a_lines = [", ".join(r) for r in a_rows]
    b_lines = [", ".join(r) for r in b_rows]
    rows, stats, truncated = build_rows(a_lines, b_lines)
    # 对齐后逐行标出发生变化的列
    for row in rows:
        if row["t"] == "mod":
            ai, bi = row["an"] - 1, row["bn"] - 1
            ra = a_rows[ai] if 0 <= ai < len(a_rows) else []
            rb = b_rows[bi] if 0 <= bi < len(b_rows) else []
            changed = []
            for c in range(max(len(ra), len(rb))):
                va = ra[c] if c < len(ra) else ""
                vb = rb[c] if c < len(rb) else ""
                if va != vb:
                    changed.append(c)
            row["changed_cols"] = changed
            row["cells_a"] = ra
            row["cells_b"] = rb
    return {"engine": "row-cell", "rows": rows, "stats": stats, "truncated": truncated,
            "a_total_lines": len(a_rows), "b_total_lines": len(b_rows)}


# ---------------- Word ----------------

def _table_to_grid(rows):
    return [list(r) for r in rows]


def _diff_tables(tables_a, tables_b):
    """按表格序号逐单元格比对，返回变化单元格列表。"""
    changes = []
    for ti in range(max(len(tables_a), len(tables_b))):
        ta = tables_a[ti] if ti < len(tables_a) else []
        tb = tables_b[ti] if ti < len(tables_b) else []
        if ta == tb:
            continue
        for r in range(max(len(ta), len(tb))):
            ra = ta[r] if r < len(ta) else []
            rb = tb[r] if r < len(tb) else []
            for c in range(max(len(ra), len(rb))):
                va = ra[c] if c < len(ra) else ""
                vb = rb[c] if c < len(rb) else ""
                if va != vb:
                    changes.append({
                        "table": ti + 1,
                        "cell": "R%dC%d" % (r + 1, c + 1),
                        "old": va[:120],
                        "new": vb[:120],
                    })
                    if len(changes) >= MAX_TABLE_CHANGES:
                        return changes, True, ti + 1
    return changes, False, max(len(tables_a), len(tables_b))


def diff_docx(hash_a, data_a, hash_b, data_b):
    ma = parsers.extract_diff_model("docx", data_a)
    mb = parsers.extract_diff_model("docx", data_b)
    rows, stats, truncated = build_rows(ma["paragraphs"], mb["paragraphs"])
    for row in rows:
        if row["t"] == "mod":
            seg_a, seg_b = inline_segments(row["a"], row["b"])
            row["a_seg"], row["b_seg"] = seg_a, seg_b
    table_changes, t_trunc, n_tables = _diff_tables(ma["tables"], mb["tables"])
    stats["tables_changed"] = len({c["table"] for c in table_changes})
    stats["cells_changed"] = len(table_changes)
    return {"engine": "paragraph", "rows": rows, "stats": stats, "truncated": truncated,
            "table_changes": table_changes, "table_changes_truncated": t_trunc,
            "tables_total": n_tables,
            "a_total_paragraphs": len(ma["paragraphs"]), "b_total_paragraphs": len(mb["paragraphs"])}


# ---------------- Excel ----------------

def _col_letter(c):
    s = ""
    c += 1
    while c:
        c, rem = divmod(c - 1, 26)
        s = chr(65 + rem) + s
    return s


def diff_xlsx(hash_a, data_a, hash_b, data_b):
    ma = parsers.extract_diff_model("xlsx", data_a)
    mb = parsers.extract_diff_model("xlsx", data_b)
    sa = {s["name"]: s for s in ma["sheets"]}
    sb = {s["name"]: s for s in mb["sheets"]}
    order = [s["name"] for s in ma["sheets"]] + [s["name"] for s in mb["sheets"] if s["name"] not in sa]
    sheets, total_cells = [], 0
    sheet_added = sheet_removed = sheet_changed = 0
    trunc = False
    for name in order:
        ga = sa.get(name)
        gb = sb.get(name)
        if ga is None:
            sheet_added += 1
            sheets.append({"name": name, "status": "added", "cells": [], "rows_a": None, "rows_b": gb["rows"]})
            continue
        if gb is None:
            sheet_removed += 1
            sheets.append({"name": name, "status": "removed", "cells": [], "rows_a": ga["rows"], "rows_b": None})
            continue
        if ga["rows"] == gb["rows"]:
            continue
        cells = []
        ra, rb = ga["rows"], gb["rows"]
        for r in range(max(len(ra), len(rb))):
            rowa = ra[r] if r < len(ra) else []
            rowb = rb[r] if r < len(rb) else []
            for c in range(max(len(rowa), len(rowb))):
                va = rowa[c] if c < len(rowa) else ""
                vb = rowb[c] if c < len(rowb) else ""
                if va != vb:
                    cells.append({"cell": "%s%d" % (_col_letter(c), r + 1), "row": r + 1, "col": c + 1,
                                  "old": va[:160], "new": vb[:160]})
                    if len(cells) + total_cells >= MAX_CELL_CHANGES:
                        trunc = True
                        break
            if trunc:
                break
        total_cells += len(cells)
        sheet_changed += 1
        sheets.append({"name": name, "status": "changed", "cells": cells,
                       "rows_a": ra if len(ra) <= 40 else None, "rows_b": rb if len(rb) <= 40 else None,
                       "cell_count": len(cells)})
        if trunc:
            break
    stats = {"sheets_added": sheet_added, "sheets_removed": sheet_removed, "sheets_changed": sheet_changed,
             "cells_changed": total_cells, "sheets_unchanged": len(set(sa) & set(sb)) - sheet_changed}
    return {"engine": "sheet-cell", "sheets": sheets, "stats": stats, "truncated": trunc,
            "a_sheet_names": list(sa.keys()), "b_sheet_names": list(sb.keys())}


# ---------------- PPT ----------------

def _slide_lines(sl):
    return [sl.get("title", "")] + list(sl.get("lines", [])) if sl.get("title") else list(sl.get("lines", []))


def diff_pptx(hash_a, data_a, hash_b, data_b):
    ma = parsers.extract_diff_model("pptx", data_a)
    mb = parsers.extract_diff_model("pptx", data_b)
    sa, sb = ma["slides"], mb["slides"]
    slides = []
    stats = {"slides_added": 0, "slides_removed": 0, "slides_changed": 0, "slides_unchanged": 0, "lines_changed": 0}
    for i in range(max(len(sa), len(sb))):
        x = sa[i] if i < len(sa) else None
        y = sb[i] if i < len(sb) else None
        if x is None:
            stats["slides_added"] += 1
            slides.append({"index": i + 1, "status": "added", "a": None, "b": y, "rows": [], "tables_changed": False})
            continue
        if y is None:
            stats["slides_removed"] += 1
            slides.append({"index": i + 1, "status": "removed", "a": x, "b": None, "rows": [], "tables_changed": False})
            continue
        same_text = _slide_lines(x) == _slide_lines(y)
        same_tables = json.dumps(x.get("tables", []), sort_keys=True) == json.dumps(y.get("tables", []), sort_keys=True)
        if same_text and same_tables:
            stats["slides_unchanged"] += 1
            continue
        rows, st, _ = build_rows(_slide_lines(x), _slide_lines(y))
        for row in rows:
            if row["t"] == "mod":
                row["a_seg"], row["b_seg"] = inline_segments(row["a"], row["b"])
        stats["slides_changed"] += 1
        stats["lines_changed"] += st["added"] + st["removed"] + st["modified"]
        slides.append({"index": i + 1, "status": "changed", "a": x, "b": y, "rows": rows,
                       "tables_changed": not same_tables})
    return {"engine": "slide", "slides": slides, "stats": stats, "truncated": False,
            "a_total_slides": len(sa), "b_total_slides": len(sb)}


# ---------------- 统一入口 ----------------

def diff_blobs(path, hash_a, data_a, hash_b, data_b):
    """对比同一路径下两份内容，返回可直接交给前端的结构化差异。"""
    fmt_a = parsers.detect_format(path)
    fmt_b = fmt_a
    kind = parsers.diff_kind(fmt_a)
    out = {
        "path": path,
        "format": fmt_a,
        "label": parsers.format_label(fmt_a),
        "diff_kind": kind,
        "meta": _meta_pair(hash_a, data_a, hash_b, data_b, fmt_a, fmt_b),
    }
    if hash_a == hash_b:
        out.update({"engine": kind, "unchanged": True})
        return out
    out["unchanged"] = False
    try:
        if kind == "text":
            out.update(diff_text(hash_a, data_a, hash_b, data_b))
        elif kind == "csv":
            out.update(diff_csv(hash_a, data_a, hash_b, data_b))
        elif kind == "docx":
            out.update(diff_docx(hash_a, data_a, hash_b, data_b))
        elif kind == "xlsx":
            out.update(diff_xlsx(hash_a, data_a, hash_b, data_b))
        elif kind == "pptx":
            out.update(diff_pptx(hash_a, data_a, hash_b, data_b))
        else:
            out.update({"engine": "binary", "rows": []})
    except Exception as e:  # 细粒度比对失败时退回基本信息对比
        out.update({"engine": "binary", "rows": [], "fallback": True, "error": str(e)[:160]})
    return out
