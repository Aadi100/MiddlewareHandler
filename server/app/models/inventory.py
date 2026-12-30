"""Inventory: what was bought, what is in stock, what was sold and who has paid. Money is in whole rupees.

inv_items      a product: {_id, name, category, brand, model, serial, own, low}
inv_suppliers  {_id, name, phone, address, note}
inv_units      one piece of a product that has serial numbers, with its history
inv_purchases  a supplier's bill        inv_sales  an invoice to a gym or someone else
inv_moves      returns, repairs, damage, own use and corrections

Pieces without serial numbers are not stored one by one: their stock is worked out from the bills and moves."""
import asyncio, calendar, datetime, re

from bson import ObjectId

from ..database import db
from . import branch as branches, files, gym as gyms

CATEGORIES = ('RFID reader', 'Fingerprint reader', 'Face reader', 'Stand', 'Gate', 'Tool', 'Cable', 'Card', 'Other')
# What each move does to the pieces of a product without serial numbers: (stock, in repair, own use).
COUNTED = {'return': (1, 0, 0), 'damaged': (-1, 0, 0), 'repair': (-1, 1, 0), 'repaired': (1, -1, 0), 'scrap': (0, -1, 0),
           'use': (-1, 0, 1), 'back': (1, 0, -1), 'add': (1, 0, 0), 'remove': (-1, 0, 0)}
# For one piece with a serial number: the states it may be in before each move.
ALLOWED = {'return': ('sold',), 'repair': ('stock', 'sold', 'used', 'damaged'), 'repaired': ('repair',), 'replaced': ('stock', 'sold', 'repair'),
           'damaged': ('stock', 'sold', 'repair', 'used'), 'use': ('stock',), 'back': ('used',)}
SAID = {'stock': 'in stock', 'sold': 'sold', 'repair': 'in repair', 'used': 'in own use', 'damaged': 'damaged'}
LOCK = asyncio.Lock()       # one change at a time, so the same piece cannot be sold twice


# ---- cleaning what was typed ----
def text(value, limit=100):
    return ' '.join(str(value or '').split())[:limit]


def money(value, what='Amount', negative=False):
    try:
        number = round(float(str(value or 0).replace(',', '')))
    except (ValueError, OverflowError):
        raise ValueError(f'{what}: enter a number.')
    if abs(number) > 10 ** 10 or (number < 0 and not negative):
        raise ValueError(f'{what}: enter a number that is not negative.')
    return number


def day(value):
    try:
        return datetime.date.fromisoformat(str(value)).isoformat()
    except ValueError:
        return datetime.date.today().isoformat()


def months_after(date, months):
    """The last day of a warranty, or '' without one."""
    if not months:
        return ''
    d = datetime.date.fromisoformat(date)
    year, month = divmod(d.month - 1 + months, 12)
    year, month = d.year + year, month + 1
    return datetime.date(year, month, min(d.day, calendar.monthrange(year, month)[1])).isoformat()


def serial_list(value):
    """Serial numbers typed or scanned one per line."""
    parts = value if isinstance(value, list) else re.split(r'[\n,;]', str(value or ''))
    found = [s for s in (text(p, 60) for p in parts) if s]
    if len({s.upper() for s in found}) != len(found):
        raise ValueError('The same serial number is written twice.')
    return found


def new_id():
    return str(ObjectId())


async def _one(collection, ident, what):
    found = await collection.find_one({'_id': str(ident or '')})
    if not found:
        raise ValueError(f'This {what} no longer exists.')
    return found


