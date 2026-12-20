/* ============================================================
 * DocHub 前端：仓库页面（文件树、预览、编辑、提交、对比、PR、分支标签、设置）
 * ============================================================ */
'use strict';

function repoHeadHtml(repo, extra) {
  return `<div class="repo-head">
    <div class="repo-title"><span class="repo-icon">${icon(repo.owner_type === 'org' ? 'org' : 'repo')}</span><span class="owner">${esc(repo.owner_name)} /</span> ${esc(repo.name)}</div>
    ${visBadge(repo.visibility)} ${repo.archived ? '<span class="badge badge-amber">已归档</span>' : ''}
    ${repo.access && repo.access.write ? '<span class="badge badge-teal">可写</span>' : '<span class="badge badge-outline">只读</span>'}
    ${extra || ''}
    <div class="muted small" style="margin-left:auto;max-width:420px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(repo.description || '')}">${esc(repo.description || '')}</div>
  </div>`;
}
function repoTabs(repo, active) {
  const b = `#/repos/${repo.id}`;
  const tabs = [['tree', '代码', `${b}/tree`], ['commits', '提交', `${b}/commits`], ['compare', '对比', `${b}/compare`], ['pulls', '合并请求', `${b}/pulls`], ['branches', '分支与标签', `${b}/branches`], ['settings', '设置', `${b}/settings`]];
  return `<div class="tabs">${tabs.map(([k, l, h]) => `<a class="tab ${active === k ? 'active' : ''}" href="${h}">${l}</a>`).join('')}</div>`;
}
function commitShort(c) {
  if (!c) return '—';
  return `<a class="sha-pill" href="#/repos/__RID__/commit/${c.sha}" data-rid="1">${esc(c.short || c.sha.slice(0, 8))}</a>`;
}
function shaLink(repoId, sha) {
  return `<a class="sha-pill" href="#/repos/${repoId}/commit/${sha}">${esc((sha || '').slice(0, 8))}</a>`;
}
function genCommitMessage(action, path) {
  const base = path ? path.split('/').pop() : '';
  return { put: `更新 ${base}`, delete: `删除 ${base}`, upload: `上传文档` }[action] || '更新文档';
}

