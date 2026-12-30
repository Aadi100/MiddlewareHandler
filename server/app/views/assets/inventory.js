// ---------- inventory ----------
// Added after app.js, so it uses the same helpers. All screens draw from one answer of the server (INV).
Object.assign(ICONS, {
  box: '<path d="M3 8l9-5 9 5v8l-9 5-9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>', cart: '<path d="M3 4h2l2 11h11l2-8H6"/><path d="M9 20h.01M17 20h.01" stroke-width="3"/>',
  tag: '<path d="M3 12V4h8l10 10-8 8z"/><path d="M7.500 7.500h.01" stroke-width="3"/>', wrench: '<path d="M14.700 6.300a4 4 0 0 0-5 5L3 18l3 3 6.700-6.700a4 4 0 0 0 5-5l-2.800 2.800-3-3z"/>',
  truck: '<path d="M2 6h11v10H2zM13 9h4l4 4v3h-8"/><path d="M6 18h.01M17 18h.01" stroke-width="3"/>', chart: '<path d="M4 4v16h16M8 16v-5M13 16V8M18 16v-9"/>',
});

let INV = null;
const loadInv = async () => (INV = await api('inv-all'));
const needInv = async () => INV || loadInv();
async function invReload() {
  await loadInv();
  if (page.redraw) page.redraw();
  else if (page === BRANCH) BRANCH.update();
}
const inv = async (action, body) => { const r = await api('inv-' + action, body); await invReload(); return r; };

const rs = n => `${n < 0 ? '−' : ''}Rs ${Math.abs(n || 0).toLocaleString('en-US')}`;
const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const date = iso => iso ? iso.split('-').reverse().join('/') : '—';
const itemOf = id => INV.items.find(i => i.id === id) || { name: 'Deleted item' };
const summary = lines => lines.map(l => `${l.qty} × ${l.name}`).join(', ');
const paidBadge = d => d.due <= 0 ? el('span', { className: 'badge on', textContent: 'Paid' })
  : el('span', { className: `badge ${d.paid ? 'warn' : 'bad'}`, textContent: d.paid ? 'Part paid' : 'Not paid' });
const STATUS = { stock: ['In stock', 'on'], sold: ['Sold', ''], installed: ['Installed', ''], repair: ['In repair', 'warn'], used: ['Own use', ''], damaged: ['Damaged', 'bad'] };
const unitState = u => u.status === 'sold' && u.installed ? 'installed' : u.status;
const unitBadge = u => { const [textContent, tone] = STATUS[unitState(u)]; return el('span', { className: `badge ${tone === 'on' ? 'ok' : tone}`, textContent }); };
const MOVES = { return: 'Returned', repair: 'Sent to repair', repaired: 'Repaired', replaced: 'Replaced', scrap: 'Thrown away', damaged: 'Damaged', use: 'Given for own use', back: 'Given back', add: 'Stock added', remove: 'Stock removed' };
const SERIAL_MOVES = { sold: ['return', 'repair', 'replaced', 'damaged'], stock: ['use', 'repair', 'replaced', 'damaged'], repair: ['repaired', 'replaced', 'damaged'], used: ['back', 'repair', 'damaged'], damaged: ['repair'] };
const stat = (label, value, cls = '') => el('div', {}, el('span', { textContent: label }), el('b', { textContent: value, className: cls }));
const stats = (...list) => el('div', { className: 'stats' }, ...list);
const fact = (label, value) => el('div', {}, el('dt', { textContent: label }), el('dd', {}, value || '—'));

