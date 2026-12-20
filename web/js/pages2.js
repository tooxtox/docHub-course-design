/* ============================================================
 * DocHub 前端：管理后台 + 只读分享页
 * ============================================================ */
'use strict';

const ADMIN_TABS = [
  ['overview', '运行总览', 'home'],
  ['users', '用户管理', 'user'],
  ['repos', '仓库管理', 'repo'],
  ['logs', '审计日志', 'log'],
  ['backups', '备份与维护', 'db'],
];

function uptimeTxt(sec) {
  sec = Number(sec || 0);
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  if (d) return `${d} 天 ${h} 小时 ${m} 分`;
  if (h) return `${h} 小时 ${m} 分`;
  return `${m} 分 ${sec % 60} 秒`;
}

function barRow(label, value, max, rightTxt) {
  const pct = max > 0 ? Math.max(2, Math.round(value / max * 100)) : 0;
  return `<div class="bar-row"><span class="bl" title="${esc(label)}">${esc(label)}</span><span class="bt"><span class="bf" style="width:${pct}%"></span></span><span class="bv">${esc(rightTxt)}</span></div>`;
}

/* ============================================================
 * 管理后台
 * ============================================================ */
async function pageAdmin(query) {
  const tab = ADMIN_TABS.some(t => t[0] === query.tab) ? query.tab : 'overview';
  let body = '', mount = null;
  if (tab === 'overview') ({ html: body, mount } = await adminOverview());
  else if (tab === 'users') ({ html: body, mount } = await adminUsers(query));
  else if (tab === 'repos') ({ html: body, mount } = await adminRepos());
  else if (tab === 'logs') ({ html: body, mount } = await adminLogs(query));
  else ({ html: body, mount } = await adminBackups());

  const html = `
  <div class="page-head"><div><div class="page-title">${icon('shield')} 管理后台</div>
    <div class="page-desc">系统运行状态、用户与仓库治理、审计日志追踪、备份恢复与对象存储维护。</div></div>
    <div class="row"><span class="badge badge-outline">管理员 · ${esc((App.user && App.user.username) || '')}</span></div></div>
  <div class="tabs">${ADMIN_TABS.map(t => `<a class="tab ${tab === t[0] ? 'active' : ''}" href="#/admin?tab=${t[0]}">${icon(t[2])} ${t[1]}</a>`).join('')}</div>
  <div id="admin-body">${body}</div>`;

  await renderPage({
    nav: 'admin', title: '管理后台', crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: '管理后台' }, { label: ADMIN_TABS.find(t => t[0] === tab)[1] }]),
    html,
    onMount(el) { if (mount) mount($('#admin-body', el) || el); }
  });
}

