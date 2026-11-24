/* board.js -- the interactive Scrumban board. */
const S = {
  columns: [], cards: [], users: [], epics: [], iterations: [], perms: {}, me: null, flat: false,
  op: null, settings: {},
  f: {q: '', assignee: '', priority: '', type: '', cos: '', tag: '', aging: '', blocked: false},
  lane: localStorage.getItem('fiu-lane') || '', standup: false, doneExpanded: false, opSnoozed: false, dragId: null,
};
let suTimer = null;

/* ================= data ================= */
async function load() {
  const r = await api('/api/board');
  if (!r.ok) return;
  Object.assign(S, {columns: r.data.columns, cards: r.data.cards, users: r.data.users, epics: r.data.epics,
    iterations: r.data.iterations, perms: r.data.perms, me: r.data.me, flat: r.data.flat,
    op: r.data.order_point, settings: r.data.settings});
  fillFilterOptions();
  render();
}
const colById = (id) => S.columns.find(c => c.id === id);
const cardById = (id) => S.cards.find(c => c.id === id);

/* ================= filters ================= */
function fillFilterOptions() {
  const a = $('#f-assignee'), keep = a.value;
  a.innerHTML = '<option value="">Anyone</option><option value="none">Unassigned</option>' +
    S.users.map(u => `<option value="${u.id}">${esc(u.name)}</option>`).join('');
  a.value = S.f.assignee;
  const t = $('#f-tag'), tags = [...new Set(S.cards.flatMap(c => c.tags))].sort((x, y) => x.localeCompare(y));
  t.innerHTML = '<option value="">Any tag</option>' + tags.map(x => `<option>${esc(x)}</option>`).join('');
  t.value = S.f.tag;
  $('#f-lane').value = S.lane;
}
function matches(c) {
  const f = S.f;
  if (f.q) {
    const q = f.q.toLowerCase();
    const hay = `${c.key} ${c.id} ${c.title} ${c.tags.join(' ')} ${c.description}`.toLowerCase();
    if (!hay.includes(q.replace(/^#/, ''))) return false;
  }
  if (f.assignee === 'none' ? c.assignee : (f.assignee && (!c.assignee || String(c.assignee.id) !== f.assignee))) return false;
  if (f.priority && c.priority !== f.priority) return false;
  if (f.type && c.task_type !== f.type) return false;
  if (f.cos && c.class_of_service !== f.cos) return false;
  if (f.tag && !c.tags.includes(f.tag)) return false;
  if (f.blocked && !c.blocked) return false;
  if (f.aging && !(c.aging_days > +f.aging && !['backlog', 'done'].includes(c.column_kind))) return false;
  return true;
}
const filtersActive = () => Object.values(S.f).some(v => v);

function bindFilters() {
  const map = {'f-assignee': 'assignee', 'f-priority': 'priority', 'f-type': 'type', 'f-cos': 'cos', 'f-tag': 'tag', 'f-aging': 'aging'};
  Object.entries(map).forEach(([id, k]) => $('#' + id).onchange = e => { S.f[k] = e.target.value; render(); });
  $('#f-q').oninput = debounce(e => { S.f.q = e.target.value.trim(); render(); }, 120);
  $('#f-blocked').onchange = e => { S.f.blocked = e.target.checked; render(); };
  $('#f-lane').onchange = e => { S.lane = e.target.value; localStorage.setItem('fiu-lane', S.lane); render(); };
  $('#f-clear').onclick = () => {
    S.f = {q: '', assignee: '', priority: '', type: '', cos: '', tag: '', aging: '', blocked: false};
    $('#f-q').value = ''; $('#f-blocked').checked = false;
    ['priority', 'type', 'cos', 'aging'].forEach(k => $('#f-' + k).value = '');
    fillFilterOptions(); render();
  };
}

/* ================= rendering ================= */
function ageLabel(d) { return d < 1 ? '<1d' : Math.round(d) + 'd'; }

function cardHTML(c) {
  const showAge = !['backlog', 'done'].includes(c.column_kind);
  const pct = c.subtasks_total ? Math.round(c.subtasks_done / c.subtasks_total * 100) : 0;
  const dodFull = c.dod_total && c.dod_done === c.dod_total;
  const idx = S.columns.findIndex(x => x.id === c.column_id);
  const prev = S.columns[idx - 1], next = S.columns[idx + 1];
  const canMove = S.perms.move_card;
  // position of this card inside its column (used by the up / down arrows)
  const order = S.cards.filter(x => x.column_id === c.column_id).sort((a, b) => a.rank - b.rank);
  const pos = order.findIndex(x => x.id === c.id);
  const arrows = (canMove && c.column_kind !== 'done' && order.length > 1) ? `<span class="ud">
      <button class="qm ud-b" data-ud="-1" title="Move up in this column" aria-label="Move ${esc(c.key)} up" ${pos <= 0 ? 'disabled' : ''}>&#9650;</button>
      <button class="qm ud-b" data-ud="1" title="Move down in this column" aria-label="Move ${esc(c.key)} down" ${pos >= order.length - 1 ? 'disabled' : ''}>&#9660;</button></span>` : '';
  const spot = S.standup && (c.blocked || c.stale || c.aging_level !== 'ok') && !['backlog', 'done'].includes(c.column_kind);
  const quick = canMove ? `<div class="tc-actions">
      ${prev ? `<button class="qm" data-mv="${prev.id}" title="Move to ${esc(prev.name)}">&#8249; ${esc(short(prev.name))}</button>` : ''}
      ${next ? `<button class="qm" data-mv="${next.id}" title="Move to ${esc(next.name)}">${esc(short(next.name))} &#8250;</button>` : ''}
    </div>` : '';
  return `<article class="tc p-${c.priority} ${c.blocked ? 'blocked' : ''} ${spot ? 'spot' : ''} ${c.column_kind === 'done' ? 'is-done' : ''}"
      data-id="${c.id}" tabindex="0" draggable="${canMove}" aria-label="${esc(c.key)} ${esc(c.title)}">
    ${c.blocked ? '<span class="tc-flag">Blocked</span>' : (c.stale ? '<span class="tc-flag stale">Not updated</span>' : '')}
    <div class="tc-top"><span class="tc-id">${esc(c.key)}</span>${typeDot(c.task_type)}<span class="spacer"></span>${arrows}${priBadge(c.priority)}</div>
    <div class="tc-title" data-open>${esc(c.title)}</div>
    ${c.blocked && c.block_reason ? `<div class="tc-reason">&#9888; ${esc(c.block_reason)}</div>` : ''}
    ${(c.tags.length || c.size || c.class_of_service !== 'standard') ? `<div class="tc-tags">
      ${c.class_of_service !== 'standard' ? `<span class="chip" style="background:var(--blue);color:#fff">${LABELS.cos[c.class_of_service]}</span>` : ''}
      ${c.size ? `<span class="chip" title="Size">&#9645; ${c.size}</span>` : ''}
      ${c.tags.slice(0, 3).map(t => `<span class="chip">#${esc(t)}</span>`).join('')}</div>` : ''}
    ${c.subtasks_total ? `<div class="tc-prog"><div class="lbl"><span>Subtasks</span><span>${c.subtasks_done}/${c.subtasks_total}</span></div><div class="meter"><i style="width:${pct}%"></i></div></div>` : ''}
    <div class="tc-foot">
      ${avatar(c.assignee)}
      ${c.due_date ? `<span class="due ${c.overdue ? 'overdue' : ''}" title="Due date">&#128197; ${fmtDate(c.due_date)}${c.overdue ? ' · overdue' : ''}</span>` : ''}
      <span class="spacer"></span>
      ${c.dod_total ? `<span class="dod ${dodFull ? 'full' : ''}" title="Done checklist">${dodFull ? '&#10004;' : '&#9744;'} ${c.dod_done}/${c.dod_total}</span>` : ''}
      ${c.comments ? `<span title="Comments">&#128172; ${c.comments}</span>` : ''}
      ${showAge ? `<span class="age ${c.aging_level}" title="Days in this column">&#9201; ${ageLabel(c.aging_days)}</span>` : ''}
    </div>${quick}</article>`;
}
const short = (n) => n.replace(/\s*\(.*\)/, '').split('/')[0].trim();

function headHTML(col, lane = false) {
  const lim = col.wip_limit;
  const pill = lim ? `${col.count}/${lim}` : col.count;
  const mode = lim ? `<span class="mode" title="${col.wip_mode === 'hard' ? 'Strict limit: going past it needs a manager approval' : 'Warning limit: going past it is allowed but recorded'}">${col.wip_mode === 'hard' ? 'strict' : 'warning'}</span>` : '';
  const add = (S.perms.create_card && ['backlog', 'ready'].includes(col.kind)) ? `<button class="add-btn" data-add="${col.id}" title="Add a card here" aria-label="Add card">+</button>` : '';
  if (lane) return `<div class="lh ${col.state === 'at_limit' ? 'at-limit' : ''} ${col.state === 'over' ? 'over' : ''}"><span>${esc(col.name)}</span><span>${pill}</span></div>`;
  return `<div class="col-head"><h3 title="${esc(col.name)}">${esc(col.name)}</h3>${mode}<span class="wip-pill">${pill}</span>${add}</div>`;
}

function colCards(col, list) {
  let cards = list.filter(c => c.column_id === col.id);
  if (col.kind === 'done') cards.sort((a, b) => (b.completed_at || '').localeCompare(a.completed_at || ''));
  return cards;
}

function bodyHTML(col, cards, laneKey) {
  let shown = cards, more = '';
  if (col.kind === 'done' && !S.doneExpanded && cards.length > 8 && !laneKey) {
    shown = cards.slice(0, 8);
    more = `<button class="btn btn-ghost btn-sm" data-expand>Show ${cards.length - 8} more done</button>`;
  }
  return shown.map(cardHTML).join('') + more || '<div class="col-empty">Drop a card here</div>';
}

function laneGroups(cards) {
  const L = S.lane;
  const defs = [];
  if (L === 'assignee') { S.users.forEach(u => defs.push({key: String(u.id), label: u.name, who: u})); defs.push({key: '', label: 'Unassigned'}); }
  if (L === 'priority') ['critical', 'high', 'medium', 'low'].forEach(p => defs.push({key: p, label: LABELS.priority[p] + ' priority'}));
  if (L === 'epic') { S.epics.forEach(e => defs.push({key: String(e.id), label: e.name})); defs.push({key: '', label: 'No epic'}); }
  if (L === 'cos') ['expedite', 'fixed_date', 'standard', 'intangible'].forEach(k => defs.push({key: k, label: LABELS.cos[k]}));
  const keyOf = (c) => L === 'assignee' ? String(c.assignee?.id ?? '') : L === 'priority' ? c.priority :
    L === 'epic' ? String(c.epic?.id ?? '') : c.class_of_service;
  defs.forEach(d => d.cards = cards.filter(c => keyOf(c) === d.key));
  return defs.filter(d => d.cards.length);
}

function render() {
  if (S.dragId) { S.pendingRender = true; return; }
  const vis = S.cards.filter(matches);
  const total = S.cards.length;
  $('#f-count').textContent = filtersActive() ? `Showing ${vis.length} of ${total}` : `${total} cards`;
  renderBanner();
  const root = $('#board');
  const sc = root.parentElement.scrollLeft;
  if (!S.lane) {
    root.innerHTML = S.columns.map(col => `
      <section class="col kind-${col.kind} ${col.state === 'at_limit' ? 'at-limit' : ''} ${col.state === 'over' ? 'over' : ''}" data-col="${col.id}" aria-label="${esc(col.name)}">
        ${headHTML(col)}<div class="col-body" data-col="${col.id}">${bodyHTML(col, colCards(col, vis))}</div></section>`).join('');
  } else {
    const groups = laneGroups(vis);
    root.style.display = 'block';
    root.innerHTML = `<div class="lane-heads">${S.columns.map(c => headHTML(c, true)).join('')}</div>` +
      (groups.map(g => `<div class="lane"><div class="lane-head">${g.who ? avatar(g.who) : ''}<b>${esc(g.label)}</b><span class="chip">${g.cards.length}</span></div>
        <div class="board">${S.columns.map(col => `<section class="col kind-${col.kind}" data-col="${col.id}"><div class="col-body" data-col="${col.id}" data-lane="${esc(g.key)}">${bodyHTML(col, colCards(col, g.cards), true)}</div></section>`).join('')}</div></div>`).join('')
        || '<div class="empty panel">No cards match the current filters.</div>');
  }
  if (!S.lane) root.style.display = '';
  root.parentElement.scrollLeft = sc;
  renderStandupPeople();
  const over = S.columns.filter(c => c.state === 'over'), at = S.columns.filter(c => c.state === 'at_limit');
  $('#board-sub').innerHTML = over.length ? `<b style="color:var(--magenta)">&#9888; ${over.map(c => esc(c.name)).join(', ')} over its work limit.</b> No more cards can be moved in until it is back within the limit, unless a manager approves it.`
    : at.length ? `${at.map(c => esc(c.name)).join(', ')} is full. Finish a card before starting another.` : 'Move cards from left to right as work moves forward. Each column can only hold so many cards at once.';
  wireBoard();
}

function renderBanner() {
  const b = $('#op-banner'), op = S.op;
  if (op && op.triggered && !S.opSnoozed) {
    b.innerHTML = `<div class="banner trigger" role="alert"><span class="big">&#9888;</span>
      <div class="grow"><b>Time to plan.</b> ${esc(op.ready_column)} has only <b>${op.ready_count}</b> card(s), below the minimum of <b>${op.threshold}</b>. Hold a short meeting to choose the next tasks. ${op.backlog_available} card(s) are waiting in the backlog.</div>
      ${S.perms.move_card ? '<button class="btn" id="op-go">Plan next tasks</button>' : ''}<button class="btn btn-ghost btn-sm" id="op-snooze">Snooze</button></div>`;
    const go = $('#op-go'); if (go) go.onclick = openReplenish;
    $('#op-snooze').onclick = () => { S.opSnoozed = true; renderBanner(); };
  } else b.innerHTML = '';
}

/* ================= wiring: clicks + drag & drop ================= */
function wireBoard() {
  $$('.tc').forEach(el => {
    const id = +el.dataset.id;
    el.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target === el) openCard(id); });
    el.querySelector('[data-open]').onclick = () => openCard(id);
    $$('[data-mv]', el).forEach(b => b.onclick = (e) => { e.stopPropagation(); moveCard(id, +b.dataset.mv); });
    $$('[data-ud]', el).forEach(b => b.onclick = (e) => { e.stopPropagation(); moveWithin(id, +b.dataset.ud); });
    el.ondragstart = (e) => { S.dragId = id; el.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(id)); };
    el.ondragend = () => { setTimeout(() => { S.dragId = null; if (S.pendingRender) { S.pendingRender = false; render(); } }, 50); el.classList.remove('dragging'); $$('.col').forEach(c => c.classList.remove('drag-over', 'deny')); };
  });
  $$('[data-add]').forEach(b => b.onclick = () => openCardForm(null, +b.dataset.add));
  const ex = $('[data-expand]'); if (ex) ex.onclick = () => { S.doneExpanded = true; render(); };
  $$('.col-body').forEach(body => {
    const col = colById(+body.dataset.col), wrap = body.closest('.col');
    body.ondragover = (e) => {
      if (!S.dragId) return; e.preventDefault();
      const c = cardById(S.dragId);
      const deny = c && c.column_id !== col.id && col.wip_limit && col.count >= col.wip_limit && col.wip_mode === 'hard';
      wrap.classList.add('drag-over'); wrap.classList.toggle('deny', !!deny);
    };
    body.ondragleave = (e) => { if (!wrap.contains(e.relatedTarget)) wrap.classList.remove('drag-over', 'deny'); };
    body.ondrop = (e) => {
      e.preventDefault(); wrap.classList.remove('drag-over', 'deny');
      const id = S.dragId || +e.dataTransfer.getData('text/plain'); if (!id) return;
      const els = $$('.tc', body).filter(x => +x.dataset.id !== id);
      let before = null;
      for (const x of els) { const r = x.getBoundingClientRect(); if (e.clientY < r.top + r.height / 2) { before = +x.dataset.id; break; } }
      let pos = null;
      if (before !== null && col.kind !== 'done') {
        const full = S.cards.filter(c => c.column_id === col.id && c.id !== id).sort((a, b) => a.rank - b.rank);
        const i = full.findIndex(c => c.id === before); pos = i < 0 ? null : i;
      }
      moveCard(id, col.id, pos, null, body.dataset.lane);
    };
  });
}

