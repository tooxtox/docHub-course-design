/* ============================================================
 * DocHub 前端核心：状态、API、图标、工具函数、Markdown、弹窗、布局
 * ============================================================ */
'use strict';

const App = {
  token: localStorage.getItem('dh_token') || '',
  user: null,
  unread: 0,
  meta: null,
  route: { name: '', params: {}, query: {} },
  timers: [],
};

/* ---------------- 基础工具 ---------------- */
const $ = (sel, root) => (root || document).querySelector(sel);
const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function fmtSize(n) {
  n = Number(n || 0);
  if (n < 1024) return n + ' B';
  if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB';
  if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(2) + ' MB';
  return (n / 1024 / 1024 / 1024).toFixed(2) + ' GB';
}

function pad2(n) { return String(n).padStart(2, '0'); }

function fmtTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

function relTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return '刚刚';
  if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
  if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前';
  if (diff < 86400 * 30) return Math.floor(diff / 86400) + ' 天前';
  return fmtTime(iso).slice(0, 10);
}

function todayStr() {
  const d = new Date();
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function qs(obj) {
  const p = new URLSearchParams();
  Object.keys(obj || {}).forEach(k => { if (obj[k] !== undefined && obj[k] !== null && obj[k] !== '') p.set(k, obj[k]); });
  const s = p.toString();
  return s ? '?' + s : '';
}

/* ---------------- 图标 ---------------- */
const IC = {
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9 21v-6h6v6"/>',
  repo: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19a2 2 0 0 1 2-2h13"/><path d="M9 7h6"/>',
  book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
  org: '<rect x="4" y="3" width="16" height="18" rx="1.5"/><path d="M9 7h1M14 7h1M9 11h1M14 11h1M9 15h1M14 15h1"/><path d="M10 21v-3h4v3"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
  trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  upload: '<path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 20h16"/>',
  download: '<path d="M12 4v12"/><path d="m7 11 5 5 5-5"/><path d="M4 20h16"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  commit: '<circle cx="12" cy="12" r="3.5"/><path d="M3 12h5.5M15.5 12H21"/>',
  branch: '<circle cx="6" cy="5" r="2.5"/><circle cx="6" cy="19" r="2.5"/><circle cx="18" cy="9" r="2.5"/><path d="M6 7.5v9"/><path d="M18 11.5c0 4-6 2.5-11.5 6"/>',
  pr: '<circle cx="6" cy="5" r="2.5"/><circle cx="6" cy="19" r="2.5"/><circle cx="18" cy="19" r="2.5"/><path d="M6 7.5v9"/><path d="M18 16.5v-5a3.5 3.5 0 0 0-3.5-3.5H10"/><path d="m12 5.5-2.5 2.5L12 10.5"/>',
  tag: '<path d="M20.6 13.4 12 22l-9-9V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.2"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.2a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.2a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3h.1a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.2a1.7 1.7 0 0 0 1 1.5h.1a1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9v.1a1.7 1.7 0 0 0 1.5 1h.2a2 2 0 1 1 0 4h-.2a1.7 1.7 0 0 0-1.5 1z"/>',
  share: '<circle cx="18" cy="5" r="2.5"/><circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="19" r="2.5"/><path d="m8.2 10.8 7.6-4.4M8.2 13.2l7.6 4.4"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
  compare: '<path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/>',
  check: '<path d="m5 12 5 5L20 7"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  refresh: '<path d="M21 12a9 9 0 0 1-15.5 6.2L3 16"/><path d="M3 12a9 9 0 0 1 15.5-6.2L21 8"/><path d="M21 3v5h-5M3 21v-5h5"/>',
  db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
  log: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h8M8 9h2"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a14 14 0 0 1 0 18 14 14 0 0 1 0-18z"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
  arrowLeft: '<path d="M19 12H5"/><path d="m12 19-7-7 7-7"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  merge: '<circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M6 21V9a9 9 0 0 0 9 9"/>',
  warn: '<path d="M12 3 2 21h20z"/><path d="M12 10v5M12 18v.5"/>',
  star: '<path d="m12 3 2.7 5.6 6.1.8-4.5 4.3 1.1 6L12 16.9 6.6 19.7l1.1-6L3.2 9.4l6.1-.8z"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
};
function icon(name, cls) {
  return `<svg class="${cls || ''}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${IC[name] || ''}</svg>`;
}

/* ---------------- API ---------------- */
async function api(method, path, body, opts) {
  opts = opts || {};
  const headers = {};
  if (App.token && !opts.noAuth) headers['Authorization'] = 'Bearer ' + App.token;
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined && body !== null) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  let resp;
  try {
    resp = await fetch(path, { method, headers, body: payload });
  } catch (e) {
    throw Object.assign(new Error('网络连接失败，请确认服务已启动'), { status: 0 });
  }
  let data = {};
  const text = await resp.text();
  try { data = text ? JSON.parse(text) : {}; } catch (e) { data = { error: text.slice(0, 200) }; }
  if (!resp.ok) {
    if (resp.status === 401 && !opts.noAuth && !location.hash.startsWith('#/login')) {
      logoutLocal();
      location.hash = '#/login';
    }
    throw Object.assign(new Error(data.error || ('请求失败（' + resp.status + '）')), { status: resp.status, data });
  }
  return data;
}