/* ---------------- 后台：运行总览 ---------------- */
async function adminOverview() {
  const [st, sy] = await Promise.all([api('GET', '/api/admin/stats'), api('GET', '/api/admin/system')]);
  const s = st.stats;
  const fmtMax = Math.max(1, ...s.formats.map(f => f.count));
  const fmtRows = s.formats.length
    ? s.formats.map(f => barRow(f.label || f.format, f.count, fmtMax, `${f.count} 个 · ${fmtSize(f.bytes)}`)).join('')
    : '<div class="muted small">暂无文件数据</div>';
  const html = `
  <div class="stat-grid">
    <div class="stat"><div class="k">注册用户</div><div class="v">${s.users}</div><div class="d">近 7 天活跃 ${s.active_users_7d} 人</div><div class="ic">${icon('user')}</div></div>
    <div class="stat teal"><div class="k">有效仓库</div><div class="v">${s.repos_active}</div><div class="d">回收站中 ${s.repos_deleted} 个</div><div class="ic">${icon('repo')}</div></div>
    <div class="stat amber"><div class="k">提交总数</div><div class="v">${s.commits}</div><div class="d">近 7 天 ${s.commits_7d} 次提交 · ${s.pushes_7d} 次推送</div><div class="ic">${icon('commit')}</div></div>
    <div class="stat purple"><div class="k">对象存储</div><div class="v">${fmtSize(s.storage_disk)}</div><div class="d">${s.objects} 个对象 · 去重节省 ${fmtSize(s.dedup_saved)}</div><div class="ic">${icon('db')}</div></div>
  </div>
  <div class="settings-grid" style="grid-template-columns:1fr 1fr">
    <div class="card"><div class="card-head"><h3>${icon('file')} 文档格式分布</h3><span class="muted small">按各仓库默认分支当前快照统计</span></div>
      <div class="card-body">${fmtRows}</div></div>
    <div class="card"><div class="card-head"><h3>${icon('cpu')} 系统运行状态</h3><span class="badge badge-green">运行中</span></div>
      <div class="card-body"><div class="kv-list">
        <div class="kv-row"><span class="k">服务端版本</span><span class="v">DocHub v${esc(sy.version)}</span></div>
        <div class="kv-row"><span class="k">桌面客户端版本</span><span class="v">v${esc(sy.client_version)}</span></div>
        <div class="kv-row"><span class="k">运行时长</span><span class="v">${uptimeTxt(sy.uptime)}</span></div>
        <div class="kv-row"><span class="k">启动时间</span><span class="v">${esc(sy.started_at)}</span></div>
        <div class="kv-row"><span class="k">数据库大小</span><span class="v">${fmtSize(sy.db_size)}</span></div>
        <div class="kv-row"><span class="k">对象目录占用</span><span class="v">${fmtSize(sy.disk)}</span></div>
        <div class="kv-row"><span class="k">数据目录</span><span class="v mono" style="font-size:11.5px">${esc(sy.data_dir)}</span></div>
        <div class="kv-row"><span class="k">自动备份间隔</span><span class="v">每 ${s.backup_interval_hours} 小时</span></div>
        <div class="kv-row"><span class="k">最近备份</span><span class="v">${s.last_backup_at ? fmtTime(s.last_backup_at) : '尚未备份'}</span></div>
      </div></div></div>
  </div>
  <div class="section-title">${icon('repo')} 仓库占用排行</div>
  <div class="card"><div class="perm-table-wrap"><table class="table"><thead><tr><th>仓库</th><th>可见性</th><th>文件数</th><th>提交数</th><th>当前快照大小</th><th></th></tr></thead><tbody>
    ${s.repo_usage.length ? s.repo_usage.map(r => `<tr>
      <td><div class="row"><span class="repo-icon">${icon('repo')}</span><div class="strong">${esc(r.owner_name)} / ${esc(r.name)}</div></div></td>
      <td>${visBadge(r.visibility)}</td><td>${r.files}</td><td>${r.commits}</td><td>${fmtSize(r.size)}</td>
      <td class="right"><a class="btn btn-sm btn-ghost" href="#/repos/${r.id}/tree">查看 ${icon('chevron')}</a></td></tr>`).join('')
      : '<tr><td colspan="6" class="muted center">暂无仓库</td></tr>'}
  </tbody></table></div></div>
  <div class="section-title">${icon('commit')} 最近提交</div>
  <div class="card">${s.recent_commits.length ? s.recent_commits.map(c => `
    <div class="commit-card"><div class="grow">
      <div class="cc-title"><a href="#/repos/${c.repo_id}/commit/${esc(c.sha)}">${esc(c.message || '（无提交说明）')}</a></div>
      <div class="cc-meta"><span class="badge badge-outline">${esc(c.repo_name)}</span><span>${esc(c.author_name)}</span><span class="sha-pill">${esc(c.short || c.sha.slice(0, 8))}</span><span>${fmtTime(c.created_at)}</span></div>
    </div></div>`).join('') : '<div class="empty"><p>暂无提交记录</p></div>'}</div>
  `;
  return { html, mount: null };
}

