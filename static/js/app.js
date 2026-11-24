/* app.js -- shared front-end helpers for every page. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const LABELS = {
  priority: {critical:'Critical', high:'High', medium:'Medium', low:'Low'},
  type: {feature:'Feature', bug:'Bug', tech_debt:'Cleanup', research:'Research'},
  cos: {expedite:'Urgent', fixed_date:'Has a deadline', standard:'Normal', intangible:'No rush'},
};
const SIZES = ['XS','S','M','L','XL'];

/* ---------- API ---------- */
async function api(url, opts = {}) {
  const init = {method: opts.method || 'GET', headers: {}};
  if (opts.body instanceof FormData) init.body = opts.body;
  else if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  let res, data = {};
  try { res = await fetch(url, init); } catch (e) { toast('Connection problem', 'Could not reach the server.', 'error'); return {ok:false, status:0, data:{error:'offline'}}; }
  try { data = await res.json(); } catch (e) {}
  if (res.status === 401) { location.href = '/login'; }
  return {ok: res.ok && data.ok !== false, status: res.status, data};
}

/* ---------- toasts ---------- */
function toast(title, msg = '', type = 'info', ms = 5200) {
  const box = $('#toasts'); if (!box) return;
  const t = document.createElement('div');
  t.className = 'toast ' + type;
  t.setAttribute('role', 'status');
  t.innerHTML = `<div class="grow"><b>${esc(title)}</b>${msg ? `<span>${esc(msg)}</span>` : ''}</div><button class="tx" aria-label="Dismiss">&times;</button>`;
  const kill = () => { t.style.opacity = 0; t.style.transform = 'translateX(30px)'; t.style.transition = '.2s'; setTimeout(() => t.remove(), 200); };
  t.querySelector('.tx').onclick = kill;
  box.appendChild(t);
  if (ms) setTimeout(kill, ms);
  while (box.children.length > 5) box.firstChild.remove();
}

/* ---------- modal ---------- */
function openModal({title, body = '', foot = '', size = '', onOpen, onClose}) {
  const ov = document.createElement('div');
  ov.className = 'overlay';
  ov.innerHTML = `<div class="modal ${size}" role="dialog" aria-modal="true">
    <div class="modal-head"><h2>${title}</h2><button class="x" aria-label="Close">&times;</button></div>
    <div class="modal-body"></div>${foot !== null ? '<div class="modal-foot"></div>' : ''}</div>`;
  const b = $('.modal-body', ov), f = $('.modal-foot', ov);
  if (typeof body === 'string') b.innerHTML = body; else b.appendChild(body);
  if (f) { if (typeof foot === 'string') f.innerHTML = foot; else f.appendChild(foot); }
  const close = () => { ov.remove(); document.removeEventListener('keydown', esc_); onClose && onClose(); };
  const esc_ = (e) => { if (e.key === 'Escape' && ov === $$('.overlay').pop()) close(); };
  document.addEventListener('keydown', esc_);
  $('.x', ov).onclick = close;
  ov.addEventListener('mousedown', e => { if (e.target === ov) close(); });
  document.body.appendChild(ov);
  const first = $('input:not([type=checkbox]),textarea,select', b); if (first && !size.includes('wide')) first.focus();
  onOpen && onOpen(ov, close);
  return {el: ov, close, body: b, foot: f};
}
function confirmDialog(title, message, okLabel = 'Confirm', danger = false) {
  return new Promise(res => {
    const m = openModal({title: esc(title), size: 'narrow', body: `<p style="margin:0">${esc(message)}</p>`,
      foot: `<button class="btn btn-secondary" data-no>Cancel</button><button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" data-yes>${esc(okLabel)}</button>`,
      onClose: () => res(false)});
    $('[data-no]', m.el).onclick = () => { res(false); m.close(); };
    $('[data-yes]', m.el).onclick = () => { res(true); m.el.remove(); };
  });
}

/* ---------- small renderers ---------- */
function avatar(u, cls = '') {
  if (!u) return `<span class="avatar none ${cls}" title="Unassigned">?</span>`;
  return `<span class="avatar ${cls}" title="${esc(u.name)}">${esc(u.initials)}</span>`;
}
function fmtDate(iso, withTime = false) {
  if (!iso) return '';
  const d = new Date(iso.length <= 10 ? iso + 'T00:00:00' : iso);
  const o = {month: 'short', day: 'numeric'}; if (withTime) { o.hour = 'numeric'; o.minute = '2-digit'; }
  return d.toLocaleDateString(undefined, o).replace(',', withTime ? ' ·' : ',');
}
function timeAgo(iso) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return 'just now'; if (s < 3600) return Math.floor(s / 60) + ' min ago';
  if (s < 86400) return Math.floor(s / 3600) + ' h ago'; return Math.floor(s / 86400) + ' d ago';
}
const debounce = (fn, ms = 250) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const priBadge = (p) => `<span class="badge pri-${p}">${LABELS.priority[p] || p}</span>`;
const typeDot = (t) => `<span class="tc-type"><i class="tdot t-${t}"></i>${LABELS.type[t] || t}</span>`;
function opts(list, sel, valKey = 'id', lblKey = 'name', blank) {
  return (blank !== undefined ? `<option value="">${esc(blank)}</option>` : '') +
    list.map(o => `<option value="${esc(o[valKey])}" ${String(o[valKey]) === String(sel) ? 'selected' : ''}>${esc(o[lblKey])}</option>`).join('');
}

