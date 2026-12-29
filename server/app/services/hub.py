"""Live connections from branch laptops. Kept in memory: they end when the process ends."""
import asyncio, json, secrets

from ..models import branch as branches, gym as gyms, record

controls = {}           # (gym, branch) -> writer of that branch's laptop
pending = {}            # id -> (branch id, future for its data connection)
scans = {}              # id -> (branch id, future for scan results)
spares = {}             # branch id -> data connections opened in advance, as (reader, writer, done)
SPARES, SPARE_AGE = 8, 50      # how many a laptop keeps ready, and for how long one is trusted


def online(bid):
    return bid in controls


def drop_spares(bid):
    for _, _, done in spares.pop(bid, []):
        done.done() or done.set_result(None)


async def keep_spare(bid, reader, writer):
    """Holds a ready connection until a request takes it, or until it is too old to trust."""
    pool = spares.setdefault(bid, [])
    if bid not in controls or len(pool) >= SPARES * 2:
        return
    done = asyncio.get_running_loop().create_future()
    item = (reader, writer, done)
    pool.append(item)
    await asyncio.wait([done], timeout=SPARE_AGE)
    if item in pool:            # nobody used it: the laptop opens a fresh one
        pool.remove(item)
    else:
        await done              # in use


def disconnect(bid):
    drop_spares(bid)
    if bid in controls:
        controls.pop(bid).close()


async def send(writer, message):
    writer.write((json.dumps(message) + '\n').encode())
    await writer.drain()


async def push_config(bid):
    if bid not in controls:
        return
    gym, branch = await gyms.get(bid[0]), await branches.get(*bid)
    if gym and branch and bid in controls:
        await send(controls[bid], {'type': 'config', 'spares': SPARES, 'title': f"{gym['name']} / {branch['name']}",
                                   'devices': [{'name': n, **record.only(d, record.AGENT)} for n, d in branch['devices'].items()]})


async def ask(table, bid, message, timeout):
    if bid not in controls:
        raise ConnectionError('offline')
    ident = secrets.token_hex(16)
    future = asyncio.get_running_loop().create_future()
    table[ident] = (bid, future)
    try:
        await send(controls[bid], {**message, 'id': ident})
        return await asyncio.wait_for(future, timeout)
    finally:
        table.pop(ident, None)


async def open_stream(bid, ip, port):
    pool = spares.get(bid, [])
    while pool and bid in controls:
        reader, writer, done = pool.pop()
        if not reader.at_eof() and not writer.is_closing():
            writer.write((json.dumps({'ip': ip, 'port': port}) + '\n').encode())
            return reader, writer, done
        done.done() or done.set_result(None)
    return await ask(pending, bid, {'type': 'open', 'ip': ip, 'port': port}, 10)


async def scan(bid):
    return await ask(scans, bid, {'type': 'scan'}, 20)