// A CSV file that Excel opens. A cell that looks like a formula is kept as text.
function exportCsv(name, heads, rows) {
  const cell = v => { let s = String(v ?? ''); if (typeof v !== 'number' && /^[=+\-@\t\r]/.test(s)) s = "'" + s; return `"${s.replace(/"/g, '""')}"`; };
  const file = new Blob(['﻿' + [heads, ...rows].map(r => r.map(cell).join(',')).join('\r\n')], { type: 'text/csv' });
  const a = el('a', { href: URL.createObjectURL(file), download: `${name}-${today()}.csv` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// A searchable table. state keeps what was typed while the page stays open.
function finder(state, { list, words, heads, row, none, tools = [] }) {
  const results = el('div');
  const draw = () => {
    const q = state.q.toLowerCase(), found = list.filter(x => !q || words(x).toLowerCase().includes(q));
    results.replaceChildren(found.length ? table(heads.map(h => th(h, h ? '' : 'end')), found.slice(0, 500).map(row)) : list.length ? empty('search', 'Nothing matches', 'Try a different search.') : none,
      found.length > 500 ? el('div', { className: 'pager' }, el('span', { textContent: `Showing 500 of ${found.length}. Search to narrow it.` })) : '');
  };
  const search = input('q', state.q, { type: 'search', placeholder: 'Search', ariaLabel: 'Search', oninput: e => { state.q = e.target.value.trim(); draw(); } });
  draw();
  return el('div', { className: 'card' }, el('div', { className: 'toolbar' }, el('div', { className: 'search' }, icon('search'), search), ...tools), results);
}
const clickRow = (open, ...cells) => el('tr', { className: 'click', tabIndex: 0, onclick: () => run0(open), onkeydown: e => { if (e.key === 'Enter' && e.target.tagName === 'TR') run0(open); } }, ...cells);

function invPage(title, sub, actions, draw) {
  return {
    title, sub, actions,
    mount(root, arg) {
      Object.assign(this, { root, arg, state: { q: '' } });
      pending(root);
      run0(async () => { await loadInv(); if (page === this && this.root === root) this.redraw(); });
    },
    redraw() { if (INV && this.root.isConnected) draw.call(this, INV); },
    update() {},
  };
}
const newPurchase = () => button('New purchase', async () => purchaseForm(), '', 'plus');
const newSale = () => button('New sale', async () => saleForm(), 'primary', 'plus');

// ---------- forms ----------
// The item lines of a purchase (buying) or a sale.
function lineEditor(buying) {
  const lines = [], box = el('div', { className: 'entries' }), total = el('strong');
  const sum = () => lines.reduce((t, l) => t + (l.item()?.serial ?? l.isSerial.checked ? l.serialList().length : +l.qty.value || 0) * (+l.price.value || 0), 0);
  const count = () => { total.textContent = rs(sum()); lines.forEach(l => l.sync()); };
  function add() {
    const usable = INV.items.filter(i => buying || !i.own);
    const pick = el('select', { ariaLabel: 'Item' }, el('option', { value: '', textContent: 'Choose an item' }), ...(buying ? [el('option', { value: 'new', textContent: '+ New item…' })] : []),
      ...usable.map(i => el('option', { value: i.id, textContent: buying ? i.name : `${i.name} (${i.stock} in stock)` })));
    const l = {
      pick, item: () => INV.items.find(i => i.id === pick.value),
      name: input('', '', { placeholder: 'e.g. ZKTeco K40', maxLength: 100 }), category: select('', Object.fromEntries(INV.categories.map(c => [c, c])), 'Fingerprint reader'),
      isSerial: el('input', { type: 'checkbox', checked: true }),
      qty: input('', '1', { type: 'number', min: 1, max: 1000 }), price: input('', '', { type: 'number', min: 0, placeholder: '0' }), warranty: input('', buying ? '12' : '12', { type: 'number', min: 0, max: 120 }),
      serials: el('textarea', { placeholder: 'One serial number on each line. A barcode scanner can type them.', spellcheck: false }),
      serialList: () => l.serials.value.split(/[\n,;]/).map(s => s.trim()).filter(Boolean),
    };
    const fresh = el('div', { className: 'entry-new' }, field('Name of the new item', l.name), field('Type', l.category), el('label', { className: 'check' }, l.isSerial, ' Each piece has a serial number'));
    const chips = el('div', { className: 'chips' });
    const serialBox = el('div', { className: 'entry-serials' }, field('Serial numbers', l.serials), chips);
    l.sync = () => {
      const item = l.item(), serial = item ? item.serial : pick.value === 'new' && l.isSerial.checked;
      fresh.hidden = pick.value !== 'new';
      serialBox.hidden = !serial;
      l.qty.disabled = serial;
      if (serial) l.qty.value = l.serialList().length;
      else if (l.qty.value === '0') l.qty.value = 1;
      // Selling: the serial numbers in stock, to click instead of typing.
      const have = new Set(l.serialList().map(s => s.toUpperCase()));
      const free = !buying && item?.serial ? INV.units.filter(u => u.item === item.id && u.status === 'stock' && !have.has(u.id)) : [];
      chips.replaceChildren(...(free.length ? [el('small', { textContent: 'In stock, click to add:' })] : []), ...free.slice(0, 60).map(u => el('button', { type: 'button', textContent: u.serial,
        onclick: () => { l.serials.value = [...l.serialList(), u.serial].join('\n'); count(); } })));
    };
    pick.onchange = () => { l.serials.value = ''; l.price.value = buying && l.item() ? l.item().cost || '' : ''; count(); };
    for (const c of [l.qty, l.price, l.serials, l.isSerial]) c.oninput = count;
    const remove = el('button', { type: 'button', className: 'btn ghost icon sm', ariaLabel: 'Remove this line', onclick: () => { if (lines.length < 2) return; lines.splice(lines.indexOf(l), 1); node.remove(); count(); } }, icon('close'));
    const node = el('div', { className: 'entry' }, el('div', { className: 'entry-main' }, field('Item', pick), field('Quantity', l.qty), field(buying ? 'Price each (Rs)' : 'Sale price each (Rs)', l.price), field('Warranty (months)', l.warranty), remove), fresh, serialBox);
    lines.push(l);
    box.append(node);
    count();
  }
  add();
  return {
    node: el('div', { className: 'entries-wrap' }, box, el('div', { className: 'row' }, el('button', { type: 'button', className: 'btn sm', onclick: add }, icon('plus'), 'Add another item'), el('span', {}, 'Items total: ', total))),
    // New items are saved first, so their id can be used on the line.
    async collect() {
      const out = [];
      for (const l of lines) {
        if (!l.pick.value) throw new Error('Choose the item on every line.');
        if (l.pick.value === 'new') {
          const { id } = await api('inv-item-save', { name: l.name.value, category: l.category.value, serial: l.isSerial.checked });
          await loadInv();
          const item = itemOf(id);
          l.pick.append(el('option', { value: id, textContent: item.name }));
          l.pick.value = id;
        }
        out.push({ item: l.pick.value, qty: l.qty.value, price: l.price.value, warranty: l.warranty.value, serials: l.serials.value });
      }
      return out;
    },
  };
}
const paidFields = () => [field('Paid now (Rs)', input('paid', '', { type: 'number', min: 0, placeholder: '0' }), 'half'), field('Paid by', input('method', '', { maxLength: 60, placeholder: 'Cash, bank…' }), 'half')];

async function purchaseForm() {
  await loadInv();
  const editor = lineEditor(true);
  const names = el('datalist', { id: 'supplier-names' }, ...INV.suppliers.map(s => el('option', { value: s.name })));
  dialog('New purchase', [
    names, field('Supplier', input('supplierName', '', { list: 'supplier-names', maxLength: 100, placeholder: 'Choose or type a new one' }), 'half'),
    field('Date', input('date', today(), { type: 'date', required: true }), 'half'), editor.node,
    field('Bill number', input('bill', '', { maxLength: 60 }), 'half'), field('Photo or PDF of the bill', input('file', '', { type: 'file', accept: 'image/*,.pdf' }), 'half'),
    ...paidFields(), field('Note', input('note', '', { maxLength: 500 })),
  ], 'Save purchase', async ({ file, supplierName, ...v }) => {
    const lines = await editor.collect();
    let supplier = INV.suppliers.find(s => s.name.toLowerCase() === supplierName.trim().toLowerCase())?.id;
    if (!supplier && supplierName.trim()) { supplier = (await api('inv-supplier-save', { name: supplierName })).id; await loadInv(); }
    const { id } = await api('inv-purchase-save', { ...v, supplier, lines });
    // The purchase is saved by now, so a failed upload must not make the form be sent again.
    if (file?.size) await send('/_pb/files?' + new URLSearchParams({ kind: 'bill', purchase: id, name: file.name }), file).then(() => toast('Purchase saved.'), x => toast(`Purchase saved, but the bill file was not: ${x.message}`));
    else toast('Purchase saved.');
    await invReload();
  }, { cls: 'wide', sub: 'What you bought. It goes into stock.' });
}

async function saleForm() {
  await loadInv();
  if (!INV.items.length) return toast('Add a purchase first, so there is something in stock.');
  const editor = lineEditor(false);
  const places = Object.fromEntries(allBranches().map(x => [x.key, x.label]));
  const branch = select('branch', { ...places, '': 'Someone else (write the name)' }, Object.keys(places)[0] || '');
  const buyer = field('Buyer name', input('buyer', '', { maxLength: 100 }));
  buyer.hidden = !!branch.value;
  branch.onchange = () => { buyer.hidden = !!branch.value; };
  dialog('New sale', [
    field('Sold to', branch, 'half'), field('Date', input('date', today(), { type: 'date', required: true }), 'half'), buyer, editor.node,
    field('Discount (Rs)', input('discount', '', { type: 'number', min: 0, placeholder: '0' })), ...paidFields(), field('Note on the invoice', input('note', '', { maxLength: 500 })),
  ], 'Save and make invoice', async v => {
    const { id } = await api('inv-sale-save', { ...v, lines: await editor.collect() });
    await invReload();
    location.hash = `#/invoice/${id}`;
  }, { cls: 'wide', sub: 'What you sold. It leaves the stock.' });
}

function payForm(kind, doc) {
  dialog(kind === 'sale' ? 'Payment received' : 'Payment to supplier', [
    field('Amount (Rs)', input('amount', Math.max(0, doc.due) || '', { type: 'number', required: true }), 'half'), field('Date', input('date', today(), { type: 'date', required: true }), 'half'),
    field('Paid by', input('note', '', { maxLength: 60, placeholder: 'Cash, bank…' })),
    el('p', { className: 'muted', textContent: `Left to pay: ${rs(doc.due)}. To give money back, write it with a minus, such as -500.` }),
  ], 'Save payment', async v => { await inv('pay', { kind, id: doc.id, ...v }); toast('Payment saved.'); });
}
const payments = (kind, doc) => doc.payments.length ? el('div', { className: 'list' }, ...doc.payments.map(p => el('div', {},
  el('span', { className: 'grow' }, el('b', { textContent: rs(p.amount) }), el('small', { textContent: [date(p.date), p.note].filter(Boolean).join(' · ') })),
  button('Remove', async () => ask('Remove this payment?', `${rs(p.amount)} of ${date(p.date)}.`, 'Remove payment', () => inv('pay-delete', { kind, id: doc.id, payment: p.id })), 'ghost sm'))))
  : el('p', { className: 'muted pad', textContent: 'No payment yet.' });

// ---------- returns, repairs, own use ----------
function moveFields(kinds, value) {
  const kind = select('kind', Object.fromEntries(kinds.map(k => [k, MOVES[k]])), value || kinds[0]);
  const person = field('Who is taking it', input('person', '', { maxLength: 60 }));
  const credit = field('Take off the invoice (Rs)', input('credit', '', { type: 'number', min: 0, placeholder: '0 if nothing is given back' }));
  const replaced = field('Serial number of the new piece', input('newSerial', '', { maxLength: 60 }));
  const sync = () => { person.hidden = kind.value !== 'use'; credit.hidden = kind.value !== 'return'; replaced.hidden = kind.value !== 'replaced'; };
  kind.addEventListener('change', sync);
  sync();
  return { kind, nodes: [field('What happened', kind, 'half'), field('Date', input('date', today(), { type: 'date', required: true }), 'half'), person, credit, replaced, field('Note', input('note', '', { maxLength: 300, placeholder: 'Why, what was wrong…' }))] };
}
function unitMove(unit, kind) {
  const { nodes } = moveFields(SERIAL_MOVES[unit.status], kind);
  dialog(unit.serial, nodes, 'Save', async v => { await inv('move', { serial: unit.serial, ...v }); toast('Saved.'); }, { sub: itemOf(unit.item).name });
}
function findUnit() {
  const names = el('datalist', { id: 'serials' }, ...INV.units.map(u => el('option', { value: u.serial, label: itemOf(u.item).name })));
  dialog('Return or repair by serial number', [names, field('Serial number', input('serial', '', { list: 'serials', required: true, autocomplete: 'off' }))], 'Next', async v => {
    const unit = INV.units.find(u => u.id === v.serial.trim().toUpperCase());
    if (!unit) throw new Error('This serial number is not in the inventory.');
    viewUnit(unit);
    return false;
  });
}
async function countedMove(item) {
  await needInv();
  const list = INV.items.filter(i => !i.serial);
  if (!list.length) return toast('All your items have serial numbers. Use the serial number.');
  const pick = select('item', Object.fromEntries(list.map(i => [i.id, `${i.name} (${i.stock} in stock)`])), item?.id || list[0].id);
  const { kind, nodes } = moveFields(Object.keys(MOVES).filter(k => k !== 'replaced'));
  const sale = el('select', { name: 'sale' }), saleField = field('From which invoice', sale);
  const sync = () => {
    saleField.hidden = kind.value !== 'return';
    sale.replaceChildren(...INV.sales.filter(s => s.lines.some(l => l.item === pick.value)).map(s => el('option', { value: s.id, textContent: `${invoiceNo(s)} · ${s.to}` })));
  };
  pick.onchange = sync;
  kind.addEventListener('change', sync);
  sync();
  dialog('Stock change by quantity', [field('Item', pick), field('Quantity', input('qty', '1', { type: 'number', min: 1, required: true })), ...nodes.slice(0, 2), saleField, ...nodes.slice(2)],
    'Save', async v => { await inv('move', v); toast('Saved.'); });
}

// ---------- one piece ----------
function viewUnit(u) {
  const item = itemOf(u.item), purchase = INV.purchases.find(p => p.id === u.purchase), sale = INV.sales.find(s => s.id === u.sale);
  const supplier = INV.suppliers.find(s => s.id === purchase?.supplier)?.name;
  show('drawer', head(u.serial, item.name), el('div', { className: 'd-body' },
    el('div', { className: 'group' }, unitBadge(u)),
    el('dl', { className: 'facts plain' }, fact('With', u.status === 'used' ? u.holder : u.where), fact('Bought from', purchase ? `${supplier || 'No supplier'}, ${date(purchase.date)}` : ''),
      fact('Bought for', u.cost ? rs(u.cost) : ''), fact('Invoice', sale ? el('a', { href: `#/invoice/${sale.id}`, textContent: invoiceNo(sale), onclick: close }) : ''),
      fact('Your warranty to buyer', date(u.until)), fact('Supplier warranty', date(u.supplierUntil))),
    el('h3', { textContent: 'History' }),
    el('div', {}, ...u.history.map(h => el('div', { className: 'item' }, el('div', {}, el('small', { textContent: date(h.date) }), h.text))).reverse())),
    el('div', { className: 'd-foot wrap' }, ...SERIAL_MOVES[u.status].map(k => el('button', { type: 'button', className: 'btn sm', textContent: MOVES[k], onclick: () => unitMove(u, k) }))));
}
const unitRow = (u, extra) => clickRow(() => viewUnit(u), td(el('strong', { textContent: u.serial })), td(itemOf(u.item).name), td(unitBadge(u)),
  td(u.status === 'used' ? u.holder : u.where || '—'), td(date(u.until)), el('td', { className: 'end' }, extra || icon('next')));

// ---------- pages ----------
const STOCK = invPage('Stock', 'What you have now, and where every piece is.', () => [newPurchase(), newSale()], function (d) {
  const units = this.arg === 'serials', low = d.items.filter(i => i.low && i.stock <= i.low);
  const count = key => d.items.reduce((t, i) => t + i[key], 0);
  const body = units ? finder(this.state, {
    list: d.units, words: u => `${u.serial} ${itemOf(u.item).name} ${u.where} ${u.holder || ''} ${STATUS[unitState(u)][0]}`, heads: ['Serial number', 'Item', 'Status', 'With', 'Warranty until', ''], row: u => unitRow(u),
    none: empty('box', 'No serial numbers yet', 'Add a purchase, or take the serial numbers already in your records.'),
    tools: [button('Add from records', async () => { const { added } = await inv('from-records'); toast(added ? `${added} devices added.` : 'No new serial numbers in the records.'); })],
  }) : finder(this.state, {
    list: d.items, words: i => `${i.name} ${i.category} ${i.brand} ${i.model}`, heads: ['Item', 'In stock', 'Sold', 'In repair', 'Own use', 'Damaged', 'Stock value', ''],
    none: empty('box', 'Your stock is empty', 'Add what you bought as a purchase. Items are made in the same form.', button('New purchase', async () => purchaseForm(), 'primary')),
    row: i => el('tr', {}, td(el('strong', { textContent: i.name }), el('small', { textContent: [i.category, i.own ? 'own use' : ''].filter(Boolean).join(' · ') })),
      td(el('span', { className: `badge ${i.low && i.stock <= i.low ? 'warn' : ''}`, textContent: i.stock })), td(i.sold), td(i.repair), td(i.used), td(i.damaged), td(rs((i.stock + i.repair + i.used) * i.cost)),
      el('td', { className: 'end' }, i.serial ? null : button('Change…', async () => countedMove(i), 'sm'))),
  });
  this.root.replaceChildren(el('div', { className: 'stack' },
    stats(stat('Stock value', rs(d.items.reduce((t, i) => t + (i.stock + i.repair + i.used) * i.cost, 0))), stat('Pieces in stock', count('stock')), stat('In repair', count('repair')), stat('Low on stock', low.length, low.length ? 'bad' : '')),
    low.length ? el('p', { className: 'notice', textContent: `Buy again: ${low.map(i => `${i.name} (${i.stock} left)`).join(', ')}` }) : null,
    tabBar([['By item', '#/stock', !units], ['Serial numbers', '#/stock/serials', units, d.units.length]]), body));
});

const PURCHASES = invPage('Purchases', 'Everything you bought, with what is still to pay.', () => [button('New purchase', async () => purchaseForm(), 'primary', 'plus')], function (d) {
  const supplier = p => d.suppliers.find(s => s.id === p.supplier)?.name || '—';
  this.root.replaceChildren(finder(this.state, {
    list: d.purchases, words: p => `${supplier(p)} ${p.bill} ${summary(p.lines)} ${p.lines.flatMap(l => l.serials).join(' ')}`, heads: ['Date', 'Supplier', 'Items', 'Total', 'Left to pay', 'Payment'],
    none: empty('cart', 'No purchases yet', 'Add what you bought, and it goes into stock.', button('New purchase', async () => purchaseForm(), 'primary')),
    row: p => clickRow(() => viewPurchase(p), td(date(p.date)), td(supplier(p), p.bill ? el('small', { textContent: `Bill ${p.bill}` }) : null), el('td', { className: 'clip', textContent: summary(p.lines) }), td(rs(p.total)), td(rs(p.due)), td(paidBadge(p))),
  }));
});
function viewPurchase(p) {
  const again = async () => { await invReload(); viewPurchase(INV.purchases.find(x => x.id === p.id)); };
  const file = el('input', { type: 'file', accept: 'image/*,.pdf', ariaLabel: 'Add a bill file' });
  file.onchange = () => run0(async () => { await send('/_pb/files?' + new URLSearchParams({ kind: 'bill', purchase: p.id, name: file.files[0].name }), file.files[0]); toast('Bill added.'); await again(); });
  show('drawer', head(`Purchase of ${date(p.date)}`, [INV.suppliers.find(s => s.id === p.supplier)?.name, p.bill && `Bill ${p.bill}`].filter(Boolean).join(' · ')), el('div', { className: 'd-body' },
    el('dl', { className: 'facts plain' }, fact('Total', rs(p.total)), fact('Paid', rs(p.paid)), fact('Left to pay', rs(p.due))),
    el('div', {}, ...p.lines.map(l => el('div', { className: 'item' }, el('div', {}, el('small', { textContent: `${l.qty} × ${rs(l.price)}${l.warranty ? ` · ${l.warranty} months warranty` : ''}` }), el('b', { textContent: l.name }),
      l.serials.length ? el('small', { className: 'mono-wrap', textContent: l.serials.join(', ') }) : null)))),
    p.note ? el('p', { className: 'muted', textContent: p.note }) : null,
    el('h3', { textContent: 'Payments' }), payments('purchase', p),
    el('h3', { textContent: 'Bill' }), el('div', {}, ...p.bills.map(f => el('div', { className: 'item' }, el('div', {}, f.name), el('a', { className: 'btn sm', href: `/_pb/files/${f.id}`, textContent: 'Download' }))), file)),
    el('div', { className: 'd-foot' }, button('Delete purchase', async () => ask('Delete this purchase?', 'Only for a mistake. Its pieces are removed from stock.', 'Delete purchase', () => inv('purchase-delete', { id: p.id })), 'ghost'),
      button('Add payment', async () => payForm('purchase', p), 'primary')));
}

const invoiceNo = s => `INV-${String(s.number).padStart(4, '0')}`;
const SALES = invPage('Sales', 'Your invoices to gyms and others.', () => [newSale()], function (d) {
  this.root.replaceChildren(finder(this.state, {
    list: d.sales, words: s => `${invoiceNo(s)} ${s.to} ${summary(s.lines)} ${s.lines.flatMap(l => l.serials).join(' ')}`, heads: ['Invoice', 'Sold to', 'Items', 'Total', 'Left to pay', 'Payment'],
    none: empty('tag', 'No sales yet', 'A sale takes items out of stock and makes an invoice.', button('New sale', async () => saleForm(), 'primary')),
    row: s => clickRow(async () => { location.hash = `#/invoice/${s.id}`; }, td(el('strong', { textContent: invoiceNo(s) }), el('small', { textContent: date(s.date) })), td(s.to), el('td', { className: 'clip', textContent: summary(s.lines) }),
      td(rs(s.total - s.credit)), td(rs(s.due)), td(paidBadge(s))),
  }));
});

function businessForm() {
  const b = INV.business;
  dialog('Your details on the invoice', [
    field('Business name', input('name', b.name || '', { maxLength: 80, required: true })), field('Phone', input('phone', b.phone || '', { maxLength: 60 }), 'half'),
    field('Email', input('email', b.email || '', { maxLength: 120 }), 'half'), field('Address', input('address', b.address || '', { maxLength: 200 })),
    field('Line at the bottom', input('note', b.note || '', { maxLength: 300, placeholder: 'Thank you. Warranty does not cover water or electric damage.' })),
  ], 'Save', v => inv('business-save', v));
}

const INVOICE = invPage('Invoice', '', () => [el('a', { className: 'btn', href: '#/sales', textContent: 'All sales' })], function (d) {
  const s = d.sales.find(x => x.id === this.arg);
  if (!s) return this.root.replaceChildren(card('', empty('tag', 'Invoice not found', 'It may have been deleted.')));
  const b = d.business, line = (label, value, cls = '') => el('div', { className: cls }, el('span', { textContent: label }), el('b', { textContent: value }));
  const sheet = el('div', { className: 'invoice' },
    el('header', {}, el('div', { className: 'who' }, el('img', { src: document.querySelector('.brand img').src, alt: '' }),
      el('div', {}, el('h2', { textContent: b.name || 'Your business name' }), ...[b.address, b.phone, b.email].filter(Boolean).map(t => el('p', { textContent: t })))),
      el('div', { className: 'no' }, el('h1', { textContent: 'INVOICE' }), el('p', { textContent: invoiceNo(s) }), el('p', { textContent: date(s.date) }))),
    el('section', {}, el('small', { textContent: 'Bill to' }), el('b', { textContent: s.to })),
    el('table', {}, el('thead', {}, el('tr', {}, ...['Item', 'Qty', 'Price', 'Amount'].map((h, i) => th(h, i ? 'num-cell' : '')))),
      el('tbody', {}, ...s.lines.map(l => el('tr', {}, td(el('strong', { textContent: l.name }), l.serials.length ? el('small', { textContent: `Serial: ${l.serials.join(', ')}` }) : null, l.until ? el('small', { textContent: `Warranty until ${date(l.until)}` }) : null),
        ...[l.qty, rs(l.price), rs(l.qty * l.price)].map(v => el('td', { className: 'num-cell', textContent: v })))))),
    el('div', { className: 'totals' }, s.discount ? line('Discount', `− ${rs(s.discount)}`) : null, s.credit ? line('Returned', `− ${rs(s.credit)}`) : null,
      line('Total', rs(s.total - s.credit), 'big'), line('Paid', rs(s.paid)), line('Left to pay', rs(s.due), 'big')),
    s.note ? el('p', { textContent: s.note }) : null, b.note ? el('footer', { textContent: b.note }) : null);
  this.root.replaceChildren(el('div', { className: 'stack' },
    el('div', { className: 'group no-print' }, el('button', { type: 'button', className: 'btn primary', textContent: 'Print or save PDF', onclick: () => { const t = document.title; document.title = `${invoiceNo(s)} ${s.to.replace(/\//g, '-')}`; print(); document.title = t; } }),
      button('Add payment', async () => payForm('sale', s)), button('Your details…', async () => businessForm()),
      button('Delete invoice', async () => ask(`Delete ${invoiceNo(s)}?`, 'Only for a mistake. Its pieces go back to stock and its payments are removed.', 'Delete invoice', async () => { await api('inv-sale-delete', { id: s.id }); location.hash = '#/sales'; }), 'ghost')),
    sheet, el('div', { className: 'no-print' }, card(`Payments of ${invoiceNo(s)}`, payments('sale', s)))));
});

const REPAIRS = invPage('Returns and repair', 'What came back, what is being repaired, and what was damaged.', () => [button('By quantity…', async () => countedMove()), button('By serial number…', async () => { await needInv(); findUnit(); }, 'primary')], function (d) {
  const waiting = d.units.filter(u => u.status === 'repair'), counted = d.items.filter(i => !i.serial && i.repair);
  this.root.replaceChildren(el('div', { className: 'stack' },
    card(`In repair now (${waiting.length + counted.reduce((t, i) => t + i.repair, 0)})`, waiting.length + counted.length ? table([th('Serial number'), th('Item'), th('Status'), th('With'), th('Warranty until'), th('', 'end')],
      [...waiting.map(u => unitRow(u)), ...counted.map(i => el('tr', {}, td('—'), td(i.name), td(el('span', { className: 'badge warn', textContent: `${i.repair} in repair` })), td('—'), td('—'), el('td', { className: 'end' }, button('Change…', async () => countedMove(i), 'sm'))))])
      : empty('wrench', 'Nothing in repair', 'Pieces you send to repair show here.')),
    finder(this.state, {
      list: d.moves, words: m => `${m.name} ${m.serial || ''} ${MOVES[m.kind]} ${m.from} ${m.person} ${m.note}`, heads: ['Date', 'Item', 'What happened', 'From / to', 'Note'],
      none: empty('wrench', 'No history yet', 'Returns, repairs, damage and own use are listed here.'),
      row: m => el('tr', {}, td(date(m.date)), td(m.name, el('small', { textContent: m.serial || `${m.qty} pieces` })), td(MOVES[m.kind], m.credit ? el('small', { textContent: `${rs(m.credit)} taken off the invoice` }) : null), td(m.person || m.from || '—'), el('td', { className: 'notes', textContent: m.note || '—' })),
    })));
});

function itemForm(i = {}) {
  dialog(i.id ? 'Edit item' : 'New item', [
    field('Name', input('name', i.name || '', { required: true, maxLength: 100, placeholder: 'ZKTeco K40' })),
    field('Type', select('category', Object.fromEntries(INV.categories.map(c => [c, c])), i.category || 'RFID reader'), 'half'),
    field('Low stock warning at', input('low', i.low || '', { type: 'number', min: 0, placeholder: 'No warning' }), 'half'),
    field('Brand', input('brand', i.brand || '', { maxLength: 60 }), 'half'), field('Model', input('model', i.model || '', { maxLength: 60 }), 'half'),
    el('label', { className: 'check' }, el('input', { type: 'checkbox', name: 'serial', checked: i.serial ?? true }), ' Each piece has a serial number'),
    el('label', { className: 'check' }, el('input', { type: 'checkbox', name: 'own', checked: !!i.own }), ' For own use only, such as a tool (not for sale)'),
  ], 'Save item', v => inv('item-save', { ...v, id: i.id }));
}
const ITEMS = invPage('Items', 'The list of things you buy.', () => [button('New item', async () => { await needInv(); itemForm(); }, 'primary', 'plus')], function (d) {
  this.root.replaceChildren(finder(this.state, {
    list: d.items, words: i => `${i.name} ${i.category} ${i.brand} ${i.model}`, heads: ['Name', 'Type', 'Brand and model', 'Serial numbers', 'Low stock at', ''],
    none: empty('box', 'No items yet', 'Add an item, or make it while adding a purchase.'),
    row: i => el('tr', {}, td(el('strong', { textContent: i.name })), td(i.category), td([i.brand, i.model].filter(Boolean).join(' ') || '—'), td(i.serial ? 'Yes' : 'No'), td(i.low || '—'),
      el('td', { className: 'end' }, button('Edit', async () => itemForm(i), 'sm'), button('Delete', async () => ask(`Delete ${i.name}?`, 'Only an item that was never bought can be deleted.', 'Delete item', () => inv('item-delete', { id: i.id })), 'ghost sm'))),
  }));
});

function supplierForm(s = {}) {
  dialog(s.id ? 'Edit supplier' : 'New supplier', [
    field('Name', input('name', s.name || '', { required: true, maxLength: 100 })), field('Phone', input('phone', s.phone || '', { maxLength: 30 })),
    field('Address', input('address', s.address || '', { maxLength: 200 })), field('Note', input('note', s.note || '', { maxLength: 300 })),
  ], 'Save supplier', v => inv('supplier-save', { ...v, id: s.id }));
}
const SUPPLIERS = invPage('Suppliers', 'Who you buy from.', () => [button('New supplier', async () => { await needInv(); supplierForm(); }, 'primary', 'plus')], function (d) {
  const mine = s => d.purchases.filter(p => p.supplier === s.id);
  this.root.replaceChildren(finder(this.state, {
    list: d.suppliers, words: s => `${s.name} ${s.phone} ${s.address}`, heads: ['Name', 'Phone', 'Address', 'Bought', 'You owe', ''],
    none: empty('truck', 'No suppliers yet', 'Add one, or type a new name while adding a purchase.'),
    row: s => el('tr', {}, td(el('strong', { textContent: s.name }), s.note ? el('small', { textContent: s.note }) : null), td(s.phone || '—'), td(s.address || '—'),
      td(rs(mine(s).reduce((t, p) => t + p.total, 0))), td(rs(mine(s).reduce((t, p) => t + p.due, 0))),
      el('td', { className: 'end' }, button('Edit', async () => supplierForm(s), 'sm'), button('Delete', async () => ask(`Delete ${s.name}?`, 'Only a supplier without purchases can be deleted.', 'Delete supplier', () => inv('supplier-delete', { id: s.id })), 'ghost sm'))),
  }));
});

const REPORTS = invPage('Reports', 'Money spent, money earned and what is still to pay.', () => [button('Your invoice details…', async () => { await needInv(); businessForm(); })], function (d) {
  const sum = (list, key) => list.reduce((t, x) => t + key(x), 0);
  const months = {};
  const at = day => months[day.slice(0, 7)] ||= { bought: 0, sold: 0, received: 0, paid: 0, profit: 0 };
  for (const p of d.purchases) { at(p.date).bought += p.total; for (const x of p.payments) at(x.date).paid += x.amount; }
  for (const s of d.sales) { at(s.date).sold += s.total - s.credit; at(s.date).profit += s.profit; for (const x of s.payments) at(x.date).received += x.amount; }
  const month = key => new Date(`${key}-01T00:00:00`).toLocaleString('en-GB', { month: 'long', year: 'numeric' });
  const owing = d.sales.filter(s => s.due > 0), owed = d.purchases.filter(p => p.due > 0);
  const supplier = id => d.suppliers.find(s => s.id === id)?.name || 'No supplier';
  const list = (rows, none) => rows.length ? el('div', { className: 'list' }, ...rows) : el('p', { className: 'muted pad', textContent: none });
  const csv = (label, job) => el('button', { type: 'button', className: 'btn', textContent: label, onclick: job });
  this.root.replaceChildren(el('div', { className: 'stack' },
    stats(stat('Total bought', rs(sum(d.purchases, p => p.total))), stat('Total sold', rs(sum(d.sales, s => s.total - s.credit))), stat('Profit on sales', rs(sum(d.sales, s => s.profit))),
      stat('Stock value', rs(sum(d.items, i => (i.stock + i.repair + i.used) * i.cost)))),
    el('div', { className: 'split even' },
      card(`Others owe you: ${rs(sum(owing, s => s.due))}`, list(owing.map(s => el('a', { href: `#/invoice/${s.id}` }, el('span', { className: 'grow' }, el('b', { textContent: s.to }), el('small', { textContent: `${invoiceNo(s)} · ${date(s.date)}` })), el('b', { textContent: rs(s.due) }))), 'Nobody owes you.')),
      card(`You owe suppliers: ${rs(sum(owed, p => p.due))}`, list(owed.map(p => el('button', { type: 'button', onclick: () => viewPurchase(p) }, el('span', { className: 'grow' }, el('b', { textContent: supplier(p.supplier) }), el('small', { textContent: date(p.date) })), el('b', { textContent: rs(p.due) }))), 'You owe nothing.'))),
    card('Month by month', Object.keys(months).length ? table(['Month', 'Bought', 'Sold', 'Profit', 'Money received', 'Money paid'].map(h => th(h)),
      Object.keys(months).sort().reverse().map(k => el('tr', {}, td(month(k)), ...['bought', 'sold', 'profit', 'received', 'paid'].map(f => td(rs(months[k][f]))))))
      : empty('chart', 'Nothing yet', 'Figures show after your first purchase.')),
    card('Export to Excel', el('div', { className: 'pad group' },
      csv('Stock', () => exportCsv('stock', ['Item', 'Type', 'Brand', 'Model', 'In stock', 'Sold', 'In repair', 'Own use', 'Damaged', 'Average cost'], d.items.map(i => [i.name, i.category, i.brand, i.model, i.stock, i.sold, i.repair, i.used, i.damaged, i.cost]))),
      csv('Serial numbers', () => exportCsv('serials', ['Serial', 'Item', 'Status', 'With', 'Cost', 'Warranty until', 'Supplier warranty'], d.units.map(u => [u.serial, itemOf(u.item).name, STATUS[unitState(u)][0], u.holder || u.where, u.cost || 0, u.until, u.supplierUntil]))),
      csv('Purchases', () => exportCsv('purchases', ['Date', 'Supplier', 'Bill', 'Items', 'Total', 'Paid', 'Left'], d.purchases.map(p => [p.date, supplier(p.supplier), p.bill, summary(p.lines), p.total, p.paid, p.due]))),
      csv('Sales', () => exportCsv('sales', ['Invoice', 'Date', 'Sold to', 'Items', 'Total', 'Returned', 'Paid', 'Left', 'Profit'], d.sales.map(s => [invoiceNo(s), s.date, s.to, summary(s.lines), s.total, s.credit, s.paid, s.due, s.profit])))))));
});

// Everything sold to one branch, on its page.
BRANCH.items = function (x) {
  this.fetch(async () => {
    const d = await loadInv(), key = `${x.g.id}/${x.b.id}`;
    const units = d.units.filter(u => `${u.gym}/${u.branch}` === key), sales = d.sales.filter(s => `${s.gym}/${s.branch}` === key);
    const record = u => u.installed ? null : button('Add to records', async () => recordForm({ gym: x.g.name, branch: x.b.name, serial: u.serial, model: itemOf(u.item).model || itemOf(u.item).name }), 'sm');
    return () => [el('div', { className: 'stack' },
      card('Devices with serial numbers', units.length ? table([th('Serial number'), th('Item'), th('Status'), th('With'), th('Warranty until'), th('', 'end')], units.map(u => unitRow(u, record(u))))
        : empty('box', 'Nothing sold to this branch yet', 'Sales to this branch show here.', button('New sale', async () => saleForm(), 'primary'))),
      sales.length ? card('Invoices', table(['Invoice', 'Date', 'Items', 'Total', 'Left to pay'].map(h => th(h)), sales.map(s => clickRow(async () => { location.hash = `#/invoice/${s.id}`; },
        td(el('strong', { textContent: invoiceNo(s) })), td(date(s.date)), el('td', { className: 'clip', textContent: summary(s.lines) }), td(rs(s.total - s.credit)), td(rs(s.due)))))) : null)];
  });
};

Object.assign(PAGES, { stock: [STOCK, 'box', 'Stock'], purchases: [PURCHASES, 'cart', 'Purchases'], sales: [SALES, 'tag', 'Sales'], invoice: [INVOICE, 'tag', 'Invoice'],
  repairs: [REPAIRS, 'wrench', 'Returns & repair'], items: [ITEMS, 'template', 'Items'], suppliers: [SUPPLIERS, 'truck', 'Suppliers'], reports: [REPORTS, 'chart', 'Reports'] });
MENU.splice(1, 0, ['Inventory', ['stock', 'purchases', 'sales', 'repairs', 'items', 'suppliers', 'reports']]);
PARENT.invoice = 'sales';