/* ================= moving ================= */
// Up / down arrows: change the order of a card inside its own column (dir = -1 up, +1 down).
async function moveWithin(id, dir) {
  const card = cardById(id);
  if (!card) return;
  const order = S.cards.filter(c => c.column_id === card.column_id).sort((a, b) => a.rank - b.rank);
  const i = order.findIndex(c => c.id === id), j = i + dir;
  if (i < 0 || j < 0 || j >= order.length) return;
  // the server counts positions without the moving card, so the new spot is simply index j
  const r = await api(`/api/cards/${id}/move`, {method: 'POST', body: {to_col_id: card.column_id, position: j}});
  if (r.ok) { toast(`${card.key} moved ${dir < 0 ? 'up' : 'down'}`, `Now number ${j + 1} of ${order.length} in ${colById(card.column_id).name}`, 'success', 1800); await load(); }
  else toast('Could not reorder', (r.data && r.data.error) || 'Try again.', 'error');
}
async function moveCard(id, colId, position = null, override = null, laneVal) {
  const card = cardById(id);
  if (!card) return;
  const r = await api(`/api/cards/${id}/move`, {method: 'POST', body: {to_col_id: colId, position, override_reason: override}});
  if (r.ok) {
    const d = r.data;
    if (d.override) toast('Approval saved', 'The limit break and your reason are saved in the card history.', 'warning');
    if (d.warning) toast(d.violation ? 'Work limit passed' : 'Work limit reached', d.warning, d.violation ? 'error' : 'warning', 7000);
    else if (d.moved) toast(`${card.key} moved`, `${d.from} → ${d.to}`, 'success', 2200);
    if (d.planning_trigger) toast('Time to plan', 'Ready to Start is running low. Choose the next tasks.', 'warning', 8000);
    if (laneVal !== undefined && S.lane) await applyLaneChange(card, laneVal);
    await load();
    return;
  }
  const d = r.data;
  if (d.code === 'wip_blocked') {
    if (d.can_override) overrideDialog(card, colById(colId), d.error, position, laneVal);
    else toast('Cannot move: column is full', d.error, 'error', 7000);
  } else if (d.code === 'dod_incomplete') {
    toast('Checklist not finished', d.error, 'error', 7000);
    openCard(id, 'lists');
  } else toast('Could not move card', d.error || 'Something went wrong.', 'error');
  load();
}
async function applyLaneChange(card, val) {
  const L = S.lane, body = {};
  if (L === 'assignee' && String(card.assignee?.id ?? '') !== val) body.assignee_id = val || null;
  if (L === 'priority' && card.priority !== val) body.priority = val;
  if (L === 'epic' && String(card.epic?.id ?? '') !== val) body.epic_id = val || null;
  if (L === 'cos' && card.class_of_service !== val) body.class_of_service = val;
  if (Object.keys(body).length) {
    const r = await api(`/api/cards/${card.id}`, {method: 'PATCH', body});
    if (r.ok) toast('Card updated', `Moved to another group (${Object.keys(body)[0].replace('_id', '')} changed).`, 'info', 2600);
  }
}
function overrideDialog(card, col, msg, position, laneVal) {
  const m = openModal({
    title: '&#9888; Work limit: manager approval', size: 'narrow',
    body: `<p style="margin-top:0">${esc(msg)}</p>
      <p class="small muted">Moving <b>${esc(card.key)}</b> into <b>${esc(col.name)}</b> will go over its limit. This is only allowed with a reason, and the reason is saved in the card history.</p>
      <label class="f" for="ov-reason">Reason</label><textarea id="ov-reason" placeholder="e.g. Registration opens Monday; advising office needs this live."></textarea>`,
    foot: '<button class="btn btn-secondary" data-no>Cancel</button><button class="btn btn-danger" data-go>Approve &amp; move</button>'});
  $('[data-no]', m.el).onclick = m.close;
  $('[data-go]', m.el).onclick = () => {
    const reason = $('#ov-reason', m.el).value.trim();
    if (reason.length < 3) return toast('Reason required', 'Explain why the limit should be passed.', 'warning');
    m.close(); moveCard(card.id, col.id, position, reason, laneVal);
  };
}