# ---- working out the numbers ----
def counts(item, units, purchases, sales, moves):
    """{stock, repair, used, damaged, sold} of one product."""
    n = dict(stock=0, repair=0, used=0, damaged=0, sold=0)
    if item['serial']:
        for u in units:
            if u['item'] == item['_id']:
                n[u['status']] += 1
        return n
    n['stock'] += sum(l['qty'] for p in purchases for l in p['lines'] if l['item'] == item['_id'])
    gone = sum(l['qty'] for s in sales for l in s['lines'] if l['item'] == item['_id'])
    n['stock'] -= gone
    n['sold'] += gone
    for m in moves:
        if m['item'] != item['_id'] or m.get('serial'):
            continue
        stock, repair, used = COUNTED[m['kind']]
        n['stock'] += stock * m['qty']
        n['repair'] += repair * m['qty']
        n['used'] += used * m['qty']
        if m['kind'] in ('damaged', 'scrap'):
            n['damaged'] += m['qty']
        if m['kind'] == 'return':
            n['sold'] -= m['qty']
    return n


def average_cost(item, purchases):
    lines = [l for p in purchases for l in p['lines'] if l['item'] == item]
    qty = sum(l['qty'] for l in lines)
    return round(sum(l['qty'] * l['price'] for l in lines) / qty) if qty else 0


async def _everything():
    return [await c.find().to_list() for c in (db.inv_items, db.inv_units, db.inv_purchases, db.inv_sales, db.inv_moves)]


def _money_state(doc):
    paid = sum(p['amount'] for p in doc['payments'])
    due = doc['total'] - doc.get('credit', 0) - paid
    return {'paid': paid, 'due': due}


async def everything():
    """All the inventory screens show comes from this."""
    items, units, purchases, sales, moves = await _everything()
    suppliers = await db.inv_suppliers.find().sort('name').to_list()
    names = {g['_id']: g['name'] for g in await gyms.all_gyms()}
    places, installed = {}, set()
    for b in await branches.all_branches():
        places[(b['gym'], b['branch'])] = f'{names.get(b["gym"], b["gym"])} / {b["name"]}'
        installed |= {(b['gym'], b['branch'], str(d.get('serial', '')).upper()) for d in b['devices'].values()}
    bills = {}
    async for f in db['files.files'].find({'metadata.kind': 'bill'}, {'filename': 1, 'metadata': 1}):
        bills.setdefault(f['metadata']['purchase'], []).append({'id': str(f['_id']), 'name': f['filename']})

    def buyer(d):
        return places.get((d.get('gym'), d.get('branch'))) or d.get('buyer', '')

    public = lambda d: {('id' if k == '_id' else k): v for k, v in d.items()}
    return {
        'categories': CATEGORIES,
        'items': sorted(({**public(i), **counts(i, units, purchases, sales, moves), 'cost': average_cost(i['_id'], purchases)} for i in items), key=lambda i: i['name'].lower()),
        'units': sorted(({**public(u), 'where': buyer(u), 'installed': (u.get('gym'), u.get('branch'), u['_id']) in installed} for u in units), key=lambda u: u['id']),
        'purchases': sorted(({**public(p), **_money_state(p), 'bills': bills.get(p['_id'], [])} for p in purchases), key=lambda p: (p['date'], p['created']), reverse=True),
        'sales': sorted(({**public(s), **_money_state(s), 'to': buyer(s),
                          'profit': s['total'] - s.get('credit', 0) - sum(l['cost'] for l in s['lines']) + s.get('returnedCost', 0)} for s in sales),
                        key=lambda s: s['number'], reverse=True),
        'moves': sorted((public(m) for m in moves), key=lambda m: (m['date'], m['created']), reverse=True),
        'suppliers': [public(s) for s in suppliers],
        'business': {k: v for k, v in (await db.settings.find_one({'_id': 'business'}) or {}).items() if k != '_id'},
    }


def now():
    return datetime.datetime.now(datetime.timezone.utc).timestamp()


