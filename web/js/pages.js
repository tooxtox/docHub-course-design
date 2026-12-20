/* ============================================================
 * DocHub 前端：页面框架、登录、总览、组织、个人设置、通知、回收站
 * ============================================================ */
'use strict';

let _shellHooks = [];

function bindTopbar() {
  const logoutBtn = $('#btn-logout');
  if (logoutBtn) logoutBtn.onclick = doLogout;
}
async function doLogout() {
  try { await api('POST', '/api/auth/logout', {}); } catch (e) { /* 忽略 */ }
  logoutLocal();
  navigate('#/login');
}

/** 用应用外壳渲染页面：nav 高亮项、crumbs、html、onMount */
async function renderPage(opt) {
  const shell = await renderShell(opt.nav || 'dashboard');
  const unread = App.unread || 0;
  $('#app').innerHTML = `<div class="shell">${shell}
    <div class="main">
      <div class="topbar">
        <div class="crumbs">${opt.crumbs || ''}</div>
        <div class="top-actions">
          <a class="icon-btn" href="#/notifications" title="通知">${icon('bell')}${unread ? `<span class="dot">${unread > 99 ? '99+' : unread}</span>` : ''}</a>
          <a class="btn btn-ghost btn-sm" href="#/profile" title="个人设置">${avatar((App.user && (App.user.display_name || App.user.username)) || '?', 'avatar-sm')}<span>${esc((App.user && (App.user.display_name || App.user.username)) || '')}</span></a>
          <button class="btn btn-ghost btn-sm" id="btn-logout" title="退出登录">${icon('logout')}</button>
        </div>
      </div>
      <div class="content" id="page">${opt.html || ''}</div>
    </div>
  </div>`;
  bindTopbar();
  setPageTitle(opt.title || '');
  if (opt.onMount) opt.onMount($('#page'));
}

function renderBare(html) {
  $('#app').innerHTML = html;
  setPageTitle(App.route.name === 'share' ? '只读分享' : '登录');
}

function errorHtml(e) {
  return `<div class="card card-pad" style="margin-top:30px;text-align:center">
    <div style="font-size:38px">${e.status === 403 ? '🔒' : e.status === 404 ? '🧭' : '⚠️'}</div>
    <h3 style="margin:8px 0 4px">${e.status === 403 ? '没有访问权限' : e.status === 404 ? '内容不存在' : '加载失败'}</h3>
    <p class="muted">${esc(e.message || e)}</p>
    <a class="btn btn-primary" href="#/dashboard" style="margin-top:8px">返回总览</a></div>`;
}

/* ============================================================
 * 登录 / 注册
 * ============================================================ */