/* 上传文件弹窗 */
function openUploadModal(repo, dir, onDone) {
  openModal({
    title: '上传文档',
    wide: true,
    body: `<form id="up-form">
      <div class="field"><label>目标目录（可留空表示仓库根目录）</label><input class="input" id="up-dir" value="${esc(dir || '')}" placeholder="例如：说明文档"></div>
      <div class="field"><label>选择文件（可多选，支持 Word / Excel / PPT / PDF / TXT / Markdown / CSV / 图片等）</label>
        <div class="upload-zone" id="up-zone">${icon('upload')} 点击选择文件，或将文件拖拽到此处<div id="up-list" class="small" style="margin-top:6px;color:var(--primary-600)"></div></div>
        <input type="file" id="up-files" multiple style="display:none">
      </div>
      <div class="field"><label>提交说明 *</label><input class="input" id="up-msg" placeholder="例如：上传课程设计报告初稿" value="上传文档"></div>
      <div id="up-err" class="alert alert-danger" style="display:none"></div>
      <div id="up-info" class="muted small"></div>
    </form>`,
    footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="up-ok">${icon('upload')} 上传并提交</button>`,
    onMount(root, close) {
      const input = $('#up-files', root), zone = $('#up-zone', root), list = $('#up-list', root);
      const showList = () => { list.textContent = Array.from(input.files || []).map(f => f.name + '（' + fmtSize(f.size) + '）').join('、'); };
      zone.onclick = () => input.click();
      input.onchange = showList;
      zone.ondragover = e => { e.preventDefault(); zone.classList.add('drag'); };
      zone.ondragleave = () => zone.classList.remove('drag');
      zone.ondrop = e => { e.preventDefault(); zone.classList.remove('drag'); input.files = e.dataTransfer.files; showList(); };
      $('#up-ok', root).onclick = async () => {
        const errEl = $('#up-err', root);
        errEl.style.display = 'none';
        if (!input.files || !input.files.length) { errEl.textContent = '请先选择要上传的文件'; errEl.style.display = ''; return; }
        const fd = new FormData();
        fd.append('dir', $('#up-dir', root).value.trim());
        fd.append('message', $('#up-msg', root).value.trim() || '上传文档');
        fd.append('branch', repo.default_branch);
        Array.from(input.files).forEach(f => fd.append('files', f, f.name));
        $('#up-info', root).textContent = '正在上传并生成提交，请稍候…';
        try {
          const r = await api('POST', `/api/repos/${repo.id}/upload`, fd);
          close(); toast(`已上传 ${r.files.length} 个文件，生成提交 ${r.commit.short}`, 'ok');
          if (onDone) onDone(r);
        } catch (e) { errEl.textContent = e.message; errEl.style.display = ''; $('#up-info', root).textContent = ''; }
      };
    }
  });
}

/* ============================================================
 * 文件树
 * ============================================================ */
async function pageRepoTree(id, query) {
  let repo, tree, branches;
  try {
    [repo, branches] = await Promise.all([api('GET', `/api/repos/${id}`), api('GET', `/api/repos/${id}/branches`)]);
    const detail = repo.repo;
    repo = detail;
    branches = detail.branches || branches.branches;
    const ref = query.ref || repo.default_branch;
    tree = await api('GET', `/api/repos/${id}/tree` + qs({ ref, path: query.path || '' }));
  } catch (e) {
    await renderPage({ nav: 'repos', html: errorHtml(e), title: '仓库' });
    return;
  }
  const canWrite = repo.access && repo.access.write;
  const ref = query.ref || repo.default_branch;
  const path = query.path || '';
  const rows = tree.entries.map(e => {
    const lc = e.last_commit;
    const isDir = e.type === 'dir';
    const href = isDir ? `#/repos/${id}/tree${qs({ ref, path: e.path })}` : `#/repos/${id}/file${qs({ path: e.path, ref })}`;
    return `<tr>
      <td><div class="name-cell">${isDir ? `<span class="fmt" style="background:#e0f2fe;color:#0369a1">${icon('folder')}</span>` : fmtIcon(e.format)}<a href="${href}">${esc(e.name)}</a>${isDir ? '' : `<span class="muted small" style="margin-left:4px">${esc(e.label || '')}</span>`}</div></td>
      <td>${lc ? `<a class="sha-pill" href="#/repos/${id}/commit/${lc.sha}">${esc(lc.short)}</a> <a class="commit-msg" href="#/repos/${id}/commit/${lc.sha}" title="${esc(lc.message)}">${esc(lc.message)}</a>` : '<span class="muted small">—</span>'}</td>
      <td class="nowrap"><span class="row" style="gap:6px">${lc ? avatar(lc.author_name, 'avatar-sm') + '<span>' + esc(lc.author_name) + '</span>' : '—'}</span></td>
      <td class="muted small nowrap">${lc ? relTime(lc.created_at) : '—'}</td>
      <td class="muted small nowrap right">${isDir ? '—' : fmtSize(e.size)}</td>
    </tr>`;
  }).join('');
  const crumbs = `<div class="crumbs"><a href="#/repos/${id}/tree${qs({ ref })}">${esc(repo.name)}</a>${tree.crumbs.map(c => `<span class="sep">/</span><a href="#/repos/${id}/tree${qs({ ref, path: c.path })}">${esc(c.name)}</a>`).join('') || `<span class="sep">/</span><span class="cur">${esc(path || '根目录')}</span>`}</div>`;
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'tree')}
    <div class="toolbar">
      <select class="select" id="branch-select">${branches.map(b => `<option value="${esc(b.name)}" ${b.name === ref ? 'selected' : ''}>🌿 ${esc(b.name)}${b.is_default ? '（默认）' : ''}</option>`).join('')}${tree.sha && !branches.some(b => b.name === ref) ? `<option value="${esc(ref)}" selected>提交 ${esc(ref.slice(0, 8))}</option>` : ''}</select>
      ${crumbs}
      <button class="btn" id="btn-search-toggle">${icon('search')} 检索文档</button>
      ${canWrite ? `<button class="btn" id="btn-new-file">${icon('plus')} 新建文件</button><button class="btn btn-primary" id="btn-upload">${icon('upload')} 上传文件</button>` : ''}
    </div>
    <div class="card" id="search-panel" style="display:none;margin-bottom:14px">
      <div class="card-body">
        <form id="search-form" class="form-inline">
          <div class="field"><label>文件名包含</label><input class="input" id="s-name" placeholder="如：报告"></div>
          <div class="field" style="max-width:150px"><label>格式类型</label><select class="select" id="s-format"><option value="">全部格式</option>${['docx', 'doc', 'xlsx', 'xls', 'pptx', 'ppt', 'pdf', 'markdown', 'txt', 'csv', 'image', 'binary'].map(f => `<option value="${f}">${(App.meta.formats.find(x => x.format === f) || {}).label || f}</option>`).join('')}</select></div>
          <div class="field" style="max-width:140px"><label>提交人</label><input class="input" id="s-author" placeholder="用户名"></div>
          <div class="field" style="max-width:150px"><label>起始日期</label><input class="input" type="date" id="s-since"></div>
          <div class="field" style="max-width:150px"><label>结束日期</label><input class="input" type="date" id="s-until"></div>
          <button class="btn btn-primary" type="submit">${icon('search')} 检索</button>
        </form>
        <div id="search-results" class="mt-2"></div>
      </div>
    </div>
    <div class="card">
      <div class="card-head" style="padding:10px 15px;background:var(--surface-2)">
        <div class="row small muted"><span class="row" style="gap:6px">${avatar(tree.commit.author_name, 'avatar-sm')}<b style="color:var(--text)">${esc(tree.commit.author_name)}</b></span><span>${esc(tree.commit.message)}</span></div>
        <div class="row small muted">${shaLink(id, tree.commit.sha)} · ${fmtTime(tree.commit.created_at)}</div>
      </div>
      ${tree.entries.length ? `<div class="table-wrap" style="overflow-x:auto"><table class="table file-table"><thead><tr><th style="width:44%">名称</th><th>最近提交</th><th>提交人</th><th>更新时间</th><th class="right">大小</th></tr></thead><tbody>${rows}</tbody></table></div>` :
        `<div class="empty"><div class="em-icon">📂</div><h4>这个目录还是空的</h4><p>${canWrite ? '点击右上角“上传文件”或“新建文件”添加第一份文档。' : '仓库中暂时没有该目录下的文档。'}</p></div>`}
    </div>
    ${tree.path === '' && tree.readme ? `<div class="card readme"><div class="card-head"><h3 class="row" style="gap:8px">${fmtIcon('markdown')} ${esc(tree.readme.name)}</h3><a class="btn btn-sm btn-ghost" href="#/repos/${id}/file${qs({ path: tree.readme.name, ref })}">查看文件 ${icon('chevron')}</a></div><div class="readme-body md">${renderMarkdown(tree.readme.text || '')}</div></div>` : ''}
  `;
  await renderPage({
    nav: 'repos', title: `${repo.name} · 代码`,
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.owner_name, href: repo.owner_type === 'org' ? `#/orgs/${repo.owner_id}` : '#/dashboard' }, { label: repo.name }]),
    html,
    onMount(el) {
      $('#branch-select', el).onchange = e => navigate(`#/repos/${id}/tree${qs({ ref: e.target.value, path })}`);
      const ub = $('#btn-upload', el);
      if (ub) ub.onclick = () => openUploadModal(repo, path, () => navigate(`#/repos/${id}/tree${qs({ ref: repo.default_branch, path })}`));
      const nb = $('#btn-new-file', el);
      if (nb) nb.onclick = () => navigate(`#/repos/${id}/edit${qs({ new: '1', dir: path, ref: repo.default_branch })}`);
      $('#btn-search-toggle', el).onclick = () => { const p = $('#search-panel', el); p.style.display = p.style.display === 'none' ? '' : 'none'; };
      $('#search-form', el).onsubmit = async e => {
        e.preventDefault();
        const box = $('#search-results', el);
        box.innerHTML = '<div class="muted small">检索中…</div>';
        try {
          const r = await api('GET', `/api/repos/${id}/search` + qs({ name: $('#s-name', el).value.trim(), format: $('#s-format', el).value, author: $('#s-author', el).value.trim(), since: $('#s-since', el).value, until: $('#s-until', el).value, ref: tree.sha }));
          if (!r.entries.length) { box.innerHTML = '<div class="muted">没有符合条件的文档。</div>'; return; }
          box.innerHTML = `<div class="muted small mb-1">共命中 ${r.total} 个文件</div><table class="table"><thead><tr><th>文档</th><th>格式</th><th>最近提交</th><th>提交人</th><th>时间</th><th>大小</th></tr></thead><tbody>${r.entries.map(x => `<tr>
            <td><div class="name-cell">${fmtIcon(x.format)}<a href="#/repos/${id}/file${qs({ path: x.path, ref: tree.sha })}">${esc(x.path)}</a></div></td>
            <td><span class="badge badge-outline">${esc(x.label)}</span></td>
            <td>${x.last_commit ? `<a class="sha-pill" href="#/repos/${id}/commit/${x.last_commit.sha}">${esc(x.last_commit.short)}</a> <span class="muted small">${esc(x.last_commit.message)}</span>` : '—'}</td>
            <td>${x.last_commit ? esc(x.last_commit.author_name) : '—'}</td><td class="muted small">${x.last_commit ? fmtTime(x.last_commit.created_at) : '—'}</td><td class="muted small">${fmtSize(x.size)}</td></tr>`).join('')}</tbody></table>`;
        } catch (err) { box.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`; }
      };
    }
  });
}

/* ============================================================
 * 文件预览页
 * ============================================================ */
async function pageRepoFile(id, query) {
  let repo, info, hist, comments;
  const path = query.path || '';
  const ref = query.ref || '';
  try {
    [repo, info, hist, comments] = await Promise.all([
      api('GET', `/api/repos/${id}`).then(r => r.repo),
      api('GET', `/api/repos/${id}/file` + qs({ path, ref })),
      api('GET', `/api/repos/${id}/file-history` + qs({ path, ref })),
      api('GET', `/api/repos/${id}/comments` + qs({ target_type: 'file', target_id: path })),
    ]);
  } catch (e) {
    await renderPage({ nav: 'repos', html: errorHtml(e), title: '文件' });
    return;
  }
  const canWrite = repo.access && repo.access.write;
  const editable = ['txt', 'markdown', 'csv'].includes(info.format);
  const curBranch = (repo.branches.find(b => b.head_sha === info.sha) || {}).name || repo.default_branch;
  const ctx = { repoId: id, token: App.token };
  const downloadUrl = repoBlobUrl(id, info.hash, path, '&download=1');
  const lockHtml = info.lock && info.lock.user_id !== App.user.id ? `<div class="alert alert-warn">${icon('lock')} 该文件正被 <b>${esc(info.lock.display_name)}</b> 编辑（租约至 ${fmtTime(info.lock.expires_at)}），提交修改可能被暂时阻止。</div>` : '';
  const histHtml = hist.history.map(h => {
    const st = { A: ['新增', 'badge-green'], M: ['修改', 'badge-amber'], D: ['删除', 'badge-red'] }[h.status] || [h.status, 'badge-slate'];
    return `<div class="comment-item" style="align-items:flex-start">
      <div class="grow">
        <div class="c-head"><span class="badge ${st[1]}">${st[0]}</span><a class="sha-pill" href="#/repos/${id}/commit/${h.sha}">${esc(h.short)}</a><b>${esc(h.author_name)}</b><span>${relTime(h.created_at)}</span></div>
        <div class="c-body" style="font-weight:600">${esc(h.message)}</div>
        <div class="row mt-1"><a class="btn btn-sm btn-ghost" href="#/repos/${id}/file${qs({ path, ref: h.sha })}">查看该版本</a>${h.hash && h.hash !== info.hash ? `<a class="btn btn-sm btn-ghost" href="#/repos/${id}/compare${qs({ base: h.sha, head: info.sha })}">${icon('compare')} 与当前对比</a>` : ''}</div>
      </div></div>`;
  }).join('');
  const commentHtml = comments.comments.length ? comments.comments.map(c => `<div class="comment-item">${avatar(c.display_name, 'avatar-sm')}<div class="grow"><div class="c-head"><b>${esc(c.display_name)}</b><span>@${esc(c.username)}</span><span>${relTime(c.created_at)}</span></div><div class="c-body">${esc(c.body)}</div></div></div>`).join('') : '<div class="muted small" style="padding:8px 0">还没有评论，来发表第一条讨论吧。</div>';
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'tree')}
    <div class="file-head">
      <div>
        <div class="file-title">${fmtIcon(info.format)}<h2>${esc(path)}</h2><span class="badge badge-outline">${esc(info.label)}</span>${ref && ref !== repo.default_branch && !repo.branches.some(b => b.name === ref) ? '<span class="badge badge-amber">历史版本</span>' : ''}</div>
        <div class="meta-chips">
          <span class="chip">大小 <b>${fmtSize(info.size)}</b></span>
          <span class="chip">格式 <b>${esc(info.format.toUpperCase())}</b></span>
          <span class="chip">历史版本 <b>${info.version_count}</b></span>
          ${metaChips(info.meta)}
          <span class="chip click" data-href="#/repos/${id}/commits${qs({ ref: info.sha, path })}">${icon('history')} 版本历史</span>
        </div>
      </div>
      <div class="row wrap" style="justify-content:flex-end">
        <a class="btn" href="${downloadUrl}">${icon('download')} 下载</a>
        ${canWrite && editable ? `<a class="btn btn-primary" href="#/repos/${id}/edit${qs({ path, ref: info.sha })}">${icon('edit')} 在线编辑</a>` : ''}
        ${canWrite ? `<button class="btn" id="btn-move">${icon('folder')} 移动/重命名</button><button class="btn btn-danger" id="btn-delete">${icon('trash')} 删除</button>` : ''}
        ${repo.access && repo.access.admin ? `<button class="btn" id="btn-share">${icon('share')} 分享</button>` : ''}
      </div>
    </div>
    ${lockHtml}
    <div class="card mb-2" style="padding:10px 15px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:12.5px">
      ${avatar(info.last_commit.author_name, 'avatar-sm')}<b>${esc(info.last_commit.author_name)}</b><span class="muted">${esc(info.last_commit.message)}</span>${shaLink(id, info.last_commit.sha)}<span class="muted" style="margin-left:auto">${fmtTime(info.last_commit.created_at)}</span>
    </div>
    <div class="preview-card mb-2">
      <div class="preview-bar"><span class="row" style="gap:6px">${icon('eye')} 在线预览 · ${esc(info.label)}</span><span class="mono">sha256:${esc(info.hash.slice(0, 24))}…</span></div>
      <div class="preview-body">${renderFilePreview(info, ctx)}</div>
    </div>
    <div style="display:grid;grid-template-columns:1.15fr .85fr;gap:16px" class="file-cols">
      <div class="card">
        <div class="card-head"><h3 class="row" style="gap:8px">${icon('history')} 文件版本历史 <span class="badge">${hist.history.length}</span></h3><a class="btn btn-sm btn-ghost" href="#/repos/${id}/commits${qs({ path })}">全部提交 ${icon('chevron')}</a></div>
        <div class="card-body" style="padding:6px 18px 10px">${histHtml || '<div class="muted small">暂无历史</div>'}</div>
      </div>
      <div class="card">
        <div class="card-head"><h3 class="row" style="gap:8px">${icon('pr')} 文档评论 <span class="badge">${comments.comments.length}</span></h3></div>
        <div class="card-body" style="padding:8px 18px 14px">
          <div id="file-comments">${commentHtml}</div>
          <form id="comment-form" class="mt-1"><textarea class="textarea" id="comment-body" rows="2" placeholder="对这份文档发表评论或讨论修改意见…"></textarea><div class="row mt-1" style="justify-content:flex-end"><button class="btn btn-primary btn-sm" type="submit">发表评论</button></div></form>
        </div>
      </div>
    </div>
    <style>@media(max-width:980px){.file-cols{grid-template-columns:1fr !important}}</style>
  `;
  await renderPage({
    nav: 'repos', title: path.split('/').pop(),
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: path }]),
    html,
    onMount(el) {
      $('#comment-form', el).onsubmit = async e => {
        e.preventDefault();
        const body = $('#comment-body', el).value.trim();
        if (!body) return;
        try { await api('POST', `/api/repos/${id}/comments`, { target_type: 'file', target_id: path, body }); toast('评论已发表', 'ok'); pageRepoFile(id, query); }
        catch (err) { toastErr(err); }
      };
      const del = $('#btn-delete', el);
      if (del) del.onclick = async () => {
        if (!(await confirmDialog('删除文件', `将从分支 <b>${esc(curBranch)}</b> 中删除 <b>${esc(path)}</b>，并生成一条新提交（历史版本仍可找回）。`, '删除并提交', true))) return;
        try {
          const r = await api('POST', `/api/repos/${id}/commit`, { branch: curBranch, message: `删除 ${path}`, changes: [{ op: 'delete', path }] });
          toast('已删除，提交 ' + r.commit.short, 'ok');
          navigate(`#/repos/${id}/tree?ref=${encodeURIComponent(curBranch)}&path=${encodeURIComponent(path.split('/').slice(0, -1).join('/'))}`);
        } catch (e) { toastErr(e); }
      };
      const mv = $('#btn-move', el);
      if (mv) mv.onclick = () => openModal({
        title: '移动 / 重命名文件',
        body: `<div class="field"><label>新路径（含文件名）</label><input class="input" id="mv-path" value="${esc(path)}"><div class="hint">例如把 <code>说明文档/旧名.txt</code> 移动到 <code>归档/新名.txt</code>，移动会生成一条新提交。</div></div><div class="alert alert-danger" id="mv-err" style="display:none"></div>`,
        footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="mv-ok">移动并提交</button>`,
        onMount(root, close) {
          $('#mv-ok', root).onclick = async () => {
            const np = $('#mv-path', root).value.trim();
            if (!np || np === path) { close(); return; }
            try {
              const r = await api('POST', `/api/repos/${id}/commit`, { branch: curBranch, message: `重命名/移动 ${path} → ${np}`, changes: [{ op: 'move', path, new_path: np }] });
              close(); toast('已移动，提交 ' + r.commit.short, 'ok'); navigate(`#/repos/${id}/file${qs({ path: np, ref: curBranch })}`);
            } catch (e) { const x = $('#mv-err', root); x.textContent = e.message; x.style.display = ''; }
          };
        }
      });
      const sh = $('#btn-share', el);
      if (sh) sh.onclick = () => openShareModal(repo, path);
    }
  });
}

