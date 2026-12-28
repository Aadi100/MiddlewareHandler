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
const addGym = () => nameForm('New gym', '', 'Add gym', v => api('gym', v));
const addBranch = g => nameForm(`New branch in ${g.name}`, '', 'Add branch', async v => { showKey((await api('branch', { gym: g.id, ...v })).key, `${g.name} / ${v.name}`); return false; });

const OVERVIEW = {
  title: 'Overview', sub: 'What is connected right now.',
  actions: () => [button('Add record', async () => recordForm(), 'primary', 'plus')],
  update(root) {
    const branches = allBranches(), online = branches.filter(x => x.b.online).length;
    const kpi = (glyph, label, value) => el('div', { className: 'card kpi' }, el('i', {}, icon(glyph)), el('div', {}, el('span', { textContent: label }), el('b', { textContent: value })));
    const rows = [...branches].sort((a, b) => a.b.online - b.b.online || a.label.localeCompare(b.label)).map(x => el('tr', { className: 'click', onclick: () => { Object.assign(filters, { q: '', gym: x.g.id, status: '', method: '', type: '', page: 1 }); location.hash = '#/devices'; } },
      td(el('strong', { textContent: x.b.name }), el('small', { textContent: x.g.name })), td(statusBadge(x.b.online)), el('td', { className: 'end', textContent: `${x.b.devices.length} ${x.b.devices.length === 1 ? 'device' : 'devices'}` })));
    root.replaceChildren(el('div', { className: 'stack' },
      el('div', { className: 'kpis' }, kpi('device', 'Devices', allDevices().length), kpi('wifi', 'Branches online', `${online} of ${branches.length}`),
        kpi('branch', 'Branches offline', branches.length - online), kpi('home', 'Gyms', data.gyms.length)),
      el('div', { className: 'split' },
        el('div', { className: 'card' }, el('div', { className: 'card-head' }, el('h2', { textContent: 'Branch status' }), el('a', { className: 'btn ghost sm', href: '#/branches', textContent: 'Manage' })),
          rows.length ? table([th('Branch'), th('Status'), th('Devices', 'end')], rows) : empty('branch', 'No branches yet', 'Add a record, or add a gym and a branch.', button('Add gym', async () => addGym(), 'primary'))),
        el('div', { className: 'card' }, el('div', { className: 'card-head' }, el('h2', { textContent: 'Quick actions' })), el('div', { className: 'quick' },
          button('Add gym', async () => addGym(), '', 'plus'), el('a', { className: 'btn', href: '#/records' }, icon('table'), 'Records'), el('a', { className: 'btn', href: '#/files' }, icon('file'), 'Setup files'))))));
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
          button('Edit', async () => recordForm({ ...await api('record', where), gym: r.gymName, branch: r.branchName }, where), 'sm'),
          button('Delete', async () => ask('Delete this record?', `${r.gymName} / ${r.branchName}, ${r.ip}. The device and its link are removed.`, 'Delete record', async () => { await api('remove', where); this.changed(); }), 'ghost sm')));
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

