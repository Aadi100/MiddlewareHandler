'use strict';
const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids.filter(k => k !== null && k !== undefined && k !== false)); return n; };
const ICONS = {
  home: '<path d="M3 11 12 4l9 7"/><path d="M5 10v10h14V10"/>', device: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 7h6M10 17h4"/>',
  branch: '<path d="M4 21V5l8-2v18M12 9h8v12M3 21h18"/><path d="M7 8h2M7 12h2M7 16h2M15 13h2M15 17h2"/>', file: '<path d="M14 3H6v18h12V7z"/><path d="M14 3v4h4"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>', plus: '<path d="M12 5v14M5 12h14"/>', search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  dots: '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3"/>', wifi: '<path d="M2 9a15 15 0 0 1 20 0M5.500 12.500a10 10 0 0 1 13 0M9 16a5 5 0 0 1 6 0"/><path d="M12 19.500h.01"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500M17.500 17.500 19 19M19 5l-1.500 1.500M6.500 17.500 5 19"/>',
  table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 4v16"/>',
  app: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
  logs: '<path d="M4 6h16M4 10h10M4 14h16M4 18h8"/>',
  db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.700 3.600 3 8 3s8-1.300 8-3V5M4 12c0 1.700 3.600 3 8 3s8-1.300 8-3"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
  template: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M10 9v12"/>',
  next: '<path d="m9 6 6 6-6 6"/>', check: '<path d="m5 13 4 4L19 7"/>',
  code: '<path d="m8 7-5 5 5 5M16 7l5 5-5 5"/>',
  out: '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>', close: '<path d="M6 6l12 12M18 6 6 18"/>',
};
const icon = name => { const s = el('span'); s.innerHTML = `<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`; return s.firstChild; };

const METHODS = { checkin: 'Check-in', checkout: 'Check-out', both: 'Check-in / Check-out' };
const TYPES = { member: 'Member', staff: 'Staff' };
const SECRETS = ['serverPass', 'adminPass', 'userPass', 'devicePass', 'apiKey', 'accountPass'];
const RECORD = [['Device', [['serial', 'Serial number'], ['model', 'Model'], ['machineNo', 'Machine number'], ['installer', 'Installer'], ['installDate', 'Installation date']]],
  ['Logins', [['serverPass', 'Server password'], ['adminId', 'Admin ID'], ['adminPass', 'Admin password / backup code'], ['userId', 'User ID'], ['userPass', 'User password / backup code'],
    ['deviceId', 'Device ID'], ['devicePass', 'Device password']]],
  ['Account', [['apiKey', 'API key'], ['accountEmail', 'Account email'], ['accountPass', 'Account password']]]];
const CONNECTION = [['ip', 'IP address'], ['port', 'Port'], ['location', 'Location'], ['department', 'Department']];
const IMPORT_FIELDS = Object.fromEntries([['', 'Do not import'], ['gym', 'Gym'], ['branch', 'Branch'], ...CONNECTION, ...RECORD.flatMap(r => r[1])]);

let data = { gyms: [], domain: '' }, loaded = false, shown = '', page = null, toastTimer;
const filters = { q: '', gym: '', status: '', method: '', type: '', sort: 'gym', desc: false, page: 1 };
const found = {};

// ---------- basics ----------
function toast(text) { $('toast').textContent = text; clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').textContent = '', 4500); }
async function send(url, body) {
  const r = await fetch(url, { method: 'POST', headers: { 'x-middlewarehandler': '1' }, body });
  const d = await r.json().catch(() => ({ error: `The server refused the request (${r.status}).` }));
  if (!r.ok) throw new Error(d.error);
  return d;
}
const api = (action, body = {}) => send('/_pb/api/' + action, JSON.stringify(body));
async function run0(fn) { try { await fn(); } catch (x) { toast(x.message); } }
async function run(fn) { try { await fn(); } catch (x) { toast(x.message); } await refresh(); }
const copy = (text, message = 'Copied.') => navigator.clipboard.writeText(text).then(() => toast(message));
function button(text, fn, cls = '', glyph) {
  return el('button', { type: 'button', className: `btn ${cls}`, onclick: e => { e.stopPropagation(); run(fn); } }, glyph ? icon(glyph) : null, text);
}
function menu(label, items) {
  const list = el('div', {}, ...items.map(([text, fn, cls = '']) => el('button', { type: 'button', textContent: text, className: cls, onclick: () => { d.open = false; run(fn); } })));
  const d = el('details', { className: 'menu', onclick: e => e.stopPropagation() }, el('summary', { className: 'btn ghost icon sm', title: label, ariaLabel: label }, icon('dots')), list);
  d.ontoggle = () => {
    if (!d.open) return;
    const r = d.firstChild.getBoundingClientRect();
    list.style.left = `${Math.max(8, r.right - list.offsetWidth)}px`;
    list.style.top = `${r.bottom + list.offsetHeight + 8 > innerHeight ? r.top - list.offsetHeight - 4 : r.bottom + 4}px`;
  };
  return d;
}
const closeMenus = except => document.querySelectorAll('.menu[open]').forEach(m => { if (m !== except) m.open = false; });
document.addEventListener('click', e => closeMenus(e.target.closest('.menu')));
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeMenus(); });
document.addEventListener('scroll', () => closeMenus(), true);

const empty = (glyph, title, text, ...actions) => el('div', { className: 'empty' }, icon(glyph), el('strong', { textContent: title }), el('p', { textContent: text }), actions.length ? el('div', { className: 'group' }, ...actions) : null);
const statusBadge = on => el('span', { className: `badge ${on ? 'on' : 'off'}`, textContent: on ? 'Online' : 'Offline' });
const table = (heads, rows) => el('div', { className: 'table-wrap' }, el('table', {}, el('thead', {}, el('tr', {}, ...heads)), el('tbody', {}, ...rows)));
const th = (textContent, className = '') => el('th', { textContent, className });
const td = (...kids) => el('td', {}, ...kids);
const size = n => n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`;

// Grey bars in the shape of the content, shown only if loading takes long enough to notice.
function pending(node, rows = 4) {
  setTimeout(() => { if (!node.firstChild) node.append(el('div', { className: 'skeleton', ariaBusy: 'true' }, ...Array.from({ length: rows }, () => el('i')))); }, 180);
  return node;
}
const card = (title, body, ...actions) => el('div', { className: 'card' }, title ? el('div', { className: 'card-head' }, el('h2', { textContent: title }), el('div', { className: 'group' }, ...actions)) : null, body);
const tabBar = tabs => el('div', { className: 'tabs' }, ...tabs.map(([label, href, here, count]) => el('a', { href, ariaCurrent: here ? 'page' : 'false' }, label, count === undefined ? null : el('em', { textContent: count }))));
const link = (href, ...kids) => el('a', { href, className: 'cell-link', onclick: e => e.stopPropagation() }, ...kids);
const branchHref = (x, tab) => `#/branch/${x.key}${tab ? `/${tab}` : ''}`;
function setHead(title, sub, actions = [], badge) {
  $('head').replaceChildren(el('div', {}, el('h1', {}, title, badge || null), sub ? el('p', { textContent: sub }) : null), el('div', { className: 'group' }, ...actions));
}
function setCrumbs(...trail) {
  $('crumbs').replaceChildren(...trail.flatMap(([label, href], i) => [i ? el('span', { textContent: '/' }) : null, href ? el('a', { href, textContent: label }) : el('b', { textContent: label })]).filter(Boolean));
  document.title = `${trail.at(-1)[0]} · MiddlewareHandler`;
}

// ---------- data ----------
const allBranches = () => data.gyms.flatMap(g => g.branches.map(b => ({ g, b, key: `${g.id}/${b.id}`, label: `${g.name} / ${b.name}` })));
const allDevices = () => allBranches().flatMap(x => x.b.devices.map(d => ({ ...x, d })));
const idsOf = x => ({ gym: x.g.id, branch: x.b.id });
const linkOf = x => `/${x.g.id}/${x.b.id}/${x.d.id}`;

// ---------- dialogs ----------
function show(cls, ...content) {
  const box = $('box');
  box.className = cls;
  box.replaceChildren(...content);
  if (!box.open) box.showModal();
}
const close = () => $('box').close();
const head = (title, sub) => el('div', { className: 'd-head' }, el('div', {}, el('h2', { textContent: title }), sub ? el('small', { textContent: sub }) : null),
  el('button', { type: 'button', className: 'btn ghost icon sm', ariaLabel: 'Close', onclick: close }, icon('close')));
// One dialog is used for every form, so live updates never disturb what you are typing.
function dialog(title, fields, label, submit, { style = 'primary', cls = '', sub } = {}) {
  const error = el('div', { className: 'error', role: 'alert' });
  const f = el('form', {}, head(title, sub), el('div', { className: 'd-body' }, ...fields, error),
    el('div', { className: 'd-foot' }, el('button', { type: 'button', className: 'btn', textContent: 'Cancel', onclick: close }), el('button', { className: `btn ${style}`, textContent: label })));
  f.onsubmit = async e => {
    e.preventDefault();
    try { if (await submit(Object.fromEntries(new FormData(f))) !== false) close(); }
    catch (x) { error.textContent = x.message; }
    await refresh();
  };
  show(cls, f);
  f.querySelector('.d-body input, .d-body select')?.focus();
}
const ask = (title, text, label, submit) => dialog(title, [el('p', { className: 'muted', textContent: text })], label, submit, { style: 'danger' });
const field = (label, control, className = '') => el('label', { className }, label, control);
function input(name, value = '', { list, ...props } = {}) {
  const i = el('input', { name, value, ...props });
  if (list) i.setAttribute('list', list);     // 'list' can only be set as an attribute
  return i;
}
function select(name, options, value, props = {}) {
  const s = el('select', { name, ...props }, ...Object.entries(options).map(([v, t]) => el('option', { value: v, textContent: t })));
  s.value = value;
  return s;
}
const nameForm = (title, value, label, submit) => dialog(title, [field('Name', input('name', value, { required: true, maxLength: 60 }))], label, submit);
function showKey(key, where) {
  show('', head('Branch key', where), el('div', { className: 'd-body' },
    el('p', { className: 'muted', textContent: "Copy it now and enter it on that branch's laptop. It is shown only once." }), el('code', { className: 'key', textContent: key })),
    el('div', { className: 'd-foot' }, el('button', { type: 'button', className: 'btn', textContent: 'Copy key', onclick: () => copy(key) }), el('button', { type: 'button', className: 'btn primary', textContent: 'Done', onclick: close })));
}
// The columns of the record sheet, in the order of the sheet.
const SHEET = [['serial', 'Serial no'], ['gym', 'Gym'], ['branch', 'Branch'], ['location', 'Location'], ['ip', 'IP'], ['serverPass', 'Server Password'], ['model', 'Model'],
  ['installer', 'Installer'], ['machineNo', 'Machine no'], ['installDate', 'Installation Date'], ['adminId', 'Admin Id'], ['adminPass', 'Admin Pass/Backupcode'], ['userId', 'User Id'],
  ['userPass', 'User Pass/Backupcode'], ['deviceId', 'Device Id'], ['devicePass', 'Device Pass'], ['apiKey', 'Api Key'], ['accountEmail', 'Account Email'], ['accountPass', 'Account Pass']];