# ---- products and suppliers ----
async def item_save(body):
    name, category = text(body.get('name')), str(body.get('category'))
    if not name:
        raise ValueError('Enter a name.')
    if category not in CATEGORIES:
        raise ValueError('Choose a type.')
    ident = str(body.get('id') or '')
    change = {'name': name, 'category': category, 'brand': text(body.get('brand'), 60), 'model': text(body.get('model'), 60),
              'low': money(body.get('low'), 'Low stock limit'), 'own': bool(body.get('own'))}
    serial = bool(body.get('serial'))
    async for other in db.inv_items.find({}, {'name': 1}):
        if other['name'].lower() == name.lower() and other['_id'] != ident:
            raise ValueError('An item with this name already exists.')
    if not ident:
        ident = new_id()
        await db.inv_items.insert_one({'_id': ident, **change, 'serial': serial, 'created': now()})
        return {'id': ident}
    old = await _one(db.inv_items, ident, 'item')
    if serial != old['serial'] and await _used(ident):
        raise ValueError('This item is already in use, so "has serial numbers" cannot be changed.')
    await db.inv_items.update_one({'_id': ident}, {'$set': {**change, 'serial': serial}})
    return {'id': ident}


async def _used(item):
    return any([await db.inv_units.find_one({'item': item}), await db.inv_purchases.find_one({'lines.item': item}),
                await db.inv_sales.find_one({'lines.item': item}), await db.inv_moves.find_one({'item': item})])


async def item_delete(body):
    ident = str(body.get('id'))
    if await _used(ident):
        raise ValueError('This item has stock history, so it cannot be deleted.')
    await db.inv_items.delete_one({'_id': ident})
    return {}


async def supplier_save(body):
    change = {'name': text(body.get('name')), 'phone': text(body.get('phone'), 30), 'address': text(body.get('address'), 200), 'note': text(body.get('note'), 300)}
    if not change['name']:
        raise ValueError('Enter the supplier name.')
    ident = str(body.get('id') or '') or new_id()
    await db.inv_suppliers.update_one({'_id': ident}, {'$set': change}, upsert=True)
    return {'id': ident}


async def supplier_delete(body):
    ident = str(body.get('id'))
    if await db.inv_purchases.find_one({'supplier': ident}):
        raise ValueError('This supplier has purchases, so it cannot be deleted.')
    await db.inv_suppliers.delete_one({'_id': ident})
    return {}


# ---- purchases and sales ----
async def _lines(body):
    """[(product, serial numbers, quantity, price, warranty months)] of the form."""
    found = []
    for line in (body.get('lines') or [])[:100]:
        item = await _one(db.inv_items, line.get('item'), 'item')
        serials = serial_list(line.get('serials')) if item['serial'] else []
        qty = len(serials) if item['serial'] else money(line.get('qty'), 'Quantity')
        if not qty:
            raise ValueError(f'{item["name"]}: enter the {"serial numbers" if item["serial"] else "quantity"}.')
        if qty > 1000:
            raise ValueError('At most 1000 pieces in one line.')
        found.append((item, serials, qty, money(line.get('price'), 'Price'), min(money(line.get('warranty'), 'Warranty'), 120)))
    if not found:
        raise ValueError('Add at least one item.')
    return found


def _first_payment(body, total, date):
    paid = money(body.get('paid'), 'Paid now')
    if paid > total:
        raise ValueError(f'Paid now is more than the total of Rs {total:,}.')
    return [{'id': new_id(), 'date': date, 'amount': paid, 'note': text(body.get('method'), 60)}] if paid else []