/* ---------- theme ---------- */
function getTheme() { return document.documentElement.dataset.theme || 'light'; }
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem('fiu-theme', t); } catch (e) {}
  const b = $('#theme-toggle'); if (b) { b.textContent = t === 'dark' ? '\u2600' : '\u263E'; b.title = t === 'dark' ? 'Switch to FIU Crisp White mode' : 'Switch to FIU Navy dark mode'; }
  document.dispatchEvent(new CustomEvent('themechange', {detail: t}));
}

/* ---------- countdown timer (daily meeting) ---------- */
class CountdownTimer {
  constructor(el, seconds = 900) { this.el = el; this.total = seconds; this.left = seconds; this.t = null; this.draw(); }
  draw() {
    const m = String(Math.floor(this.left / 60)).padStart(2, '0'), s = String(this.left % 60).padStart(2, '0');
    this.el.textContent = `${m}:${s}`;
    this.el.classList.toggle('low', this.left <= 60 && this.left > 0 && this.running);
  }
  get running() { return !!this.t; }
  start() { if (this.t) return; if (this.left <= 0) this.left = this.total;
    this.t = setInterval(() => { this.left--; this.draw();
      if (this.left <= 0) { this.pause(); toast("Time's up!", 'The 15 minute daily meeting is over. Continue any other talks later.', 'warning', 9000); } }, 1000); this.draw(); }
  pause() { clearInterval(this.t); this.t = null; this.draw(); }
  reset() { this.pause(); this.left = this.total; this.draw(); }
}

/* ---------- planning the next tasks ---------- */
async function openReplenish() {
  const r = await api('/api/backlog');
  if (!r.ok) return toast('Could not load the backlog', r.data.error || '', 'error');
  const {backlog, order_point: op} = r.data;
  const need = Math.max(op.threshold - op.ready_count, 1);
  const rows = backlog.length ? backlog.map((c, i) => `
    <label class="rank-row" style="cursor:pointer">
      <input type="checkbox" value="${c.id}" ${i < need ? 'checked' : ''}>
      <span class="num">${i + 1}</span>
      <span class="ttl">${esc(c.title)}<div class="small muted">${esc(c.key)} · ${LABELS.type[c.task_type]}${c.size ? ' · ' + c.size : ''}</div></span>
      ${priBadge(c.priority)}${avatar(c.assignee)}
    </label>`).join('') : '<div class="empty">The backlog is empty. Add cards first.</div>';
  const m = openModal({
    title: 'Plan next tasks', size: 'wide',
    body: `<div class="banner trigger" style="margin-bottom:14px"><span class="big">&#9888;</span><div><b>${esc(op.ready_column || 'Ready to Start')}</b> has <b>${op.ready_count}</b> card(s) and the minimum is <b>${op.threshold}</b>. Choose the tasks the team will start next. The most important ones are at the top.</div></div>
      <div class="rank-list">${rows}</div>`,
    foot: `<span class="muted small grow">Cards are moved in the order shown.</span><button class="btn btn-secondary" data-x>Cancel</button><button class="btn btn-primary" data-go>Move selected to ${esc(op.ready_column || 'Ready to Start')}</button>`});
  $('[data-x]', m.el).onclick = m.close;
  $('[data-go]', m.el).onclick = async () => {
    const ids = $$('input:checked', m.el).map(i => +i.value);
    if (!ids.length) return toast('Nothing selected', 'Tick at least one card.', 'warning');
    const res = await api('/api/backlog/replenish', {method: 'POST', body: {card_ids: ids}});
    if (res.ok) {
      toast('Tasks planned', `${res.data.moved} card(s) moved to ${op.ready_column}.`, 'success');
      (res.data.problems || []).forEach(p => toast('Not moved', p, 'warning', 8000));
      m.close(); document.dispatchEvent(new CustomEvent('board_changed', {detail: {kind: 'local'}}));
    } else toast('Could not plan tasks', res.data.error, 'error');
  };
}

/* ---------- notifications bell ---------- */
async function loadNotifications() {
  const r = await api('/api/notifications'); if (!r.ok) return;
  const dot = $('#bell-dot');
  if (dot) { dot.hidden = !r.data.unread; dot.textContent = r.data.unread; }
  const pop = $('#notif-pop'); if (!pop) return;
  pop.innerHTML = '<h4>Notifications</h4>' + (r.data.items.length ? r.data.items.map(n =>
    `<div class="notif-item ${n.level}">${esc(n.message)}<time>${timeAgo(n.at)}</time></div>`).join('') : '<div class="notif-item muted">Nothing yet.</div>');
}

/* ---------- boot ---------- */
document.addEventListener('DOMContentLoaded', () => {
  setTheme(getTheme());
  const tt = $('#theme-toggle'); if (tt) tt.onclick = () => setTheme(getTheme() === 'dark' ? 'light' : 'dark');
  const bell = $('#bell');
  if (bell) {
    bell.onclick = async (e) => {
      e.stopPropagation(); const pop = $('#notif-pop'); pop.hidden = !pop.hidden;
      if (!pop.hidden) { await loadNotifications(); await api('/api/notifications/seen', {method: 'POST'}); const d = $('#bell-dot'); if (d) d.hidden = true; }
    };
    document.addEventListener('click', e => { const p = $('#notif-pop'); if (p && !p.contains(e.target)) p.hidden = true; });
    loadNotifications();
  }
  document.addEventListener('board_changed', debounce(loadNotifications, 600));
});