// One form adds or edits a row. original = { gym, branch, device } when editing.
function recordForm(values = {}, original) {
  const names = (list, all) => el('datalist', { id: list }, ...[...new Set(all)].map(value => el('option', { value })));
  const props = { gym: { required: true, list: 'gym-names', placeholder: 'Choose or type a new gym' }, branch: { list: 'branch-names', placeholder: 'Main' },
    ip: { required: true, placeholder: '192.168.18.67' }, location: { placeholder: 'Gents-Check-in', list: 'locations' } };
  const fields = SHEET.map(([name, label]) => field(label, input(name, values[name] || '', { maxLength: 2000, autocomplete: 'off', ...props[name] }), name === 'apiKey' ? '' : 'half'));
  dialog(original ? 'Edit record' : 'Add record', [
    names('gym-names', data.gyms.map(g => g.name)), names('branch-names', allBranches().map(x => x.b.name)), ...fields,
    el('h3', { textContent: 'Device options' }),
    field('Port', input('port', values.port || 80, { type: 'number', min: 1, max: 65535 }), 'half'),
    field('Department', input('department', values.department || '', { maxLength: 60, list: 'departments' }), 'half'),
    field('Method', select('method', { '': 'From location', ...METHODS }, values.method || ''), 'half'),
    field('Device type', select('type', TYPES, values.type || 'member'), 'half'),
  ], original ? 'Save changes' : 'Add record', async v => {
    const r = await api('record-save', { ...v, original });
    page.changed?.();
    if (!r.key) return toast('Record saved.');
    showKey(r.key, `New branch: ${v.gym} / ${v.branch || 'Main'}`);
    return false;
  }, { cls: 'wide', sub: original ? '' : 'One record is one device.' });
}
const deviceForm = x => recordForm(x ? { gym: x.g.name, branch: x.b.name } : {});
const idOf = x => ({ ...idsOf(x), device: x.d.id });
const fetchRecord = x => api('record', { ...idsOf(x), device: x.d.id });
const editDevice = async x => recordForm({ ...await fetchRecord(x), gym: x.g.name, branch: x.b.name }, idOf(x));
const removeDevice = x => ask(`Remove ${x.d.id}?`, 'Its link stops working and its record is deleted.', 'Delete record', async () => { await api('remove', idOf(x)); page.changed?.(); });

// Passwords are fetched only when one device is opened.
async function viewDevice(x) {
  const r = await fetchRecord(x), url = linkOf(x);
  const item = ([name, label]) => {
    const value = String(r[name]), secret = SECRETS.includes(name), text = el('span', { textContent: secret ? '••••••••' : value });
    const reveal = secret ? el('button', { type: 'button', className: 'btn ghost sm', textContent: 'Show' }) : null;
    if (reveal) reveal.onclick = () => { const hidden = reveal.textContent === 'Show'; text.textContent = hidden ? value : '••••••••'; reveal.textContent = hidden ? 'Hide' : 'Show'; };
    return el('div', { className: 'item' }, el('div', {}, el('small', { textContent: label }), text), reveal,
      el('button', { type: 'button', className: 'btn ghost sm', textContent: 'Copy', onclick: () => copy(value) }));
  };
  const sections = [['Connection', CONNECTION], ...RECORD].map(([title, list]) => {
    const filled = list.filter(([name]) => r[name]);
    return filled.length ? el('div', {}, el('h3', { textContent: title }), ...filled.map(item)) : null;
  });
  show('drawer', head(x.d.id, x.label), el('div', { className: 'd-body' },
    el('div', { className: 'group' }, statusBadge(x.b.online), el('span', { className: 'badge', textContent: METHODS[x.d.method || 'both'] }), el('span', { className: 'badge', textContent: TYPES[x.d.type || 'member'] })),
    el('div', { className: 'group' }, el('a', { className: 'btn primary', href: url, target: '_blank', textContent: 'Open device' }),
      el('button', { type: 'button', className: 'btn', textContent: 'Copy link', onclick: () => copy(location.origin + url, 'Link copied.') })),
    ...sections),
    el('div', { className: 'd-foot' }, button('Remove', async () => removeDevice(x), 'ghost'), button('Edit device', () => editDevice(x), 'primary')));
}
async function scanBranch(x) {
  toast('Scanning the branch network…');
  found[x.key] = (await api('scan', idsOf(x))).found;
  if (!found[x.key].length) return toast('No new devices found.');
  const list = () => show('', head('Found on the network', x.label), el('div', { className: 'd-body' },
    found[x.key].length ? el('div', {}, ...found[x.key].map(ip => el('div', { className: 'item' }, el('div', { className: 'mono', textContent: ip }),
      button('Add', async () => { await api('device', { ...idsOf(x), ip }); found[x.key] = found[x.key].filter(i => i !== ip); toast(`${ip} added.`); list(); }, 'sm'))))
      : el('p', { className: 'muted', textContent: 'All added.' })),
    el('div', { className: 'd-foot' }, el('button', { type: 'button', className: 'btn primary', textContent: 'Done', onclick: close })));
  list();
}

// ---------- file upload ----------
function dropZone(title, hint, accept, multiple, onFiles) {
  const picker = el('input', { type: 'file', accept, multiple, hidden: true });
  const zone = el('div', { className: 'drop' }, icon('upload'), el('strong', { textContent: title }), el('span', { textContent: hint }),
    el('button', { type: 'button', className: 'btn primary', textContent: multiple ? 'Choose files' : 'Choose file', onclick: () => picker.click() }), picker);
  const take = list => { const files = [...list]; picker.value = ''; if (files.length) run(() => onFiles(multiple ? files : files.slice(0, 1))); };
  picker.onchange = () => take(picker.files);
  zone.ondragover = e => { e.preventDefault(); zone.classList.add('over'); };
  zone.ondragleave = () => zone.classList.remove('over');
  zone.ondrop = e => { e.preventDefault(); zone.classList.remove('over'); take(e.dataTransfer.files); };
  return zone;
}

// ---------- pages ----------
// Contact details of a gym or a branch.
const DETAILS = [['contact', 'Contact person', 60], ['phone', 'Phone', 30], ['email', 'Email', 120, 'email'], ['city', 'City', 60], ['address', 'Address', 200]];
const detailFields = (of = {}) => DETAILS.map(([name, label, maxLength, type]) => field(label, input(name, of[name] || '', { maxLength, type: type || 'text', autocomplete: 'off' }), name === 'address' ? '' : 'half'));
const nameField = (value = '') => field('Name', input('name', value, { required: true, maxLength: 60 }));
const detailLine = of => DETAILS.map(([name]) => of[name]).filter(Boolean).join(' · ');
const addGym = () => dialog('New gym', [nameField(), ...detailFields()], 'Add gym', v => api('gym', v));
const addBranch = g => dialog(`New branch in ${g.name}`, [nameField(), ...detailFields()], 'Add branch', async v => { showKey((await api('branch', { gym: g.id, ...v })).key, `${g.name} / ${v.name}`); return false; });
const editDetails = (title, of, ids) => dialog(title, detailFields(of), 'Save details', v => api('details', { ...ids, ...v }), { sub: 'Replies to emails from this gym or branch go to its email.' });

// What a person should look at, worst first.
function attention(apps, backups, latest) {
  const items = [];
  for (const x of allBranches()) {
    const mine = apps.filter(a => `${a.gym}/${a.branch}` === x.key);
    if (!x.b.online) items.push([0, x, 'Laptop offline', x.b.subnet ? 'Its devices cannot be opened.' : 'It has never connected.', '']);
    for (const a of mine) if (release(a.version, latest)?.old) items.push([2, x, 'Old app version', `${a.pc} runs ${a.version}, latest is ${latest}.`, 'app']);
    const last = backups.find(f => f.scope === x.key);
    if (mine.length && (!last || Date.now() / 1000 - last.date > 48 * 3600)) items.push([1, x, 'No recent backup', last ? `Last one ${when(last.date)}.` : 'None received yet.', 'backups']);
  }
  return items.sort((a, b) => a[0] - b[0] || a[1].label.localeCompare(b[1].label));
}
const OVERVIEW = {
  title: 'Overview', sub: 'The health of every branch.',
  actions: () => [button('Add record', async () => recordForm(), 'primary', 'plus')],
  mount(root) {
    this.figures = el('div'); this.alerts = el('div'); this.side = el('div', { className: 'stack' });
    root.replaceChildren(el('div', { className: 'stack' }, this.figures, el('div', { className: 'split' }, this.alerts, this.side)));
    pending(this.side);
    this.load();
  },
  update() {
    const branches = allBranches(), online = branches.filter(x => x.b.online).length, offline = branches.length - online;
    const figure = (label, value, href, cls = '') => el('a', { href }, el('span', { textContent: label }), el('b', { textContent: value, className: cls }));
    this.figures.replaceChildren(el('div', { className: 'stats' }, figure('Branches online', `${online} / ${branches.length}`, '#/branches'),
      figure('Branches offline', offline, '#/branches', offline ? 'bad' : ''), figure('Devices', allDevices().length, '#/devices'), figure('Gyms', data.gyms.length, '#/branches')));
    this.draw();
  },
  draw() {
    if (!this.apps) return;
    const items = attention(this.apps, this.backups, this.latest);
    this.alerts.replaceChildren(card(`Needs attention${items.length ? ` (${items.length})` : ''}`, !allBranches().length
      ? empty('branch', 'Start with your first branch', 'Add a gym and a branch, then connect its laptop.', button('Add gym', async () => addGym(), 'primary'))
      : items.length ? el('div', { className: 'list' }, ...items.map(([level, x, title, detail, tab]) => el('a', { href: branchHref(x, tab) },
        el('i', { className: `dot ${['bad', 'warn', 'note'][level]}` }), el('span', { className: 'grow' }, el('b', { textContent: title }), el('small', { textContent: `${x.label} · ${detail}` })), icon('next'))))
        : empty('check', 'All clear', 'Every branch is online, backed up and on the latest version.')));
  },
  // Desktop apps and backups are not part of the live state, so they are fetched here.
  load() {
    run0(async () => {
      const [a, b, v] = await Promise.all([api('apps'), api('app-files', { kind: 'backup' }), api('versions')]);
      Object.assign(this, { apps: a.apps, backups: b.files, latest: v.versions[0]?.version });
      const names = Object.fromEntries(allBranches().map(x => [x.key, x.label]));
      this.side.replaceChildren(
        card('Desktop apps', a.apps.length ? el('div', { className: 'list' }, ...a.apps.slice(0, 6).map(p => el('a', { href: `#/branch/${p.gym}/${p.branch}/app` },
          el('span', { className: 'grow' }, el('b', { textContent: names[`${p.gym}/${p.branch}`] || `${p.gym}/${p.branch}` }), el('small', { textContent: `${p.pc} · seen ${when(p.lastSeen)}` })),
          el('span', { className: `badge ${p.open ? 'on' : 'off'}`, textContent: p.open ? 'Open' : 'Closed' }))))
          : empty('app', 'No app connected yet', 'Create an app key on a branch page and put it in the desktop app.')),
        card('Latest backups', b.files.length ? el('div', { className: 'list' }, ...b.files.slice(0, 5).map(f => el('div', {},
          el('span', { className: 'grow' }, el('b', { textContent: names[f.scope] || f.scope }), el('small', { textContent: `${when(f.date)} · ${size(f.size)} · ${f.pc}` })),
          el('a', { className: 'btn sm', href: `/_pb/files/${f.id}`, textContent: 'Download' }))))
          : empty('db', 'No backups yet', 'Backups sent by the desktop app show here.'), el('a', { className: 'btn ghost sm', href: '#/backups', textContent: 'View all' })));
      this.draw();
    });
  },
};