async def purchase_save(body):
    lines, date, ident = await _lines(body), day(body.get('date')), new_id()
    supplier = str(body.get('supplier') or '')
    if supplier:
        await _one(db.inv_suppliers, supplier, 'supplier')
    every = [s for _, serials, *_ in lines for s in serials]
    serial_list(every)
    if taken := await db.inv_units.find_one({'_id': {'$in': [s.upper() for s in every]}}):
        raise ValueError(f'Serial number {taken["serial"]} is already in the inventory.')
    total = sum(qty * price for _, _, qty, price, _ in lines)
    await db.inv_purchases.insert_one({'_id': ident, 'date': date, 'supplier': supplier, 'bill': text(body.get('bill'), 60), 'note': text(body.get('note'), 500),
        'lines': [{'item': i['_id'], 'name': i['name'], 'qty': qty, 'price': price, 'warranty': w, 'serials': serials} for i, serials, qty, price, w in lines],
        'total': total, 'payments': _first_payment(body, total, date), 'created': now()})
    units = [{'_id': s.upper(), 'serial': s, 'item': i['_id'], 'status': 'stock', 'purchase': ident, 'cost': price,
              'supplierUntil': months_after(date, w), 'history': [{'date': date, 'text': f'Bought for Rs {price:,}'}], 'created': now()}
             for i, serials, _, price, w in lines for s in serials]
    if units:
        await db.inv_units.insert_many(units)
    return {'id': ident}


async def purchase_delete(body):
    """For a bill entered by mistake: only while nothing from it has left the stock."""
    doc = await _one(db.inv_purchases, body.get('id'), 'purchase')
    keys = [s.upper() for l in doc['lines'] for s in l['serials']]
    untouched = await db.inv_units.count_documents({'_id': {'$in': keys}, 'purchase': doc['_id'], 'status': 'stock', 'history': {'$size': 1}})
    if untouched != len(keys):
        raise ValueError('Some pieces of this purchase were already sold or moved, so it cannot be deleted.')
    items, units, purchases, sales, moves = await _everything()
    for item in items:
        bought = sum(l['qty'] for l in doc['lines'] if l['item'] == item['_id'])
        if bought and not item['serial'] and counts(item, units, purchases, sales, moves)['stock'] < bought:
            raise ValueError(f'{item["name"]}: some of this stock is already used, so the purchase cannot be deleted.')
    await db.inv_units.delete_many({'_id': {'$in': keys}})
    async for f in db['files.files'].find({'metadata.kind': 'bill', 'metadata.purchase': doc['_id']}, {'_id': 1}):
        await files.delete(f['_id'])
    await db.inv_purchases.delete_one({'_id': doc['_id']})
    return {}


async def _buyer(body):
    """{gym, branch, buyer}: a branch of yours, or a typed name."""
    place = str(body.get('branch') or '')
    if place:
        g, _, b = place.partition('/')
        branch = await branches.get(g, b)
        if not branch:
            raise ValueError('Unknown branch.')
        gym = await gyms.get(g)
        return {'gym': g, 'branch': b, 'buyer': f'{gym["name"]} / {branch["name"]}'}
    name = text(body.get('buyer'))
    if not name:
        raise ValueError('Choose a gym, or write the buyer name.')
    return {'gym': '', 'branch': '', 'buyer': name}