/* 分享链接弹窗（供文件页与设置页复用） */
function openShareModal(repo, fixedPath) {
  openModal({
    title: '生成分享链接',
    body: `<form id="sh-form">
      <div class="field"><label>分享范围</label><input class="input" value="${esc(fixedPath ? '单个文档：' + fixedPath : '整个仓库（只读浏览）')}" disabled></div>
      <div class="form-row">
        <div class="field"><label>访问权限</label><select class="select" id="sh-perm"><option value="read">仅在线查看（禁止下载原文件）</option><option value="download">允许下载原文件</option></select></div>
        <div class="field"><label>有效期</label><select class="select" id="sh-days"><option value="1">1 天</option><option value="7" selected>7 天</option><option value="30">30 天</option><option value="0">永久有效</option></select></div>
      </div>
      <div id="sh-result"></div><div class="alert alert-danger" id="sh-err" style="display:none"></div>
    </form>`,
    footer: `<button class="btn" data-close="1">关闭</button><button class="btn btn-primary" id="sh-ok">${icon('share')} 生成链接</button>`,
    onMount(root) {
      $('#sh-ok', root).onclick = async () => {
        try {
          const r = await api('POST', `/api/repos/${repo.id}/shares`, { path: fixedPath || undefined, permission: $('#sh-perm', root).value, expires_days: Number($('#sh-days', root).value) || undefined });
          const url = location.origin + r.url;
          $('#sh-result', root).innerHTML = `<div class="alert alert-success" style="margin-top:10px">链接已生成：${r.expires_at ? '有效期至 ' + fmtTime(r.expires_at) : '永久有效'}，权限：${r.permission === 'download' ? '允许下载' : '仅在线查看'}</div>
            <div class="row"><input class="input mono" readonly value="${esc(url)}" id="sh-url"><button class="btn" data-copy="${esc(url)}">复制</button><a class="btn btn-soft" href="${esc(r.url)}" target="_blank">打开</a></div>`;
        } catch (e) { const x = $('#sh-err', root); x.textContent = e.message; x.style.display = ''; }
      };
    }
  });
}

/* ============================================================
 * 在线编辑（含租约锁）
 * ============================================================ */
async function pageRepoEdit(id, query) {
  let repo;
  try { repo = (await api('GET', `/api/repos/${id}`)).repo; }
  catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '编辑' }); return; }
  if (!(repo.access && repo.access.write)) { await renderPage({ nav: 'repos', html: errorHtml({ status: 403, message: '需要开发者及以上权限才能在线编辑文档' }), title: '编辑' }); return; }
  const isNew = query.new === '1';
  const dir = query.dir || '';
  const origPath = query.path || '';
  const ref = query.ref || repo.default_branch;
  const curBranch = (repo.branches.find(b => b.head_sha === ref) || {}).name || (repo.branches.some(b => b.name === ref) ? ref : repo.default_branch);
  let content = '', lockHeld = false, origInfo = null;
  if (!isNew) {
    try {
      origInfo = await api('GET', `/api/repos/${id}/file` + qs({ path: origPath, ref }));
      if (!['txt', 'markdown', 'csv'].includes(origInfo.format)) {
        await renderPage({ nav: 'repos', title: '在线编辑', html: `${repoHeadHtml(repo)}${repoTabs(repo, 'tree')}<div class="alert alert-warn">${esc(origInfo.label)} 属于二进制/富文本格式，暂不支持在线文本编辑，请下载后使用本地软件编辑，再通过“上传文件”提交新版本。</div><a class="btn" href="#/repos/${id}/file${qs({ path: origPath, ref })}">${icon('arrowLeft')} 返回文件</a>` });
        return;
      }
      content = (origInfo.preview.lines || []).join('\n');
      if (origInfo.lock && origInfo.lock.user_id !== App.user.id) {
        await renderPage({ nav: 'repos', title: '在线编辑', html: `${repoHeadHtml(repo)}${repoTabs(repo, 'tree')}<div class="alert alert-warn">${icon('lock')} 文件 <b>${esc(origPath)}</b> 正被 <b>${esc(origInfo.lock.display_name)}</b> 编辑（租约至 ${fmtTime(origInfo.lock.expires_at)}）。请稍后再试。</div><a class="btn" href="#/repos/${id}/file${qs({ path: origPath, ref })}">${icon('arrowLeft')} 返回文件</a>` });
        return;
      }
      try { await api('POST', `/api/repos/${id}/locks`, { path: origPath }); lockHeld = true; } catch (e) { toastErr(e); }
    } catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '编辑' }); return; }
  }
  const releaseLock = () => { if (lockHeld) { api('DELETE', `/api/repos/${id}/locks?path=${encodeURIComponent(origPath)}`, null).catch(() => {}); lockHeld = false; } };
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'tree')}
    <div class="page-head"><div><div class="page-title">${icon('edit')} ${isNew ? '新建文本文件' : '在线编辑'}</div><div class="page-desc">${isNew ? '创建新的 TXT / Markdown / CSV 文本文件' : '正在编辑 ' + esc(origPath)} · 保存后会生成一条新的提交记录${lockHeld ? ' · <span class="badge badge-teal">' + icon('lock') + ' 已获取编辑租约（5 分钟）</span>' : ''}</div></div></div>
    <div class="card card-pad">
      <form id="edit-form">
        <div class="form-row">
          <div class="field" style="flex:2"><label>文件路径 *</label><input class="input mono" id="ed-path" value="${esc(origPath || (dir ? dir + '/' : ''))}" ${isNew ? '' : 'disabled'} placeholder="例如：说明文档/新的说明.md${isNew ? '' : ''}"><div class="hint">支持 .txt / .md / .csv；路径中的 / 表示目录层级</div></div>
          <div class="field"><label>提交到分支</label><select class="select" id="ed-branch" ${isNew ? '' : 'disabled'}>${repo.branches.map(b => `<option value="${esc(b.name)}" ${b.name === curBranch ? 'selected' : ''}>${esc(b.name)}</option>`).join('')}</select></div>
        </div>
        <div class="field"><label>文件内容 *</label><textarea class="textarea mono" id="ed-content" rows="22" spellcheck="false" style="font-family:var(--mono);font-size:13px;line-height:1.7">${esc(content)}</textarea></div>
        <div class="field"><label>提交说明 *</label><input class="input" id="ed-msg" placeholder="${isNew ? '例如：新增会议纪要文档' : '简要说明本次修改内容'}" value="${isNew ? '新建文件' : '在线编辑更新'}"></div>
        <div id="ed-err" class="alert alert-danger" style="display:none"></div>
        <div class="row"><button class="btn btn-primary" type="submit" id="ed-save">${icon('check')} 保存并提交</button><a class="btn" href="#/repos/${id}/file${qs({ path: origPath, ref })}" id="ed-cancel">取消</a></div>
      </form>
    </div>`;
  await renderPage({
    nav: 'repos', title: isNew ? '新建文件' : '在线编辑',
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: isNew ? '新建文件' : '编辑 ' + origPath }]),
    html,
    onMount(el) {
      $('#ed-cancel', el).onclick = () => { releaseLock(); };
      const ta = $('#ed-content', el);
      ta.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); $('#ed-save', el).click(); } });
      $('#edit-form', el).onsubmit = async e => {
        e.preventDefault();
        const errEl = $('#ed-err', el);
        errEl.style.display = 'none';
        const p = $('#ed-path', el).value.trim();
        const msg = $('#ed-msg', el).value.trim();
        if (!p) { errEl.textContent = '请填写文件路径'; errEl.style.display = ''; return; }
        if (!msg) { errEl.textContent = '请填写提交说明'; errEl.style.display = ''; return; }
        const branch = isNew ? $('#ed-branch', el).value : curBranch;
        const btn = $('#ed-save', el); btn.disabled = true; btn.textContent = '提交中…';
        try {
          const r = await api('POST', `/api/repos/${id}/commit`, { branch, message: msg, changes: [{ op: 'put', path: p, content_text: ta.value }] });
          lockHeld = false;
          toast('已保存并生成提交 ' + r.commit.short, 'ok');
          navigate(`#/repos/${id}/file${qs({ path: p, ref: branch })}`);
        } catch (err) {
          errEl.textContent = err.message; errEl.style.display = '';
          btn.disabled = false; btn.innerHTML = icon('check') + ' 保存并提交';
        }
      };
    }
  });
}