async function pageLogin() {
  if (App.token && App.user) { navigate('#/dashboard'); return; }
  renderBare(`<div class="auth-wrap">
    <div class="auth-side">
      <div class="brand" style="padding:0">
        <span class="brand-mark">D</span>
        <span><span class="brand-name">DocHub</span><br><span class="brand-sub">Docs · Version · Share</span></span>
      </div>
      <h1>类 GitHub 的多格式<br>文档共享与版本管理平台</h1>
      <p class="lead">像管理代码一样管理 Word、Excel、PowerPoint、PDF、Markdown 等办公文档：每一次修改都有迹可循，每一次协作都有据可查。</p>
      <div class="auth-feats">
        <div class="auth-feat"><span class="fi">${icon('file')}</span><div><b>多格式在线预览</b><span>Word 段落、Excel 工作表、PPT 幻灯片、PDF、图片等 9 类文档统一解析渲染</span></div></div>
        <div class="auth-feat"><span class="fi">${icon('compare')}</span><div><b>跨格式差异对比</b><span>文本行级高亮、Word 段落与表格、Excel 单元格、PPT 逐页比对</span></div></div>
        <div class="auth-feat"><span class="fi">${icon('branch')}</span><div><b>分支、合并请求与审核</b><span>成员在分支上修改文档，管理员审核后三方合并入主分支</span></div></div>
        <div class="auth-feat"><span class="fi">${icon('cpu')}</span><div><b>桌面客户端同步</b><span>本地目录监控、暂存提交、推送拉取、冲突处理、大文件断点续传</span></div></div>
      </div>
      <div class="foot">程序设计综合实践 · 课程结课项目 · DocHub v1.0</div>
    </div>
    <div class="auth-main">
      <div class="auth-card">
        <div class="auth-tabs"><button class="on" id="tab-login">登录</button><button id="tab-reg">注册账号</button></div>
        <h2 id="auth-title">欢迎回来</h2>
        <div class="sub" id="auth-sub">登录后管理你的文档仓库、版本与协作</div>
        <form id="auth-form">
          <div class="field"><label>用户名</label><input class="input" name="username" id="f-username" placeholder="请输入用户名" autocomplete="username" required></div>
          <div class="field reg-only" style="display:none"><label>显示名称</label><input class="input" name="display_name" id="f-display" placeholder="例如：张伟"></div>
          <div class="field"><label>密码</label><input class="input" type="password" name="password" id="f-password" placeholder="请输入密码" autocomplete="current-password" required></div>
          <div class="field reg-only" style="display:none"><label>确认密码</label><input class="input" type="password" id="f-password2" placeholder="请再次输入密码"></div>
          <div id="auth-err" class="alert alert-danger" style="display:none"></div>
          <button class="btn btn-primary btn-lg btn-block" type="submit" id="auth-submit">登 录</button>
        </form>
        <div class="auth-demo">
          <b>演示账号</b>（密码均为 <code>DocHub@2026</code>）：<br>
          管理员 <code>zhangwei</code>（张伟） · 管理员 <code>lina</code>（李娜） · 开发者 <code>wangqiang</code>（王强） · 只读成员 <code>chenjing</code>（陈静）
        </div>
      </div>
    </div>
  </div>`);

  let mode = 'login';
  const setMode = m => {
    mode = m;
    $('#tab-login').classList.toggle('on', m === 'login');
    $('#tab-reg').classList.toggle('on', m === 'register');
    $$('.reg-only').forEach(el => { el.style.display = m === 'register' ? '' : 'none'; });
    $('#auth-title').textContent = m === 'login' ? '欢迎回来' : '创建新账号';
    $('#auth-sub').textContent = m === 'login' ? '登录后管理你的文档仓库、版本与协作' : '注册后即可创建仓库、上传文档并邀请成员协作';
    $('#auth-submit').textContent = m === 'login' ? '登 录' : '注册并登录';
    $('#auth-err').style.display = 'none';
  };
  $('#tab-login').onclick = () => setMode('login');
  $('#tab-reg').onclick = () => setMode('register');

  $('#auth-form').onsubmit = async e => {
    e.preventDefault();
    const username = $('#f-username').value.trim();
    const password = $('#f-password').value;
    const errEl = $('#auth-err');
    errEl.style.display = 'none';
    try {
      let d;
      if (mode === 'register') {
        if (password !== $('#f-password2').value) throw new Error('两次输入的密码不一致');
        d = await api('POST', '/api/auth/register', { username, password, display_name: $('#f-display').value.trim() || username }, { noAuth: true });
      } else {
        d = await api('POST', '/api/auth/login', { username, password }, { noAuth: true });
      }
      App.token = d.token; App.user = d.user;
      localStorage.setItem('dh_token', d.token);
      await refreshMe();
      toast('欢迎，' + (d.user.display_name || d.user.username), 'ok');
      navigate('#/dashboard');
    } catch (err) {
      errEl.textContent = err.message; errEl.style.display = '';
    }
  };
}

/* ============================================================
 * 总览 / 仓库列表
 * ============================================================ */
function repoCardHtml(r) {
  const lc = r.latest_commit;
  const role = r.access && r.access.role;
  return `<a class="repo-card" href="#/repos/${r.id}/tree">
    <div class="top"><span class="repo-icon">${icon(r.owner_type === 'org' ? 'org' : 'repo')}</span>
      <span class="rname" title="${esc(r.owner_name + '/' + r.name)}">${esc(r.owner_name)} / ${esc(r.name)}</span>
      <span style="margin-left:auto">${visBadge(r.visibility)}</span></div>
    <div class="rdesc">${esc(r.description || '暂无描述')}</div>
    <div class="meta">
      <span>${icon('commit', '')} ${r.commit_count} 次提交</span><span>${icon('file', '')} ${r.file_count} 个文件</span><span>${icon('db', '')} ${fmtSize(r.size)}</span>
      ${r.archived ? '<span class="badge badge-amber">已归档</span>' : ''}
      ${role ? `<span class="badge badge-outline">${ROLE_TXT[role] || role}</span>` : ''}
    </div>
    <div class="foot">${lc ? `${avatar(lc.author_name, 'avatar-sm')}<span class="msg" title="${esc(lc.message)}">${esc(lc.message)}</span><span class="nowrap">${relTime(lc.created_at)}</span>` : '<span class="msg">暂无提交</span>'}</div>
  </a>`;
}