const RECORDS = {
  title: 'Records', sub: 'Your installation sheet. One row is one device.',
  actions: () => [el('a', { className: 'btn', href: '#/import' }, icon('upload'), 'Import'), button('Add record', async () => recordForm(), 'primary', 'plus')],
  mount(root) {
    this.rows = []; this.secrets = false; this.q = ''; this.results = el('div');
    const search = input('q', '', { type: 'search', placeholder: 'Search any column', ariaLabel: 'Search records', oninput: e => { this.q = e.target.value.trim().toLowerCase(); this.draw(); } });
    const reveal = el('button', { type: 'button', className: 'btn', textContent: 'Show passwords', onclick: () => { this.secrets = !this.secrets; reveal.textContent = this.secrets ? 'Hide passwords' : 'Show passwords'; this.changed(); } });
    root.replaceChildren(el('div', { className: 'card' }, el('div', { className: 'toolbar' }, el('div', { className: 'search' }, icon('search'), search), reveal), this.results));
  },
  update() { this.changed(); },
  changed() { run0(async () => { const asked = this.secrets, { rows } = await api('records', { secrets: asked }); if (asked === this.secrets) { this.rows = rows; this.draw(); } }); },
  draw() {
    const value = (r, k) => String(k === 'gym' ? r.gymName : k === 'branch' ? r.branchName : r[k] ?? '');
    const numbered = this.rows.map((r, i) => ({ r, n: i + 1 }));
    const list = numbered.filter(({ r }) => !this.q || SHEET.filter(([k]) => !SECRETS.includes(k)).map(([k]) => value(r, k)).join(' ').toLowerCase().includes(this.q));
    if (!list.length) return this.results.replaceChildren(this.rows.length ? empty('search', 'Nothing matches', 'Try a different search.')
      : empty('table', 'No records yet', 'Add your first record, or import the old ones.', el('a', { className: 'btn', href: '#/import', textContent: 'Import' }), button('Add record', async () => recordForm(), 'primary')));
    const cell = (r, k) => {
      const text = value(r, k), masked = SECRETS.includes(k) && !this.secrets;
      return el('td', { textContent: text, className: k === 'ip' || SECRETS.includes(k) ? 'mono' : '', title: text && !masked ? `${text}\nClick to copy` : '', onclick: () => { if (text && !masked) copy(text); } });
    };
    const rows = list.map(({ r, n }) => {
      const where = { gym: r.gym, branch: r.branch, device: r.device };
      return el('tr', {}, el('td', { className: 'num', textContent: n }), ...SHEET.map(([k]) => cell(r, k)),
        el('td', { className: 'end' }, el('a', { className: 'btn sm', href: `/${r.gym}/${r.branch}/${r.device}`, target: '_blank', textContent: 'Open' }),
          menu(`Actions for ${r.ip}`, [
            ['Edit record', async () => recordForm({ ...await api('record', where), gym: r.gymName, branch: r.branchName }, where)],
            ['Delete record', async () => ask('Delete this record?', `${r.gymName} / ${r.branchName}, ${r.ip}. The device and its link are removed.`, 'Delete record', async () => { await api('remove', where); this.changed(); }), 'red']])));
    });
    const old = this.results.querySelector('.table-wrap'), x = old?.scrollLeft || 0, y = old?.scrollTop || 0;
    const wrap = table([th('S.no', 'num'), ...SHEET.map(([, label]) => th(label)), th('', 'end')], rows);
    wrap.classList.add('sheet');
    this.results.replaceChildren(wrap, el('div', { className: 'pager' }, el('span', { textContent: `${list.length} of ${this.rows.length} records` }), el('span', { textContent: 'Click a cell to copy it.' })));
    wrap.scrollLeft = x; wrap.scrollTop = y;
  },
};

const SORTS = { device: x => x.d.id, gym: x => `${x.label} ${String(x.d.machineNo || '').padStart(4, '0')} ${x.d.id}`, ip: x => x.d.ip.split('.').map(n => n.padStart(3, '0')).join('.'), serial: x => x.d.serial || '', model: x => x.d.model || '' };
const DEVICES = {
  title: 'Devices', sub: 'Every device across your gyms. Click a row for its full record.',
  actions: () => [button('Add device', async () => recordForm(), 'primary', 'plus')],
  mount(root) {
    const pick = (key, options, label) => select(key, options, filters[key], { ariaLabel: label, onchange: e => { filters[key] = e.target.value; filters.page = 1; this.update(); } });
    const search = input('q', filters.q, { type: 'search', placeholder: 'Search name, IP, serial number, model, location', ariaLabel: 'Search', oninput: e => { filters.q = e.target.value; filters.page = 1; this.update(); } });
    this.gym = pick('gym', { '': 'All gyms', ...Object.fromEntries(data.gyms.map(g => [g.id, g.name])) }, 'Gym');
    this.results = el('div');
    root.replaceChildren(el('div', { className: 'card' }, el('div', { className: 'toolbar' }, el('div', { className: 'search' }, icon('search'), search), this.gym,
      pick('status', { '': 'Any status', on: 'Online', off: 'Offline' }, 'Status'), pick('method', { '': 'Any method', ...METHODS }, 'Method'), pick('type', { '': 'Any type', ...TYPES }, 'Device type')), this.results));
  },
  update() {
    const wanted = ['', ...data.gyms.map(g => g.id)];
    if (wanted.join() !== [...this.gym.options].map(o => o.value).join()) {
      this.gym.replaceChildren(el('option', { value: '', textContent: 'All gyms' }), ...data.gyms.map(g => el('option', { value: g.id, textContent: g.name })));
      if (!wanted.includes(filters.gym)) filters.gym = '';
      this.gym.value = filters.gym;
    }
    const q = filters.q.trim().toLowerCase(), everything = allDevices();
    const list = everything.filter(x => (!filters.gym || x.g.id === filters.gym) && (!filters.status || x.b.online === (filters.status === 'on'))
      && (!filters.method || (x.d.method || 'both') === filters.method) && (!filters.type || (x.d.type || 'member') === filters.type)
      && (!q || [x.d.id, x.d.ip, x.d.serial, x.d.model, x.d.location, x.d.department, x.d.installer, x.label].join(' ').toLowerCase().includes(q)));
    list.sort((a, b) => SORTS[filters.sort](a).localeCompare(SORTS[filters.sort](b), undefined, { numeric: true }) * (filters.desc ? -1 : 1));
    if (!list.length) return this.results.replaceChildren(everything.length ? empty('search', 'Nothing matches', 'Try a different search or filter.')
      : empty('device', 'No devices yet', 'Every record you add shows here.', button('Add record', async () => recordForm(), 'primary')));
    const per = 25, pages = Math.ceil(list.length / per);
    filters.page = Math.min(filters.page, pages);
    const from = (filters.page - 1) * per, slice = list.slice(from, from + per);
    const sorter = (key, label) => el('th', { ariaSort: filters.sort === key ? (filters.desc ? 'descending' : 'ascending') : 'none' },
      el('button', { type: 'button', textContent: label + (filters.sort === key ? (filters.desc ? ' ↓' : ' ↑') : ''), onclick: () => { filters.desc = filters.sort === key && !filters.desc; filters.sort = key; this.update(); } }));
    const rows = slice.map(x => el('tr', { className: 'click', tabIndex: 0, onclick: () => run(() => viewDevice(x)), onkeydown: e => { if (e.key === 'Enter' && e.target.tagName === 'TR') run(() => viewDevice(x)); } },
      td(el('strong', { textContent: x.d.id }), el('small', { textContent: x.d.location || '—' })),
      td(x.g.name, el('small', { textContent: x.b.name })),
      el('td', { className: 'mono', textContent: x.d.port === 80 ? x.d.ip : `${x.d.ip}:${x.d.port}` }),
      el('td', { className: 'mono', textContent: x.d.serial || '—' }),
      td(x.d.model || '—', x.d.machineNo ? el('small', { textContent: `Machine ${x.d.machineNo}` }) : null),
      td(el('span', { className: 'badge', textContent: METHODS[x.d.method || 'both'] }), el('small', { textContent: TYPES[x.d.type || 'member'] })),
      td(statusBadge(x.b.online)),
      el('td', { className: 'end' }, el('a', { className: 'btn sm', href: linkOf(x), target: '_blank', textContent: 'Open', onclick: e => e.stopPropagation() }),
        menu(`Actions for ${x.d.id}`, [['View record', () => viewDevice(x)], ['Edit device', () => editDevice(x)], ['Copy link', () => copy(location.origin + linkOf(x), 'Link copied.')], ['Remove device', async () => removeDevice(x), 'red']]))));
    const step = (label, delta, off) => el('button', { type: 'button', className: 'btn sm', textContent: label, disabled: off, onclick: () => { filters.page += delta; this.update(); } });
    this.results.replaceChildren(table([sorter('device', 'Device'), sorter('gym', 'Gym / Branch'), sorter('ip', 'IP address'), sorter('serial', 'Serial no.'), sorter('model', 'Model'), th('Method'), th('Status'), th('')], rows),
      el('div', { className: 'pager' }, el('span', { textContent: `${from + 1}–${from + slice.length} of ${list.length}` }), el('div', { className: 'group' }, step('Previous', -1, filters.page === 1), step('Next', 1, filters.page === pages))));
  },
};

// "v2.1.0" and "2.1" are the same release.
function release(version, latest) {
  if (!latest || !version) return null;
  const plain = v => v.trim().replace(/^v/i, '').replace(/(\.0)+$/, '');
  return { old: plain(version) !== plain(latest) };
}
const versionBadge = (version, latest) => { const r = release(version, latest); return r && el('span', { className: `badge ${r.old ? 'warn' : 'on'}`, textContent: r.old ? `Latest is ${latest}` : 'Latest' }); };
const gymMenu = g => menu(`Actions for ${g.name}`, [
  ['Add branch…', async () => addBranch(g)],
  ['Gym details…', async () => editDetails(`Details of ${g.name}`, g, { gym: g.id })],
  ['Rename gym…', async () => nameForm('Rename gym', g.name, 'Save', v => api('rename', { gym: g.id, ...v }))],
  ['Delete gym…', async () => ask(`Delete ${g.name}?`, 'The gym, its branches, devices, records and files are removed.', 'Delete gym', () => api('remove', { gym: g.id })), 'red']]);
const rotateKey = x => ask('Create a new branch key?', 'The old key stops working. The branch laptop stays offline until you enter the new one.', 'Create new key', async () => { showKey((await api('key', idsOf(x))).key, x.label); return false; });
const deleteBranch = x => ask(`Delete ${x.b.name}?`, 'The branch, its devices, records and files are removed.', 'Delete branch', async () => { await api('remove', idsOf(x)); location.hash = '#/branches'; });
const appKeyOff = x => ask('Turn off the app key?', 'The desktop app of this branch stops connecting until you give it a new key. Do this if the key may have been copied.', 'Turn off', () => api('app-key-off', idsOf(x)));
const branchMenu = x => menu(`Actions for ${x.label}`, [
  ['Add device…', async () => deviceForm(x)],
  ['Branch details…', async () => editDetails(`Details of ${x.label}`, x.b, idsOf(x))],
  ['Rename branch…', async () => nameForm('Rename branch', x.b.name, 'Save', v => api('rename', { ...idsOf(x), ...v }))],
  ['New branch key…', async () => rotateKey(x)],
  ['Delete branch…', async () => deleteBranch(x), 'red']]);