async def sale_save(body):
    lines, date, ident = await _lines(body), day(body.get('date')), new_id()
    buyer = await _buyer(body)
    items, units, purchases, sales, moves = await _everything()
    stock = {i['_id']: counts(i, units, purchases, sales, moves)['stock'] for i in items}
    by_key = {u['_id']: u for u in units}
    saved, sold = [], []
    serial_list([s for _, serials, *_ in lines for s in serials])
    for item, serials, qty, price, warranty in lines:
        if item['serial']:
            chosen = []
            for s in serials:
                unit = by_key.get(s.upper())
                if not unit or unit['item'] != item['_id']:
                    raise ValueError(f'{s} is not a serial number of {item["name"]}.')
                if unit['status'] != 'stock':
                    raise ValueError(f'{s} is not in stock. It is {SAID[unit["status"]]}.')
                chosen.append(unit)
            cost = sum(u.get('cost', 0) for u in chosen)
            sold += [(u, price, warranty) for u in chosen]
            serials = [u['serial'] for u in chosen]
        else:
            stock[item['_id']] -= qty
            if stock[item['_id']] < 0:
                raise ValueError(f'{item["name"]}: only {stock[item["_id"]] + qty} in stock.')
            cost = qty * average_cost(item['_id'], purchases)
        saved.append({'item': item['_id'], 'name': item['name'], 'qty': qty, 'price': price, 'cost': cost,
                      'warranty': warranty, 'until': months_after(date, warranty), 'serials': serials})
    discount = money(body.get('discount'), 'Discount')
    total = sum(l['qty'] * l['price'] for l in saved) - discount
    if total < 0:
        raise ValueError('The discount is more than the total.')
    payments = _first_payment(body, total, date)
    number = (await db.settings.find_one_and_update({'_id': 'invoice'}, {'$inc': {'value': 1}}, upsert=True, return_document=True))['value']
    await db.inv_sales.insert_one({'_id': ident, 'number': number, 'date': date, **buyer, 'lines': saved, 'discount': discount, 'total': total,
                                   'payments': payments, 'credit': 0, 'returnedCost': 0, 'note': text(body.get('note'), 500), 'created': now()})
    for unit, price, warranty in sold:
        await db.inv_units.update_one({'_id': unit['_id']}, {'$set': {'status': 'sold', 'sale': ident, **buyer, 'until': months_after(date, warranty)},
            '$push': {'history': {'date': date, 'text': f'Sold to {buyer["buyer"]} for Rs {price:,} (INV-{number:04})'}}})
    return {'id': ident}


async def sale_delete(body):
    """For an invoice made by mistake: its pieces go back to stock."""
    doc = await _one(db.inv_sales, body.get('id'), 'invoice')
    keys = [s.upper() for l in doc['lines'] for s in l['serials']]
    still = await db.inv_units.count_documents({'_id': {'$in': keys}, 'sale': doc['_id'], 'status': 'sold'})
    if still != len(keys) or await db.inv_moves.find_one({'sale': doc['_id']}):
        raise ValueError('Something from this invoice was returned or repaired, so it cannot be deleted.')
    await db.inv_units.update_many({'_id': {'$in': keys}}, {'$set': {'status': 'stock', 'sale': '', 'gym': '', 'branch': '', 'buyer': '', 'until': ''},
                                   '$push': {'history': {'date': day(None), 'text': f'Invoice INV-{doc["number"]:04} deleted, back in stock'}}})
    await db.inv_sales.delete_one({'_id': doc['_id']})
    return {}


# ---- payments ----
def _bills(kind):
    if kind not in ('sale', 'purchase'):
        raise ValueError('Unknown payment.')
    return db.inv_sales if kind == 'sale' else db.inv_purchases


async def pay(body):
    """A part or full payment. A minus amount is money given back."""
    collection = _bills(body.get('kind'))
    doc = await _one(collection, body.get('id'), 'bill')
    amount = money(body.get('amount'), 'Amount', negative=True)
    state = _money_state(doc)
    if not amount:
        raise ValueError('Enter the amount.')
    if amount > 0 and amount > state['due']:
        raise ValueError(f'Only Rs {max(0, state["due"]):,} is left to pay.')
    if amount < 0 and -amount > state['paid']:
        raise ValueError(f'Only Rs {state["paid"]:,} was paid.')
    entry = {'id': new_id(), 'date': day(body.get('date')), 'amount': amount, 'note': text(body.get('note'), 60)}
    await collection.update_one({'_id': doc['_id']}, {'$push': {'payments': entry}})
    return {}


async def pay_delete(body):
    await _bills(body.get('kind')).update_one({'_id': str(body.get('id'))}, {'$pull': {'payments': {'id': str(body.get('payment'))}}})
    return {}