/* ================= card form (create) ================= */
function formHTML(c, colId) {
  c = c || {};
  const dis = c.id && !S.perms.edit_card ? 'disabled' : '';
  const cols = S.columns.filter(x => ['backlog', 'ready'].includes(x.kind));
  return `<div class="form-grid" id="card-form">
    <div class="full"><label class="f" for="cf-title">Title</label><input id="cf-title" value="${esc(c.title || '')}" maxlength="240" ${dis} placeholder="What needs to happen?"></div>
    <div class="full"><label class="f" for="cf-desc">Description</label><textarea id="cf-desc" ${dis}>${esc(c.description || '')}</textarea></div>
    <div><label class="f" for="cf-type">Task type</label><select id="cf-type" ${dis}>${Object.entries(LABELS.type).map(([k, v]) => `<option value="${k}" ${c.task_type === k ? 'selected' : ''}>${v}</option>`).join('')}</select></div>
    <div><label class="f" for="cf-pri">Priority</label><select id="cf-pri" ${dis}>${Object.entries(LABELS.priority).map(([k, v]) => `<option value="${k}" ${(c.priority || 'medium') === k ? 'selected' : ''}>${v}</option>`).join('')}</select></div>
    <div><label class="f" for="cf-cos">Urgency</label><select id="cf-cos" ${dis}>${Object.entries(LABELS.cos).map(([k, v]) => `<option value="${k}" ${(c.class_of_service || 'standard') === k ? 'selected' : ''}>${v}</option>`).join('')}</select></div>
    <div><label class="f" for="cf-size">Size (optional)</label><select id="cf-size" ${dis}><option value="">No estimate</option>${SIZES.map(s => `<option ${c.size === s ? 'selected' : ''}>${s}</option>`).join('')}</select></div>
    <div><label class="f" for="cf-who">Person</label><select id="cf-who" ${dis}>${opts(S.users, c.assignee?.id, 'id', 'name', 'Unassigned')}</select></div>
    <div><label class="f" for="cf-due">Due date</label><input id="cf-due" type="date" value="${c.due_date || ''}" ${dis}></div>
    <div><label class="f" for="cf-epic">Project area</label><select id="cf-epic" ${dis}>${opts(S.epics, c.epic?.id, 'id', 'name', 'No epic')}</select></div>
    <div><label class="f" for="cf-iter">Sprint</label><select id="cf-iter" ${dis}>${opts(S.iterations, c.iteration?.id, 'id', 'name', 'No sprint')}</select></div>
    <div class="${c.id ? 'full' : ''}"><label class="f" for="cf-tags">Tags (comma separated)</label><input id="cf-tags" value="${esc((c.tags || []).join(', '))}" ${dis}></div>
    ${c.id ? '' : `<div><label class="f" for="cf-col">Add to</label><select id="cf-col">${opts(cols, colId, 'id', 'name')}</select></div>
    <div class="full"><label class="f" for="cf-subs">Subtasks (one per line, optional)</label><textarea id="cf-subs" style="min-height:60px"></textarea></div>`}
  </div>`;
}
function readForm(root) {
  const v = (id) => { const e = $('#' + id, root); return e ? e.value : undefined; };
  return {title: v('cf-title'), description: v('cf-desc'), task_type: v('cf-type'), priority: v('cf-pri'),
    class_of_service: v('cf-cos'), size: v('cf-size') || null, assignee_id: v('cf-who') || null,
    due_date: v('cf-due') || null, epic_id: v('cf-epic') || null, iteration_id: v('cf-iter') || null, tags: v('cf-tags')};
}
function openCardForm(card, colId) {
  const m = openModal({title: 'New card', body: formHTML(null, colId || (S.columns.find(c => c.kind === 'backlog') || {}).id),
    foot: '<button class="btn btn-secondary" data-no>Cancel</button><button class="btn btn-primary" data-go>Create card</button>'});
  $('[data-no]', m.el).onclick = m.close;
  const go = async () => {
    const body = readForm(m.el); body.column_id = $('#cf-col', m.el).value;
    body.subtasks = ($('#cf-subs', m.el).value || '').split('\n').map(x => x.trim()).filter(Boolean);
    if (!body.title.trim()) return toast('Title required', 'Give the card a title.', 'warning');
    const r = await api('/api/cards', {method: 'POST', body});
    if (r.ok) { m.close(); toast('Card created', r.data.card.key + ' added to the board.', 'success'); load(); }
    else toast('Could not create card', r.data.error, 'error');
  };
  $('[data-go]', m.el).onclick = go;
  $('#cf-title', m.el).addEventListener('keydown', e => { if (e.key === 'Enter') go(); });
}

