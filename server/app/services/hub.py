"""Live connections from branch laptops. Kept in memory: they end when the process ends."""
import asyncio, json, secrets

from ..models import branch as branches, gym as gyms, record

controls = {}           # (gym, branch) -> writer of that branch's laptop
pending = {}            # id -> (branch id, future for its data connection)
scans = {}              # id -> (branch id, future for scan results)


def online(bid):
    return bid in controls


def disconnect(bid):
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
        await send(controls[bid], {'type': 'config', 'title': f"{gym['name']} / {branch['name']}",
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
    return await ask(pending, bid, {'type': 'open', 'ip': ip, 'port': port}, 10)


async def scan(bid):
    return await ask(scans, bid, {'type': 'scan'}, 20)
