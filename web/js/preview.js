/* ============================================================
 * DocHub 前端：多格式文件预览 + 跨格式差异对比渲染
 * ============================================================ */
'use strict';

function repoBlobUrl(repoId, hash, path, extra) {
  return `/api/repos/${repoId}/blob/${hash}?token=${encodeURIComponent(App.token)}&path=${encodeURIComponent(path || '')}${extra || ''}`;
}
function shareBlobUrl(token, path, extra) {
  return `/api/share/${encodeURIComponent(token)}/blob?path=${encodeURIComponent(path || '')}${extra || ''}`;
}
function blobBase(ctx, info, extra) {
  if (ctx && ctx.shareToken) return shareBlobUrl(ctx.shareToken, info.path, extra);
  return repoBlobUrl(ctx.repoId, info.hash, info.path, extra);
}

/* ---------------- 表格渲染 ---------------- */
function colLetter(i) {
  let s = '', c = i + 1;
  while (c > 0) { const r = (c - 1) % 26; s = String.fromCharCode(65 + r) + s; c = Math.floor((c - 1) / 26); }
  return s;
}
function sheetTable(rows, opts) {
  opts = opts || {};
  rows = rows || [];
  if (!rows.length) return '<div class="muted small" style="padding:10px">（空工作表）</div>';
  const cols = Math.min(40, Math.max.apply(null, rows.map(r => (r || []).length).concat([1])));
  let h = '<div style="overflow:auto"><table class="sheet-table"><thead><tr><th></th>';
  for (let c = 0; c < cols; c++) h += `<th>${colLetter(c)}</th>`;
  h += '</tr></thead><tbody>';
  rows.forEach((row, r) => {
    h += `<tr><td class="rownum">${r + 1}</td>`;
    for (let c = 0; c < cols; c++) {
      const v = row && row[c] !== undefined ? row[c] : '';
      const cls = opts.highlight && opts.highlight.has(`${r},${c}`) ? ' class="cell-changed"' : '';
      h += `<td${cls}>${esc(v)}</td>`;
    }
    h += '</tr>';
  });
  h += '</tbody></table></div>';
  return h;
}