/* ============================================================
 * 提交历史
 * ============================================================ */
async function pageRepoCommits(id, query) {
  let repo, data;
  try {
    repo = (await api('GET', `/api/repos/${id}`)).repo;
    const ref = query.ref || repo.default_branch;
    const path = query.path || '';
    data = await api('GET', `/api/repos/${id}/commits` + qs({ ref, path, page: query.page || 1, per_page: 15 }));
  } catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '提交历史' }); return; }
  const ref = query.ref || repo.default_branch;
  const pathFilter = query.path || '';
  const page = Number(query.page || 1);
  const pages = Math.max(1, Math.ceil(data.total / data.per_page));
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'commits')}
    <div class="toolbar">
      <select class="select" id="ref-select">${repo.branches.map(b => `<option value="${esc(b.name)}" ${b.name === ref ? 'selected' : ''}>🌿 ${esc(b.name)}${b.is_default ? '（默认）' : ''}</option>`).join('')}${!repo.branches.some(b => b.name === ref) ? `<option value="${esc(ref)}" selected>提交 ${esc(ref.slice(0, 8))}</option>` : ''}</select>
      ${pathFilter ? `<span class="chip click on">${icon('file')} 仅看 <b>${esc(pathFilter)}</b> <a href="#/repos/${id}/commits${qs({ ref })}" style="margin-left:4px">✕</a></span>` : '<span class="muted small">显示该分支的完整提交历史（含合并提交）</span>'}
      <span class="muted small" style="margin-left:auto">共 ${data.total} 条提交</span>
    </div>
    <div class="card">
      ${data.commits.length ? data.commits.map(c => `<div class="commit-card">
        ${avatar(c.author_name)}
        <div class="cc-main">
          <a class="cc-title" href="#/repos/${id}/commit/${c.sha}">${esc(c.message)}</a>
          <div class="cc-meta"><b style="color:var(--text-2)">${esc(c.author_name)}</b><span>${fmtTime(c.created_at)}</span>${shaLink(id, c.sha)}${c.is_merge ? '<span class="badge badge-purple">合并提交</span>' : ''}${c.parents && c.parents.length > 1 ? `<span class="muted">父提交 ${c.parents.map(p => shaLink(id, p)).join(' + ')}</span>` : ''}</div>
        </div>
        <a class="btn btn-sm" href="#/repos/${id}/commit/${c.sha}">${icon('eye')} 详情</a>
      </div>`).join('') : '<div class="empty"><div class="em-icon">🕘</div><h4>没有提交记录</h4></div>'}
    </div>
    ${pages > 1 ? `<div class="row mt-2" style="justify-content:center">
      ${page > 1 ? `<a class="btn btn-sm" href="#/repos/${id}/commits${qs({ ref, path: pathFilter, page: page - 1 })}">上一页</a>` : ''}
      <span class="muted small">第 ${page} / ${pages} 页</span>
      ${page < pages ? `<a class="btn btn-sm" href="#/repos/${id}/commits${qs({ ref, path: pathFilter, page: page + 1 })}">下一页</a>` : ''}
    </div>` : ''}`;
  await renderPage({
    nav: 'repos', title: `${repo.name} · 提交历史`,
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: '提交历史' }]),
    html,
    onMount(el) { const s = $('#ref-select', el); if (s) s.onchange = () => navigate(`#/repos/${id}/commits${qs({ ref: s.value, path: pathFilter })}`); }
  });
}

/* ============================================================
 * 提交详情
 * ============================================================ */
async function pageCommitDetail(id, sha) {
  let repo, d, comments;
  try {
    [repo, d, comments] = await Promise.all([
      api('GET', `/api/repos/${id}`).then(r => r.repo),
      api('GET', `/api/repos/${id}/commits/${sha}`),
      api('GET', `/api/repos/${id}/comments` + qs({ target_type: 'commit', target_id: sha })),
    ]);
  } catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '提交详情' }); return; }
  const c = d.commit;
  const canWrite = repo.access && repo.access.write;
  const stMap = { A: ['新增', 'badge-green'], M: ['修改', 'badge-amber'], D: ['删除', 'badge-red'] };
  const changesHtml = c.changes.length ? c.changes.map(ch => {
    const st = stMap[ch.status] || [ch.status, 'badge-slate'];
    return `<tr>
      <td><span class="badge ${st[1]}">${st[0]}</span></td>
      <td><div class="row" style="gap:8px">${fmtIcon(ch.format)}<a class="mono" href="#/repos/${id}/file${qs({ path: ch.path, ref: c.sha })}">${esc(ch.path)}</a></div></td>
      <td><span class="badge badge-outline">${esc(ch.label)}</span></td>
      <td class="muted small nowrap">${ch.status === 'A' ? '+' + fmtSize(ch.new_size) : ch.status === 'D' ? '−' + fmtSize(ch.old_size) : fmtSize(ch.old_size) + ' → ' + fmtSize(ch.new_size)}</td>
      <td class="right nowrap">${c.parent_sha ? `<a class="btn btn-sm btn-soft" href="#/repos/${id}/compare${qs({ base: c.parent_sha, head: c.sha })}#diff-${encodeURIComponent(ch.path)}">${icon('compare')} 查看差异</a>` : ''}</td>
    </tr>`;
  }).join('') : `<tr><td colspan="5"><div class="empty" style="padding:20px">${c.is_merge ? '合并提交：相对于第一父提交没有额外的手工文件变更（合并结果已取自第二父）' : '本次提交没有文件变更'}</div></td></tr>`;
  const commentHtml = comments.comments.length ? comments.comments.map(x => `<div class="comment-item">${avatar(x.display_name, 'avatar-sm')}<div class="grow"><div class="c-head"><b>${esc(x.display_name)}</b><span>@${esc(x.username)}</span><span>${relTime(x.created_at)}</span></div><div class="c-body">${esc(x.body)}</div></div></div>`).join('') : '<div class="muted small" style="padding:8px 0">还没有评论，对这次提交说点什么吧。</div>';
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'commits')}
    <div class="card mb-2">
      <div class="card-body">
        <div class="row" style="align-items:flex-start;gap:12px">
          ${avatar(c.author_name, 'avatar-lg')}
          <div class="grow">
            <h2 style="font-size:18px;line-height:1.4">${esc(c.message)} ${c.is_merge ? '<span class="badge badge-purple">合并提交</span>' : ''}</h2>
            <div class="muted small mt-1"><b style="color:var(--text-2)">${esc(c.author_name)}</b> 提交于 ${fmtTime(c.created_at)} · ${shaLink(id, c.sha)}${c.parent_sha ? ' · 父提交 ' + shaLink(id, c.parent_sha) : ' · 根提交'}${c.parent2_sha ? ' · 第二父提交 ' + shaLink(id, c.parent2_sha) : ''}</div>
            <div class="chips mt-1">
              ${c.stats.added ? `<span class="chip">新增 <b class="plus">+${c.stats.added}</b></span>` : ''}
              ${c.stats.modified ? `<span class="chip">修改 <b style="color:#b45309">~${c.stats.modified}</b></span>` : ''}
              ${c.stats.removed ? `<span class="chip">删除 <b class="minus">−${c.stats.removed}</b></span>` : ''}
            </div>
          </div>
          <div class="row wrap" style="justify-content:flex-end">
            ${c.parent_sha ? `<a class="btn" href="#/repos/${id}/compare${qs({ base: c.parent_sha, head: c.sha })}">${icon('compare')} 与父提交对比</a>` : ''}
            ${c.parent2_sha ? `<a class="btn" href="#/repos/${id}/compare${qs({ base: c.parent2_sha, head: c.sha })}">${icon('compare')} 与第二父对比</a>` : ''}
            ${canWrite ? `<button class="btn btn-soft" id="btn-rollback">${icon('history')} 回滚到此版本</button>` : ''}
          </div>
        </div>
      </div>
    </div>
    <div class="card mb-2">
      <div class="card-head"><h3>变更文件清单 <span class="badge">${c.changes.length}</span></h3></div>
      <div style="overflow-x:auto"><table class="table"><thead><tr><th>状态</th><th>文件路径</th><th>格式</th><th>大小变化</th><th></th></tr></thead><tbody>${changesHtml}</tbody></table></div>
    </div>
    <div class="card">
      <div class="card-head"><h3 class="row" style="gap:8px">${icon('pr')} 提交评论 <span class="badge">${comments.comments.length}</span></h3></div>
      <div class="card-body">
        <div id="commit-comments">${commentHtml}</div>
        <form id="commit-comment-form" class="mt-1"><textarea class="textarea" id="cc-body" rows="2" placeholder="对这次提交发表评论…"></textarea><div class="row mt-1" style="justify-content:flex-end"><button class="btn btn-primary btn-sm" type="submit">发表评论</button></div></form>
      </div>
    </div>`;
  await renderPage({
    nav: 'repos', title: c.message.slice(0, 24),
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: '提交', href: `#/repos/${id}/commits` }, { label: c.short }]),
    html,
    onMount(el) {
      $('#commit-comment-form', el).onsubmit = async e => {
        e.preventDefault();
        const body = $('#cc-body', el).value.trim();
        if (!body) return;
        try { await api('POST', `/api/repos/${id}/comments`, { target_type: 'commit', target_id: sha, body }); toast('评论已发表', 'ok'); pageCommitDetail(id, sha); } catch (err) { toastErr(err); }
      };
      const rb = $('#btn-rollback', el);
      if (rb) rb.onclick = async () => {
        if (!(await confirmDialog('回滚版本', `将把仓库恢复到提交 <b>${esc(c.short)}</b> 的完整内容，并生成一条新的回滚提交（不会改写历史）。`, '回滚并提交', false))) return;
        try {
          const r = await api('POST', `/api/repos/${id}/rollback`, { commit: sha, branch: repo.default_branch });
          toast('已生成回滚提交 ' + r.commit.short, 'ok');
          navigate(`#/repos/${id}/commit/${r.commit.sha}`);
        } catch (err) { toastErr(err); }
      };
    }
  });
}

