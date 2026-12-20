/* ============================================================
 * DocHub 前端入口：元信息加载、hash 路由分发、登录守卫、全局错误页
 * ============================================================ */
'use strict';

async function loadMeta() {
  try {
    App.meta = await api('GET', '/api/meta/formats', null, { noAuth: true });
  } catch (e) {
    App.meta = { formats: [], max_upload_mb: 300, client_version: '' };
  }
  if (!App.meta.formats) App.meta.formats = [];
}

function splitHash(path) {
  return String(path || '').split('/').filter(Boolean).map(s => {
    try { return decodeURIComponent(s); } catch (e) { return s; }
  });
}

async function renderRouteError(e) {
  if (e && e.status === 401) return; // api() 已处理登出与跳转
  if (App.token && App.user) {
    try {
      await renderPage({
        nav: '', title: '出错了',
        crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: '出错了' }]),
        html: errorHtml(e || {})
      });
      return;
    } catch (err) { /* 回退到裸错误页 */ }
  }
  renderBare(`<div class="share-wrap" style="padding-top:70px"><div class="card card-pad" style="max-width:520px;margin:0 auto;text-align:center">
    <div style="font-size:40px">⚠️</div><h3 style="margin:10px 0 6px">页面加载失败</h3>
    <p class="muted">${esc((e && e.message) || String(e))}</p>
    <a class="btn btn-primary" href="#/login" style="margin-top:10px">返回登录</a></div></div>`);
}

let _routeSeq = 0;
let _routeChain = Promise.resolve();

/**
 * 路由入口：把每次导航串行化。
 * 快速连续切换页面（例如连续点击多个文件）时，上一页较慢的接口响应返回后
 * 可能把新页面覆盖回旧内容；这里等待上一页的加载与渲染整体结束后再处理下一次导航。
 */
function onRoute() {
  _routeChain = _routeChain.then(() => _routeOnce().catch(() => {}), () => _routeOnce().catch(() => {}));
  return _routeChain;
}

async function _routeOnce() {
  const seq = ++_routeSeq;
  const { path, query } = parseHash();
  const segs = splitHash(path);
  App.route = { name: segs[0] || 'dashboard', params: {}, query };

  try {
    // 只读分享页：匿名可访问，不经过登录守卫
    if (segs[0] === 'share') {
      App.route.name = 'share';
      await pageShare(segs[1] || '', segs.slice(2), query);
      return;
    }
    if (segs[0] === 'login') {
      App.route.name = 'login';
      await pageLogin();
      return;
    }
    if (!App.token) { navigate('#/login'); return; }
    if (!App.user) {
      try { await refreshMe(); } catch (e) { /* 下面统一判断 */ }
      if (seq !== _routeSeq) return;
      if (!App.user) { logoutLocal(); navigate('#/login'); return; }
    }

    const [a, b, c] = segs;
    let result;
    if (!a || a === 'dashboard') result = await pageDashboard(query);
    else if (a === 'orgs') result = b ? await pageOrgDetail(b) : await pageOrgs();
    else if (a === 'profile') result = await pageProfile();
    else if (a === 'notifications') result = await pageNotifications();
    else if (a === 'trash') result = await pageTrash();
    else if (a === 'pulls') result = await pageAllPulls();
    else if (a === 'admin') result = await pageAdmin(query);
    else if (a === 'repos' && b) {
      const id = b, tab = c || 'tree';
      if (tab === 'tree') result = await pageRepoTree(id, query);
      else if (tab === 'file') result = await pageRepoFile(id, query);
      else if (tab === 'edit') result = await pageRepoEdit(id, query);
      else if (tab === 'commits') result = await pageRepoCommits(id, query);
      else if (tab === 'commit' && segs[3]) result = await pageCommitDetail(id, segs[3]);
      else if (tab === 'compare') result = await pageCompare(id, query);
      else if (tab === 'pulls' && segs[3]) result = await pagePullDetail(id, segs[3]);
      else if (tab === 'pulls') result = await pagePulls(id, query);
      else if (tab === 'branches') result = await pageBranches(id);
      else if (tab === 'settings') result = await pageSettings(id);
      else result = await pageRepoTree(id, query);
    } else {
      await renderPage({
        nav: '', title: '页面不存在',
        crumbs: crumbsHtml([{ label: '工作台', href: '#/dashboard' }, { label: '页面不存在' }]),
        html: `<div class="card card-pad" style="margin-top:30px;text-align:center"><div style="font-size:38px">🧭</div><h3 style="margin:8px 0 4px">页面不存在</h3>
          <p class="muted">找不到地址对应的页面：<code>${esc(path)}</code></p><a class="btn btn-primary" href="#/dashboard" style="margin-top:8px">返回总览</a></div>`
      });
      return;
    }
    void result;
  } catch (e) {
    if (seq !== _routeSeq) return;
    if (e && e.status === 401) return;
    renderRouteError(e);
  }
}

async function initApp() {
  bindGlobalDelegates();
  await loadMeta();
  if (!location.hash) {
    const sm = location.pathname.match(/^\/share\/([^/]+)\/?$/);
    if (sm) history.replaceState(null, '', '/#/share/' + sm[1]);
    else history.replaceState(null, '', App.token ? '#/dashboard' : '#/login');
  }
  window.addEventListener('hashchange', onRoute);
  await onRoute();
  // 定期刷新未读数（仅更新角标，不重绘页面）
  setInterval(async () => {
    if (!App.token || !App.user || document.hidden) return;
    try {
      const me = await api('GET', '/api/me');
      App.user = me.user; App.unread = me.unread;
      const sideCount = $('.sidebar .nav-item .count');
      const topDot = $('.topbar .icon-btn .dot');
      if (sideCount) sideCount.textContent = me.unread || '';
      if (topDot) {
        if (me.unread > 0) { topDot.textContent = me.unread > 99 ? '99+' : me.unread; topDot.style.display = ''; }
        else topDot.style.display = 'none';
      }
    } catch (e) { /* 静默失败，不打断当前操作 */ }
  }, 45000);
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initApp);
else initApp();