const BRANCHES = {
  title: 'Branches', sub: 'Each branch has one laptop that connects its devices, and may run your desktop app.',
  actions: () => [button('Add gym', async () => addGym(), 'primary', 'plus')],
  mount(root) {
    this.q = ''; this.show_ = 'all'; this.apps = []; this.results = el('div');
    const search = input('q', '', { type: 'search', placeholder: 'Search gym or branch', ariaLabel: 'Search branches', oninput: e => { this.q = e.target.value.trim().toLowerCase(); this.update(); } });
    const seg = el('div', { className: 'seg', role: 'group', ariaLabel: 'Status' });
    const pick = value => { this.show_ = value; seg.replaceChildren(...[['all', 'All'], ['on', 'Online'], ['off', 'Offline']].map(([v, t]) => el('button', { type: 'button', textContent: t, ariaPressed: String(v === value), onclick: () => pick(v) }))); this.update(); };
    root.replaceChildren(el('div', { className: 'card' }, el('div', { className: 'toolbar' }, el('div', { className: 'search' }, icon('search'), search), seg), this.results));
    pick('all');
    this.load();
  },
  load() { run0(async () => { const [a, v] = await Promise.all([api('apps'), api('versions')]); this.apps = a.apps; this.latest = v.versions[0]?.version; this.update(); }); },
  update() {
    if (!data.gyms.length) return this.results.replaceChildren(empty('branch', 'No gyms yet', 'Add your first gym, then a branch to get its key.', button('Add gym', async () => addGym(), 'primary')));
    const rows = data.gyms.flatMap(g => {
      const list = g.branches.map(b => ({ g, b, key: `${g.id}/${b.id}`, label: `${g.name} / ${b.name}` }))
        .filter(x => (this.show_ === 'all' || x.b.online === (this.show_ === 'on')) && (!this.q || x.label.toLowerCase().includes(this.q)));
      if (!list.length && (this.q || this.show_ !== 'all' || g.branches.length)) return [];
      const head = el('tr', { className: 'group-row' }, el('td', { colSpan: 4 }, el('b', { textContent: g.name }), detailLine(g) ? el('span', { textContent: detailLine(g) }) : null),
        el('td', { className: 'end' }, button('Add branch', async () => addBranch(g), 'ghost sm', 'plus'), gymMenu(g)));
      return [head, ...list.map(x => {
        const apps = this.apps.filter(a => `${a.gym}/${a.branch}` === x.key), app = apps.find(a => a.open) || apps[0];
        return el('tr', { className: 'click', onclick: () => { location.hash = branchHref(x); } },
          td(link(branchHref(x), x.b.name), el('small', { textContent: x.b.subnet ? `Network ${x.b.subnet}.x` : 'Laptop has not connected yet' })),
          td(statusBadge(x.b.online)),
          td(app ? el('span', { className: `badge ${app.open ? 'on' : 'off'}`, textContent: app.open ? 'Open' : 'Closed' }) : el('span', { className: 'muted', textContent: 'Not connected' }),
            app ? el('small', { textContent: `${app.pc} · version ${app.version || '—'}${release(app.version, this.latest)?.old ? ' (old)' : ''}` }) : null),
          el('td', { className: 'num-cell', textContent: x.b.devices.length }),
          el('td', { className: 'end' }, branchMenu(x)));
      })];
    });
    this.results.replaceChildren(rows.length ? table([th('Branch'), th('Laptop'), th('Desktop app'), th('Devices'), th('', 'end')], rows) : empty('search', 'Nothing matches', 'Try a different search or filter.'));
  },
};

// Everything about one branch in one place.
const BRANCH = {
  mount(root, arg) {
    const [gym, branch, tab] = arg.split('/');
    this.id = `${gym}/${branch}`; this.tab = ['items', 'app', 'backups', 'logs', 'settings'].includes(tab) ? tab : 'devices';
    this.tabs = el('div'); this.body = el('div');
    root.replaceChildren(el('div', { className: 'stack' }, this.tabs, this.body));
    pending(this.body);
  },
  update() {
    const x = allBranches().find(b => b.key === this.id);
    if (!x) { setCrumbs(['Branches', '#/branches'], ['Not found']); setHead('Branch not found', ''); this.tabs.replaceChildren(); return this.body.replaceChildren(card('', empty('branch', 'This branch no longer exists', 'It may have been deleted.', el('a', { className: 'btn', href: '#/branches', textContent: 'All branches' })))); }
    setCrumbs(['Branches', '#/branches'], [x.g.name, '#/branches'], [x.b.name]);
    const scan = button('Scan network', () => scanBranch(x));
    scan.disabled = !x.b.online;
    setHead(`${x.g.name} / ${x.b.name}`, detailLine(x.b) || (x.b.subnet ? `Network ${x.b.subnet}.x` : 'The laptop of this branch has not connected yet.'), [scan, button('Add device', async () => deviceForm(x), 'primary', 'plus'), branchMenu(x)], statusBadge(x.b.online));
    this.tabs.replaceChildren(tabBar([['Devices', branchHref(x), this.tab === 'devices', x.b.devices.length], ...[['items', 'Items'], ['app', 'Desktop app'], ['backups', 'Backups'], ['logs', 'Logs'], ['settings', 'Settings']].map(([t, l]) => [l, branchHref(x, t), this.tab === t])]));
    this[this.tab](x);
  },
  devices(x) {
    const rows = x.b.devices.map(d => ({ ...x, d })).map(y => el('tr', { className: 'click', tabIndex: 0, onclick: () => run(() => viewDevice(y)), onkeydown: e => { if (e.key === 'Enter' && e.target.tagName === 'TR') run(() => viewDevice(y)); } },
      td(el('strong', { textContent: y.d.id }), el('small', { textContent: y.d.location || '—' })),
      el('td', { className: 'mono', textContent: y.d.port === 80 ? y.d.ip : `${y.d.ip}:${y.d.port}` }),
      td(y.d.model || '—', y.d.serial ? el('small', { textContent: y.d.serial }) : null),
      td(METHODS[y.d.method || 'both'], el('small', { textContent: TYPES[y.d.type || 'member'] })),
      el('td', { className: 'end' }, el('a', { className: 'btn sm', href: linkOf(y), target: '_blank', textContent: 'Open', onclick: e => e.stopPropagation() }),
        menu(`Actions for ${y.d.id}`, [['View record', () => viewDevice(y)], ['Edit device…', () => editDevice(y)], ['Copy link', () => copy(location.origin + linkOf(y), 'Link copied.')], ['Remove device…', async () => removeDevice(y), 'red']]))));
    this.body.replaceChildren(card('', rows.length ? table([th('Device'), th('IP address'), th('Model / serial'), th('Method'), th('', 'end')], rows)
      : empty('device', 'No devices yet', x.b.online ? 'Scan the branch network to find them, or add one by its IP.' : 'Add one by its IP, or connect the laptop and scan.', button('Add device', async () => deviceForm(x), 'primary'))),
      x.b.subnet ? el('p', { className: 'hint', textContent: `Any address on this network opens as /${x.key}/67 (that is ${x.b.subnet}.67).` }) : '');
  },
  // The tabs below load their own data, then draw it if the person is still on the same page.
  fetch(job) { const body = this.body, id = `${this.id}/${this.tab}`; run0(async () => { const draw = await job(); if (body === this.body && id === `${this.id}/${this.tab}`) body.replaceChildren(...draw()); }); },
  app(x) {
    this.fetch(async () => {
      const [a, v] = await Promise.all([api('apps'), api('versions')]);
      const latest = v.versions[0]?.version, mine = a.apps.filter(p => `${p.gym}/${p.branch}` === x.key);
      const fact = (label, ...value) => el('div', {}, el('dt', { textContent: label }), el('dd', {}, ...value));
      return () => [el('div', { className: 'stack' },
        ...(mine.length ? mine.map(p => card(p.pc, el('dl', { className: 'facts' },
          fact('Version', p.version || '—', ' ', versionBadge(p.version, latest) || ''), fact('Last opened', when(p.lastOpened)), fact('Last seen', when(p.lastSeen)),
          fact('Used today', hours(p.today)), fact('Used in 30 days', hours(p.month))), el('span', { className: `badge ${p.open ? 'on' : 'off'}`, textContent: p.open ? 'Open' : 'Closed' })))
          : [card('', empty('app', 'No desktop app has connected', 'Create an app key, then enter it in the desktop app of this branch.', button('Create app key', async () => appKey(x), 'primary')))]),
        card('App key', el('div', { className: 'pad row' }, el('p', { className: 'muted', textContent: 'The desktop app signs in with this key. It is shown only once, when it is created.' }),
          el('div', { className: 'group' }, button('New app key…', async () => appKey(x)), button('Turn off…', async () => appKeyOff(x), 'ghost'))))) ];
    });
  },
  backups(x) {
    this.fetch(async () => {
      const { files } = await api('app-files', { kind: 'backup', scope: x.key });
      return () => [card('', files.length ? backupTable(files) : empty('db', 'No backups yet', 'Backups sent by the desktop app of this branch show here.'))];
    });
  },
  logs(x) {
    this.fetch(async () => {
      const { files } = await api('app-files', { kind: 'log', scope: x.key });
      return () => [card('', files.length ? table([th('Log'), th('PC'), th('Size'), th('Date'), th('', 'end')], files.map(f => el('tr', {},
        td(el('strong', { textContent: f.name })), td(f.pc), td(size(f.size)), td(when(f.date)), el('td', { className: 'end' }, el('a', { className: 'btn sm', href: `/_pb/files/${f.id}`, textContent: 'Download' })))))
        : empty('logs', 'No logs yet', 'Logs sent by the desktop app of this branch show here.'), files.length ? el('a', { className: 'btn ghost sm', href: `#/logs/${x.key}`, textContent: 'Open in log viewer' }) : null)];
    });
  },
  settings(x) {
    const line = (title, text, control) => el('div', {}, el('div', {}, el('h3', { textContent: title }), el('p', { textContent: text })), el('div', { className: 'controls' }, control));
    this.body.replaceChildren(el('div', { className: 'stack' },
      el('div', { className: 'card settings' },
        line('Branch details', detailLine(x.b) || 'No contact details saved. The branch email receives replies to its emails.', el('div', {}, button('Edit details…', async () => editDetails(`Details of ${x.label}`, x.b, idsOf(x))))),
        line('Name', x.b.name, el('div', {}, button('Rename…', async () => nameForm('Rename branch', x.b.name, 'Save', v => api('rename', { ...idsOf(x), ...v }))))),
        line('Branch key', 'Connects the laptop of this branch. A new key disconnects it until the key is entered again.', el('div', {}, button('New branch key…', async () => rotateKey(x))))),
      el('div', { className: 'card settings danger' }, line('Delete branch', 'Removes its devices, records, backups and logs. This cannot be undone.', el('div', {}, button('Delete branch…', async () => deleteBranch(x), 'danger'))))));
  },
};
const backupTable = (files, names) => table([th('File'), names ? th('Branch') : th('PC'), th('Size'), th('Received'), th('', 'end')], files.map(f => el('tr', {},
  td(el('strong', { textContent: f.name })), td(names ? names[f.scope] || f.scope : f.pc, names ? el('small', { textContent: f.pc }) : null), td(size(f.size)), td(when(f.date)),
  el('td', { className: 'end' }, el('a', { className: 'btn sm', href: `/_pb/files/${f.id}`, textContent: 'Download' })))));