async function pageDashboard(query) {
  const scope = query.scope || 'all';
  const q = query.q || '';
  const [me, orgsData] = await Promise.all([api('GET', '/api/me'), api('GET', '/api/orgs')]);
  App.user = me.user; App.unread = me.unread;
  const data = await api('GET', '/api/repos' + qs({ scope, q }));
  const repos = data.repos;
  const myCount = repos.filter(r => r.owner_type === 'user' && r.owner_id === me.user.id).length;
  const hour = new Date().getHours();
  const greet = hour < 6 ? '夜深了' : hour < 12 ? '上午好' : hour < 18 ? '下午好' : '晚上好';
  const u = me.user;
  const html = `
  <div class="hero">
    <div><h2>${greet}，${esc(u.display_name || u.username)} 👋</h2>
      <p>在 DocHub 中管理多格式文档的版本历史、差异对比与团队协作。${u.is_admin ? '你是系统管理员，可在左侧进入管理后台。' : ''}</p></div>
    <div class="row"><button class="btn btn-lg" id="btn-new-repo" style="background:#fff;border-color:transparent;color:#14325c">${icon('plus')} 新建仓库</button></div>
  </div>
  <div class="stat-grid">
    <div class="stat"><div class="k">可见仓库</div><div class="v">${repos.length}</div><div class="d">当前筛选条件下</div><div class="ic">${icon('repo')}</div></div>
    <div class="stat teal"><div class="k">我拥有的仓库</div><div class="v">${myCount}</div><div class="d">个人名下</div><div class="ic">${icon('star')}</div></div>
    <div class="stat amber"><div class="k">加入的组织</div><div class="v">${orgsData.orgs.length}</div><div class="d">团队协作空间</div><div class="ic">${icon('org')}</div></div>
    <div class="stat purple"><div class="k">未读通知</div><div class="v">${me.unread}</div><div class="d">评论、审核与权限变更</div><div class="ic">${icon('bell')}</div></div>
  </div>
  <div class="row wrap" style="margin-bottom:14px">
    <div class="tabbar-pill" style="margin-bottom:0">
      <button data-scope="all" class="${scope === 'all' ? 'on' : ''}">全部仓库</button>
      <button data-scope="mine" class="${scope === 'mine' ? 'on' : ''}">我的仓库</button>
      <button data-scope="public" class="${scope === 'public' ? 'on' : ''}">公开仓库</button>
    </div>
    <form id="search-form" class="row" style="flex:1;min-width:240px">
      <input class="input" id="repo-q" placeholder="搜索仓库名称或描述…" value="${esc(q)}" style="max-width:320px">
      <button class="btn" type="submit">${icon('search')} 搜索</button>
      ${q ? `<a class="btn btn-ghost" href="#/dashboard?scope=${scope}">清除</a>` : ''}
    </form>
    <button class="btn btn-primary" id="btn-new-repo2">${icon('plus')} 新建仓库</button>
  </div>
  ${repos.length ? `<div class="repo-grid">${repos.map(repoCardHtml).join('')}</div>` :
    `<div class="card empty"><div class="em-icon">📁</div><h4>还没有${scope === 'mine' ? '属于你的' : '可见的'}仓库</h4><p>点击“新建仓库”创建一个文档仓库，或让管理员把你加入成员。</p></div>`}
  `;
  const openNewRepo = () => {
    const orgOpts = orgsData.orgs.filter(o => ['owner', 'admin', 'developer'].includes(o.my_role))
      .map(o => `<option value="org:${o.id}">组织 · ${esc(o.name)} (${esc(o.slug)})</option>`).join('');
    openModal({
      title: '新建文档仓库',
      body: `<form id="new-repo-form">
        <div class="field"><label>仓库名称 *</label><input class="input" name="name" placeholder="例如：course-design" required maxlength="80"><div class="hint">支持中英文、数字、点、下划线与连字符</div></div>
        <div class="field"><label>仓库描述</label><textarea class="textarea" name="description" rows="2" placeholder="一句话说明这个仓库存放什么文档"></textarea></div>
        <div class="form-row">
          <div class="field"><label>归属</label><select class="select" name="owner"><option value="user">个人 · ${esc(App.user.username)}</option>${orgOpts}</select></div>
          <div class="field"><label>可见性</label><select class="select" name="visibility">
            <option value="private">私有 · 仅成员可访问</option><option value="internal">内部可见 · 任意登录用户可查看</option><option value="public">公开 · 所有人可浏览</option></select></div>
        </div>
        <label class="row small" style="gap:6px;margin-bottom:8px"><input type="checkbox" name="init_readme" checked> 自动创建 README.md 并生成初始提交</label>
        <div id="new-repo-err" class="alert alert-danger" style="display:none"></div>
      </form>`,
      footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="new-repo-ok">创建仓库</button>`,
      onMount(root, close) {
        $('#new-repo-ok', root).onclick = async () => {
          const f = $('#new-repo-form', root);
          const fd = new FormData(f);
          const owner = String(fd.get('owner'));
          const payload = {
            name: (fd.get('name') || '').trim(), description: (fd.get('description') || '').trim(),
            visibility: fd.get('visibility'), init_readme: !!fd.get('init_readme'),
            owner_type: owner === 'user' ? 'user' : 'org', owner_id: owner === 'user' ? undefined : Number(owner.split(':')[1]),
          };
          try {
            const r = await api('POST', '/api/repos', payload);
            close(); toast('仓库创建成功', 'ok');
            navigate(`#/repos/${r.repo.id}/tree`);
          } catch (e) { const el = $('#new-repo-err', root); el.textContent = e.message; el.style.display = ''; }
        };
      }
    });
  };
  await renderPage({
    nav: scope === 'mine' ? 'repos' : scope === 'public' ? 'public' : 'dashboard',
    title: '总览', crumbs: crumbsHtml([{ label: '工作台' }, { label: scope === 'mine' ? '我的仓库' : scope === 'public' ? '公开仓库' : '全部仓库' }]),
    html,
    onMount(el) {
      $('#btn-new-repo', el).onclick = openNewRepo;
      $('#btn-new-repo2', el).onclick = openNewRepo;
      $$('[data-scope]', el).forEach(b => b.onclick = () => navigate('#/dashboard' + qs({ scope: b.dataset.scope, q })));
      $('#search-form', el).onsubmit = e => { e.preventDefault(); navigate('#/dashboard' + qs({ scope, q: $('#repo-q', el).value.trim() })); };
    }
  });
}