/* ============================================================
 * 差异对比
 * ============================================================ */
async function pageCompare(id, query) {
  let repo, commitsData, branches;
  try {
    repo = (await api('GET', `/api/repos/${id}`)).repo;
    [commitsData, branches] = await Promise.all([
      api('GET', `/api/repos/${id}/commits` + qs({ ref: repo.default_branch, per_page: 100 })),
      api('GET', `/api/repos/${id}/branches`),
    ]);
  } catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '版本对比' }); return; }
  const commits = commitsData.commits;
  let base = query.base || '';
  let head = query.head || '';
  if (!head) head = commits[0] ? commits[0].sha : '';
  if (!base) base = (commits[0] && commits[0].parent_sha) || (commits[1] ? commits[1].sha : '');
  if (!base || !head) {
    await renderPage({ nav: 'repos', title: '版本对比', crumbs: crumbsHtml([{ label: repo.name, href: `#/repos/${id}/tree` }, { label: '对比' }]), html: `${repoHeadHtml(repo)}${repoTabs(repo, 'compare')}<div class="card empty"><div class="em-icon">⇄</div><h4>至少需要两个提交才能对比</h4><p>仓库目前的历史还不够，先上传或编辑文件生成更多版本吧。</p></div>` });
    return;
  }
  let cmp = null, err = null;
  try { cmp = await api('GET', `/api/repos/${id}/compare` + qs({ base, head })); } catch (e) { err = e; }
  const optionsHtml = (selected) => {
    const bOpts = branches.branches.map(b => `<optgroup label="分支 · ${esc(b.name)}">${b.head_sha ? `<option value="${b.head_sha}" ${b.head_sha === selected ? 'selected' : ''}>🌿 ${esc(b.name)}（${b.head_sha.slice(0, 8)}）</option>` : ''}</optgroup>`).join('');
    const cOpts = commits.map(c => `<option value="${c.sha}" ${c.sha === selected ? 'selected' : ''}>${c.short} · ${esc(c.message.slice(0, 34))}${c.is_merge ? '（合并）' : ''}</option>`).join('');
    return `<optgroup label="历史提交">${cOpts}</optgroup>${bOpts}`;
  };
  const findLabel = sha => {
    const b = branches.branches.find(x => x.head_sha === sha); if (b) return b.name;
    const c = commits.find(x => x.sha === sha); return c ? c.short : sha.slice(0, 8);
  };
  const ctx = { repoId: id, token: App.token };
  let body = '';
  if (err) body = errorHtml(err);
  else {
    const files = cmp.files;
    body = `
      <div class="row wrap mb-2">
        <span class="chip">对比范围：<b>${esc(findLabel(base))}</b> → <b>${esc(findLabel(head))}</b></span>
        <span class="chip">变更文件 <b>${files.length}</b></span>
        <span class="chip"><span class="plus">+${cmp.stats.added}</span> 新增</span>
        <span class="chip"><span style="color:#b45309;font-weight:700">~${cmp.stats.modified}</span> 修改</span>
        <span class="chip"><span class="minus">−${cmp.stats.removed}</span> 删除</span>
        <span class="muted small" style="margin-left:auto">每个文件均支持独立查看差异；点击左侧列表可快速定位</span>
      </div>
      ${files.length ? `<div class="cmp-layout">
        <div class="cmp-side"><div class="card"><div class="card-head" style="padding:10px 12px"><h3 style="font-size:13px">变更文件（${files.length}）</h3></div>
          <div class="cmp-file-list">${files.map((f, i) => `<div class="cmp-file ${i === 0 ? 'active' : ''}" data-target="diff-${encodeURIComponent(f.path)}"><span class="st st-${f.status}">${f.status}</span><span class="fn" title="${esc(f.path)}">${esc(f.path)}</span></div>`).join('')}</div></div>
          <div class="muted small" style="margin-top:8px;line-height:1.7">图例：<span class="st st-A">A</span> 新增 · <span class="st st-M">M</span> 修改 · <span class="st st-D">D</span> 删除<br>文本按行高亮，Word 按段落/表格，Excel 按单元格，PPT 按页。</div>
        </div>
        <div class="cmp-main">${files.map(f => renderCompareFileCard(f, ctx)).join('')}</div>
      </div>` : `<div class="card empty"><div class="em-icon">✅</div><h4>两个版本内容完全一致</h4><p>没有需要展示的差异。</p></div>`}
    `;
  }
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'compare')}
    <div class="card card-pad mb-2">
      <div class="row wrap" style="align-items:flex-end">
        <div class="field" style="flex:1;min-width:240px;margin-bottom:0"><label>基准版本 A（旧）</label><select class="select" id="cmp-base">${optionsHtml(base)}</select></div>
        <button class="btn" id="cmp-swap" title="交换新旧版本">${icon('compare')} 交换</button>
        <div class="field" style="flex:1;min-width:240px;margin-bottom:0"><label>目标版本 B（新）</label><select class="select" id="cmp-head">${optionsHtml(head)}</select></div>
        <button class="btn btn-primary" id="cmp-go">${icon('compare')} 开始对比</button>
      </div>
      <div class="muted small mt-1">可以任选两个历史版本、分支或标签进行对比；Word / Excel / PPT 会先抽取结构化内容再做细粒度比对。</div>
    </div>
    ${body}`;
  await renderPage({
    nav: 'repos', title: `${repo.name} · 对比`,
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: '版本对比' }]),
    html,
    onMount(el) {
      const go = () => navigate(`#/repos/${id}/compare${qs({ base: $('#cmp-base', el).value, head: $('#cmp-head', el).value })}`);
      $('#cmp-go', el).onclick = go;
      $('#cmp-base', el).onchange = () => {};
      $('#cmp-swap', el).onclick = () => navigate(`#/repos/${id}/compare${qs({ base: $('#cmp-head', el).value, head: $('#cmp-base', el).value })}`);
      $$('.cmp-file', el).forEach(item => item.onclick = () => {
        $$('.cmp-file', el).forEach(x => x.classList.remove('active'));
        item.classList.add('active');
        const target = document.getElementById(item.dataset.target);
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
      if (location.hash.includes('#diff-')) {
        setTimeout(() => { const t = document.getElementById(decodeURIComponent(location.hash.split('#diff-')[1])); if (t) t.scrollIntoView({ block: 'start' }); }, 60);
      }
    }
  });
}

/* ============================================================
 * 合并请求
 * ============================================================ */
async function pagePulls(id, query) {
  let repo, data;
  try {
    repo = (await api('GET', `/api/repos/${id}`)).repo;
    data = await api('GET', `/api/repos/${id}/pulls`);
  } catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '合并请求' }); return; }
  const canWrite = repo.access && repo.access.write;
  const status = query.status || '';
  const pulls = status ? data.pulls.filter(p => p.status === status) : data.pulls;
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'pulls')}
    <div class="row wrap mb-2">
      <div class="tabbar-pill" style="margin-bottom:0">${[['', '全部'], ['open', '待审核'], ['merged', '已合并'], ['rejected', '已驳回'], ['closed', '已关闭']].map(([k, l]) => `<button data-st="${k}" class="${status === k ? 'on' : ''}">${l}</button>`).join('')}</div>
      ${canWrite ? `<button class="btn btn-primary" style="margin-left:auto" id="btn-new-pr">${icon('plus')} 新建合并请求</button>` : '<span class="muted small" style="margin-left:auto">只读成员可查看与评论合并请求</span>'}
    </div>
    <div class="card">${pulls.length ? pulls.map(p => `<div class="pr-item">
      <span class="pr-icon ${p.status}">${icon(p.status === 'merged' ? 'merge' : p.status === 'open' ? 'pr' : 'x')}</span>
      <div class="grow"><a class="pi-title" href="#/repos/${id}/pulls/${p.id}">${esc(p.title)} <span class="muted">#${p.id}</span></a>
        <div class="muted small" style="margin-top:3px">${esc(p.author_name)} 请求将 <span class="branch-pill">${esc(p.source_branch)}</span> 合并到 <span class="branch-pill">${esc(p.target_branch)}</span> · 更新于 ${relTime(p.updated_at)}</div></div>
      <div class="row">${statusBadge(p.status)}<a class="btn btn-sm" href="#/repos/${id}/pulls/${p.id}">查看</a></div></div>`).join('') : `<div class="empty"><div class="em-icon">🔀</div><h4>暂无合并请求</h4><p>${canWrite ? '在分支上修改文档后，点击“新建合并请求”，由管理员审核后合并入主分支。' : '仓库中还没有变更请求。'}</p></div>`}</div>`;
  await renderPage({
    nav: 'repos', title: `${repo.name} · 合并请求`,
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: '合并请求' }]),
    html,
    onMount(el) {
      $$('[data-st]', el).forEach(b => b.onclick = () => navigate(`#/repos/${id}/pulls${qs({ status: b.dataset.st })}`));
      const nb = $('#btn-new-pr', el);
      if (nb) nb.onclick = () => {
        const bs = repo.branches.filter(b => b.head_sha);
        if (bs.length < 2) { toast('至少需要两个有提交的分支才能发起合并请求，请先创建分支并提交', 'err'); return; }
        openModal({
          title: '新建合并请求',
          body: `<form id="pr-form">
            <div class="form-row"><div class="field"><label>源分支（包含修改）</label><select class="select" id="pr-src">${bs.filter(b => !b.is_default).map(b => `<option value="${esc(b.name)}">${esc(b.name)}</option>`).join('')}${bs.filter(b => b.is_default).map(b => `<option value="${esc(b.name)}">${esc(b.name)}${bs.length === 1 ? '（仅一个分支）' : ''}</option>`).join('')}</select></div>
            <div class="field"><label>目标分支（合并入）</label><select class="select" id="pr-tgt">${repo.branches.filter(b => b.head_sha).map(b => `<option value="${esc(b.name)}" ${b.is_default ? 'selected' : ''}>${esc(b.name)}${b.is_default ? '（默认）' : ''}</option>`).join('')}</select></div></div>
            <div class="field"><label>标题 *</label><input class="input" id="pr-title" placeholder="例如：补充评审记录与设计备注" required></div>
            <div class="field"><label>说明</label><textarea class="textarea" id="pr-desc" rows="3" placeholder="描述本次修改的内容、原因，方便审核人理解"></textarea></div>
            <div id="pr-err" class="alert alert-danger" style="display:none"></div>
          </form>`,
          footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="pr-ok">创建合并请求</button>`,
          onMount(root, close) {
            $('#pr-ok', root).onclick = async () => {
              try {
                const r = await api('POST', `/api/repos/${id}/pulls`, { title: $('#pr-title', root).value.trim(), description: $('#pr-desc', root).value.trim(), source_branch: $('#pr-src', root).value, target_branch: $('#pr-tgt', root).value });
                close(); toast('合并请求已创建，已通知管理员审核', 'ok');
                navigate(`#/repos/${id}/pulls/${r.pull_id}`);
              } catch (e) { const x = $('#pr-err', root); x.textContent = e.message; x.style.display = ''; }
            };
          }
        });
      };
    }
  });
}