const OTHER_FILES = {
  mount(root) {
    const list = el('div'), progress = el('span', { className: 'muted', role: 'status' });
    const load = async () => {
      const { files } = await api('files');
      list.replaceChildren(files.length ? table([th('File'), th('Size'), th('Uploaded'), th('', 'end')], files.map(f => el('tr', {},
        td(el('strong', { textContent: f.name })), el('td', { textContent: size(f.size) }), el('td', { textContent: when(f.date) }),
        el('td', { className: 'end' }, el('a', { className: 'btn sm', href: `/_pb/files/${f.id}`, textContent: 'Download' }),
          button('Delete', async () => ask(`Delete ${f.name}?`, 'This cannot be undone.', 'Delete file', async () => { await api('file-delete', { id: f.id }); await load(); }), 'ghost sm')))))
        : empty('file', 'No files yet', 'Uploaded files appear here.'));
    };
    const zone = dropZone('Drop files here', 'Up to 500 MB each', '', true, async files => {
      try {
        for (const file of files) {
          progress.textContent = `Uploading ${file.name}…`;
          await send(`/_pb/files?name=${encodeURIComponent(file.name)}`, file);
          await load();
        }
        toast(files.length === 1 ? 'File uploaded.' : `${files.length} files uploaded.`);
      } finally { progress.textContent = ''; }
    });
    root.replaceChildren(el('div', { className: 'stack' },
      zone, progress,
      el('div', { className: 'card' }, list)));
    run(load);
  },
};

const day = iso => iso.split('-').reverse().join('/');
const VERSIONS = {
  mount(root) {
    const list = el('div');
    const load = async () => {
      const { versions } = await api('versions');
      list.replaceChildren(versions.length ? table([th('Version'), th('Release date'), th('What changed'), th('File'), th('', 'end')], versions.map((v, i) => el('tr', {},
        td(el('strong', { textContent: v.version }), i ? null : el('span', { className: 'badge on latest', textContent: 'Latest' })),
        el('td', { textContent: day(v.date) }), el('td', { className: 'notes', textContent: v.notes || '—' }),
        v.missing ? td(el('span', { className: 'badge warn', textContent: v.name })) : td(v.name, el('small', { textContent: size(v.size) })),
        el('td', { className: 'end' }, v.missing ? null : el('a', { className: 'btn sm', href: `/_pb/files/${v.id}`, textContent: 'Download' }),
          button('Delete', async () => ask(`Delete version ${v.version}?`, 'The file is removed. This cannot be undone.', 'Delete version', async () => { await api('file-delete', { id: v.id }); await load(); }), 'ghost sm')))))
        : empty('file', 'No versions yet', 'Add your first middleware release.', button('Add version', async () => this.add(), 'primary')));
    };
    this.load = load;
    const auto = el('div', { className: 'card' });
    root.replaceChildren(el('div', { className: 'stack' }, auto, el('div', { className: 'card' }, el('div', { className: 'card-head' }, el('h2', { textContent: 'Version history' }), button('Add version', async () => this.add(), 'primary sm', 'plus')), list)));
    this.updates(auto);
    run(load);
  },
  // The changelog link, and the buttons that look there for new versions.
  updates(box) {
    const changelog = input('changelogUrl', '', { type: 'url', maxLength: 500, placeholder: 'https://example.com/CHANGELOG.md' });
    const download = input('downloadUrl', '', { type: 'url', maxLength: 500, placeholder: 'https://example.com/downloads/Setup-{version}.exe' });
    const wanted = input('wanted', '', { maxLength: 30, placeholder: 'Version, e.g. 2.1', ariaLabel: 'Version to check' });
    const status = el('p', { className: 'muted', role: 'status' });
    const save = () => api('update-save', { changelogUrl: changelog.value, downloadUrl: download.value });
    let timer, wasRunning = false;
    const poll = async () => {
      clearTimeout(timer);
      if (!box.isConnected) return;
      const s = await api('update-info');
      if (!box.dataset.filled) { box.dataset.filled = '1'; changelog.value = s.changelogUrl; download.value = s.downloadUrl; }
      for (const b of [all, one]) b.disabled = s.running;
      status.textContent = s.running ? 'Checking… a setup file can take a few minutes.' : [s.message, s.lastChecked ? `Last full check ${when(s.lastChecked)}.` : 'Not checked yet.'].filter(Boolean).join(' ');
      status.className = !s.running && !s.ok ? 'error' : 'muted';
      if (s.running) timer = setTimeout(() => run0(poll), 2000);
      else if (wasRunning) await this.load();
      wasRunning = s.running;
    };
    const check = async version => { await save(); await api('update-check', { version }); wasRunning = true; await poll(); };
    const all = button('Check for updates', () => check(''), 'primary sm');
    const one = button('Check this version', async () => { if (!wanted.value.trim()) throw new Error('Enter the version number.'); await check(wanted.value); }, 'sm');
    box.replaceChildren(el('div', { className: 'card-head' }, el('h2', { textContent: 'Automatic updates' }), all),
      el('div', { className: 'pad stack' }, field('Changelog link', changelog), field('Setup download link ({version} is replaced by the version number)', download),
        el('div', { className: 'group' }, button('Save links', async () => { await save(); toast('Links saved. They are checked every 24 hours.'); }, 'sm'), el('div', { className: 'short' }, wanted), one),
        status));
    run0(poll);
  },
  add() {
    const now = new Date(), today = new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const status = el('p', { className: 'muted', role: 'status' });
    dialog('Add version', [
      field('Version number', input('version', '', { required: true, maxLength: 30, placeholder: '2.1' }), 'half'),
      field('Release date', input('date', today, { type: 'date', required: true }), 'half'),
      field('What changed', el('textarea', { name: 'notes', maxLength: 1000, className: 'prose' })),
      field('File', input('file', '', { type: 'file', required: true })), status,
    ], 'Upload version', async ({ file, ...details }) => {
      status.textContent = `Uploading ${file.name}…`;
      try { await send('/_pb/files?' + new URLSearchParams({ kind: 'version', name: file.name, ...details }), file); }
      finally { status.textContent = ''; }
      await this.load();
      toast(`Version ${details.version} saved.`);
    });
  },
};
const FILES = {
  title: 'Setup files', sub: 'Middleware versions, installers and documents.',
  actions: () => [],
  mount(root, arg) {
    const other = !!arg, body = el('div');
    const tab = (href, label, here) => el('a', { href, textContent: label, ariaCurrent: here ? 'page' : 'false' });
    root.replaceChildren(el('div', { className: 'stack' }, el('div', { className: 'tabs' }, tab('#/files', 'Middleware versions', !other), tab('#/files/other', 'Other files', other)), body));
    if (other) OTHER_FILES.mount(body); else VERSIONS.mount(body);
  },
  update() {},
};

// The server sends times as epoch seconds; they are shown in the browser's own time zone.
const when = seconds => seconds ? new Date(seconds * 1000).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' }) : '—';
const hours = s => s < 60 ? '0 min' : s < 3600 ? `${Math.floor(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.floor(s % 3600 / 60)} min`;
const appKey = x => ask('Create an app key?', 'The desktop app of this branch uses it. If the branch already has one, the old key stops working.', 'Create key', async () => {
  const { key } = await api('app-key', idsOf(x));
  show('', head('App key', x.label), el('div', { className: 'd-body' }, el('p', { className: 'muted', textContent: 'Copy it now and put it in the desktop app of this branch. It is shown only once.' }), el('code', { className: 'key', textContent: key })),
    el('div', { className: 'd-foot' }, el('button', { type: 'button', className: 'btn', textContent: 'Copy key', onclick: () => copy(key) }), el('button', { type: 'button', className: 'btn primary', textContent: 'Done', onclick: close })));
  return false;
});
const BACKUPS = {
  title: 'Backups', sub: 'SQL Server backups sent by the desktop apps. The newest 14 of each PC are kept.',
  actions: () => [],
  mount(root) {
    this.only = ''; this.results = el('div');
    const branch = select('branch', { '': 'All branches', ...Object.fromEntries(allBranches().map(x => [x.key, x.label])) }, '', { ariaLabel: 'Branch', onchange: () => { this.only = branch.value; this.load(); } });
    root.replaceChildren(el('div', { className: 'card' }, el('div', { className: 'toolbar' }, branch), pending(this.results)));
    this.load();
  },
  load() {
    run0(async () => {
      const { files } = await api('app-files', this.only ? { kind: 'backup', scope: this.only } : { kind: 'backup' });
      const names = Object.fromEntries(allBranches().map(x => [x.key, x.label]));
      this.results.replaceChildren(files.length ? backupTable(files, names) : empty('db', 'No backups yet', 'Backups sent by the desktop app show here.'));
    });
  },
  update() {},
};