/* ============================================================
 * 组织
 * ============================================================ */
async function pageOrgs() {
  const data = await api('GET', '/api/orgs');
  const html = `
  <div class="page-head"><div><div class="page-title">${icon('org')} 组织与团队</div><div class="page-desc">组织用于多人协作：成员按 所有者 / 管理员 / 开发者 / 只读成员 分配权限，组织的仓库继承组织角色。</div></div>
    <button class="btn btn-primary" id="btn-new-org">${icon('plus')} 创建组织</button></div>
  ${data.orgs.length ? `<div class="repo-grid">${data.orgs.map(o => `
    <a class="repo-card" href="#/orgs/${o.id}">
      <div class="top"><span class="repo-icon" style="background:#ede9fe;color:#6d28d9">${icon('org')}</span><span class="rname">${esc(o.name)}</span><span class="badge badge-outline" style="margin-left:auto">${ROLE_TXT[o.my_role] || o.my_role}</span></div>
      <div class="rdesc">${esc(o.description || '暂无描述')}</div>
      <div class="meta"><span>${icon('user')} ${o.member_count} 名成员</span><span>${icon('repo')} ${o.repo_count} 个仓库</span><span class="mono">@${esc(o.slug)}</span></div>
    </a>`).join('')}</div>` :
    `<div class="card empty"><div class="em-icon">🏢</div><h4>还没有加入任何组织</h4><p>创建一个组织，把同学或同事添加进来，按角色分工协作。</p></div>`}`;
  await renderPage({
    nav: 'orgs', title: '组织与团队', crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: '组织与团队' }]), html,
    onMount(el) {
      $('#btn-new-org', el).onclick = () => openModal({
        title: '创建组织', body: `<form id="org-form">
          <div class="field"><label>组织名称 *</label><input class="input" name="name" placeholder="例如：课程协作团队" required></div>
          <div class="field"><label>组织标识（可选）</label><input class="input" name="slug" placeholder="小写字母、数字、连字符，如 course-team；留空自动生成"><div class="hint">标识会作为仓库路径前缀显示，例如 course-team/course-design</div></div>
          <div class="field"><label>简介</label><textarea class="textarea" name="description" rows="2"></textarea></div>
          <div class="alert alert-danger" id="org-err" style="display:none"></div></form>`,
        footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="org-ok">创建</button>`,
        onMount(root, close) {
          $('#org-ok', root).onclick = async () => {
            const fd = new FormData($('#org-form', root));
            try {
              const r = await api('POST', '/api/orgs', { name: fd.get('name'), slug: fd.get('slug'), description: fd.get('description') });
              close(); toast('组织创建成功', 'ok'); navigate('#/orgs/' + r.org_id);
            } catch (e) { const x = $('#org-err', root); x.textContent = e.message; x.style.display = ''; }
          };
        }
      });
    }
  });
}

async function pageOrgDetail(id) {
  const d = await api('GET', '/api/orgs/' + id);
  const org = d.org, canManage = ['owner', 'admin'].includes(org.my_role), isOwner = org.my_role === 'owner';
  const memberRows = d.members.map(m => `<tr>
    <td><div class="row">${avatar(m.display_name || m.username)}<div><div class="strong">${esc(m.display_name || m.username)}</div><div class="muted small">@${esc(m.username)}</div></div></div></td>
    <td>${canManage && m.role !== 'owner' ? `<select class="select" data-role-user="${m.user_id}" style="width:auto;height:30px">${['admin', 'developer', 'readonly'].map(r => `<option value="${r}" ${m.role === r ? 'selected' : ''}>${ROLE_TXT[r]}</option>`).join('')}</select>` : `<span class="badge ${m.role === 'owner' ? 'badge-purple' : m.role === 'admin' ? 'badge-blue' : m.role === 'developer' ? 'badge-teal' : 'badge-slate'}">${ROLE_TXT[m.role]}</span>`}</td>
    <td class="muted small">${fmtTime(m.created_at)}</td>
    <td class="right">${canManage && m.role !== 'owner' ? `<button class="btn btn-sm btn-danger" data-remove-user="${m.user_id}" data-name="${esc(m.username)}">移除</button>` : ''}</td>
  </tr>`).join('');
  const html = `
  <div class="page-head"><div>
    <div class="page-title">${icon('org')} ${esc(org.name)} <span class="badge badge-purple">${ROLE_TXT[org.my_role]}</span></div>
    <div class="page-desc">${esc(org.description || '暂无简介')} <span class="mono muted">@${esc(org.slug)}</span> · 创建于 ${fmtTime(org.created_at).slice(0, 10)}</div>
  </div><div class="row">${canManage ? `<button class="btn" id="btn-edit-org">${icon('edit')} 编辑组织</button>` : ''}${isOwner ? `<button class="btn btn-danger" id="btn-del-org">${icon('trash')} 删除组织</button>` : ''}</div></div>
  <div class="section-title">${icon('repo')} 组织仓库 <span class="badge">${d.repos.length}</span></div>
  ${d.repos.length ? `<div class="repo-grid">${d.repos.map(repoCardHtml).join('')}</div>` : '<div class="card empty" style="padding:24px"><p>该组织下暂无仓库。开发者及以上角色可在总览页“新建仓库”时选择归属该组织。</p></div>'}
  <div class="section-title">${icon('user')} 成员与角色 <span class="badge">${d.members.length}</span></div>
  <div class="card"><div class="perm-table-wrap"><table class="table"><thead><tr><th>成员</th><th>角色</th><th>加入时间</th><th></th></tr></thead><tbody>${memberRows}</tbody></table></div>
  ${canManage ? `<div class="card-body" style="border-top:1px solid var(--border)"><form id="add-member-form" class="form-inline">
    <div class="field"><label>用户名</label><input class="input" id="m-username" placeholder="输入要邀请的用户名" required></div>
    <div class="field" style="max-width:180px"><label>角色</label><select class="select" id="m-role"><option value="developer">开发者</option><option value="readonly">只读成员</option><option value="admin">管理员</option></select></div>
    <button class="btn btn-primary" type="submit">${icon('plus')} 添加成员</button>
  </form></div>` : ''}</div>
  <div class="alert alert-info" style="margin-top:14px">角色说明：<b>所有者</b> 拥有全部权限；<b>管理员</b> 可管理成员、仓库与审核合并请求；<b>开发者</b> 可在组织下创建仓库并提交修改；<b>只读成员</b> 只能查看与评论。</div>
  `;
  await renderPage({
    nav: 'orgs', title: org.name, crumbs: crumbsHtml([{ label: '组织与团队', href: '#/orgs' }, { label: org.name }]), html,
    onMount(el) {
      const addForm = $('#add-member-form', el);
      if (addForm) addForm.onsubmit = async e => {
        e.preventDefault();
        try { await api('POST', `/api/orgs/${id}/members`, { username: $('#m-username', el).value.trim(), role: $('#m-role', el).value }); toast('成员已添加', 'ok'); pageOrgDetail(id); }
        catch (err) { toastErr(err); }
      };
      $$('[data-role-user]', el).forEach(sel => sel.onchange = async () => {
        try { await api('PUT', `/api/orgs/${id}/members/${sel.dataset.roleUser}`, { role: sel.value }); toast('角色已更新', 'ok'); }
        catch (err) { toastErr(err); pageOrgDetail(id); }
      });
      $$('[data-remove-user]', el).forEach(b => b.onclick = async () => {
        if (!(await confirmDialog('移除成员', `确定把 <b>${esc(b.dataset.name)}</b> 移出组织吗？`, '移除', true))) return;
        try { await api('DELETE', `/api/orgs/${id}/members/${b.dataset.removeUser}`); toast('已移除', 'ok'); pageOrgDetail(id); } catch (err) { toastErr(err); }
      });
      const eb = $('#btn-edit-org', el);
      if (eb) eb.onclick = () => openModal({
        title: '编辑组织', body: `<form id="eo-form"><div class="field"><label>名称</label><input class="input" name="name" value="${esc(org.name)}"></div><div class="field"><label>简介</label><textarea class="textarea" name="description" rows="2">${esc(org.description || '')}</textarea></div></form>`,
        footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="eo-ok">保存</button>`,
        onMount(root, close) {
          $('#eo-ok', root).onclick = async () => {
            const fd = new FormData($('#eo-form', root));
            try { await api('PATCH', '/api/orgs/' + id, { name: fd.get('name'), description: fd.get('description') }); close(); toast('已保存', 'ok'); pageOrgDetail(id); }
            catch (e) { toastErr(e); }
          };
        }
      });
      const db = $('#btn-del-org', el);
      if (db) db.onclick = async () => {
        if (!(await confirmDialog('删除组织', '删除后不可恢复，且只有没有仓库的组织才能删除。', '删除组织', true))) return;
        try { await api('DELETE', '/api/orgs/' + id); toast('组织已删除', 'ok'); navigate('#/orgs'); } catch (e) { toastErr(e); }
      };
    }
  });
}