/* ---------------- 文件预览 ---------------- */
function codeView(lines) {
  if (!lines || !lines.length) return '<div class="empty">（空文件）</div>';
  return '<pre class="code-view"><code>' + lines.map((l, i) =>
    `<span class="code-line"><span class="ln">${i + 1}</span><span class="lc">${esc(l) || ' '}</span></span>`).join('') + '</code></pre>';
}
function docxPreview(prev) {
  const blocks = (prev && prev.blocks) || [];
  if (!blocks.length) return '<div class="empty">（文档为空）</div>';
  let h = '<div class="doc-page"><div class="doc-paper">';
  blocks.forEach((b, i) => {
    if (b.type === 'table') {
      h += '<table>' + (b.rows || []).map(r => '<tr>' + r.map(c => `<td>${esc(c)}</td>`).join('') + '</tr>').join('') + '</table>';
    } else if (b.heading && i === 0 && b.style === 'Title') {
      h += `<div class="doc-title">${esc(b.text)}</div>`;
    } else if (b.heading) {
      h += `<p class="heading">${esc(b.text)}</p>`;
    } else {
      h += `<p>${esc(b.text) || '&nbsp;'}</p>`;
    }
  });
  h += '</div></div>';
  if (prev.blocks_truncated) h += '<div class="preview-note">文档较长，仅预览前 500 个段落 / 表格块。</div>';
  return h;
}
function xlsxPreview(prev) {
  const sheets = (prev && prev.sheets) || [];
  if (!sheets.length) return '<div class="empty">（空工作簿）</div>';
  let h = '<div class="sheet-wrap">';
  sheets.forEach(s => {
    h += `<div class="sheet-block"><div class="sheet-name">${icon('repo')} ${esc(s.name)} <span class="muted small">${s.row_count || s.rows.length} 行 × ${s.col_count || 0} 列${s.truncated ? '（仅预览前 200 行 / 40 列）' : ''}</span></div>${sheetTable(s.rows)}</div>`;
  });
  h += '</div>';
  return h;
}
function pptxPreview(prev) {
  const slides = (prev && prev.slides) || [];
  if (!slides.length) return '<div class="empty">（空演示文稿）</div>';
  return '<div class="ppt-wrap">' + slides.map(s => {
    const long = (s.lines || []).join('').length > 180;
    return `<div class="slide ${long ? 'small' : ''}">
      <h3>${esc(s.title || '（无标题）')}</h3>
      ${s.lines && s.lines.length ? `<ul>${s.lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : ''}
      ${(s.tables || []).map(t => `<table class="slide-table">${t.map(r => '<tr>' + r.map(c => `<td>${esc(c)}</td>`).join('') + '</tr>').join('')}</table>`).join('')}
      <span class="s-no">${s.index}</span></div>`;
  }).join('') + '</div>';
}
function metaChips(meta) {
  meta = meta || {};
  const c = [];
  if (meta.width) c.push(`<span class="chip">尺寸 <b>${meta.width} × ${meta.height}</b></span>`);
  if (meta.pages) c.push(`<span class="chip">页数 <b>${meta.pages}</b></span>`);
  if (meta.sheets) c.push(`<span class="chip">工作表 <b>${meta.sheets}</b></span>`);
  if (meta.slides) c.push(`<span class="chip">幻灯片 <b>${meta.slides}</b></span>`);
  if (meta.paragraphs !== undefined && meta.tables !== undefined) c.push(`<span class="chip">段落 <b>${meta.paragraphs}</b> · 表格 <b>${meta.tables}</b></span>`);
  if (meta.lines) c.push(`<span class="chip">行数 <b>${meta.lines}</b></span>`);
  if (meta.chars) c.push(`<span class="chip">字符 <b>${meta.chars}</b></span>`);
  if (meta.legacy) c.push(`<span class="chip">旧版二进制格式</span>`);
  return c.join('');
}

/**
 * 渲染文件预览主体。
 * info: {format, kind, preview, meta, parse_error, hash, path, size, label}
 * ctx: {repoId, token} 或 {shareToken}
 */
function renderFilePreview(info, ctx) {
  const fmt = info.format || 'binary';
  const prev = info.preview || {};
  let body = '';
  if (info.parse_error) {
    body += `<div class="alert alert-warn" style="margin:14px">${esc(info.parse_error)}</div>`;
  }
  if (fmt === 'markdown') {
    body = `<div class="card-body md">${renderMarkdown((prev.lines || []).join('\n'))}</div>`;
    if (prev.truncated) body += '<div class="preview-note">文件较长，仅渲染前一部分内容。</div>';
  } else if (fmt === 'txt') {
    body = codeView(prev.lines || []);
    if (prev.truncated) body += '<div class="preview-note">文件较大，仅预览前 4000 行。</div>';
  } else if (fmt === 'csv') {
    body = `<div class="sheet-wrap">${sheetTable(prev.rows || [])}</div>`;
    if (prev.truncated) body += '<div class="preview-note">仅预览前 200 行。</div>';
  } else if (fmt === 'docx') {
    body = docxPreview(prev);
  } else if (fmt === 'xlsx') {
    body = xlsxPreview(prev);
  } else if (fmt === 'pptx') {
    body = pptxPreview(prev);
  } else if (fmt === 'pdf') {
    const src = blobBase(ctx, info);
    body = `<iframe class="pdf-frame" src="${src}" title="PDF 预览"></iframe>`;
    if (prev.pages && prev.pages.length) {
      body += `<details style="padding:10px 16px"><summary class="muted" style="cursor:pointer;font-size:12.5px">查看抽取的文本（前 ${prev.pages.length} 页）</summary><div class="md" style="padding:10px 0">${prev.pages.map(p => `<h4>第 ${p.page} 页</h4><pre style="white-space:pre-wrap;font-family:var(--sans);font-size:13px;margin:0">${esc(p.text)}</pre>`).join('')}</div></details>`;
    }
  } else if (fmt === 'image') {
    const src = blobBase(ctx, info);
    body = `<div class="img-stage"><img src="${src}" alt="${esc(info.path || '')}"></div>`;
  } else if (['doc', 'xls', 'ppt'].includes(fmt)) {
    const strings = prev.strings || [];
    body = `<div class="legacy-box">
      <div class="alert alert-info">这是旧版二进制格式（${esc(info.label || fmt)}），无法直接解析结构。系统按完整快照保存版本，可查看基本信息与从文件中粗略抽取的可见字符串。</div>
      ${strings.length ? `<div class="legacy-strings">${strings.map(s => esc(s)).join('\n')}</div>` : '<div class="muted">未抽取到可读字符串。</div>'}
    </div>`;
  } else {
    body = `<div class="binary-box">${fmtIcon(fmt)}<div style="margin-top:8px">该格式不支持在线预览，仅提供基本信息对比与下载。</div></div>`;
  }
  return body;
}

/* ---------------- 差异渲染 ---------------- */
function segHtml(segs, side) {
  if (!segs) return '';
  return segs.map(sg => {
    if (sg.t === 'eq') return esc(sg.s);
    return side === 'a' ? `<del class="d">${esc(sg.s)}</del>` : `<ins class="a">${esc(sg.s)}</ins>`;
  }).join('');
}

function diffTable(rows, opts) {
  opts = opts || {};
  if (!rows || !rows.length) return '<div class="diff-empty">两侧内容完全一致</div>';
  let h = '<table class="diff-table"><colgroup><col style="width:42px"><col><col style="width:42px"><col></colgroup><tbody>';
  rows.forEach(r => {
    const cls = r.t === 'eq' ? '' : r.t;
    let aHtml, bHtml;
    if (r.t === 'mod') {
      if (r.a_seg || r.b_seg) { aHtml = segHtml(r.a_seg, 'a') || '&nbsp;'; bHtml = segHtml(r.b_seg, 'b') || '&nbsp;'; }
      else { aHtml = r.aHtml !== undefined ? r.aHtml : (esc(r.a) || '&nbsp;'); bHtml = r.bHtml !== undefined ? r.bHtml : (esc(r.b) || '&nbsp;'); }
    } else {
      aHtml = r.aHtml !== undefined ? r.aHtml : (esc(r.a) || '&nbsp;');
      bHtml = r.bHtml !== undefined ? r.bHtml : (esc(r.b) || '&nbsp;');
    }
    h += `<tr class="${cls}"><td class="ln a">${r.an != null ? r.an : ''}</td><td class="c ${r.a == null && r.t === 'add' ? 'empty' : ''}">${r.t === 'add' ? '' : aHtml}</td><td class="ln b">${r.bn != null ? r.bn : ''}</td><td class="c ${r.b == null && r.t === 'del' ? 'empty' : ''}">${r.t === 'del' ? '' : bHtml}</td></tr>`;
  });
  h += '</tbody></table>';
  if (opts.truncated) h += '<div class="preview-note">内容较长，仅对前 1200 行进行比对。</div>';
  return h;
}

function statChips(d) {
  const s = d.stats || {};
  const out = [];
  const add = v => { if (v) out.push(`<span class="plus">+${v}</span>`); };
  const del = v => { if (v) out.push(`<span class="minus">−${v}</span>`); };
  if (s.added) add(s.added); if (s.removed) del(s.removed); if (s.modified) out.push(`<span style="color:#b45309;font-weight:700">~${s.modified}</span>`);
  if (s.cells_changed) out.push(`<span style="color:#6d28d9;font-weight:700">${s.cells_changed} 个单元格</span>`);
  if (s.slides_added) out.push(`<span class="plus">+${s.slides_added} 页</span>`);
  if (s.slides_removed) out.push(`<span class="minus">−${s.slides_removed} 页</span>`);
  if (s.slides_changed) out.push(`<span style="color:#b45309;font-weight:700">~${s.slides_changed} 页</span>`);
  if (s.sheets_added) out.push(`<span class="plus">+${s.sheets_added} 表</span>`);
  if (s.sheets_removed) out.push(`<span class="minus">−${s.sheets_removed} 表</span>`);
  if (s.sheets_changed && !s.cells_changed) out.push(`<span style="color:#b45309;font-weight:700">~${s.sheets_changed} 表</span>`);
  return out.join(' ') || '<span class="muted">无行级变化</span>';
}

function csvRowHtml(cells, changed) {
  const set = new Set(changed || []);
  const parts = (cells || []).map((v, i) => set.has(i) ? `<span class="cell-changed">${esc(v) || ' '}</span>` : esc(v));
  return '<span style="color:#94a3b8">│</span> ' + parts.join(' <span style="color:#cbd5e1">│</span> ') + ' <span style="color:#94a3b8">│</span>';
}

function metaCompareBox(m) {
  m = m || {};
  const a = m.a || {}, b = m.b || {};
  const box = (x, label) => `<div class="meta-box"><h4>${label}</h4>
    <div class="kv"><span>大小</span><span>${esc(fmtSize(x.size))}（${x.size} 字节）</span></div>
    <div class="kv"><span>格式</span><span>${esc(x.label || x.format || '—')}</span></div>
    <div class="kv"><span>SHA-256</span><span>${esc((x.hash || '').slice(0, 16))}…</span></div></div>`;
  return `<div class="diff-meta">${box(a, '旧版本 A')}${box(b, '新版本 B')}</div>`;
}

function binarySideBySide(file, ctx, d) {
  const fmt = file.format;
  const m = d.meta || {};
  let h = '';
  if (fmt === 'image' || fmt === 'pdf') {
    const pane = (hash, label, side) => {
      const url = blobBase(ctx, { hash, path: file.path });
      const inner = fmt === 'image' ? `<img src="${url}" alt="${esc(file.path)}">` : `<iframe src="${url}" title="${label}"></iframe>`;
      return `<div class="side-pane"><div class="ph"><span>${label}</span><span>${esc((hash || '').slice(0, 8))}</span></div><div class="pb" style="${fmt === 'image' ? 'background:#eef1f6' : 'padding:0'}">${inner}</div></div>`;
    };
    h += `<div class="side-view">${pane(file.old_hash, 'A · 旧版本', 'a')}${pane(file.new_hash, 'B · 新版本', 'b')}</div>`;
  } else {
    h += `<div class="side-view">
      <div class="side-pane"><div class="ph"><span>A · 旧版本</span></div><div class="pb"><div class="empty" style="padding:16px">${esc(m.a ? m.a.label : '')}<br>${m.a ? esc(fmtSize(m.a.size)) : ''}<br><a href="${blobBase(ctx, { hash: file.old_hash, path: file.path }, '&download=1')}">下载旧版本</a></div></div></div>
      <div class="side-pane"><div class="ph"><span>B · 新版本</span></div><div class="pb"><div class="empty" style="padding:16px">${esc(m.b ? m.b.label : '')}<br>${m.b ? esc(fmtSize(m.b.size)) : ''}<br><a href="${blobBase(ctx, { hash: file.new_hash, path: file.path }, '&download=1')}">下载新版本</a></div></div></div>
    </div>`;
  }
  return h;
}

/** 渲染修改文件（M）的差异主体 */
function renderDiffBody(file, ctx) {
  const d = file.diff || {};
  const engine = d.engine || 'binary';
  let h = '<div class="diff-body">';
  if (d.unchanged) return '<div class="diff-empty">两侧内容完全相同</div>';
  if (d.oversize) {
    return metaCompareBox(d.meta) + '<div class="preview-note">文件超过 25MB，仅展示基本信息对比。</div>';
  }
  if (engine === 'line') {
    h += diffTable(d.rows || [], { truncated: d.truncated });
  } else if (engine === 'row-cell') {
    const rows = (d.rows || []).map(r => {
      if (r.t === 'mod' && r.cells_a) {
        return Object.assign({}, r, { aHtml: csvRowHtml(r.cells_a, r.changed_cols), bHtml: csvRowHtml(r.cells_b, r.changed_cols) });
      }
      return r;
    });
    h += diffTable(rows, { truncated: d.truncated });
  } else if (engine === 'paragraph') {
    h += diffTable(d.rows || [], { truncated: d.truncated });
    h += '</div>';
    if (d.table_changes && d.table_changes.length) {
      h += `<div class="word-changes"><div class="wc-title">表格单元格变化（${d.table_changes.length} 处${d.table_changes_truncated ? '，已截断' : ''}）</div>
        <table class="wc-table"><thead><tr><th>表格</th><th>单元格</th><th>旧内容</th><th>新内容</th></tr></thead><tbody>
        ${d.table_changes.map(tc => `<tr><td>表 ${tc.table}</td><td>${esc(tc.cell)}</td><td class="wc-old">${esc(tc.old) || '（空）'}</td><td class="wc-new">${esc(tc.new) || '（空）'}</td></tr>`).join('')}
        </tbody></table></div>`;
    }
    return h;
  } else if (engine === 'sheet-cell') {
    h += '<div style="padding:14px">';
    if (!(d.sheets || []).length) h += '<div class="diff-empty">工作表数据无变化</div>';
    (d.sheets || []).forEach(s => {
      h += `<div class="sheet-block"><div class="sheet-name">${icon('repo')} ${esc(s.name)} ${s.status === 'added' ? '<span class="badge badge-green">新增工作表</span>' : s.status === 'removed' ? '<span class="badge badge-red">删除工作表</span>' : `<span class="badge badge-amber">修改 · ${(s.cells || []).length} 个单元格</span>`}</div>`;
      if (s.status === 'added') {
        h += sheetTable(s.rows_b || []);
      } else if (s.status === 'removed') {
        h += sheetTable(s.rows_a || []);
      } else {
        if ((s.cells || []).length) {
          h += `<table class="wc-table"><thead><tr><th>单元格</th><th>旧值</th><th>新值</th></tr></thead><tbody>${s.cells.map(c => `<tr><td><b>${esc(c.cell)}</b></td><td class="wc-old">${esc(c.old) || '（空）'}</td><td class="wc-new">${esc(c.new) || '（空）'}</td></tr>`).join('')}</tbody></table>`;
        } else {
          h += '<div class="muted small" style="margin:6px 0">（变化超出预览范围或被截断）</div>';
        }
        if (s.rows_a && s.rows_b) {
          const hlA = new Set(), hlB = new Set();
          (s.cells || []).forEach(c => { hlA.add(`${c.row - 1},${c.col - 1}`); hlB.add(`${c.row - 1},${c.col - 1}`); });
          h += `<details style="margin-top:10px"><summary class="muted small" style="cursor:pointer">并列查看两侧工作表数据（变化单元格高亮）</summary>
            <div class="side-view" style="padding:10px 0"><div class="side-pane"><div class="ph"><span>A · 旧版本</span></div><div class="pb">${sheetTable(s.rows_a, { highlight: hlA })}</div></div>
            <div class="side-pane"><div class="ph"><span>B · 新版本</span></div><div class="pb">${sheetTable(s.rows_b, { highlight: hlB })}</div></div></div></details>`;
        }
      }
      h += '</div>';
    });
    h += '</div>';
  } else if (engine === 'slide') {
    h += '<div class="slide-diff">';
    if (!(d.slides || []).length) h += '<div class="diff-empty">幻灯片文字无变化</div>';
    (d.slides || []).forEach(s => {
      const badge = s.status === 'added' ? '<span class="badge badge-green">新增页</span>' : s.status === 'removed' ? '<span class="badge badge-red">删除页</span>' : '<span class="badge badge-amber">内容修改</span>';
      h += `<div><div class="sd-title">${badge} 第 ${s.index} 页${s.a && s.a.title ? '：' + esc(s.a.title) : (s.b && s.b.title ? '：' + esc(s.b.title) : '')}${s.tables_changed ? ' <span class="badge badge-purple">表格变化</span>' : ''}</div>`;
      if (s.status === 'changed') h += `<div style="border:1px solid var(--border);border-radius:8px;overflow:auto;max-height:300px">${diffTable(s.rows || [])}</div>`;
      else {
        const sl = s.b || s.a;
        h += `<div class="slide small" style="aspect-ratio:auto;border-left-color:${s.status === 'added' ? '#16a34a' : '#dc2626'}"><h3>${esc(sl.title || '（无标题）')}</h3><ul>${(sl.lines || []).map(l => `<li>${esc(l)}</li>`).join('')}</ul></div>`;
      }
      h += '</div>';
    });
    h += '</div>';
  } else {
    // binary：基本信息 + 并列查看
    h += metaCompareBox(d.meta) + binarySideBySide(file, ctx, d);
  }
  h += '</div>';
  return h;
}

function renderAddedRemoved(file, ctx, status) {
  const cls = status === 'A' ? 'add' : 'del';
  const color = status === 'A' ? '#16a34a' : '#dc2626';
  const label = status === 'A' ? '新增文件 · 旧版本中不存在' : '删除文件 · 新版本中已移除';
  let h = `<div style="padding:8px 14px;font-size:12.5px;color:${color};font-weight:700;background:${status === 'A' ? '#f0fdf4' : '#fef2f2'};border-bottom:1px solid var(--border)">${label}</div>`;
  const fmt = file.format;
  const preview = file.preview || {};
  const info = { format: fmt, preview: preview, meta: file.meta || {}, path: file.path, hash: status === 'A' ? file.new_hash : file.old_hash, label: file.label };
  if (['txt', 'markdown'].includes(fmt)) {
    const lines = preview.lines || [];
    if (!lines.length) return h + '<div class="diff-empty">（空文件）</div>';
    h += '<div class="diff-body"><table class="diff-table"><colgroup><col style="width:42px"><col></colgroup><tbody>' +
      lines.map((l, i) => `<tr class="${cls}"><td class="ln ${status === 'A' ? 'b' : 'a'}">${i + 1}</td><td class="c">${esc(l) || '&nbsp;'}</td></tr>`).join('') + '</tbody></table></div>';
    if (preview.truncated) h += '<div class="preview-note">仅展示前一部分内容。</div>';
  } else {
    h += `<div style="max-height:420px;overflow:auto">${renderFilePreview(info, ctx)}</div>`;
  }
  return h;
}

/** 对比页的文件卡片（compare 接口返回的 files[] 元素） */
function renderCompareFileCard(file, ctx) {
  const stTxt = { A: '新增', M: '修改', D: '删除' }[file.status] || file.status;
  let statHtml = '';
  if (file.status === 'M' && file.diff) statHtml = statChips(file.diff);
  let sizeTxt = '';
  if (file.status === 'A') sizeTxt = `<span class="plus">+${fmtSize(file.new_size || 0)}</span>`;
  else if (file.status === 'D') sizeTxt = `<span class="minus">−${fmtSize(file.old_size || 0)}</span>`;
  else sizeTxt = `<span class="muted">${fmtSize(file.old_size)} → ${fmtSize(file.new_size)}</span>`;
  let head = `<div class="diff-head">${fmtIcon(file.format)}<span class="st st-${file.status}">${file.status}</span><span class="path">${esc(file.path)}</span>
    <span class="badge badge-outline">${esc(file.label)}</span>
    <span class="stat">${statHtml ? statHtml + ' · ' : ''}${sizeTxt}</span></div>`;
  let body = '';
  if (file.error) body = `<div class="alert alert-warn" style="margin:14px">${esc(file.error)}</div>`;
  else if (file.status === 'M') body = renderDiffBody(file, ctx);
  else body = renderAddedRemoved(file, ctx, file.status);
  return `<div class="diff-card" id="diff-${encodeURIComponent(file.path)}">${head}${body}</div>`;
}