const LOGS = {
  title: 'Logs', sub: 'Log files from the desktop apps. The last 7 days of each PC are kept.',
  actions: () => [],
  mount(root, only) {
    this.only = only || ''; this.files = []; this.current = null; this.lines = []; this.q = ''; this.level = '';
    const branch = select('branch', { '': 'All branches', ...Object.fromEntries(allBranches().map(x => [x.key, x.label])) }, this.only, { ariaLabel: 'Branch', onchange: () => { this.only = branch.value; this.update(); } });
    this.list = el('div');
    this.name = el('strong', { textContent: 'Choose a log on the left' });
    this.info = el('span', { className: 'muted' });
    this.body = el('div', { className: 'lines' });
    const search = input('q', '', { type: 'search', placeholder: 'Find in this log', ariaLabel: 'Find in this log', oninput: e => { this.q = e.target.value.toLowerCase(); this.show(); } });
    const level = select('level', { '': 'All lines', error: 'Errors only', warn: 'Errors and warnings' }, '', { ariaLabel: 'Level', onchange: () => { this.level = level.value; this.show(); } });
    const wrap = el('button', { type: 'button', className: 'btn', textContent: 'Wrap lines', onclick: () => this.body.classList.toggle('wrap') });
    this.download = el('a', { className: 'btn', textContent: 'Download', hidden: true });
    root.replaceChildren(el('div', { className: 'logs' },
      el('div', { className: 'log-list' }, el('div', { className: 'toolbar' }, branch), this.list),
      el('div', { className: 'log-view' }, el('div', { className: 'toolbar' }, el('div', { className: 'search' }, icon('search'), search), level, wrap, this.download),
        el('div', { className: 'card-head' }, this.name, this.info), this.body)));
  },
  update() {
    run0(async () => {
      this.files = (await api('app-files', this.only ? { kind: 'log', scope: this.only } : { kind: 'log' })).files;
      this.drawList();
      if (!this.current && this.files.length) this.open(this.files[0]);
    });
  },
  drawList() {
    const names = Object.fromEntries(allBranches().map(x => [x.key, x.label]));
    this.list.replaceChildren(...(this.files.length ? this.files.map(f => el('button', { type: 'button', className: 'log-item', ariaCurrent: String(f.id === this.current?.id), onclick: () => this.open(f) },
      f.name, el('small', { textContent: `${names[f.scope] || f.scope} · ${f.pc}` }), el('small', { textContent: `${when(f.date)} · ${size(f.size)}` })))
      : [el('div', { className: 'empty', textContent: 'No logs received yet.' })]));
  },
  open(file) {
    this.current = file;
    this.drawList();
    this.name.textContent = file.name;
    this.info.textContent = 'Loading…';
    this.download.href = `/_pb/files/${file.id}`;
    this.download.hidden = false;
    run0(async () => {
      const r = await api('log-text', { id: file.id });
      if (this.current !== file) return;      // another log was chosen meanwhile
      this.lines = r.text.replace(/\r?\n$/, '').split(/\r?\n/);
      this.cut = r.cut;
      this.show();
      this.body.scrollTop = this.body.scrollHeight;      // the newest lines are at the end
    });
  },
  show() {
    const level = line => /\b(error|fatal|exception|fail(ed|ure)?)\b/i.test(line) ? 'error' : /\bwarn(ing)?\b/i.test(line) ? 'warn' : '';
    const rows = [], limit = 5000;
    let matches = 0;
    for (let i = this.lines.length - 1; i >= 0; i--) {
      const text = this.lines[i], kind = level(text), at = this.q ? text.toLowerCase().indexOf(this.q) : -1;
      if ((this.q && at < 0) || (this.level === 'error' && kind !== 'error') || (this.level === 'warn' && !kind)) continue;
      if (++matches > limit) continue;
      const content = at < 0 ? [text] : [text.slice(0, at), el('mark', { textContent: text.slice(at, at + this.q.length) }), text.slice(at + this.q.length)];
      rows.push(el('div', { className: `line ${kind}` }, el('i', { textContent: i + 1 }), el('span', {}, ...content)));
    }
    this.body.replaceChildren(...(rows.length ? rows.reverse() : [el('div', { className: 'empty', textContent: 'No lines match.' })]));
    this.info.textContent = `${matches} of ${this.lines.length} lines${matches > limit ? `, showing the last ${limit}` : ''}${this.cut ? ' · only the end of this big log is shown' : ''}`;
  },
};

const EMAIL = {
  title: 'Email', sub: 'Your desktop app sends email through this server, so the Resend key stays here.',
  actions: () => [el('a', { className: 'btn', href: '#/api' }, 'How to call it')],
  mount(root, arg) {
    const key = input('key', '', { type: 'password', autocomplete: 'new-password', maxLength: 200, placeholder: 're_...' });
    const sender = input('from', '', { maxLength: 200, placeholder: 'Fit Zone <noreply@yourdomain.com>' });
    const limit = input('dailyLimit', '200', { type: 'number', min: 1, max: 10000 });
    const test = input('to', '', { type: 'email', placeholder: 'Your email address', ariaLabel: 'Send a test to' });
    const saved = el('p', { className: 'muted' });
    this.sent = el('div');
    const perGym = el('div');
    const testAs = el('select', { name: 'gym', ariaLabel: 'Send the test as' }, el('option', { value: '', textContent: 'Default sender' }), ...data.gyms.map(g => el('option', { value: g.id, textContent: `As ${g.name}` })));
    const remove = button('Remove key', async () => ask('Remove the Resend key?', 'Desktop apps cannot send email until a key is saved again.', 'Remove key', async () => { await api('email-forget'); await this.load(); }), 'ghost sm');
    this.load = async () => {
      const s = await api('email-info');
      if (!root.dataset.filled) { root.dataset.filled = '1'; sender.value = s.from; limit.value = s.dailyLimit; }
      saved.textContent = s.hasKey ? `A key ending in ${s.keyEnd} is saved. Leave the box empty to keep it.` : 'No key saved yet.';
      remove.hidden = !s.hasKey;
      const senderRow = (label, of, ids, name) => {
        const own = input('sender', of.sender, { maxLength: 200, placeholder: of.automatic || 'name@yourdomain.com', ariaLabel: `Sender for ${name}` });
        return el('tr', {}, td(label), td(own), el('td', { className: 'end' }, button('Save', async () => { await api('email-sender', { ...ids, from: own.value }); toast(`Sender for ${name} saved.`); await this.load(); }, 'sm')));
      };
      perGym.replaceChildren(s.gyms.length ? table([th('Gym / branch'), th('Sends as'), th('', 'end')], s.gyms.flatMap(g => [
        senderRow(el('strong', { textContent: g.name }), g, { gym: g.id }, g.name),
        ...g.branches.map(b => senderRow(el('span', { className: 'sub-row', textContent: b.name }), b, { gym: g.id, branch: b.id }, `${g.name} / ${b.name}`))
      ])) : empty('branch', 'No gyms yet', 'Each gym and branch you add can have its own sender.'));
      const names = { dashboard: 'Test from dashboard', ...Object.fromEntries(allBranches().map(x => [x.key, x.label])) };
      this.sent.replaceChildren(s.sent.length ? table([th('Sent'), th('Branch'), th('To'), th('Subject'), th('Result')], s.sent.map(e => el('tr', {},
        td(when(e.time)), td(names[e.scope] || e.scope, el('small', { textContent: e.from })), td(e.to), td(e.subject), td(el('span', { className: `badge ${e.ok ? 'on' : 'bad'}`, textContent: e.ok ? 'Sent' : 'Failed' }), e.error ? el('small', { textContent: e.error }) : null))))
        : empty('mail', 'Nothing sent yet', 'Emails from the last 30 days show here.'));
    };
    const row = (title, help, ...controls) => el('div', {}, el('div', {}, el('h3', { textContent: title }), help ? el('p', { textContent: help }) : null), el('div', { className: 'controls' }, ...controls));
    const panels = {
      Account: el('div', { className: 'card settings' },
        row('API key', 'From your Resend dashboard. It is stored encrypted and never shown again.', key, el('div', { className: 'group' }, saved, remove)),
        row('Default sender', 'An address on a domain you verified in Resend.', sender),
        row('Daily limit', 'Emails each branch may send per day.', el('div', { className: 'short' }, limit),
          el('div', {}, button('Save settings', async () => { await api('email-save', { key: key.value, from: sender.value, dailyLimit: limit.value }); key.value = ''; toast('Email settings saved.'); await this.load(); }, 'primary'))),
        row('Send a test', 'Checks that the key and the sender work.', el('div', { className: 'group' }, el('div', { className: 'short' }, test), el('div', { className: 'short' }, testAs),
          button('Send test', async () => { try { await api('email-test', { to: test.value, gym: testAs.value }); toast('Test email sent.'); } finally { await this.load(); } })))),
      Senders: el('div', { className: 'card' }, el('div', { className: 'card-head' }, el('div', {}, el('h2', { textContent: 'Sender for each gym and branch' }),
        el('small', { textContent: "The branch's sender is used, else the gym's, else the gym's name with the default address. For a Gmail or other address, add it under Gym or Branch details: replies go there." }))), perGym),
      History: el('div', { className: 'card' }, this.sent),
    };
    const names = ['account', 'senders', 'templates', 'history'], here = names.includes(arg) ? arg : 'account';
    const body = el('div');
    if (here === 'templates') TEMPLATES.mount(body);
    else body.append(panels[{ account: 'Account', senders: 'Senders', history: 'History' }[here]]);
    root.replaceChildren(el('div', { className: 'stack' }, tabBar(names.map(n => [n[0].toUpperCase() + n.slice(1), `#/email/${n}`, n === here])), body));
    run0(this.load);
  },
  update() {},
};