function branchRow(x) {
  const scan = button('Scan', () => scanBranch(x), 'sm');
  scan.disabled = !x.b.online;
  return el('tr', {},
    td(el('strong', { textContent: x.b.name }), el('small', { textContent: x.b.subnet ? `Network ${x.b.subnet}.x` : 'Laptop has not connected yet' })),
    td(statusBadge(x.b.online)),
    el('td', { textContent: x.b.devices.length }),
    el('td', { className: 'mono' }, x.b.subnet ? `/${x.key}/67` : '—', x.b.subnet ? el('small', { textContent: `opens ${x.b.subnet}.67` }) : null),
    el('td', { className: 'end' }, scan, button('Add device', async () => deviceForm(x), 'sm'),
      menu(`Actions for ${x.label}`, [
        ['View devices', () => { Object.assign(filters, { q: x.b.name, gym: x.g.id, status: '', method: '', type: '', page: 1 }); location.hash = '#/devices'; }],
        ['Setup files', () => { location.hash = `#/files/${x.key}`; }],
        ['Rename branch', async () => nameForm('Rename branch', x.b.name, 'Save', v => api('rename', { ...idsOf(x), ...v }))],
        ['New branch key', async () => ask('Create a new key?', 'The old key stops working. The branch laptop stays offline until you enter the new one.', 'Create new key', async () => { showKey((await api('key', idsOf(x))).key, x.label); return false; })],
        ['Delete branch', async () => ask(`Delete ${x.b.name}?`, 'The branch, its devices, records and files are removed.', 'Delete branch', () => api('remove', idsOf(x))), 'red']])));
}
const BRANCHES = {
  title: 'Gyms & branches', sub: 'Each branch has one laptop that connects it, using the branch key.',
  actions: () => [button('Add gym', async () => addGym(), 'primary', 'plus')],
  update(root) {
    if (!data.gyms.length) return root.replaceChildren(el('div', { className: 'card' }, empty('branch', 'No gyms yet', 'Add your first gym, then a branch to get its key.', button('Add gym', async () => addGym(), 'primary'))));
    root.replaceChildren(el('div', { className: 'stack' }, ...data.gyms.map(g => el('div', { className: 'card' },
      el('div', { className: 'card-head' }, el('h2', {}, g.name, el('span', { className: 'badge', textContent: `${g.branches.length} ${g.branches.length === 1 ? 'branch' : 'branches'}` })),
        el('div', { className: 'group' }, button('Add branch', async () => addBranch(g), 'sm', 'plus'), menu(`Actions for ${g.name}`, [
          ['Rename gym', async () => nameForm('Rename gym', g.name, 'Save', v => api('rename', { gym: g.id, ...v }))],
          ['Delete gym', async () => ask(`Delete ${g.name}?`, 'The gym, its branches, devices, records and files are removed.', 'Delete gym', () => api('remove', { gym: g.id })), 'red']]))),
      g.branches.length ? table([th('Branch'), th('Status'), th('Devices'), th('Quick link'), th('', 'end')], g.branches.map(b => branchRow({ g, b, key: `${g.id}/${b.id}`, label: `${g.name} / ${b.name}` })))
        : empty('branch', 'No branches yet', 'Add a branch to get its key.')))));
  },
};