/* ---------------- 提示 / 弹窗 ---------------- */
function toast(msg, type) {
  const el = document.createElement('div');
  el.className = 'toast' + (type ? ' ' + type : '');
  el.textContent = msg;
  $('#toasts').appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity .3s'; setTimeout(() => el.remove(), 320); }, type === 'err' ? 4200 : 2400);
}
function toastErr(e) { toast((e && e.message) || String(e), 'err'); }

function openModal({ title, body, footer, wide, onMount }) {
  const root = $('#modal-root');
  root.innerHTML = `<div class="modal-mask" data-mask="1"><div class="modal ${wide ? 'wide' : ''}">
    <div class="modal-head"><h3>${esc(title || '')}</h3><button class="icon-btn" data-close="1">${icon('x')}</button></div>
    <div class="modal-body">${body || ''}</div>
    ${footer !== false ? `<div class="modal-foot">${footer || '<button class="btn" data-close="1">关闭</button>'}</div>` : ''}
  </div></div>`;
  const close = () => { root.innerHTML = ''; };
  root.querySelector('[data-mask]').addEventListener('mousedown', e => { if (e.target.dataset.mask) close(); });
  $$('[data-close]', root).forEach(b => b.addEventListener('click', close));
  if (onMount) onMount(root, close);
  return { root, close };
}

function confirmDialog(title, message, okText, danger) {
  return new Promise(resolve => {
    const m = openModal({
      title,
      body: `<p style="margin:4px 0 8px;color:var(--text-2)">${message}</p>`,
      footer: `<button class="btn" data-cancel="1">取消</button><button class="btn ${danger ? 'btn-danger-solid' : 'btn-primary'}" data-ok="1">${esc(okText || '确定')}</button>`,
      onMount(root, close) {
        $('[data-cancel]', root).onclick = () => { close(); resolve(false); };
        $('[data-ok]', root).onclick = () => { close(); resolve(true); };
      }
    });
  });
}

/* ---------------- 会话 ---------------- */
function logoutLocal() {
  App.token = ''; App.user = null; App.unread = 0;
  localStorage.removeItem('dh_token');
}

async function refreshMe() {
  if (!App.token) return null;
  try {
    const d = await api('GET', '/api/me', null, { noAuth: false });
    App.user = d.user; App.unread = d.unread;
    return d;
  } catch (e) {
    if (e.status === 401) return null;
    throw e;
  }
}