/* ================= card detail ================= */
const EV_LABEL = {create: 'Created', move: 'Moved', violation: 'Limit passed', override: 'Manager approval', correction: 'Limit fixed',
  block: 'Blocked', unblock: 'Unblocked', edit: 'Edited', comment: 'Comment', subtask: 'Subtask', dod: 'Checklist',
  automation: 'Automatic action', rollover: 'Moved to next sprint', rank: 'Reordered', import: 'Imported', delete: 'Deleted', note: 'Note'};

async function openCard(id, tab = 'details') {
  const r = await api('/api/cards/' + id);
  if (!r.ok) return toast('Card not found', r.data.error || '', 'error');
  let c = r.data.card, cur = tab;
  const canEdit = S.perms.edit_card;
  const m = openModal({title: '', size: 'wide', body: '<div id="cm"></div>',
    foot: `${S.perms.delete_card ? '<button class="btn btn-ghost" data-del style="color:var(--magenta)">Delete</button>' : ''}<span class="spacer"></span>
      ${canEdit ? '<button class="btn btn-secondary" data-block></button><button class="btn btn-primary" data-save>Save changes</button>' : ''}`});
  const body = $('#cm', m.el);

  async function refresh(keep = true) {
    const rr = await api('/api/cards/' + id); if (!rr.ok) return;
    c = rr.data.card; draw();
  }
  function draw() {
    $('.modal-head h2', m.el).innerHTML = `<span style="color:var(--bright)">${esc(c.key)}</span> &nbsp;·&nbsp; ${esc(c.title)}`;
    const bb = $('[data-block]', m.el); if (bb) bb.textContent = c.blocked ? 'Clear block' : 'Mark as blocked';
    const sv = $('[data-save]', m.el); if (sv) sv.style.display = cur === 'details' ? '' : 'none';
    const tabs = [['details', 'Details'], ['lists', `Checklists (${c.subtasks_done + c.dod_done}/${c.subtasks_total + c.dod_total})`], ['comments', `Comments (${c.comment_list.length})`], ['activity', 'Audit trail']];
    body.innerHTML = `<div class="row" style="margin-bottom:12px">
        <span class="status-tag st-${c.column_kind === 'done' ? 'done' : c.column_kind === 'blocked' ? 'blocked' : c.column_kind === 'active' || c.column_kind === 'review' ? 'progress' : 'planned'}">${esc(c.column_name)}</span>
        ${priBadge(c.priority)}${c.blocked ? '<span class="status-tag st-blocked">Blocked</span>' : ''}${c.stale ? '<span class="status-tag st-active">Not updated</span>' : ''}
        ${!['backlog', 'done'].includes(c.column_kind) ? `<span class="age ${c.aging_level}">&#9201; ${c.aging_days} days in this column</span>` : ''}
        ${c.rollover_count ? `<span class="chip">&#8635; moved to a new sprint ${c.rollover_count}×</span>` : ''}
        <span class="spacer"></span><span class="small muted">Created ${fmtDate(c.created_at)}${c.completed_at ? ' · Done ' + fmtDate(c.completed_at) : ''}</span></div>
      ${c.blocked && c.block_reason ? `<div class="banner" style="border-left:5px solid var(--magenta)"><b style="color:var(--magenta)">Blocked:</b>&nbsp;${esc(c.block_reason)}</div>` : ''}
      <div class="tabs">${tabs.map(([k, l]) => `<button class="tab ${cur === k ? 'active' : ''}" data-tab="${k}">${l}</button>`).join('')}</div>
      <div id="tabbody"></div>`;
    $$('.tab', body).forEach(t => t.onclick = () => { cur = t.dataset.tab; draw(); });
    const tb = $('#tabbody', body);
    if (cur === 'details') tb.innerHTML = formHTML(c);
    if (cur === 'lists') drawLists(tb);
    if (cur === 'comments') drawComments(tb);
    if (cur === 'activity') drawActivity(tb);
  }

  function drawLists(tb) {
    const sp = c.subtasks_total ? Math.round(c.subtasks_done / c.subtasks_total * 100) : 0;
    const dp = c.dod_total ? Math.round(c.dod_done / c.dod_total * 100) : 100;
    tb.innerHTML = `<div class="grid g2">
      <div class="panel"><div class="panel-title"><h3>Subtasks</h3><span class="chip">${c.subtasks_done}/${c.subtasks_total}</span></div>
        <div class="meter"><i style="width:${sp}%"></i></div>
        <ul class="checklist" style="margin-top:10px">${c.subtasks.map(x => `<li class="${x.done ? 'done' : ''}"><input type="checkbox" data-sub="${x.id}" ${x.done ? 'checked' : ''} ${canEdit ? '' : 'disabled'}><span>${esc(x.title)}</span>${canEdit ? `<button class="del" data-delsub="${x.id}" aria-label="Delete">&times;</button>` : ''}</li>`).join('') || '<li class="muted">No subtasks yet.</li>'}</ul>
        ${canEdit ? '<div class="row" style="margin-top:10px"><input id="new-sub" placeholder="Add a subtask…" class="grow"><button class="btn btn-secondary btn-sm" id="add-sub">Add</button></div>' : ''}</div>
      <div class="panel ${dp === 100 ? '' : 'hl-row'}"><div class="panel-title"><h3>Done checklist</h3><span class="chip">${c.dod_done}/${c.dod_total}</span></div>
        <div class="meter"><i class="${dp === 100 ? '' : 'warn'}" style="width:${dp}%"></i></div>
        <p class="small muted" style="margin:8px 0 0">${dp === 100 ? 'Every item is checked. This card can move to Done.' : 'All items must be checked before this card can enter a Done column.'}</p>
        <ul class="checklist" style="margin-top:8px">${c.dod.map(x => `<li class="${x.checked ? 'done' : ''}"><input type="checkbox" data-dod="${x.id}" ${x.checked ? 'checked' : ''} ${canEdit ? '' : 'disabled'}><span>${esc(x.text)}</span>${x.source !== 'card' ? `<span class="chip" style="margin-left:6px">${x.source === 'global' ? 'global' : esc(x.source)}</span>` : ''}${canEdit ? `<button class="del" data-deldod="${x.id}" aria-label="Delete">&times;</button>` : ''}</li>`).join('') || '<li class="muted">No checklist items.</li>'}</ul>
        ${canEdit ? '<div class="row" style="margin-top:10px"><input id="new-dod" placeholder="Add a checklist item for this card…" class="grow"><button class="btn btn-secondary btn-sm" id="add-dod">Add</button></div>' : ''}</div></div>`;
    $$('[data-sub]', tb).forEach(i => i.onchange = async () => { await api('/api/subtasks/' + i.dataset.sub, {method: 'PATCH', body: {done: i.checked}}); await refresh(); load(); });
    $$('[data-delsub]', tb).forEach(b => b.onclick = async () => { await api('/api/subtasks/' + b.dataset.delsub, {method: 'DELETE'}); await refresh(); load(); });
    $$('[data-dod]', tb).forEach(i => i.onchange = async () => { await api('/api/dod/' + i.dataset.dod, {method: 'PATCH', body: {checked: i.checked}}); await refresh(); load(); });
    $$('[data-deldod]', tb).forEach(b => b.onclick = async () => { await api('/api/dod/' + b.dataset.deldod, {method: 'DELETE'}); await refresh(); load(); });
    const addSub = async () => { const v = $('#new-sub', tb).value.trim(); if (!v) return; await api(`/api/cards/${id}/subtasks`, {method: 'POST', body: {title: v}}); await refresh(); load(); };
    const addDod = async () => { const v = $('#new-dod', tb).value.trim(); if (!v) return; await api(`/api/cards/${id}/dod`, {method: 'POST', body: {text: v}}); await refresh(); load(); };
    if (canEdit) {
      $('#add-sub', tb).onclick = addSub; $('#new-sub', tb).addEventListener('keydown', e => { if (e.key === 'Enter') addSub(); });
      $('#add-dod', tb).onclick = addDod; $('#new-dod', tb).addEventListener('keydown', e => { if (e.key === 'Enter') addDod(); });
    }
  }
  function drawComments(tb) {
    tb.innerHTML = (c.comment_list.map(x => `<div class="comment"><span class="avatar lg">${esc(x.initials)}</span><div class="bubble"><b>${esc(x.author)}</b><time>${timeAgo(x.at)}</time><div>${esc(x.body)}</div></div></div>`).join('') || '<div class="empty">No comments yet.</div>') +
      (S.perms.comment ? '<textarea id="new-comment" placeholder="Write a comment…"></textarea><div style="text-align:right;margin-top:8px"><button class="btn btn-primary btn-sm" id="post-comment">Post comment</button></div>' : '');
    const pc = $('#post-comment', tb);
    if (pc) pc.onclick = async () => { const v = $('#new-comment', tb).value.trim(); if (!v) return; const r2 = await api(`/api/cards/${id}/comments`, {method: 'POST', body: {body: v}}); if (r2.ok) { await refresh(); load(); } };
  }
  function drawActivity(tb) {
    tb.innerHTML = `<p class="small muted" style="margin-top:0">Everything that happened to this card, newest first.</p><ul class="timeline">${c.events.map(e => `<li class="t-${e.type}"><b>${EV_LABEL[e.type] || e.type}</b> <span class="muted">by ${esc(e.user)}</span> ${e.detail ? `<div>${esc(e.detail)}</div>` : ''}<time>${fmtDate(e.at, true)}</time></li>`).join('') || '<li>No history.</li>'}</ul>`;
  }

  draw();
  const sv = $('[data-save]', m.el);
  if (sv) sv.onclick = async () => {
    const data = readForm(m.el);
    if (!data.title.trim()) return toast('Title required', '', 'warning');
    const r2 = await api('/api/cards/' + id, {method: 'PATCH', body: data});
    if (r2.ok) { toast('Saved', c.key + ' updated.', 'success', 2000); await refresh(); load(); } else toast('Could not save', r2.data.error, 'error');
  };
  const bb = $('[data-block]', m.el);
  if (bb) bb.onclick = async () => {
    if (c.blocked) { await api(`/api/cards/${id}/unblock`, {method: 'POST', body: {}}); await refresh(); load(); return; }
    const m2 = openModal({title: 'Mark as blocked', size: 'narrow', body: '<label class="f" for="blk">What is blocking this card?</label><textarea id="blk" placeholder="Waiting on …"></textarea>',
      foot: '<button class="btn btn-secondary" data-no>Cancel</button><button class="btn btn-danger" data-go>Mark blocked</button>'});
    $('[data-no]', m2.el).onclick = m2.close;
    $('[data-go]', m2.el).onclick = async () => { await api(`/api/cards/${id}/block`, {method: 'POST', body: {reason: $('#blk', m2.el).value}}); m2.close(); await refresh(); load(); };
  };
  const del = $('[data-del]', m.el);
  if (del) del.onclick = async () => {
    if (!(await confirmDialog('Delete this card?', `${c.key} will be removed from the board. Its history is kept.`, 'Delete card', true))) return;
    await api('/api/cards/' + id, {method: 'DELETE'}); m.close(); toast('Card deleted', c.key, 'info'); load();
  };
}

/* ================= daily meeting mode ================= */
function renderStandupPeople() {
  if (!S.standup) return;
  const open = (u) => S.cards.filter(c => c.assignee && c.assignee.id === u.id && !['backlog', 'done'].includes(c.column_kind));
  const chips = [`<button class="person ${!S.f.assignee ? 'on' : ''}" data-p="">Whole team</button>`].concat(S.users.filter(u => u.role !== 'viewer').map(u => {
    const o = open(u), bl = o.filter(c => c.blocked).length;
    return `<button class="person ${S.f.assignee === String(u.id) ? 'on' : ''}" data-p="${u.id}">${avatar(u)} ${esc(u.name.split(' ')[0])} <span class="chip">${o.length}</span>${bl ? `<span class="chip" style="background:var(--magenta);color:#fff">${bl} blocked</span>` : ''}</button>`;
  }));
  $('#su-people').innerHTML = chips.join('');
  $$('#su-people .person').forEach(b => b.onclick = () => { S.f.assignee = b.dataset.p; $('#f-assignee').value = S.f.assignee; render(); });
}
function toggleStandup(on) {
  S.standup = on ?? !S.standup;
  $('#standup').classList.toggle('hidden', !S.standup);
  $('#standup-btn').classList.toggle('btn-primary', S.standup);
  $('#standup-btn').classList.toggle('btn-secondary', !S.standup);
  if (S.standup && !suTimer) {
    suTimer = new CountdownTimer($('#su-timer'), 900);
    $('#su-start').onclick = () => suTimer.start(); $('#su-pause').onclick = () => suTimer.pause(); $('#su-reset').onclick = () => suTimer.reset();
  }
  if (!S.standup) { S.f.assignee = ''; $('#f-assignee').value = ''; }
  render();
}

/* ================= import ================= */
function openImport() {
  const m = openModal({title: 'Import cards from a spreadsheet', size: '',
    body: `<p style="margin-top:0">Upload a CSV file (a spreadsheet saved as CSV) with a <b>title</b> column. You can also add these columns: description, priority, type, class_of_service, size, tags, assignee, epic, column, due_date.</p>
      <input type="file" id="imp-file" accept=".csv,text/csv"><p class="small"><a href="/export/template.csv">Download an example file</a></p><div id="imp-res"></div>`,
    foot: '<button class="btn btn-secondary" data-no>Close</button><button class="btn btn-primary" data-go>Import</button>'});
  $('[data-no]', m.el).onclick = m.close;
  $('[data-go]', m.el).onclick = async () => {
    const f = $('#imp-file', m.el).files[0]; if (!f) return toast('Choose a file', '', 'warning');
    const fd = new FormData(); fd.append('file', f);
    const r = await api('/api/import/cards', {method: 'POST', body: fd});
    if (!r.ok) return toast('Import failed', r.data.error, 'error');
    $('#imp-res', m.el).innerHTML = `<div class="banner"><b>${r.data.created}</b>&nbsp;card(s) imported, ${r.data.skipped} skipped.</div>` +
      (r.data.errors.length ? `<ul class="small" style="color:var(--magenta)">${r.data.errors.map(e => `<li>${esc(e)}</li>`).join('')}</ul>` : '');
    if (r.data.created) { toast('Import complete', r.data.created + ' cards added to the backlog.', 'success'); load(); }
  };
}

/* ================= boot ================= */
document.addEventListener('DOMContentLoaded', async () => {
  bindFilters();
  const nc = $('#new-card'); if (nc) nc.onclick = () => openCardForm(null);
  const im = $('#import-btn'); if (im) im.onclick = openImport;
  $('#standup-btn').onclick = () => toggleStandup();
  await load();
  const p = new URLSearchParams(location.search);
  if (p.get('card')) openCard(+p.get('card'));
  if (p.get('standup')) toggleStandup(true);
  document.addEventListener('board_changed', debounce((e) => {
    if (S.dragId) return;
    load();
    const d = e.detail || {};
    if (d.by_id && S.me && d.by_id !== S.me.id && d.kind === 'move') toast('Board updated', `${d.by} moved a card.`, 'info', 2200);
  }, 300));
  document.addEventListener('planning_trigger', () => { S.opSnoozed = false; });
});