// A dark block of code with a Copy button.
const snippet = text => el('div', { className: 'snippet' }, el('button', { type: 'button', className: 'btn sm', textContent: 'Copy', onclick: () => copy(text) }), el('pre', { textContent: text }));
// An example of the body every successful answer has.
const answer = data => JSON.stringify({ success: true, data, time: 1798621200 }, null, 2);
const grid = (heads, rows) => table(heads.map(h => th(h)), rows.map(cells => el('tr', {}, ...cells.map((c, i) => i ? td(c) : td(el('code', { textContent: c }))))));
const APIDOCS = {
  title: 'API docs', sub: 'What the desktop middleware calls to report that it is open and to send backups, logs and email.',
  actions: () => [el('a', { className: 'btn', href: '#/branches', textContent: 'Create an app key' })],
  mount(root) {
    const base = location.origin;
    const card = (title, ...body) => el('div', { className: 'card' }, el('div', { className: 'card-head' }, el('h2', {}, ...[].concat(title))), el('div', { className: 'body' }, ...body));
    const text = t => el('p', { textContent: t });
    const sub = t => el('h3', { textContent: t });
    const endpoint = path => [el('span', { className: 'method', textContent: 'POST' }), el('span', { className: 'mono', textContent: path })];
    const fileCard = (path, what, example, kept) => card(endpoint(path), text(what),
      grid(['Query', 'Required', 'Meaning'], [['name', 'No', 'File name, up to 150 characters.'], ['pc', 'No', 'Computer name. Anything but letters, digits, - and _ becomes -. Up to 40 characters.']]),
      text('The request body is the file itself (not a form). Send it gzipped to save upload time.'),
      sub('Example'), snippet(`curl -X POST "${base}${path}?name=${example}&pc=FRONT-DESK" \\\n  -H "Authorization: Bearer YOUR_APP_KEY" \\\n  --data-binary @${example}`),
      sub('Response 200'), snippet(answer({ name: example, pc: 'FRONT-DESK', size: 48213 })), text(kept));
    const sections = el('div', { className: 'stack doc' },
      card('Basics', grid(['Item', 'Value'], [['Base URL', base], ['Method', 'POST for every endpoint'], ['Sign in', 'The app key gets a token at /api/v1/token; every other request uses the token'], ['Times', 'Epoch seconds (UTC)'], ['Length', 'Content-Length is required. Chunked uploads are not accepted.']]),
        text('Each branch has its own app key. Create it on the page of the branch, under Desktop app. It is shown only once, and creating a new one stops the old one. Store it encrypted (MiddlewareClient.SaveKey does that), never in source code, and always use https. If it may have been copied, turn it off or create a new one.'),
        grid(['Limit per branch', 'Value'], [['Computers', '10'], ['Backups in 24 hours', '30'], ['Log files in 24 hours', '200'], ['Data in 24 hours', '5 GB'], ['Emails a day', 'As set under Email']])),
      card(endpoint('/api/v1/token'), text('Exchanges the app key for a JWT (HS256) that works for one hour. Get a new one shortly before it expires. Replacing or turning off the app key stops its tokens at once.'),
        sub('Example'), snippet(`curl -X POST "${base}/api/v1/token" \\\n  -H "Authorization: Bearer YOUR_TOKEN" \\\n  -H "Content-Length: 0"`),
        sub('Response 200'), snippet(answer({ token: 'eyJhbGciOiJIUzI1NiIs...', tokenType: 'Bearer', expiresIn: 3600, expiresAt: 1798624800 })),
        grid(['Claim in the token', 'Meaning'], [['sub', 'gym/branch'], ['iat', 'Issued at, epoch seconds'], ['exp', 'Expires at, epoch seconds'], ['kid', 'Which app key it came from']])),
      card(endpoint('/api/v1/ping'), text('Send "opened" when the app starts, "running" every minute, and "closed" when it exits. After 3 minutes without a ping the app is shown as closed.'),
        grid(['Field', 'Type', 'Meaning'], [['event', 'text, required', 'opened, running or closed'], ['pc', 'text', 'Computer name'], ['version', 'text', 'Version from your installer, up to 30 characters'], ['utcOffset', 'number', 'Minutes ahead of UTC (Pakistan: 300). Used to count usage per local day.']]),
        sub('Example'), snippet(`curl -X POST "${base}/api/v1/ping" \\\n  -H "Authorization: Bearer YOUR_TOKEN" \\\n  -H "Content-Type: application/json" \\\n  -d '{"pc":"FRONT-DESK","version":"2.1","event":"opened","utcOffset":300}'`),
        sub('Response 200'), snippet(answer({ pc: 'FRONT-DESK', event: 'opened' }))),
      fileCard('/api/v1/backups', 'Sends a SQL Server backup. It is stored encrypted and can be downloaded from the Backups page.', 'gym.bak.gz', 'The newest 14 backups are kept for each PC.'),
      fileCard('/api/v1/logs', 'Sends a log file. It is stored encrypted and shows under Logs.', 'app.log.gz', 'For each PC the last 7 days that have logs are kept. Add &date= with the time of the log in epoch seconds; without it the time of arrival counts.'),
      card(endpoint('/api/v1/templates'), text('Lists the email templates made under Email, Templates, with the values each one needs. The body is empty.'),
        sub('Response 200'), snippet(answer({ templates: [{ id: 'fee-reminder', name: 'Fee reminder', fields: ['name', 'amount', 'date'], attachments: false }] }))),
      card(endpoint('/api/v1/email'), text('Sends one of your templates. The app cannot write its own subject or message. The server chooses the sender from the branch of the app key (the branch sender, else the gym sender, as set under Email). Without replyTo, replies go to the email saved in the branch details, else the gym details.'),
        grid(['Field', 'Type', 'Meaning'], [['to', 'text or list, required', 'Recipients. At most 50 with cc and bcc together.'], ['template', 'text, required', 'The template name in the app, such as fee-reminder.'], ['data', 'object', 'A value for every field of the template, up to 500 characters each.'],
          ['cc, bcc, replyTo', 'text or list', 'Optional.'], ['attachments', 'list', 'Only if the template allows it. Up to 10 of {"filename": "a.pdf", "content": "<base64>"}. The whole request can be 10 MB.']]),
        sub('Example'), snippet(`curl -X POST "${base}/api/v1/email" \\\n  -H "Authorization: Bearer YOUR_TOKEN" \\\n  -H "Content-Type: application/json" \\\n  -d '{"to":"member@example.com","template":"fee-reminder","data":{"name":"Ali","amount":"5000","date":"5 January"}}'`),
        sub('Response 200'), snippet(answer({ id: '49a3999c-0ce1-4ea6-ab68-afcd6dc2e794' })),
        sub('C#'), snippet('bool sent = await client.SendEmailAsync("member@example.com", "fee-reminder", new Dictionary<string, string>\n{\n    { "name", "Ali" }, { "amount", "5000" }, { "date", "5 January" }\n});\nif (!sent) MessageBox.Show(client.LastError);'),
        text('Also: 400 when the template does not exist or a value is missing, 429 when the daily limit of the branch is used up, 502 when Resend refuses or cannot be reached, 503 when no key is saved. A failed email is not retried by itself.')),
      card('Response format', text('Every answer is JSON with the same shape. Check success, then read data or error. time is the server time in epoch seconds.'),
        sub('Success'), snippet(answer({ id: '...' })),
        sub('Failure'), snippet(JSON.stringify({ success: false, error: { code: 'unauthorized', message: 'Missing, wrong or expired token.' }, time: 1798621200 }, null, 2)),
        sub('Headers'), grid(['Header', 'Meaning'], [['Content-Type', 'application/json; charset=utf-8'], ['Content-Length', 'Size of the body in bytes'], ['Date', 'When the answer was sent'], ['Cache-Control', 'no-store, so tokens and data are not cached'], ['X-Content-Type-Options', 'nosniff'], ['WWW-Authenticate', 'On 401: a Bearer token or app key is needed'], ['Allow', 'On 405: POST'], ['Retry-After', 'On 429 and 503: seconds to wait before trying again']])),
      card('Errors', text('Use error.code in your program; error.message is for people.'),
        grid(['Status', 'error.code', 'Meaning'], [['400', 'bad_request', 'Something in the request is wrong, for example an unknown event.'], ['401', 'unauthorized', 'Wrong app key, or a missing, wrong or expired token.'], ['404', 'not_found', 'Unknown endpoint.'], ['405', 'method_not_allowed', 'Not a POST.'], ['413', 'too_large', 'Empty or too large: ping 4000 bytes, files 500 MB unless the server is set otherwise.'], ['429', 'limit_reached', 'A limit of the branch is reached. Try again later.'], ['500', 'server_error', 'Something went wrong on the server.'], ['502', 'email_failed', 'Resend refused the email or could not be reached.'], ['503', 'unavailable', 'The database is not available, or email is not set up.']])),
      card('.NET Framework 4.8 client', text('client/dotnet/MiddlewareClient.cs in the repository does all of this, and keeps files that could not be sent until the internet is back. Add it to your project with references to System.Net.Http and System.Security.'),
        snippet(`// once, when the key is typed in (stored encrypted):  MiddlewareClient.SaveKey(textBoxKey.Text);\nstring version = MiddlewareClient.InstalledVersion("Your App Name") ?? Application.ProductVersion;\nclient = new MiddlewareClient("${base}/", MiddlewareClient.LoadKey(), version);\nclient.Start();                 // when the app opens\nclient.Stop();                  // when it closes\n\nawait client.SendBackupAsync(connectionString, "YourDatabase", @"C:\\MiddlewareBackups");\nawait client.SendLogAsync(@"C:\\YourApp\\logs\\app.log");\nawait client.SendLogsAsync(Directory.GetFiles(@"C:\\YourApp\\logs", "*.log"));   // many at once`)));
    const contents = el('nav', { className: 'toc', ariaLabel: 'On this page' }, el('span', { textContent: 'On this page' }), ...[...sections.children].map(section =>
      el('button', { type: 'button', textContent: section.querySelector('h2 .mono')?.textContent || section.querySelector('h2').textContent, onclick: () => section.scrollIntoView({ behavior: 'smooth' }) })));
    root.replaceChildren(el('div', { className: 'docs' }, sections, contents));
  },
  update() {},
};

const IMPORT = {
  title: 'Import old records', sub: 'From Excel, CSV or PDF. You see everything before it is saved.',
  actions: () => [el('a', { className: 'btn', href: '#/records', textContent: 'Back to records' })],
  mount(root) { this.root = root; this.choose(); },
  update() {},
  steps(now) { return el('div', { className: 'steps' }, ...['Choose file', 'Check', 'Done'].map((t, i) => el('span', { className: i === now ? 'now' : '' }, el('b', { textContent: i + 1 }), t))); },
  choose() {
    const read = async (name, body) => this.check(await send(`/_pb/import/read?name=${encodeURIComponent(name)}`, body), name);
    const paste = el('textarea', { placeholder: 'S.no\tSerial no\tGym\tBranch\tlocation\tip\t…', ariaLabel: 'Pasted cells', spellcheck: false });
    this.root.replaceChildren(el('div', { className: 'stack' }, this.steps(0),
      el('div', { className: 'card pad stack' },
        dropZone('Drop your Excel, CSV or PDF file here', '.xlsx, .csv or .pdf. Excel and CSV are read exactly; check PDF results carefully.', '.xlsx,.xlsm,.csv,.tsv,.pdf', false, ([file]) => { toast('Reading the file…'); return read(file.name, file); }),
        el('p', { className: 'muted', textContent: 'The file needs a row of column titles that includes Gym and ip.' })),
      el('div', { className: 'card pad stack' }, el('strong', { textContent: 'Or paste cells from your sheet' }), paste,
        el('div', { className: 'group' }, button('Continue', async () => { if (!paste.value.trim()) throw new Error('Paste the cells first.'); await read('pasted.txt', paste.value); })))));
  },
  check(sheet, name) {
    const fields = [...sheet.fields], box = el('div', { className: 'stack' });
    const rows = () => sheet.rows.map(cells => Object.fromEntries(fields.map((f, i) => [f, (cells[i] || '').trim()]).filter(([f, v]) => f && v && v !== '-')));
    const problem = r => !r.gym ? 'No gym' : !r.ip ? 'No IP' : !/^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)\d/.test(r.ip) ? 'Not a local IP' : '';
    const draw = () => {
      const list = rows(), bad = list.filter(problem).length;
      const body = sheet.rows.slice(0, 200).map((cells, n) => el('tr', {},
        td(problem(list[n]) ? el('span', { className: 'badge bad', textContent: problem(list[n]) }) : el('span', { className: 'badge on', textContent: 'Ready' })),
        ...fields.map((f, i) => el('td', { textContent: SECRETS.includes(f) && cells[i] && cells[i] !== '-' ? '••••••' : cells[i] || '' }))));
      const heads = [th('Row'), ...sheet.titles.map((title, i) => el('th', {}, el('div', { textContent: title || `Column ${i + 1}` }),
        select(`c${i}`, IMPORT_FIELDS, fields[i], { className: 'map', ariaLabel: `Import ${title} as`, onchange: e => { fields[i] = e.target.value; draw(); } })))];
      const missing = ['gym', 'ip'].filter(f => !fields.includes(f));
      const go = button(`Import ${list.length - bad} ${list.length - bad === 1 ? 'row' : 'rows'}`, async () => this.done(await api('import', { rows: list.filter(r => !problem(r)) }), bad), 'primary');
      go.disabled = !!missing.length || bad === list.length;
      const wrap = table(heads, body);
      wrap.classList.add('preview');
      box.replaceChildren(this.steps(1), el('div', { className: 'card' },
        el('div', { className: 'card-head' }, el('h2', {}, name, el('span', { className: 'badge', textContent: `${list.length} rows` }),
          bad ? el('span', { className: 'badge warn', textContent: `${bad} will be skipped` }) : null),
          el('div', { className: 'group' }, button('Choose another file', async () => this.choose()), go)),
        missing.length ? el('div', { className: 'pad error', textContent: `Choose which column is ${missing.map(f => IMPORT_FIELDS[f]).join(' and ')}.` }) : null,
        wrap));
    };
    draw();
    this.root.replaceChildren(box);
  },
  done(result, skipped) {
    this.root.replaceChildren(el('div', { className: 'stack' }, this.steps(2), el('div', { className: 'card' },
      empty('upload', `${result.saved} devices saved`, skipped ? `${skipped} rows were skipped.` : 'Importing the same file again updates these devices.',
        el('a', { className: 'btn primary', href: '#/records', textContent: 'View records' }), button('Import another', async () => this.choose())),
      result.errors.length ? el('div', { className: 'pad error' }, ...result.errors.map(e => el('div', { textContent: e }))) : null)));
  },
};