# ---- returns, repairs, damage, own use ----
async def move(body):
    kind, date, note, person = str(body.get('kind')), day(body.get('date')), text(body.get('note'), 300), text(body.get('person'), 60)
    credit = money(body.get('credit'), 'Amount to take off the invoice')
    if kind == 'use' and not person:
        raise ValueError('Write who is taking it.')
    if serial := text(body.get('serial'), 60):
        return await _move_unit(serial, kind, date, note, person, credit, text(body.get('newSerial'), 60))
    item = await _one(db.inv_items, body.get('item'), 'item')
    if item['serial']:
        raise ValueError('Choose the serial number.')
    if kind not in COUNTED:
        raise ValueError('Unknown action.')
    qty = money(body.get('qty'), 'Quantity')
    if not qty:
        raise ValueError('Enter the quantity.')
    items, units, purchases, sales, moves = await _everything()
    have = counts(item, units, purchases, sales, moves)
    for change, key, where in zip(COUNTED[kind], ('stock', 'repair', 'used'), ('in stock', 'in repair', 'in own use')):
        if change < 0 and have[key] < qty:
            raise ValueError(f'Only {have[key]} {where}.')
    sale = None
    if kind == 'return':
        sale = await _one(db.inv_sales, body.get('sale'), 'invoice')
        sold = sum(l['qty'] for l in sale['lines'] if l['item'] == item['_id'])
        back = sum(m['qty'] for m in moves if m['kind'] == 'return' and m.get('sale') == sale['_id'] and m['item'] == item['_id'])
        if qty > sold - back:
            raise ValueError(f'That invoice has only {sold - back} of these left to return.')
        cost = sum(l['cost'] for l in sale['lines'] if l['item'] == item['_id'])
        await _credit(sale, credit, round(cost * qty / sold))
    await db.inv_moves.insert_one({'_id': new_id(), 'date': date, 'item': item['_id'], 'name': item['name'], 'kind': kind, 'qty': qty,
                                   'sale': sale['_id'] if sale else '', 'from': sale['buyer'] if sale else '', 'person': person, 'note': note, 'credit': credit if sale else 0, 'created': now()})
    return {}


async def _credit(sale, credit, cost):
    """A return: the invoice gets smaller, and the returned goods stop counting as sold cost."""
    if credit > sale['total'] - sale.get('credit', 0):
        raise ValueError('The amount to take off is more than the invoice.')
    await db.inv_sales.update_one({'_id': sale['_id']}, {'$inc': {'credit': credit, 'returnedCost': cost}})


async def _move_unit(serial, kind, date, note, person, credit, new_serial):
    unit = await db.inv_units.find_one({'_id': serial.upper()})
    if not unit:
        raise ValueError(f'Serial number {serial} is not in the inventory.')
    if kind not in ALLOWED:
        raise ValueError('Unknown action.')
    if unit['status'] not in ALLOWED[kind]:
        raise ValueError(f'{unit["serial"]} is {SAID[unit["status"]]}, so this is not possible.')
    item = await _one(db.inv_items, unit['item'], 'item')
    sale = await db.inv_sales.find_one({'_id': unit.get('sale') or ''})
    was_from = unit.get('buyer', '')
    entry = {'return': f'Returned by {was_from}', 'repair': 'Sent to repair', 'repaired': 'Repaired', 'replaced': f'Replaced with {new_serial}',
             'damaged': 'Marked damaged', 'use': f'Given to {person}', 'back': 'Given back'}[kind]
    change = {'status': {'return': 'stock', 'repair': 'repair', 'damaged': 'damaged', 'use': 'used', 'back': 'stock', 'replaced': 'damaged'}.get(kind)}
    nobody = {'sale': '', 'gym': '', 'branch': '', 'buyer': '', 'until': ''}
    if kind == 'repaired':
        change['status'] = 'sold' if unit.get('buyer') else 'stock'
    if kind in ('return', 'damaged', 'replaced'):
        change.update(nobody)
    if kind == 'use':
        change['holder'] = person
    if kind == 'back':
        change['holder'] = ''
    if kind == 'replaced':
        if not new_serial:
            raise ValueError('Enter the serial number of the new piece.')
        if await db.inv_units.find_one({'_id': new_serial.upper()}):
            raise ValueError(f'Serial number {new_serial} is already in the inventory.')
    if kind == 'return' and sale:
        await _credit(sale, credit, unit.get('cost', 0))
    await db.inv_units.update_one({'_id': unit['_id']}, {'$set': change, '$push': {'history': {'date': date, 'text': entry + (f' — {note}' if note else '')}}})
    if kind == 'replaced':      # the new piece takes the old one's place
        keep = {k: unit.get(k, '') for k in ('item', 'purchase', 'cost', 'supplierUntil', 'sale', 'gym', 'branch', 'buyer', 'until')}
        await db.inv_units.insert_one({'_id': new_serial.upper(), 'serial': new_serial, **keep, 'status': 'sold' if unit.get('buyer') else 'stock',
                                       'history': [{'date': date, 'text': f'Came as replacement for {unit["serial"]}'}], 'created': now()})
    await db.inv_moves.insert_one({'_id': new_id(), 'date': date, 'item': item['_id'], 'name': item['name'], 'kind': kind, 'qty': 1, 'serial': unit['serial'],
                                   'sale': sale['_id'] if sale else '', 'from': was_from, 'person': person, 'note': note, 'credit': credit if kind == 'return' and sale else 0, 'created': now()})
    return {}