/* ---------------- 后台：用户管理 ---------------- */
async function adminUsers(query) {
  const q = query.q || '';
  const d = await api('GET', '/api/admin/users' + qs({ q }));
  const rows = d.users.map(u => `<tr>
    <td><div class="row">${avatar(u.display_name || u.username)}<div><div class="strong">${esc(u.display_name || u.username)}</div><div class="muted small">@${esc(u.username)}${u.email ? ' · ' + esc(u.email) : ''}</div></div></div></td>
    <td>${u.is_admin ? '<span class="badge badge-purple">系统管理员</span>' : '<span class="badge badge-slate">普通用户</span>'}</td>
    <td>${u.repo_count}</td><td>${u.commit_count}</td>
    <td class="muted small">${fmtTime(u.created_at)}</td>
    <td class="muted small">${u.last_login_at ? relTime(u.last_login_at) : '从未登录'}</td>
    <td class="right nowrap">
      <button class="btn btn-sm" data-toggle-admin="${u.id}" data-val="${u.is_admin ? 0 : 1}" data-name="${esc(u.username)}">${u.is_admin ? '取消管理员' : '设为管理员'}</button>
      <button class="btn btn-sm btn-danger" data-reset-pw="${u.id}" data-name="${esc(u.username)}">重置密码</button>
    </td></tr>`).join('');
  const html = `
  <div class="card"><div class="card-head"><h3>${icon('user')} 用户列表 <span class="badge">${d.users.length}</span></h3>
    <form id="admin-user-form" class="row"><input class="input" id="admin-user-q" placeholder="按用户名或姓名搜索" value="${esc(q)}" style="width:220px"><button class="btn btn-sm" type="submit">${icon('search')} 搜索</button>${q ? `<a class="btn btn-sm btn-ghost" href="#/admin?tab=users">清除</a>` : ''}</form></div>
    <div class="perm-table-wrap"><table class="table"><thead><tr><th>用户</th><th>角色</th><th>个人仓库</th><th>提交数</th><th>注册时间</th><th>最近登录</th><th></th></tr></thead>
    <tbody>${rows || '<tr><td colspan="7" class="muted center">没有匹配的用户</td></tr>'}</tbody></table></div>
    <div class="card-body muted small" style="border-top:1px solid var(--border)">管理员可调整用户的管理员身份或重置其密码；重置密码后该用户所有已登录会话将立即失效，需要重新登录。</div></div>`;
  const mount = el => {
    $('#admin-user-form', el).onsubmit = e => { e.preventDefault(); navigate('#/admin' + qs({ tab: 'users', q: $('#admin-user-q', el).value.trim() })); };
    $$('[data-toggle-admin]', el).forEach(b => b.onclick = async () => {
      const on = b.dataset.val === '1';
      if (!(await confirmDialog(on ? '设为系统管理员' : '取消管理员身份', `确定${on ? '授予' : '取消'} <b>${esc(b.dataset.name)}</b> 的系统管理员权限吗？`, '确定'))) return;
      try { await api('PUT', '/api/admin/users/' + b.dataset.toggleAdmin, { is_admin: on }); toast('已更新', 'ok'); pageAdmin({ tab: 'users', q }); } catch (err) { toastErr(err); }
    });
    $$('[data-reset-pw]', el).forEach(b => b.onclick = () => openModal({
      title: '重置用户密码 · ' + b.dataset.name,
      body: `<div class="field"><label>新密码（至少 6 位）</label><input class="input" type="password" id="rp-pw" placeholder="请输入新密码"></div><div class="hint muted small">重置后该用户的全部登录令牌会立即失效。</div>`,
      footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="rp-ok">确认重置</button>`,
      onMount(root, close) {
        $('#rp-ok', root).onclick = async () => {
          try { await api('PUT', '/api/admin/users/' + b.dataset.resetPw, { reset_password: $('#rp-pw', root).value }); close(); toast('密码已重置', 'ok'); }
          catch (err) { toastErr(err); }
        };
      }
    }));
  };
  return { html, mount };
}

/* ---------------- 后台：仓库管理 ---------------- */
async function adminRepos() {
  const d = await api('GET', '/api/admin/repos');
  const rows = d.repos.map(r => `<tr>
    <td><div class="row"><span class="repo-icon">${icon(r.owner_type === 'org' ? 'org' : 'repo')}</span><div><div class="strong">${esc(r.owner_name)} / ${esc(r.name)}</div><div class="muted small">${esc(r.description || '')}</div></div></div></td>
    <td>${visBadge(r.visibility)}</td><td>${r.commit_count}</td><td>${r.file_count}</td><td>${fmtSize(r.size)}</td>
    <td class="muted small">${fmtTime(r.updated_at)}</td>
    <td>${r.deleted ? '<span class="badge badge-red">回收站</span>' : '<span class="badge badge-green">正常</span>'}</td>
    <td class="right nowrap">${r.deleted ? '' : `<a class="btn btn-sm btn-ghost" href="#/repos/${r.id}/tree">查看</a>`}<button class="btn btn-sm btn-danger" data-admin-purge="${r.id}" data-name="${esc(r.owner_name + '/' + r.name)}">彻底删除</button></td></tr>`).join('');
  const html = `
  <div class="card"><div class="card-head"><h3>${icon('repo')} 全部仓库 <span class="badge">${d.repos.length}</span></h3><span class="muted small">包含回收站中的仓库</span></div>
    <div class="perm-table-wrap"><table class="table"><thead><tr><th>仓库</th><th>可见性</th><th>提交数</th><th>文件数</th><th>当前快照</th><th>更新时间</th><th>状态</th><th></th></tr></thead>
    <tbody>${rows || '<tr><td colspan="8" class="muted center">暂无仓库</td></tr>'}</tbody></table></div>
    <div class="card-body muted small" style="border-top:1px solid var(--border)">“彻底删除”会永久移除仓库及其全部提交历史、分支、标签、评论、分享链接与回收站记录，不可恢复；请谨慎操作。</div></div>`;
  const mount = el => {
    $$('[data-admin-purge]', el).forEach(b => b.onclick = async () => {
      if (!(await confirmDialog('彻底删除仓库', `将永久删除 <b>${esc(b.dataset.name)}</b> 及其全部历史与协作数据，<b>不可恢复</b>。`, '彻底删除', true))) return;
      try { await api('DELETE', `/api/admin/repos/${b.dataset.adminPurge}/purge`); toast('已彻底删除', 'ok'); pageAdmin({ tab: 'repos' }); } catch (err) { toastErr(err); }
    });
  };
  return { html, mount };
}

/* ---------------- 后台：审计日志 ---------------- */
async function adminLogs(query) {
  const action = query.action || '', username = query.username || '', page = Math.max(1, Number(query.page || 1));
  const perPage = 50;
  const d = await api('GET', '/api/admin/logs' + qs({ action, username, page, per_page: perPage }));
  const totalPages = Math.max(1, Math.ceil(d.total / d.per_page));
  const rows = d.logs.map(l => `<tr>
    <td class="muted small nowrap">${fmtTime(l.created_at)}</td>
    <td class="nowrap">${l.username ? `<span class="row gap-sm">${avatar(l.display_name || l.username, 'avatar-sm')}<span>${esc(l.display_name || l.username)}</span></span>` : '<span class="muted">系统</span>'}</td>
    <td><span class="log-action">${esc(l.action)}</span></td>
    <td><div class="log-detail" title="${esc(l.detail || '')}">${esc(l.detail || '')}</div></td>
    <td class="muted small nowrap">${esc(l.ip || '—')}</td></tr>`).join('');
  const pageHref = p => '#/admin' + qs({ tab: 'logs', action, username, page: p });
  const html = `
  <div class="card">
    <div class="card-head"><h3>${icon('log')} 审计日志 <span class="badge">${d.total} 条</span></h3>
      <form id="admin-log-form" class="row wrap">
        <select class="select" id="al-action" style="width:auto"><option value="">全部操作类型</option>${d.actions.map(a => `<option value="${esc(a)}" ${a === action ? 'selected' : ''}>${esc(a)}</option>`).join('')}</select>
        <input class="input" id="al-user" placeholder="操作人用户名" value="${esc(username)}" style="width:150px">
        <button class="btn btn-sm" type="submit">${icon('search')} 筛选</button>
        ${(action || username) ? `<a class="btn btn-sm btn-ghost" href="#/admin?tab=logs">清除</a>` : ''}
      </form></div>
    <div class="perm-table-wrap"><table class="table"><thead><tr><th>时间</th><th>操作人</th><th>动作</th><th>详情</th><th>来源 IP</th></tr></thead>
    <tbody>${rows || '<tr><td colspan="5" class="muted center">没有匹配的日志</td></tr>'}</tbody></table></div>
    <div class="card-body row between" style="border-top:1px solid var(--border)">
      <span class="muted small">第 ${d.page} / ${totalPages} 页，每页 ${d.per_page} 条，共 ${d.total} 条</span>
      <span class="row gap-sm">${d.page > 1 ? `<a class="btn btn-sm" href="${pageHref(d.page - 1)}">上一页</a>` : ''}${d.page < totalPages ? `<a class="btn btn-sm" href="${pageHref(d.page + 1)}">下一页</a>` : ''}</span>
    </div></div>`;
  const mount = el => {
    $('#admin-log-form', el).onsubmit = e => {
      e.preventDefault();
      navigate('#/admin' + qs({ tab: 'logs', action: $('#al-action', el).value, username: $('#al-user', el).value.trim() }));
    };
  };
  return { html, mount };
}

/* ---------------- 后台：备份与维护 ---------------- */
async function adminBackups() {
  const [d, sy] = await Promise.all([api('GET', '/api/admin/backups'), api('GET', '/api/admin/system')]);
  const rows = d.backups.map(b => `<tr>
    <td class="mono small">${esc(b.name)}</td><td>${fmtSize(b.size)}</td><td>${esc(b.note || '')}</td>
    <td class="muted small">${fmtTime(b.created_at)}</td>
    <td class="right"><button class="btn btn-sm btn-soft" data-restore="${esc(b.name)}">从此备份恢复</button></td></tr>`).join('');
  const html = `
  <div class="settings-grid" style="grid-template-columns:1fr 1fr">
    <div class="card"><div class="card-head"><h3>${icon('db')} 备份与恢复</h3><span class="muted small">${d.backups.length} 个备份</span></div>
      <div class="card-body">
        <div class="kv-list">
          <div class="kv-row"><span class="k">当前自动备份间隔</span><span class="v">每 ${d.interval_hours} 小时</span></div>
          <div class="kv-row"><span class="k">最近备份时间</span><span class="v">${d.last_backup_at ? fmtTime(d.last_backup_at) : '尚未备份'}</span></div>
        </div>
        <form id="bk-interval-form" class="form-inline mt-2">
          <div class="field"><label>自动备份间隔（小时，0.1 - 720）</label><input class="input" type="number" step="0.5" min="0.1" max="720" id="bk-hours" value="${d.interval_hours}"></div>
          <button class="btn" type="submit">保存间隔</button>
        </form>
        <div class="alert alert-info mt-2" style="margin-top:14px">备份内容：完整数据库快照（SQLite 在线备份）+ 全部文档对象与清单，打包为 zip 存放在数据目录的 backups 文件夹。恢复时会先校验备份包，再把服务回滚到该备份时刻的状态。</div>
      </div></div>
    <div class="card"><div class="card-head"><h3>${icon('refresh')} 维护操作</h3></div>
      <div class="card-body">
        <div class="row wrap">
          <button class="btn btn-primary" id="btn-bk-create">${icon('plus')} 立即创建备份</button>
          <button class="btn" id="btn-gc">${icon('trash')} 回收孤立对象（GC）</button>
        </div>
        <div class="kv-list mt-2">
          <div class="kv-row"><span class="k">服务端版本</span><span class="v">v${esc(sy.version)}</span></div>
          <div class="kv-row"><span class="k">数据库大小</span><span class="v">${fmtSize(sy.db_size)}</span></div>
          <div class="kv-row"><span class="k">对象目录占用</span><span class="v">${fmtSize(sy.disk)}</span></div>
          <div class="kv-row"><span class="k">数据目录</span><span class="v mono" style="font-size:11.5px">${esc(sy.data_dir)}</span></div>
          <div class="kv-row"><span class="k">运行时长</span><span class="v">${uptimeTxt(sy.uptime)}</span></div>
        </div>
        <div class="muted small mt-1">垃圾回收会删除未被任何提交快照引用的孤立对象，以及未完成的上传临时分片，不影响任何历史版本。</div>
      </div></div>
  </div>
  <div class="section-title">${icon('history')} 备份记录</div>
  <div class="card"><div class="perm-table-wrap"><table class="table"><thead><tr><th>备份文件名</th><th>大小</th><th>备注</th><th>创建时间</th><th></th></tr></thead>
    <tbody>${rows || '<tr><td colspan="5" class="muted center">还没有备份，点击“立即创建备份”生成第一个备份。</td></tr>'}</tbody></table></div></div>`;

  const mount = el => {
    $('#bk-interval-form', el).onsubmit = async e => {
      e.preventDefault();
      try { await api('PUT', '/api/admin/settings', { backup_interval_hours: Number($('#bk-hours', el).value) }); toast('已保存备份间隔', 'ok'); pageAdmin({ tab: 'backups' }); } catch (err) { toastErr(err); }
    };
    $('#btn-bk-create', el).onclick = () => openModal({
      title: '立即创建备份',
      body: `<div class="field"><label>备份备注</label><input class="input" id="bk-note" placeholder="例如：期末验收前备份" maxlength="100"></div>
        <div class="muted small">备份会包含当前全部仓库、提交、对象与元数据，所需时间取决于数据量。</div>`,
      footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="bk-ok">开始备份</button>`,
      onMount(root, close) {
        $('#bk-ok', root).onclick = async () => {
          const btn = $('#bk-ok', root); btn.disabled = true; btn.textContent = '备份中…';
          try {
            const r = await api('POST', '/api/admin/backup', { note: $('#bk-note', root).value.trim() });
            close(); toast('备份完成：' + r.backup.name, 'ok'); pageAdmin({ tab: 'backups' });
          } catch (err) { btn.disabled = false; btn.textContent = '开始备份'; toastErr(err); }
        };
      }
    });
    $('#btn-gc', el).onclick = async () => {
      if (!(await confirmDialog('回收孤立对象', '将删除未被任何提交引用的孤立对象和未完成的上传分片，不影响任何历史版本。继续吗？', '开始回收'))) return;
      try {
        const r = await api('POST', '/api/admin/gc', {});
        toast(`回收完成：清理 ${r.removed} 个对象，释放 ${fmtSize(r.freed)}`, 'ok');
        pageAdmin({ tab: 'backups' });
      } catch (err) { toastErr(err); }
    };
    $$('[data-restore]', el).forEach(b => b.onclick = async () => {
      if (!(await confirmDialog('从备份恢复', `确定从备份 <b>${esc(b.dataset.restore)}</b> 恢复吗？<br>恢复后数据库与对象将回滚到该备份时刻的状态，之后新增的仓库、提交与用户都将丢失。`, '确认恢复', true))) return;
      try {
        const r = await api('POST', '/api/admin/restore', { name: b.dataset.restore });
        toast(r.message || '恢复完成', 'ok');
        setTimeout(() => location.reload(), 600);
      } catch (err) { toastErr(err); }
    });
  };
  return { html, mount };
}

/* ============================================================
 * 只读分享页（无需登录）
 * ============================================================ */
function sharePageShell(inner, extraHead) {
  setPageTitle('只读分享');
  $('#app').innerHTML = inner;
  void extraHead;
}

function shareBanner(info) {
  const repo = info.repo;
  const perm = info.permission === 'download'
    ? '<span class="badge badge-green">可查看 · 可下载</span>'
    : '<span class="badge badge-amber">仅在线查看</span>';
  const exp = info.expires_at ? `有效期至 ${fmtTime(info.expires_at)}` : '长期有效';
  return `<div class="share-banner">
    <div class="row wrap"><span class="brand-mark" style="width:28px;height:28px;border-radius:7px;font-size:14px">D</span>
      <span><b>DocHub 只读分享</b> · ${esc(repo.owner_name)} / ${esc(repo.name)} ${perm}</span></div>
    <div class="row">${exp ? `<span>${esc(exp)}</span>` : ''}<a class="btn btn-sm" style="background:rgba(255,255,255,.14);border-color:rgba(255,255,255,.25);color:#fff" href="#/login">登录 DocHub</a></div>
  </div>`;
}

function shareCrumbs(path) {
  const parts = String(path || '').split('/').filter(Boolean);
  return parts.map((p, i) => (i < parts.length - 1 ? `<span>${esc(p)}</span><span class="sep" style="color:var(--faint)">/</span>` : `<span class="cur">${esc(p)}</span>`)).join('');
}

async function pageShare(token, segs, query) {
  if (!token) {
    sharePageShell(`<div class="share-wrap" style="padding-top:70px"><div class="card card-pad" style="max-width:520px;margin:0 auto;text-align:center">
      <div style="font-size:40px">🧭</div><h3 style="margin:10px 0 6px">分享链接不存在</h3>
      <p class="muted">缺少分享令牌，无法打开该分享页面。</p>
      <a class="btn btn-primary" href="#/login" style="margin-top:10px">前往 DocHub</a></div></div>`);
    return;
  }
  const enc = encodeURIComponent(token);
  let info;
  try {
    info = await api('GET', '/api/share/' + enc, null, { noAuth: true });
  } catch (e) {
    sharePageShell(`<div class="share-wrap" style="padding-top:70px"><div class="card card-pad" style="max-width:520px;margin:0 auto;text-align:center">
      <div style="font-size:40px">${e.status === 410 ? '⌛' : e.status === 403 ? '🔒' : '🧭'}</div>
      <h3 style="margin:10px 0 6px">${e.status === 410 ? '分享链接已过期' : e.status === 403 ? '分享链接已被撤销' : e.status === 404 ? '分享链接不存在' : '加载失败'}</h3>
      <p class="muted">${esc(e.message || e)}</p>
      <a class="btn btn-primary" href="#/login" style="margin-top:10px">前往 DocHub</a></div></div>`);
    return;
  }

  App.route.name = 'share';
  // 单文件分享
  if (info.file) {
    renderShareFile(info, info.file, token, info, true);
    return;
  }
  // 文件视图
  if (segs[0] === 'file') {
    const path = query.path || '';
    if (!path) { navigate('#/share/' + enc); return; }
    try {
      const f = await api('GET', `/api/share/${enc}/file` + qs({ path }), null, { noAuth: true });
      renderShareFile(info, f, token, info, false);
    } catch (e) {
      sharePageShell(shareBanner(info) + `<div class="share-wrap"><div class="card card-pad" style="text-align:center"><h3>无法打开文件</h3><p class="muted">${esc(e.message || e)}</p><a class="btn" href="#/share/${enc}?path=${encodeURIComponent(path.split('/').slice(0, -1).join('/'))}">返回目录</a></div></div>`);
    }
    return;
  }
  // 目录浏览
  const path = storageClean(query.path || '');
  let tree;
  try { tree = await api('GET', `/api/share/${enc}/tree` + qs({ path }), null, { noAuth: true }); }
  catch (e) { sharePageShell(shareBanner(info) + `<div class="share-wrap"><div class="card card-pad" style="text-align:center"><h3>无法读取目录</h3><p class="muted">${esc(e.message || e)}</p></div></div>`); return; }
  const rows = tree.entries.map(en => {
    const isDir = en.type === 'dir';
    const href = isDir
      ? `#/share/${enc}` + qs({ path: en.path })
      : `#/share/${enc}/file` + qs({ path: en.path });
    return `<tr>
      <td><div class="row"><span class="repo-icon" style="${isDir ? '' : 'background:transparent'}">${isDir ? icon('folder') : fmtIcon(en.format)}</span>
        <a class="strong" href="${href}" style="color:var(--text)">${esc(en.name)}</a>${!isDir && en.label ? `<span class="badge badge-slate">${esc(en.label)}</span>` : ''}</div></td>
      <td class="muted small">${isDir ? '文件夹' : esc(en.label || '')}</td>
      <td class="right muted small">${isDir ? '—' : fmtSize(en.size)}</td></tr>`;
  }).join('');
  const up = path ? path.split('/').slice(0, -1).join('/') : null;
  const cm = info.commit;
  const html = shareBanner(info) + `<div class="share-wrap">
    <div class="row wrap between" style="margin-bottom:12px">
      <div class="row wrap" style="gap:4px;font-size:14px">
        <a href="#/share/${enc}" class="strong">${esc(info.repo.name)}</a>
        ${path ? `<span class="sep" style="color:var(--faint)">/</span>${shareCrumbs(path)}` : ''}
      </div>
      ${cm ? `<span class="muted small">快照提交 <span class="sha-pill">${esc(cm.short)}</span> · ${esc(cm.message || '')} · ${esc(cm.author_name)} · ${relTime(cm.created_at)}</span>` : ''}
    </div>
    <div class="card"><div class="perm-table-wrap"><table class="table"><thead><tr><th>名称</th><th>类型</th><th class="right">大小</th></tr></thead><tbody>
      ${up !== null ? `<tr><td><a href="#/share/${enc}${up ? qs({ path: up }) : ''}" class="row" style="gap:6px">${icon('arrowLeft')} 返回上级目录</a></td><td></td><td></td></tr>` : ''}
      ${rows || '<tr><td colspan="3" class="muted center" style="padding:30px">该目录为空</td></tr>'}
    </tbody></table></div></div>
    <p class="muted small" style="margin-top:12px">这是只读分享页面：你可以在线预览文档，但无法修改、评论或查看其他人的操作记录。${info.path ? '该链接只分享单个文件。' : ''}</p>
  </div>`;
  sharePageShell(html);
}

function storageClean(p) {
  return String(p || '').split('/').map(s => s.trim()).filter(s => s && s !== '.' && s !== '..').join('/');
}

function renderShareFile(info, f, token, shareInfo, singleFile) {
  const enc = encodeURIComponent(token);
  const canDownload = info.permission === 'download';
  const ctx = { shareToken: token };
  const previewInfo = { format: f.format, kind: f.kind, preview: f.preview, meta: f.meta, parse_error: f.parse_error || f.error, hash: f.hash, path: f.path, size: f.size, label: f.label };
  const dlUrl = `/api/share/${enc}/blob?path=${encodeURIComponent(f.path)}&download=1`;
  const rawUrl = `/api/share/${enc}/blob?path=${encodeURIComponent(f.path)}`;
  const parentDir = f.path.split('/').slice(0, -1).join('/');
  const backHref = singleFile ? '' : `#/share/${enc}${parentDir ? qs({ path: parentDir }) : ''}`;
  const cm = f.commit || info.commit;
  const html = shareBanner(info) + `<div class="share-wrap">
    <div class="row wrap between" style="margin-bottom:12px">
      <div class="row wrap" style="gap:4px;font-size:14px">
        ${singleFile ? `<span class="strong">${esc(info.repo.name)}</span><span class="sep" style="color:var(--faint)">/</span><span class="cur">${esc(f.path)}</span>` :
          `<a href="#/share/${enc}" class="strong">${esc(info.repo.name)}</a><span class="sep" style="color:var(--faint)">/</span><button class="btn btn-sm btn-ghost" id="share-up" title="返回上级目录">${icon('arrowLeft')}</button>${shareCrumbs(f.path)}`}
      </div>
      <div class="row">
        ${canDownload ? `<a class="btn btn-sm btn-primary" href="${dlUrl}">${icon('download')} 下载文件</a>` : `<span class="badge badge-amber">${icon('lock')} 仅在线查看</span>`}
      </div>
    </div>
    <div class="card">
      <div class="card-head"><div class="row wrap">${fmtIcon(f.format)}<h3 style="margin:0">${esc(f.name)}</h3><span class="badge badge-slate">${esc(f.label || f.format)}</span><span class="muted small">${fmtSize(f.size)}</span></div>
        <div class="row">${canDownload ? `<a class="btn btn-sm btn-ghost" href="${rawUrl}" target="_blank" rel="noopener">${icon('eye')} 原文件</a>` : ''}</div></div>
      <div class="chips" style="padding:12px 16px 0;border-bottom:0">${metaChips(f.meta || {})}</div>
      <div style="border-top:1px solid var(--border);margin-top:12px">${renderFilePreview(previewInfo, ctx)}</div>
      ${cm ? `<div class="card-body muted small" style="border-top:1px solid var(--border)">快照提交 <span class="sha-pill">${esc(cm.short || String(cm.sha || '').slice(0, 8))}</span> · ${esc(cm.message || '')} · ${esc(cm.author_name || '')} · ${fmtTime(cm.created_at)}</div>` : ''}
    </div>
    <p class="muted small" style="margin-top:12px">${info.expires_at ? `本分享链接有效期至 ${fmtTime(info.expires_at)}。` : '本分享链接长期有效。'}${canDownload ? '链接允许下载原文件。' : '管理员只开放了在线查看权限，下载请求会被服务器拒绝。'}</p>
  </div>`;
  sharePageShell(html);
  const up = $('#share-up');
  if (up) up.onclick = () => { location.hash = backHref; };
}