const OTHER_FILES = {
  mount(root, scope) {
    const scopes = { '': 'Shared (all branches)', ...Object.fromEntries(allBranches().map(x => [x.key, x.label])) };
    let only = scope in scopes && scope ? scope : null;
    const target = select('scope', scopes, only || '', { ariaLabel: 'Save uploads to' });
    const filter = select('filter', { all: 'All files', ...scopes }, only ?? 'all', { ariaLabel: 'Show', onchange: () => { only = filter.value === 'all' ? null : filter.value; if (only !== null) target.value = only; run(load); } });
    const list = el('div'), progress = el('span', { className: 'muted', role: 'status' });
    const load = async () => {
      const { files } = await api('files', only === null ? {} : { scope: only });
      list.replaceChildren(files.length ? table([th('File'), th('Belongs to'), th('Size'), th('Uploaded'), th('', 'end')], files.map(f => el('tr', {},
        td(el('strong', { textContent: f.name })), el('td', { textContent: scopes[f.scope] || f.scope }), el('td', { textContent: size(f.size) }), el('td', { textContent: f.date }),
        el('td', { className: 'end' }, el('a', { className: 'btn sm', href: `/_pb/files/${f.id}`, textContent: 'Download' }),
          button('Delete', async () => ask(`Delete ${f.name}?`, 'This cannot be undone.', 'Delete file', async () => { await api('file-delete', { id: f.id }); await load(); }), 'ghost sm')))))
        : empty('file', 'No files yet', 'Uploaded files appear here.'));
    };
    const zone = dropZone('Drop files here', 'Up to 500 MB each', '', true, async files => {
      try {
        for (const file of files) {
          progress.textContent = `Uploading ${file.name}…`;
          await send(`/_pb/files?scope=${encodeURIComponent(target.value)}&name=${encodeURIComponent(file.name)}`, file);
          await load();
        }
        toast(files.length === 1 ? 'File uploaded.' : `${files.length} files uploaded.`);
      } finally { progress.textContent = ''; }
    });
    root.replaceChildren(el('div', { className: 'stack' },
      el('div', { className: 'card pad stack' }, field('Save uploads to', target), zone, progress),
      el('div', { className: 'card' }, el('div', { className: 'toolbar' }, filter), list)));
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
        el('td', { textContent: day(v.date) }), el('td', { className: 'notes', textContent: v.notes || '—' }), td(v.name, el('small', { textContent: size(v.size) })),
        el('td', { className: 'end' }, el('a', { className: 'btn sm', href: `/_pb/files/${v.id}`, textContent: 'Download' }),
          button('Delete', async () => ask(`Delete version ${v.version}?`, 'The file is removed. This cannot be undone.', 'Delete version', async () => { await api('file-delete', { id: v.id }); await load(); }), 'ghost sm')))))
        : empty('file', 'No versions yet', 'Add your first middleware release.', button('Add version', async () => this.add(), 'primary')));
    };
    this.load = load;
    root.replaceChildren(el('div', { className: 'card' }, el('div', { className: 'card-head' }, el('h2', { textContent: 'Version history' }), button('Add version', async () => this.add(), 'primary sm', 'plus')), list));
    run(load);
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
    if (other) OTHER_FILES.mount(body, arg); else VERSIONS.mount(body);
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
const PAGES = { overview: [OVERVIEW, 'home', 'Overview'], records: [RECORDS, 'table', 'Records'], devices: [DEVICES, 'device', 'Devices'], branches: [BRANCHES, 'branch', 'Gyms & branches'], files: [FILES, 'file', 'Setup files'], import: [IMPORT, 'upload', 'Import'] };
const current = () => { const [name, ...rest] = location.hash.replace(/^#\//, '').split('/'); return [name in PAGES ? name : 'overview', rest.join('/')]; };
function nav() {
  const here = current()[0].replace('import', 'records'), counts = { records: allDevices().length, devices: allDevices().length, branches: allBranches().length };
  $('nav').replaceChildren(...Object.entries(PAGES).filter(([name]) => name !== 'import').map(([name, [, glyph, label]]) => el('a', { className: 'nav', href: `#/${name}`, ariaCurrent: name === here ? 'page' : 'false' },
    icon(glyph), label, loaded && counts[name] !== undefined ? el('em', { textContent: counts[name] }) : null)));
}
function mount() {
  const [name, arg] = current();
  page = PAGES[name][0];
  closeMenus();
  if ($('box').open) close();
  nav();
  $('head').replaceChildren(el('div', {}, el('h1', { textContent: page.title }), el('p', { textContent: page.sub })), el('div', { className: 'group' }, ...page.actions()));
  $('view').replaceChildren();
  const root = el('div');
  $('view').append(root);
  page.root = root;
  if (page.mount) page.mount(root, arg);
  page.update(root);
}
function update() {
  const devices = allDevices();
  for (const [list, k] of [['locations', 'location'], ['departments', 'department']])
    $(list).replaceChildren(...[...new Set(devices.map(x => x.d[k]).filter(Boolean))].map(value => el('option', { value })));
  nav();
  page.update(page.root);
}
async function refresh() {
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
const theme = t => { document.documentElement.dataset.theme = t; };
theme(localStorage.getItem('theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
$('foot').replaceChildren(
  el('button', { type: 'button', className: 'nav', onclick: () => { const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem('theme', t); theme(t); } }, icon('sun'), 'Light / dark'),
  el('a', { className: 'nav', href: '/_pb/logout' }, icon('out'), 'Sign out'));
window.addEventListener('hashchange', () => { if (loaded) mount(); });
refresh(); setInterval(refresh, 3000);