/* ============================================================
 * 个人设置
 * ============================================================ */
async function pageProfile() {
  const [me, tk] = await Promise.all([api('GET', '/api/me'), api('GET', '/api/me/tokens')]);
  const u = me.user;
  const tokenRows = tk.tokens.map(t => `<tr>
    <td class="strong">${esc(t.name || '未命名令牌')} ${t.current ? '<span class="badge badge-blue">当前会话</span>' : ''} ${t.revoked ? '<span class="badge badge-slate">已吊销</span>' : ''}</td>
    <td class="mono small">${esc(t.masked)}</td><td class="muted small">${fmtTime(t.created_at)}</td><td class="muted small">${t.last_used_at ? relTime(t.last_used_at) : '—'}</td>
    <td class="right">${!t.revoked && !t.current ? `<button class="btn btn-sm btn-danger" data-revoke="${t.id}">吊销</button>` : ''}</td></tr>`).join('');
  const html = `
  <div class="page-head"><div><div class="page-title">${icon('user')} 个人设置</div><div class="page-desc">管理个人资料、登录密码与桌面客户端使用的个人访问令牌。</div></div></div>
  <div class="card" style="max-width:760px;margin-bottom:16px"><div class="card-head"><h3>个人资料</h3><span class="badge badge-outline">@${esc(u.username)}</span></div><div class="card-body">
    <form id="profile-form">
      <div class="form-row"><div class="field"><label>显示名称</label><input class="input" id="p-display" value="${esc(u.display_name)}"></div><div class="field"><label>邮箱</label><input class="input" id="p-email" value="${esc(u.email)}" placeholder="name@example.com"></div></div>
      <div class="muted small">注册时间：${fmtTime(u.created_at)} · 角色：${u.is_admin ? '系统管理员' : '普通用户'}</div>
      <div class="mt-2"><button class="btn btn-primary" type="submit">保存资料</button></div>
    </form></div></div>
  <div class="card" style="max-width:760px;margin-bottom:16px"><div class="card-head"><h3>修改密码</h3></div><div class="card-body">
    <form id="pwd-form"><div class="form-row"><div class="field"><label>原密码</label><input class="input" type="password" id="pw-old" required></div><div class="field"><label>新密码</label><input class="input" type="password" id="pw-new" required minlength="6"></div><div class="field"><label>确认新密码</label><input class="input" type="password" id="pw-new2" required></div></div>
    <button class="btn" type="submit">${icon('lock')} 修改密码</button></form></div></div>
  <div class="card" style="max-width:900px"><div class="card-head"><h3>个人访问令牌</h3><button class="btn btn-sm btn-primary" id="btn-new-token">${icon('plus')} 生成令牌</button></div>
    <div class="perm-table-wrap"><table class="table"><thead><tr><th>名称</th><th>令牌（脱敏）</th><th>创建时间</th><th>最近使用</th><th></th></tr></thead><tbody>${tokenRows || '<tr><td colspan="5" class="muted center">还没有令牌</td></tr>'}</tbody></table></div>
    <div class="card-body muted small" style="border-top:1px solid var(--border)">桌面客户端可使用账号密码登录，也可以直接粘贴访问令牌。令牌只会在创建时完整显示一次。</div></div>
  `;
  await renderPage({
    nav: '', title: '个人设置', crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: '个人设置' }]), html,
    onMount(el) {
      $('#profile-form', el).onsubmit = async e => {
        e.preventDefault();
        try { const r = await api('PUT', '/api/me', { display_name: $('#p-display', el).value, email: $('#p-email', el).value }); App.user = r.user; toast('资料已保存', 'ok'); }
        catch (err) { toastErr(err); }
      };
      $('#pwd-form', el).onsubmit = async e => {
        e.preventDefault();
        if ($('#pw-new', el).value !== $('#pw-new2', el).value) { toast('两次输入的新密码不一致', 'err'); return; }
        try { await api('PUT', '/api/me', { old_password: $('#pw-old', el).value, new_password: $('#pw-new', el).value }); toast('密码已修改', 'ok'); e.target.reset(); }
        catch (err) { toastErr(err); }
      };
      $('#btn-new-token', el).onclick = () => openModal({
        title: '生成个人访问令牌',
        body: `<div id="tk-step"><div class="field"><label>令牌名称</label><input class="input" id="tk-name" value="桌面客户端" placeholder="例如：桌面客户端 / 自动化脚本"></div></div>`,
        footer: `<button class="btn" data-close="1">取消</button><button class="btn btn-primary" id="tk-ok">生成</button>`,
        onMount(root, close) {
          $('#tk-ok', root).onclick = async () => {
            try {
              const r = await api('POST', '/api/me/tokens', { name: $('#tk-name', root).value.trim() || '令牌' });
              $('#tk-step', root).innerHTML = `<div class="alert alert-success">令牌创建成功，请立即复制保存（只显示这一次）：</div>
                <div class="mono" style="background:#0f1b2d;color:#a5f3fc;padding:10px 12px;border-radius:8px;word-break:break-all">${esc(r.token)}</div>
                <div class="mt-1"><button class="btn btn-sm btn-soft" data-copy="${esc(r.token)}">复制令牌</button></div>`;
              $('.modal-foot', root).innerHTML = `<button class="btn btn-primary" data-close="1">完成</button>`;
              $$('[data-close]', root).forEach(b => b.addEventListener('click', () => { close(); pageProfile(); }));
              $('[data-copy]', root).onclick = () => { navigator.clipboard.writeText(r.token).then(() => toast('已复制', 'ok')); };
            } catch (err) { toastErr(err); }
          };
        }
      });
      $$('[data-revoke]', el).forEach(b => b.onclick = async () => {
        try { await api('DELETE', '/api/me/tokens/' + b.dataset.revoke); toast('令牌已吊销', 'ok'); pageProfile(); } catch (err) { toastErr(err); }
      });
    }
  });
}