// ---------- shell ----------
// ---------- email templates ----------
const STARTERS = [
  ['Fee reminder', 'Your {{gym}} fee is due on {{date}}', 'Dear {{name}},\n\nYour fee of Rs {{amount}} is due on {{date}}.\n\nThank you,\n{{gym}}\n{{phone}}'],
  ['Payment receipt', 'Payment received: Rs {{amount}}', 'Dear {{name}},\n\nWe received your payment of Rs {{amount}} on {{date}}.\n\nThank you,\n{{gym}}\n{{phone}}'],
  ['Welcome', 'Welcome to {{gym}}', 'Dear {{name}},\n\nWelcome to {{gym}}. We are happy to have you.\n\n{{address}}\n{{phone}}']];
function templateForm(t = {}, done) {
  const subject = input('subject', t.subject || '', { required: true, maxLength: 200, placeholder: 'Your {{gym}} fee is due' });
  const message = el('textarea', { name: 'body', required: true, value: t.body || '', placeholder: 'Dear {{name}},\n\nYour fee of {{amount}} is due.' });
  const attach = el('input', { type: 'checkbox', name: 'attachments', checked: !!t.attachments });
  const preview = el('iframe', { className: 'mail-preview', title: 'Preview' });
  preview.setAttribute('sandbox', '');     // nothing in a template can run here
  const draw = () => {
    let text = message.value;
    if (!/<[A-Za-z!/]/.test(text)) text = '<p>' + text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/\n\n/g, '</p><p>').replace(/\n/g, '<br>') + '</p>';
    preview.srcdoc = '<body style="font:14px sans-serif;color:#111;background:#fff">' + text.replace(/\{\{\s*(\w+)\s*\}\}/g, '<mark>$1</mark>');
  };
  message.oninput = draw;
  draw();
  dialog(t.id ? 'Edit template' : 'New template', [
    field('Name', input('name', t.name || '', { required: true, maxLength: 60, placeholder: 'Fee reminder' })),
    field('Subject', subject),
    field('Message (plain text or HTML)', message),
    el('p', { className: 'muted', textContent: 'Write {{name}}, {{amount}} or any word in double braces where the app puts a value. {{gym}}, {{branch}}, {{phone}}, {{address}} and {{email}} are filled in from the branch.' }),
    el('label', { className: 'check' }, attach, ' The app may attach files, such as a PDF receipt'),
    field('Preview', preview)], 'Save template', async v => { await api('template-save', { ...v, id: t.id }); toast('Template saved.'); await done(); }, { cls: 'wide' });
}
const TEMPLATES = {
  mount(root) {
    const list = el('div');
    this.load = async () => {
      const { templates } = await api('templates');
      const test = t => dialog(`Send a test of ${t.name}`, [
        field('Send to', input('to', '', { type: 'email', required: true, placeholder: 'Your email address' })),
        field('As', select('gym', { '': 'Default sender', ...Object.fromEntries(data.gyms.map(g => [g.id, g.name])) }, ''))],
        'Send test', async v => { await api('template-test', { id: t.id, ...v }); toast('Test sent.'); }, { sub: 'Values show as their names, such as [amount].' });
      list.replaceChildren(templates.length ? table([th('Template'), th('Name in the app'), th('Values to send'), th('', 'end')], templates.map(t => el('tr', {},
        td(el('strong', { textContent: t.name }), el('small', { textContent: t.subject })), td(el('code', { textContent: t.id })),
        td(t.fields.join(', ') || '—', t.attachments ? el('small', { textContent: 'Attachments allowed' }) : null),
        el('td', { className: 'end' }, button('Edit', async () => templateForm(t, this.load), 'sm'), button('Test', async () => test(t), 'sm'),
          button('Delete', async () => ask(`Delete ${t.name}?`, 'Apps that send this template will be refused.', 'Delete template', async () => { await api('template-delete', { id: t.id }); await this.load(); }), 'ghost sm')))))
        : empty('mail', 'No templates yet', 'Until you add one, your app cannot send email.', button('Add starter templates', async () => {
          for (const [name, subject, body] of STARTERS) await api('template-save', { name, subject, body });
          await this.load();
        }, 'primary')));
    };
    root.replaceChildren(card('Your app can only send these emails', pending(list), button('New template', async () => templateForm({}, this.load), 'primary sm', 'plus')));
    run0(this.load);
  },
};

const PAGES = { overview: [OVERVIEW, 'home', 'Overview'], branches: [BRANCHES, 'branch', 'Branches'], branch: [BRANCH, 'branch', 'Branch'], devices: [DEVICES, 'device', 'Devices'], records: [RECORDS, 'table', 'Records'], import: [IMPORT, 'upload', 'Import'],
  backups: [BACKUPS, 'db', 'Backups'], logs: [LOGS, 'logs', 'Logs'], files: [FILES, 'file', 'Setup files'], email: [EMAIL, 'mail', 'Email'], api: [APIDOCS, 'code', 'API docs'] };
const MENU = [['', ['overview', 'branches', 'devices', 'records']], ['Data', ['backups', 'logs', 'files']], ['Developer', ['email', 'api']]];
const PARENT = { branch: 'branches', import: 'records' };
const current = () => {
  let [name, ...rest] = location.hash.replace(/^#\//, '').split('/');
  if (name === 'apps') name = 'branches';           // old addresses keep working
  if (name === 'templates') [name, rest] = ['email', ['templates']];
  return [name in PAGES ? name : 'overview', rest.join('/')];
};
function nav() {
  const here = PARENT[current()[0]] || current()[0];
  const offline = allBranches().filter(x => !x.b.online).length;
  const item = name => { const [, glyph, label] = PAGES[name]; return el('a', { className: 'nav', href: `#/${name}`, ariaCurrent: name === here ? 'page' : 'false' },
    icon(glyph), label, loaded && name === 'branches' && offline ? el('em', { className: 'alert', textContent: offline, title: `${offline} offline` }) : null); };
  $('nav').replaceChildren(...MENU.flatMap(([title, names]) => [title ? el('div', { className: 'group-label', textContent: title }) : null, ...names.map(item)]).filter(Boolean));
}
function mount() {
  const [name, arg] = current();
  page = PAGES[name][0];
  closeMenus();
  if ($('box').open) close();
  nav();
  // Wide tables use the whole window; everything else keeps a comfortable width.
  document.querySelector('main').classList.toggle('full', ['records', 'logs', 'import'].includes(name));
  scrollTo(0, 0);
  if (name !== 'branch') {
    setCrumbs(...(PARENT[name] ? [[PAGES[PARENT[name]][2], `#/${PARENT[name]}`], [PAGES[name][2]]] : [[PAGES[name][2]]]));
    setHead(page.title, page.sub, page.actions());
  }
  $('view').replaceChildren();
  const root = el('div');
  $('view').append(root);
  page.root = root;
  if (page.mount) page.mount(root, arg);
  page.update?.(root);
}

// Ctrl+K: go anywhere, find any branch or device, or start a task.
function commands() {
  if ($('box').open) return $('box').className === 'palette' ? close() : undefined;
  const go = hash => () => { location.hash = hash; };
  const all = [
    ...MENU.flatMap(([, names]) => names).map(n => ['Go to', PAGES[n][2], '', PAGES[n][1], go(`#/${n}`)]),
    ...allBranches().map(x => ['Branch', x.label, x.b.online ? 'Online' : 'Offline', 'branch', go(branchHref(x))]),
    ...allDevices().map(x => ['Device', `${x.d.id} · ${x.d.ip}`, x.label, 'device', () => run(() => viewDevice(x))]),
    ['Action', 'Add record', '', 'plus', () => recordForm()], ['Action', 'Add gym', '', 'plus', () => addGym()], ['Action', 'Import records', '', 'upload', go('#/import')],
    ['Action', 'Switch light or dark', '', 'sun', () => toggleTheme()]];
  const box = el('input', { type: 'search', placeholder: 'Search branches, devices, pages…', ariaLabel: 'Search', autocomplete: 'off' });
  const list = el('div', { className: 'results', role: 'listbox' });
  let shownItems = [], at = 0;
  const run_ = item => { close(); item[4](); };
  const mark = () => [...list.querySelectorAll('button')].forEach((b, i) => { b.ariaSelected = String(i === at); if (i === at) b.scrollIntoView({ block: 'nearest' }); });
  const draw = () => {
    const words = box.value.toLowerCase().split(/\s+/).filter(Boolean);
    shownItems = all.filter(([kind, label, hint]) => words.every(w => `${kind} ${label} ${hint}`.toLowerCase().includes(w))).slice(0, 40);
    at = 0;
    let last = '';
    list.replaceChildren(...(shownItems.length ? shownItems.flatMap((item, i) => {
      const [kind, label, hint, glyph] = item, head = kind !== last ? el('span', { textContent: last = kind }) : null;
      return [head, el('button', { type: 'button', role: 'option', onclick: () => run_(item), onmousemove: () => { at = i; mark(); } }, icon(glyph), el('b', { textContent: label }), el('small', { textContent: hint }))].filter(Boolean);
    }) : [el('p', { className: 'muted pad', textContent: 'Nothing found.' })]));
    mark();
  };
  box.oninput = draw;
  box.onkeydown = e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at = (at + (e.key === 'ArrowDown' ? 1 : -1) + shownItems.length) % Math.max(1, shownItems.length); mark(); }
    if (e.key === 'Enter' && shownItems[at]) { e.preventDefault(); run_(shownItems[at]); }
  };
  show('palette', box, list);
  draw();
  box.focus();
}
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && loaded) { e.preventDefault(); commands(); } });
function update() {
  const devices = allDevices();
  for (const [list, k] of [['locations', 'location'], ['departments', 'department']])
    $(list).replaceChildren(...[...new Set(devices.map(x => x.d[k]).filter(Boolean))].map(value => el('option', { value })));
  nav();
  page.update?.(page.root);
}
async function refresh() {
  if (loaded && document.hidden) return;
  try {
    const r = await fetch('/_pb/api/state');
    if (r.status === 401) return location.reload();
    data = await r.json();
  } catch { return toast('Cannot reach the server.'); }
  if (!loaded) { loaded = true; shown = JSON.stringify(data); return mount(); }
  if (document.querySelector('.menu[open]')) return;     // do not close a menu in use
  const key = JSON.stringify(data);
  if (key !== shown) { shown = key; update(); }
}
setInterval(() => {
  if (!loaded || document.hidden) return;
  const [name] = current();
  if (name === 'logs') LOGS.update();
  else if (name === 'overview') OVERVIEW.load();
  else if (name === 'branches') BRANCHES.load();
  else if (name === 'backups') BACKUPS.load();
  else if (name === 'branch' && BRANCH.tab === 'app' && !document.querySelector('.menu[open]')) BRANCH.update();
}, 30000);
const theme = t => { document.documentElement.dataset.theme = t; };
theme(localStorage.getItem('theme') || 'light');
function toggleTheme() { const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem('theme', t); theme(t); }
$('foot').replaceChildren(el('a', { className: 'nav', href: '/_pb/logout' }, icon('out'), 'Sign out'));
$('tools').replaceChildren(
  el('button', { type: 'button', className: 'finder', onclick: () => commands() }, icon('search'), el('span', { textContent: 'Search' }), el('kbd', { textContent: 'Ctrl K' })),
  el('button', { type: 'button', className: 'btn ghost icon', title: 'Light or dark', ariaLabel: 'Light or dark', onclick: toggleTheme }, icon('sun')));
window.addEventListener('hashchange', () => { if (loaded) mount(); });
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
refresh(); setInterval(refresh, 3000);