/* ---------------- Markdown 轻量渲染 ---------------- */
function mdInline(s) {
  let t = esc(s);
  t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
  t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  t = t.replace(/\*([^*]+)\*/g, '<em>$1</em>');
  t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  return t;
}
function renderMarkdown(src) {
  const lines = String(src || '').replace(/\r\n/g, '\n').split('\n');
  let html = '', inCode = false, listType = null, inTable = false;
  const closeList = () => { if (listType) { html += `</${listType}>`; listType = null; } };
  const closeTable = () => { if (inTable) { html += '</table>'; inTable = false; } };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^```/.test(line)) {
      if (!inCode) { closeList(); closeTable(); html += '<pre><code>'; inCode = true; }
      else { html += '</code></pre>'; inCode = false; }
      continue;
    }
    if (inCode) { html += esc(line) + '\n'; continue; }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) { closeList(); closeTable(); html += `<h${h[1].length}>${mdInline(h[2])}</h${h[1].length}>`; continue; }
    if (/^\s*[-*_]{3,}\s*$/.test(line)) { closeList(); closeTable(); html += '<hr>'; continue; }
    const bq = line.match(/^>\s?(.*)$/);
    if (bq) { closeList(); closeTable(); html += `<blockquote>${mdInline(bq[1])}</blockquote>`; continue; }
    const ul = line.match(/^\s*[-*+]\s+(.*)$/);
    const ol = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (ul || ol) {
      closeTable();
      const want = ul ? 'ul' : 'ol';
      if (listType !== want) { closeList(); html += `<${want}>`; listType = want; }
      html += `<li>${mdInline((ul || ol)[1])}</li>`;
      continue;
    }
    // 简单表格：| a | b |
    if (/^\s*\|.*\|\s*$/.test(line)) {
      closeList();
      const cells = line.trim().slice(1, -1).split('|').map(c => c.trim());
      if (!inTable) {
        // 下一行是分隔行时视为表头
        const next = lines[i + 1] || '';
        if (/^\s*\|?[\s:|-]+\|?\s*$/.test(next) && next.includes('-')) {
          html += '<table><thead><tr>' + cells.map(c => `<th>${mdInline(c)}</th>`).join('') + '</tr></thead><tbody>';
          inTable = true; i++; continue;
        }
      }
      html += '<tr>' + cells.map(c => `<td>${mdInline(c)}</td>`).join('') + '</tr>';
      continue;
    }
    closeTable();
    if (!line.trim()) { closeList(); continue; }
    closeList();
    html += `<p>${mdInline(line)}</p>`;
  }
  closeList(); closeTable();
  if (inCode) html += '</code></pre>';
  return html;
}

/* ---------------- 小组件 ---------------- */
const AV_COLORS = ['#2563eb', '#0d9488', '#7c3aed', '#db2777', '#d97706', '#0891b2', '#4f46e5', '#16a34a', '#be123c', '#475569'];
function avatar(name, cls) {
  const n = String(name || '?');
  let h = 0; for (let i = 0; i < n.length; i++) h = (h * 31 + n.charCodeAt(i)) >>> 0;
  const color = AV_COLORS[h % AV_COLORS.length];
  return `<span class="avatar ${cls || ''}" style="background:${color}" title="${esc(n)}">${esc(n.slice(0, 1).toUpperCase())}</span>`;
}

const FMT_TXT = { docx: 'W', doc: 'W', xlsx: 'X', xls: 'X', pptx: 'P', ppt: 'P', pdf: 'PDF', markdown: 'MD', txt: 'TXT', csv: 'CSV', image: 'IMG', binary: 'BIN' };
function fmtIcon(fmt) {
  return `<span class="fmt fmt-${esc(fmt)}">${FMT_TXT[fmt] || '?'}</span>`;
}

const VIS_TXT = {
  public: ['公开', 'badge-green', 'globe'],
  internal: ['内部可见', 'badge-amber', 'org'],
  private: ['私有', 'badge-slate', 'lock'],
};
function visBadge(v) {
  const x = VIS_TXT[v] || VIS_TXT.private;
  return `<span class="badge ${x[1]}">${x[0]}</span>`;
}

const ROLE_TXT = { owner: '所有者', admin: '管理员', developer: '开发者', readonly: '只读成员', read: '只读', anonymous: '匿名' };
const STATUS_TXT = { open: ['待审核', 'badge-green'], merged: ['已合并', 'badge-purple'], rejected: ['已驳回', 'badge-red'], closed: ['已关闭', 'badge-slate'] };

function statusBadge(s) {
  const x = STATUS_TXT[s] || [s, 'badge-slate'];
  return `<span class="badge ${x[1]}">${x[0]}</span>`;
}

function parseHash() {
  const raw = location.hash.replace(/^#/, '') || '/dashboard';
  const [pathPart, queryPart] = raw.split('?');
  const query = {};
  new URLSearchParams(queryPart || '').forEach((v, k) => { query[k] = v; });
  return { path: pathPart || '/dashboard', query };
}

function navigate(hash) { location.hash = hash; }

function crumbsHtml(items) {
  return items.map((it, i) => {
    const sep = i > 0 ? '<span class="sep">/</span>' : '';
    if (it.href && i < items.length - 1) return `${sep}<a href="${it.href}">${esc(it.label)}</a>`;
    return `${sep}<span class="cur">${esc(it.label)}</span>`;
  }).join('');
}

function bindGlobalDelegates() {
  document.addEventListener('click', e => {
    const a = e.target.closest('[data-href]');
    if (a) { e.preventDefault(); location.hash = a.dataset.href; }
    const cp = e.target.closest('[data-copy]');
    if (cp) {
      navigator.clipboard.writeText(cp.dataset.copy).then(() => toast('已复制到剪贴板', 'ok')).catch(() => toast('复制失败', 'err'));
    }
  });
}

function setPageTitle(t) { document.title = (t ? t + ' · ' : '') + 'DocHub'; }

/* 侧边栏与外壳 */
async function renderShell(activeNav) {
  const u = App.user || { username: '', display_name: '' };
  const nav = [
    { key: 'dashboard', label: '总览', icon: 'home', href: '#/dashboard' },
    { key: 'repos', label: '我的仓库', icon: 'repo', href: '#/dashboard?scope=mine' },
    { key: 'public', label: '公开仓库', icon: 'globe', href: '#/dashboard?scope=public' },
    { key: 'orgs', label: '组织与团队', icon: 'org', href: '#/orgs' },
    { key: 'pulls', label: '合并请求', icon: 'pr', href: '#/pulls' },
    { key: 'notifications', label: '通知', icon: 'bell', href: '#/notifications', count: App.unread },
    { key: 'trash', label: '回收站', icon: 'trash', href: '#/trash' },
  ];
  if (u.is_admin) nav.push({ key: 'admin', label: '管理后台', icon: 'shield', href: '#/admin' });
  return `<aside class="sidebar">
    <a class="brand" href="#/dashboard" style="text-decoration:none">
      <span class="brand-mark">D</span>
      <span><span class="brand-name">DocHub</span><br><span class="brand-sub">Docs · Version · Share</span></span>
    </a>
    <div class="nav-group-title">工作台</div>
    ${nav.map(n => `<a class="nav-item ${activeNav === n.key ? 'active' : ''}" href="${n.href}">${icon(n.icon)}<span>${n.label}</span>${n.count ? `<span class="count">${n.count}</span>` : ''}</a>`).join('')}
    <div class="sidebar-foot">
      <a class="nav-item" href="#/profile">${icon('user')}<span>个人设置</span></a>
      <div class="side-user" data-href="#/profile">
        ${avatar(u.display_name || u.username)}
        <div class="grow"><div class="name">${esc(u.display_name || u.username)}</div><div class="role">${u.is_admin ? '系统管理员' : '@' + esc(u.username)}</div></div>
      </div>
    </div>
  </aside>`;
}