/* ============================================================
 * 通知
 * ============================================================ */
const NOTE_ICON = { comment: 'pr', pr: 'pr', permission: 'shield', push: 'upload', info: 'bell' };
async function pageNotifications() {
  const d = await api('GET', '/api/notifications');
  App.unread = d.unread;
  const html = `
  <div class="page-head"><div><div class="page-title">${icon('bell')} 通知 ${d.unread ? `<span class="badge badge-red">${d.unread} 条未读</span>` : ''}</div>
    <div class="page-desc">评论、合并请求审核、权限变更与推送提醒都会出现在这里。</div></div>
    ${d.unread ? `<button class="btn" id="btn-read-all">${icon('check')} 全部标为已读</button>` : ''}</div>
  <div class="card">${d.notifications.length ? d.notifications.map(n => `
    <div class="pr-item" style="${n.is_read ? 'opacity:.72' : ''}">
      <span class="pr-icon" style="background:var(--primary-50);color:var(--primary)">${icon(NOTE_ICON[n.type] || 'bell')}</span>
      <div class="grow"><div class="row"><span class="pi-title" style="cursor:pointer" data-href="${esc(n.link || '#/notifications')}">${esc(n.title)}</span>${!n.is_read ? '<span class="badge badge-red">未读</span>' : ''}</div>
        ${n.body ? `<div class="muted small" style="margin-top:2px">${esc(n.body)}</div>` : ''}
        <div class="muted small" style="margin-top:4px">${relTime(n.created_at)} · ${fmtTime(n.created_at)}</div></div>
      ${n.link ? `<button class="btn btn-sm btn-ghost" data-href="${esc(n.link)}">查看 ${icon('chevron')}</button>` : ''}
    </div>`).join('') : '<div class="empty"><div class="em-icon">🔔</div><h4>暂时没有通知</h4><p>当有人评论、审核或邀请你协作时会在这里提醒。</p></div>'}</div>`;
  await renderPage({
    nav: 'notifications', title: '通知', crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: '通知' }]), html,
    onMount(el) {
      const b = $('#btn-read-all', el);
      if (b) b.onclick = async () => { try { await api('POST', '/api/notifications/read', {}); await refreshMe(); toast('已全部标为已读', 'ok'); pageNotifications(); } catch (e) { toastErr(e); } };
      $$('[data-href]', el).forEach(x => x.addEventListener('click', async () => {
        const nid = x.closest('.pr-item'); // 点击通知时标记已读（简化：单条通过全部已读接口之外的处理）
        location.hash = x.dataset.href;
      }));
    }
  });
}