const PR_STATUS_ICON = { open: 'pr', merged: 'merge', rejected: 'x', closed: 'x' };
async function pagePullDetail(id, pid) {
  let repo, d;
  try { repo = (await api('GET', `/api/repos/${id}`)).repo; d = (await api('GET', `/api/repos/${id}/pulls/${pid}`)).pull; }
  catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '合并请求' }); return; }
  const canReview = d.can_review, canMerge = d.can_merge;
  const kindTxt = { comment: ['评论', 'k-comment'], approve: ['审核通过', 'k-approve'], reject: ['驳回', 'k-reject'], merge: ['合并', 'k-merge'] };
  const eventsHtml = d.events.map(ev => `<div class="ev-item">${avatar(ev.author_display || ev.author_name, 'avatar-sm')}<div class="grow"><div class="row wrap" style="gap:6px"><b>${esc(ev.author_display || ev.author_name)}</b><span class="ev-kind ${kindTxt[ev.kind][1]}">${kindTxt[ev.kind][0]}</span><span class="muted small">${relTime(ev.created_at)}</span></div>${ev.body ? `<div style="margin-top:4px;white-space:pre-wrap">${esc(ev.body)}</div>` : ''}</div></div>`).join('');
  const filesHtml = (d.files_preview || []).length ? `<table class="table"><thead><tr><th>状态</th><th>文件</th><th>格式</th></tr></thead><tbody>${d.files_preview.map(f => `<tr><td><span class="st st-${f.status}">${f.status}</span></td><td class="mono small">${esc(f.path)}</td><td><span class="badge badge-outline">${esc(f.label)}</span></td></tr>`).join('')}</tbody></table>${d.file_count > d.files_preview.length ? `<div class="muted small" style="padding:8px 12px">仅显示前 ${d.files_preview.length} 个文件，共 ${d.file_count} 个</div>` : ''}` : '<div class="empty" style="padding:18px">源分支相对目标分支没有文件差异</div>';
  let actionBox = '';
  if (d.status === 'open') {
    actionBox = `<div class="card card-pad" style="margin-top:14px">
      <h3 style="font-size:14px;margin-bottom:8px">${icon('edit')} 发表评论 / 审核意见</h3>
      <textarea class="textarea" id="ev-body" rows="3" placeholder="填写评论内容；驳回时必须填写具体的修改意见…"></textarea>
      <div class="row wrap mt-1">
        <button class="btn" id="ev-comment">${icon('pr')} 发表评论</button>
        ${canReview ? `<button class="btn btn-success" id="ev-approve">${icon('check')} 审核通过</button><button class="btn btn-danger" id="ev-reject">${icon('x')} 驳回并说明意见</button>` : '<span class="muted small" style="margin-left:auto">审核与合并需要仓库管理员权限</span>'}
      </div></div>`;
  }
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'pulls')}
    <div class="row wrap mb-1"><a class="btn btn-sm btn-ghost" href="#/repos/${id}/pulls">${icon('arrowLeft')} 返回合并请求列表</a></div>
    <div class="card mb-2">
      <div class="card-body">
        <div class="row" style="align-items:flex-start;gap:12px">
          <span class="pr-icon ${d.status}" style="width:40px;height:40px">${icon(PR_STATUS_ICON[d.status])}</span>
          <div class="grow">
            <h2 style="font-size:19px">${esc(d.title)} <span class="muted">#${d.id}</span> ${statusBadge(d.status)}</h2>
            <div class="muted small mt-1">${avatar(d.author_display, 'avatar-sm')} <b>${esc(d.author_display)}</b> 请求将 <span class="branch-pill">${esc(d.source_branch)}</span> 合并到 <span class="branch-pill">${esc(d.target_branch)}</span> · 创建于 ${fmtTime(d.created_at)}</div>
            ${d.description ? `<div class="md mt-1" style="font-size:13.5px">${esc(d.description).replace(/\n/g, '<br>')}</div>` : ''}
            ${d.status === 'merged' ? `<div class="alert alert-success" style="margin-top:10px;margin-bottom:0">${icon('merge')} ${esc(d.merged_by_name || '管理员')} 已于 ${fmtTime(d.merged_at)} 合并，合并提交 ${shaLink(id, d.merge_sha)}。</div>` : ''}
            ${d.status === 'rejected' ? `<div class="alert alert-danger" style="margin-top:10px;margin-bottom:0">审核意见：${esc(d.review_note || '被驳回')}</div>` : ''}
            ${d.status === 'closed' ? `<div class="alert alert-info" style="margin-top:10px;margin-bottom:0">该合并请求已由发起人或管理员关闭。</div>` : ''}
            ${d.status === 'open' && d.approved ? `<div class="alert alert-success" style="margin-top:10px;margin-bottom:0">${icon('check')} 已通过管理员审核，可以合并入目标分支。</div>` : ''}
          </div>
        </div>
      </div>
    </div>
    <div style="display:grid;grid-template-columns:1.25fr .75fr;gap:16px" class="pr-cols">
      <div>
        <div class="card">
          <div class="card-head"><h3>变更文件 <span class="badge">${d.file_count != null ? d.file_count : (d.files_preview || []).length}</span></h3>
            ${d.status === 'open' && d.base_sha ? `<a class="btn btn-sm btn-soft" href="#/repos/${id}/compare${qs({ base: d.base_sha, head: d.source_head })}">${icon('compare')} 查看完整差异</a>` : ''}</div>
          ${d.status === 'open' ? `<div style="padding:10px 15px;border-bottom:1px solid var(--border);display:flex;gap:14px;flex-wrap:wrap" class="small muted">
            <span>目标分支头：${shaLink(id, d.target_head)}</span><span>源分支头：${shaLink(id, d.source_head)}</span>${d.base_sha ? `<span>共同祖先：${shaLink(id, d.base_sha)}</span>` : ''}
            ${d.changes_summary ? `<span><span class="plus">+${d.changes_summary.added}</span> 新增 · <span style="color:#b45309;font-weight:700">~${d.changes_summary.modified}</span> 修改 · <span class="minus">−${d.changes_summary.removed}</span> 删除</span>` : ''}</div>` : ''}
          <div style="overflow-x:auto">${filesHtml}</div>
        </div>
        <div class="card" style="margin-top:16px">
          <div class="card-head"><h3>讨论与审核记录 <span class="badge">${d.events.length}</span></h3></div>
          <div class="card-body" style="padding:8px 18px 14px">${eventsHtml || '<div class="muted small" style="padding:8px 0">暂无记录</div>'}</div>
        </div>
        ${actionBox}
      </div>
      <div>
        <div class="card card-pad">
          <h3 style="font-size:14px;margin-bottom:10px">合并操作</h3>
          ${d.status === 'open' ? `
            ${canMerge ? `<button class="btn btn-primary btn-block btn-lg" id="btn-merge" ${!d.approved ? 'disabled title="需先由管理员审核通过"' : ''}>${icon('merge')} 合并入 ${esc(d.target_branch)}</button>
              <div class="muted small mt-1">${d.approved ? '合并将通过共同祖先进行三方合并，并生成一条合并提交；若同一文件两侧修改不同则拒绝自动合并。' : '需要先由仓库管理员点击“审核通过”后才能合并。'}</div>` : `<div class="alert alert-info" style="margin-bottom:8px">你当前不是仓库管理员，不能审核或合并。</div>`}
            ${(d.is_author || repo.access.admin) ? `<button class="btn btn-danger btn-block" id="btn-close-pr" style="margin-top:10px">${icon('x')} 关闭此合并请求</button>` : ''}
          ` : `<div class="muted small">该合并请求已结束（${statusBadge(d.status)}）。</div>`}
        </div>
        <div class="card card-pad" style="margin-top:14px">
          <h3 style="font-size:14px;margin-bottom:8px">流程说明</h3>
          <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.9">
            <li>成员在独立分支上修改文档并提交；</li>
            <li>填写说明发起合并请求，系统自动计算与目标分支的差异；</li>
            <li>管理员发表意见、通过或驳回；</li>
            <li>审核通过后由管理员执行三方合并，生成合并提交；</li>
            <li>相关成员收到站内通知。</li>
          </ol>
        </div>
      </div>
    </div>
    <style>@media(max-width:980px){.pr-cols{grid-template-columns:1fr !important}}</style>`;
  await renderPage({
    nav: 'repos', title: `合并请求 #${d.id}`,
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: '合并请求', href: `#/repos/${id}/pulls` }, { label: '#' + d.id }]),
    html,
    onMount(el) {
      const sendEvent = async (kind) => {
        const body = $('#ev-body', el).value.trim();
        if (kind !== 'comment' && !body && kind === 'reject') { toast('驳回时请填写修改意见', 'err'); return; }
        try { await api('POST', `/api/repos/${id}/pulls/${pid}/events`, { kind, body }); toast('已提交', 'ok'); pagePullDetail(id, pid); } catch (e) { toastErr(e); }
      };
      const c = $('#ev-comment', el); if (c) c.onclick = () => sendEvent('comment');
      const a = $('#ev-approve', el); if (a) a.onclick = () => sendEvent('approve');
      const r = $('#ev-reject', el); if (r) r.onclick = () => sendEvent('reject');
      const m = $('#btn-merge', el);
      if (m) m.onclick = async () => {
        if (!(await confirmDialog('合并请求', `确定把 <b>${esc(d.source_branch)}</b> 合并入 <b>${esc(d.target_branch)}</b> 吗？将生成一条合并提交。`, '确认合并', false))) return;
        try { const res = await api('POST', `/api/repos/${id}/pulls/${pid}/merge`, {}); toast('合并成功：' + res.merge_sha.slice(0, 8), 'ok'); pagePullDetail(id, pid); }
        catch (e) { toast(e.message + (e.data && e.data.conflicts ? '：' + e.data.conflicts.join('、') : ''), 'err'); }
      };
      const cl = $('#btn-close-pr', el);
      if (cl) cl.onclick = async () => {
        if (!(await confirmDialog('关闭合并请求', '关闭后该请求不再处于待审核状态，不可重新打开。', '关闭', true))) return;
        try { await api('POST', `/api/repos/${id}/pulls/${pid}/close`, {}); toast('已关闭', 'ok'); pagePullDetail(id, pid); } catch (e) { toastErr(e); }
      };
    }
  });
}