# ---- devices already in the records ----
async def from_records(body):
    """Serial numbers already in the record sheet become sold pieces, one product for each model."""
    items = {i['name'].lower(): i for i in await db.inv_items.find().to_list()}
    names = {g['_id']: g['name'] for g in await gyms.all_gyms()}
    added = 0
    for b in await branches.all_branches():
        for d in b['devices'].values():
            serial = text(d.get('serial'), 60)
            if not serial or serial == '-' or await db.inv_units.find_one({'_id': serial.upper()}):
                continue
            name = text(d.get('model')) or 'Device'
            item = items.get(name.lower())
            if item and not item['serial']:
                name = f'{name} (serial)'
                item = items.get(name.lower())
            if not item:
                item = items[name.lower()] = {'_id': new_id(), 'name': name, 'category': 'Other', 'brand': '', 'model': text(d.get('model'), 60),
                                              'low': 0, 'own': False, 'serial': True, 'created': now()}
                await db.inv_items.insert_one(item)
            date = day(d.get('installDate'))
            await db.inv_units.insert_one({'_id': serial.upper(), 'serial': serial, 'item': item['_id'], 'status': 'sold', 'cost': 0,
                'gym': b['gym'], 'branch': b['branch'], 'buyer': f'{names.get(b["gym"], b["gym"])} / {b["name"]}',
                'history': [{'date': date, 'text': 'Added from the device records'}], 'created': now()})
            added += 1
    return {'added': added}


# ---- your details on the invoice ----
async def business_save(body):
    change = {k: text(body.get(k), n) for k, n in (('name', 80), ('phone', 60), ('email', 120), ('address', 200), ('note', 300))}
    await db.settings.update_one({'_id': 'business'}, {'$set': change}, upsert=True)
    return {}


ACTIONS = {'item-save': item_save, 'item-delete': item_delete, 'supplier-save': supplier_save, 'supplier-delete': supplier_delete,
           'purchase-save': purchase_save, 'purchase-delete': purchase_delete, 'sale-save': sale_save, 'sale-delete': sale_delete,
           'pay': pay, 'pay-delete': pay_delete, 'move': move, 'from-records': from_records, 'business-save': business_save}


async def action(name, body):
    if name == 'all':
        return await everything()
    if name not in ACTIONS:
        raise ValueError('Unknown action.')
    async with LOCK:
        return await ACTIONS[name](body)


async def is_purchase(ident):
    return bool(await db.inv_purchases.find_one({'_id': str(ident)}, {'_id': 1}))