/* ============================================================
 * 回收站
 * ============================================================ */
async function pageTrash() {
  const d = await api('GET', '/api/repos/trash');
  const html = `
  <div class="page-head"><div><div class="page-title">${icon('trash')} 回收站</div><div class="page-desc">删除的仓库会进入回收站并保留 30 天，期间可恢复；超过保留期将被自动清理，也可以手动彻底删除。</div></div></div>
  ${d.repos.length ? `<div class="card"><div class="perm-table-wrap"><table class="table"><thead><tr><th>仓库</th><th>可见性</th><th>提交数</th><th>删除时间</th><th>自动清理时间</th><th></th></tr></thead><tbody>
    ${d.repos.map(r => `<tr><td><div class="row"><span class="repo-icon">${icon(r.owner_type === 'org' ? 'org' : 'repo')}</span><div><div class="strong">${esc(r.owner_name)} / ${esc(r.name)}</div><div class="muted small">${esc(r.description || '')}</div></div></div></td>
      <td>${visBadge(r.visibility)}</td><td>${r.commit_count}</td><td class="muted small">${fmtTime(r.deleted_at)}</td><td class="muted small">${fmtTime(r.purge_at)}</td>
      <td class="right nowrap"><button class="btn btn-sm btn-soft" data-restore="${r.id}">恢复</button> <button class="btn btn-sm btn-danger" data-purge="${r.id}" data-name="${esc(r.name)}">彻底删除</button></td></tr>`).join('')}
  </tbody></table></div></div>` : '<div class="card empty"><div class="em-icon">🗑️</div><h4>回收站是空的</h4><p>在仓库设置中删除的仓库会出现在这里。</p></div>'}`;
  await renderPage({
    nav: 'trash', title: '回收站', crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: '回收站' }]), html,
    onMount(el) {
      $$('[data-restore]', el).forEach(b => b.onclick = async () => {
        try { await api('POST', `/api/repos/${b.dataset.restore}/restore`, {}); toast('仓库已恢复', 'ok'); pageTrash(); } catch (e) { toastErr(e); }
      });
      $$('[data-purge]', el).forEach(b => b.onclick = async () => {
        if (!(await confirmDialog('彻底删除仓库', `将永久删除 <b>${esc(b.dataset.name)}</b> 及其全部版本历史、分支、标签、评论与分享链接，<b>不可恢复</b>。`, '彻底删除', true))) return;
        try { await api('DELETE', `/api/repos/${b.dataset.purge}/purge`); toast('已彻底删除', 'ok'); pageTrash(); } catch (e) { toastErr(e); }
      });
    }
  });
}