/* ============================================================
 * 分支与标签
 * ============================================================ */
async function pageBranches(id) {
  let repo, commits;
  try {
    repo = (await api('GET', `/api/repos/${id}`)).repo;
    commits = (await api('GET', `/api/repos/${id}/commits` + qs({ ref: repo.default_branch, per_page: 50 }))).commits;
  } catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '分支与标签' }); return; }
  const canWrite = repo.access && repo.access.write, canAdmin = repo.access && repo.access.admin;
  const refOptions = (sel) => repo.branches.filter(b => b.head_sha).map(b => `<option value="${esc(b.name)}" ${b.name === sel ? 'selected' : ''}>分支 · ${esc(b.name)}（${b.head_sha.slice(0, 8)}）</option>`).join('') +
    `<optgroup label="历史提交">${commits.map(c => `<option value="${c.sha}" ${c.sha === sel ? 'selected' : ''}>${c.short} · ${esc(c.message.slice(0, 30))}</option>`).join('')}</optgroup>`;
  const branchRows = repo.branches.map(b => `<tr>
    <td><div class="row" style="gap:7px">${icon('branch')}<b class="mono">${esc(b.name)}</b>${b.is_default ? '<span class="badge badge-blue">默认分支</span>' : ''}</div></td>
    <td>${b.commit ? `<a class="sha-pill" href="#/repos/${id}/commit/${b.commit.sha}">${esc(b.commit.short)}</a> <span class="muted small">${esc(b.commit.message)}</span>` : '<span class="muted small">暂无提交</span>'}</td>
    <td class="muted small nowrap">${b.commit ? esc(b.commit.author_name) + ' · ' + relTime(b.commit.created_at) : '—'}</td>
    <td class="right nowrap">
      <a class="btn btn-sm btn-ghost" href="#/repos/${id}/tree${qs({ ref: b.name })}">浏览</a>
      <a class="btn btn-sm btn-ghost" href="#/repos/${id}/commits${qs({ ref: b.name })}">提交</a>
      ${!b.is_default && canWrite ? `<button class="btn btn-sm btn-danger" data-del-branch="${esc(b.name)}">删除</button>` : ''}
    </td></tr>`).join('');
  const tagRows = (repo.tags || []).map(t => `<tr>
    <td><div class="row" style="gap:7px">${icon('tag')}<b class="mono">${esc(t.name)}</b></div></td>
    <td>${shaLink(id, t.commit_sha)}</td><td class="muted small">${esc(t.message || '—')}</td>
    <td class="muted small nowrap">${esc(t.created_by_name || '—')} · ${fmtTime(t.created_at).slice(0, 10)}</td>
    <td class="right nowrap"><a class="btn btn-sm btn-ghost" href="#/repos/${id}/tree${qs({ ref: t.commit_sha })}">浏览</a>${canAdmin ? `<button class="btn btn-sm btn-danger" data-del-tag="${esc(t.name)}">删除</button>` : ''}</td></tr>`).join('');
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'branches')}
    <div class="section-title" style="margin-top:0">${icon('branch')} 分支 <span class="badge">${repo.branches.length}</span></div>
    <div class="card">
      <div style="overflow-x:auto"><table class="table"><thead><tr><th>分支</th><th>最新提交</th><th>更新</th><th></th></tr></thead><tbody>${branchRows}</tbody></table></div>
      ${canWrite ? `<div class="card-body" style="border-top:1px solid var(--border)"><form id="new-branch-form" class="form-inline">
        <div class="field"><label>新分支名称</label><input class="input mono" id="nb-name" placeholder="例如：feature/doc-update" required></div>
        <div class="field" style="flex:1.4"><label>起点（分支或历史提交）</label><select class="select" id="nb-from">${refOptions(repo.default_branch)}</select></div>
        <button class="btn btn-primary" type="submit">${icon('plus')} 创建分支</button>
      </form><div class="hint mt-1">分支用于隔离修改：在分支上提交后，可发起合并请求由管理员审核后并入默认分支。</div></div>` : ''}
    </div>
    <div class="section-title">${icon('tag')} 标签 <span class="badge">${(repo.tags || []).length}</span></div>
    <div class="card">
      ${tagRows ? `<div style="overflow-x:auto"><table class="table"><thead><tr><th>标签</th><th>指向提交</th><th>说明</th><th>创建人 / 时间</th><th></th></tr></thead><tbody>${tagRows}</tbody></table></div>` : '<div class="empty" style="padding:24px"><div class="em-icon">🏷️</div><h4>还没有标签</h4><p>为重要版本打标签（如 v1.0），便于快速定位里程碑版本。</p></div>'}
      ${canWrite ? `<div class="card-body" style="border-top:1px solid var(--border)"><form id="new-tag-form" class="form-inline">
        <div class="field"><label>标签名</label><input class="input mono" id="nt-name" placeholder="例如：v1.0" required></div>
        <div class="field" style="flex:1.4"><label>指向版本</label><select class="select" id="nt-ref">${refOptions(repo.default_branch)}</select></div>
        <div class="field" style="flex:1.2"><label>标签说明</label><input class="input" id="nt-msg" placeholder="例如：第一版里程碑"></div>
        <button class="btn btn-primary" type="submit">${icon('plus')} 创建标签</button>
      </form></div>` : ''}
    </div>`;
  await renderPage({
    nav: 'repos', title: `${repo.name} · 分支与标签`,
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: '分支与标签' }]),
    html,
    onMount(el) {
      const nf = $('#new-branch-form', el);
      if (nf) nf.onsubmit = async e => {
        e.preventDefault();
        try { await api('POST', `/api/repos/${id}/branches`, { name: $('#nb-name', el).value.trim(), from: $('#nb-from', el).value }); toast('分支已创建', 'ok'); pageBranches(id); }
        catch (err) { toastErr(err); }
      };
      $$('[data-del-branch]', el).forEach(b => b.onclick = async () => {
        if (!(await confirmDialog('删除分支', `确定删除分支 <b>${esc(b.dataset.delBranch)}</b> 吗？分支上的提交记录仍会保留在仓库对象库中。`, '删除分支', true))) return;
        try { await api('DELETE', `/api/repos/${id}/branches/${encodeURIComponent(b.dataset.delBranch)}`); toast('分支已删除', 'ok'); pageBranches(id); } catch (err) { toastErr(err); }
      });
      const tf = $('#new-tag-form', el);
      if (tf) tf.onsubmit = async e => {
        e.preventDefault();
        try { await api('POST', `/api/repos/${id}/tags`, { name: $('#nt-name', el).value.trim(), commit: $('#nt-ref', el).value, message: $('#nt-msg', el).value.trim() }); toast('标签已创建', 'ok'); pageBranches(id); }
        catch (err) { toastErr(err); }
      };
      $$('[data-del-tag]', el).forEach(b => b.onclick = async () => {
        if (!(await confirmDialog('删除标签', `确定删除标签 <b>${esc(b.dataset.delTag)}</b> 吗？`, '删除', true))) return;
        try { await api('DELETE', `/api/repos/${id}/tags/${encodeURIComponent(b.dataset.delTag)}`); toast('标签已删除', 'ok'); pageBranches(id); } catch (err) { toastErr(err); }
      });
    }
  });
}

/* ============================================================
 * 仓库设置（基本信息 / 成员 / 分享 / 危险操作）
 * ============================================================ */
async function pageSettings(id) {
  let repo, shares = { shares: [] };
  try {
    repo = (await api('GET', `/api/repos/${id}`)).repo;
    if (repo.access.admin) shares = await api('GET', `/api/repos/${id}/shares`);
  } catch (e) { await renderPage({ nav: 'repos', html: errorHtml(e), title: '仓库设置' }); return; }
  const canAdmin = repo.access && repo.access.admin;
  const canWrite = repo.access && repo.access.write;
  const memberRows = (repo.members || []).map(m => `<tr>
    <td><div class="row">${avatar(m.display_name || m.username)}<div><div class="strong">${esc(m.display_name || m.username)}</div><div class="muted small">@${esc(m.username)}</div></div></div></td>
    <td>${canAdmin ? `<select class="select" data-mrole="${m.user_id}" style="width:auto;height:30px">${['admin', 'developer', 'readonly'].map(r => `<option value="${r}" ${m.role === r ? 'selected' : ''}>${ROLE_TXT[r]}</option>`).join('')}</select>` : `<span class="badge badge-outline">${ROLE_TXT[m.role] || m.role}</span>`}</td>
    <td class="muted small">${fmtTime(m.added_at)}</td>
    <td class="right">${canAdmin ? `<button class="btn btn-sm btn-danger" data-mremove="${m.user_id}" data-name="${esc(m.username)}">移除</button>` : ''}</td></tr>`).join('');
  const shareRows = (shares.shares || []).map(s => {
    const url = location.origin + s.url; const expired = s.expires_at && s.expires_at < new Date().toISOString().slice(0, 19) + 'Z';
    return `<tr style="${s.revoked ? 'opacity:.55' : ''}">
      <td><div class="strong">${s.path ? '单文档：' + esc(s.path) : '整个仓库'}</div><div class="muted small mono">${esc(url)}</div></td>
      <td><span class="badge ${s.permission === 'download' ? 'badge-teal' : 'badge-blue'}">${s.permission === 'download' ? '可下载' : '仅在线查看'}</span></td>
      <td class="small ${expired ? 'muted' : ''}">${s.expires_at ? (expired ? '已过期 ' : '') + fmtTime(s.expires_at) : '永久有效'}</td>
      <td class="muted small nowrap">${esc(s.created_by_name || '—')} · ${relTime(s.created_at)}</td>
      <td class="right nowrap">
        ${!s.revoked ? `<button class="btn btn-sm btn-ghost" data-copy="${esc(url)}">复制</button><a class="btn btn-sm btn-ghost" href="${esc(s.url)}" target="_blank">打开</a><button class="btn btn-sm btn-danger" data-revoke-share="${s.id}">撤销</button>` : '<span class="badge badge-slate">已撤销</span>'}
      </td></tr>`;
  }).join('');
  const html = `
    ${repoHeadHtml(repo)}
    ${repoTabs(repo, 'settings')}
    <div class="section-title" style="margin-top:0">${icon('settings')} 基本信息</div>
    <div class="card" style="max-width:860px;margin-bottom:6px"><div class="card-body">
      <form id="repo-basic-form">
        <div class="field"><label>仓库名称</label><input class="input" id="rb-name" value="${esc(repo.name)}" ${canAdmin ? '' : 'disabled'}></div>
        <div class="field"><label>仓库描述</label><textarea class="textarea" id="rb-desc" rows="2" ${canAdmin ? '' : 'disabled'}>${esc(repo.description || '')}</textarea></div>
        <div class="form-row">
          <div class="field"><label>可见性</label><select class="select" id="rb-vis" ${canAdmin ? '' : 'disabled'}>
            <option value="private" ${repo.visibility === 'private' ? 'selected' : ''}>私有 · 仅仓库成员与组织成员可访问</option>
            <option value="internal" ${repo.visibility === 'internal' ? 'selected' : ''}>内部可见 · 任意登录用户可查看</option>
            <option value="public" ${repo.visibility === 'public' ? 'selected' : ''}>公开 · 所有人可浏览（含分享链接）</option></select></div>
          <div class="field"><label>默认分支</label><select class="select" id="rb-branch" ${canAdmin ? '' : 'disabled'}>${repo.branches.map(b => `<option value="${esc(b.name)}" ${b.name === repo.default_branch ? 'selected' : ''}>${esc(b.name)}</option>`).join('')}</select></div>
        </div>
        <label class="row small" style="gap:6px"><input type="checkbox" id="rb-archived" ${repo.archived ? 'checked' : ''} ${canAdmin ? '' : 'disabled'}> 归档此仓库（归档后默认列表不再显示，不再活跃维护）</label>
        ${canAdmin ? `<div class="mt-2"><button class="btn btn-primary" type="submit">${icon('check')} 保存设置</button></div>` : '<div class="muted small mt-1">只有仓库管理员可以修改设置。</div>'}
      </form></div></div>

    <div class="section-title">${icon('user')} 仓库成员 <span class="badge">${(repo.members || []).length}</span></div>
    <div class="card" style="max-width:980px">
      ${memberRows ? `<div class="perm-table-wrap"><table class="table"><thead><tr><th>成员</th><th>角色</th><th>加入时间</th><th></th></tr></thead><tbody>${memberRows}</tbody></table></div>` : '<div class="empty" style="padding:22px"><p>还没有单独邀请的仓库成员。组织成员默认拥有其组织角色对应的仓库权限。</p></div>'}
      ${canAdmin ? `<div class="card-body" style="border-top:1px solid var(--border)"><form id="add-rm-form" class="form-inline">
        <div class="field"><label>用户名</label><input class="input" id="rm-user" placeholder="输入要邀请的用户名" required></div>
        <div class="field" style="max-width:180px"><label>角色</label><select class="select" id="rm-role"><option value="developer">开发者</option><option value="readonly">只读成员</option><option value="admin">管理员</option></select></div>
        <button class="btn btn-primary" type="submit">${icon('plus')} 邀请成员</button>
      </form></div>` : ''}
    </div>

    ${canAdmin ? `
    <div class="section-title">${icon('share')} 分享链接 <span class="badge">${(shares.shares || []).filter(s => !s.revoked).length} 个有效</span></div>
    <div class="card" style="max-width:1100px">
      ${shareRows ? `<div class="perm-table-wrap"><table class="table"><thead><tr><th>分享范围 / 链接</th><th>权限</th><th>有效期</th><th>创建</th><th></th></tr></thead><tbody>${shareRows}</tbody></table></div>` : '<div class="empty" style="padding:22px"><p>还没有分享链接。可以为整个仓库或单个文档生成只读分享链接，并设置有效期与是否允许下载。</p></div>'}
      <div class="card-body" style="border-top:1px solid var(--border)"><form id="new-share-form" class="form-inline">
        <div class="field"><label>文档路径（留空分享整个仓库）</label><input class="input mono" id="ns-path" placeholder="例如：说明文档/项目说明.md"></div>
        <div class="field" style="max-width:200px"><label>权限</label><select class="select" id="ns-perm"><option value="read">仅在线查看</option><option value="download">允许下载原文件</option></select></div>
        <div class="field" style="max-width:130px"><label>有效期</label><select class="select" id="ns-days"><option value="1">1 天</option><option value="7" selected>7 天</option><option value="30">30 天</option><option value="0">永久</option></select></div>
        <button class="btn btn-primary" type="submit">${icon('share')} 生成链接</button>
      </form></div>
    </div>` : ''}

    ${canAdmin ? `
    <div class="section-title" style="color:var(--red)">${icon('warn')} 危险操作</div>
    <div class="card" style="max-width:980px;border-color:#fecaca"><div class="card-body row between wrap">
      <div><div class="strong">删除此仓库</div><div class="muted small">删除后仓库进入回收站并保留 30 天，期间可由管理员恢复；超过保留期自动清理。历史版本、分支、标签、评论与分享链接将一并移除。</div></div>
      <button class="btn btn-danger-solid" id="btn-del-repo">${icon('trash')} 删除仓库</button>
    </div></div>` : ''}
  `;
  await renderPage({
    nav: 'repos', title: `${repo.name} · 设置`,
    crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: repo.name, href: `#/repos/${id}/tree` }, { label: '设置' }]),
    html,
    onMount(el) {
      $('#repo-basic-form', el).onsubmit = async e => {
        e.preventDefault();
        try {
          await api('PATCH', `/api/repos/${id}`, { name: $('#rb-name', el).value.trim(), description: $('#rb-desc', el).value.trim(), visibility: $('#rb-vis', el).value, default_branch: $('#rb-branch', el).value, archived: $('#rb-archived', el).checked });
          toast('设置已保存', 'ok'); pageSettings(id);
        } catch (err) { toastErr(err); }
      };
      const af = $('#add-rm-form', el);
      if (af) af.onsubmit = async e => {
        e.preventDefault();
        try { await api('POST', `/api/repos/${id}/members`, { username: $('#rm-user', el).value.trim(), role: $('#rm-role', el).value }); toast('成员已邀请', 'ok'); pageSettings(id); }
        catch (err) { toastErr(err); }
      };
      $$('[data-mrole]', el).forEach(s => s.onchange = async () => {
        try { await api('PUT', `/api/repos/${id}/members/${s.dataset.mrole}`, { role: s.value }); toast('角色已更新', 'ok'); } catch (err) { toastErr(err); pageSettings(id); }
      });
      $$('[data-mremove]', el).forEach(b => b.onclick = async () => {
        if (!(await confirmDialog('移除成员', `确定把 <b>${esc(b.dataset.name)}</b> 移出仓库吗？`, '移除', true))) return;
        try { await api('DELETE', `/api/repos/${id}/members/${b.dataset.mremove}`); toast('已移除', 'ok'); pageSettings(id); } catch (err) { toastErr(err); }
      });
      const sf = $('#new-share-form', el);
      if (sf) sf.onsubmit = async e => {
        e.preventDefault();
        try {
          const r = await api('POST', `/api/repos/${id}/shares`, { path: $('#ns-path', el).value.trim() || undefined, permission: $('#ns-perm', el).value, expires_days: Number($('#ns-days', el).value) || undefined });
          toast('分享链接已生成', 'ok'); pageSettings(id);
          setTimeout(() => navigator.clipboard.writeText(location.origin + r.url).then(() => toast('链接已复制到剪贴板', 'ok')).catch(() => {}), 200);
        } catch (err) { toastErr(err); }
      };
      $$('[data-revoke-share]', el).forEach(b => b.onclick = async () => {
        if (!(await confirmDialog('撤销分享链接', '撤销后该链接立即失效。', '撤销', true))) return;
        try { await api('DELETE', `/api/shares/${b.dataset.revokeShare}`); toast('已撤销', 'ok'); pageSettings(id); } catch (err) { toastErr(err); }
      });
      const db = $('#btn-del-repo', el);
      if (db) db.onclick = async () => {
        if (!(await confirmDialog('删除仓库', `将把 <b>${esc(repo.owner_name)}/${esc(repo.name)}</b> 移入回收站（保留 30 天，可恢复）。`, '删除仓库', true))) return;
        try { await api('DELETE', `/api/repos/${id}`); toast('仓库已移入回收站', 'ok'); navigate('#/trash'); } catch (err) { toastErr(err); }
      };
    }
  });
}