/* ============================================================
 * 全局合并请求
 * ============================================================ */
async function pageAllPulls() {
  const repos = (await api('GET', '/api/repos?scope=all&archived=1')).repos;
  const pulls = [];
  for (const r of repos.slice(0, 30)) {
    try {
      const p = await api('GET', `/api/repos/${r.id}/pulls`);
      p.pulls.forEach(x => pulls.push(Object.assign({ repo: r }, x)));
    } catch (e) { /* 无权限的仓库跳过 */ }
  }
  pulls.sort((a, b) => (a.status === 'open' ? 0 : 1) - (b.status === 'open' ? 0 : 1) || (b.updated_at || '').localeCompare(a.updated_at || ''));
  const html = `
  <div class="page-head"><div><div class="page-title">${icon('pr')} 合并请求</div><div class="page-desc">你可见仓库中的全部变更请求：成员在分支上修改文档后发起，由仓库管理员审核、通过或驳回，并在通过后合并入目标分支。</div></div></div>
  ${pulls.length ? `<div class="card">${pulls.map(p => `
    <div class="pr-item">
      <span class="pr-icon ${p.status}">${icon(p.status === 'merged' ? 'merge' : p.status === 'open' ? 'pr' : 'x')}</span>
      <div class="grow">
        <a class="pi-title" href="#/repos/${p.repo.id}/pulls/${p.id}">${esc(p.title)} <span class="muted">#${p.id}</span></a>
        <div class="muted small" style="margin-top:3px"><span class="strong">${esc(p.repo.owner_name)}/${esc(p.repo.name)}</span> · ${esc(p.author_name)} 请求将 <span class="branch-pill">${esc(p.source_branch)}</span> 合并到 <span class="branch-pill">${esc(p.target_branch)}</span> · ${relTime(p.updated_at)}</div>
      </div>
      <div class="row">${statusBadge(p.status)}<a class="btn btn-sm" href="#/repos/${p.repo.id}/pulls/${p.id}">查看</a></div>
    </div>`).join('')}</div>` : '<div class="card empty"><div class="em-icon">🔀</div><h4>还没有合并请求</h4><p>进入任意仓库的“合并请求”页，选择分支发起第一个变更请求。</p></div>'}`;
  await renderPage({
    nav: 'pulls', title: '合并请求', crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: '合并请求' }]), html
  });
}
