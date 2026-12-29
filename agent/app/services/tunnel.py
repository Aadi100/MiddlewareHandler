"""The connection to the server and the links it asks for."""
import asyncio, json, os, ssl
from urllib.parse import urlsplit

from ..models import settings, status
from . import network

runner = None           # task holding the server connection
control = None          # writer of that connection
links = set()
slots = []              # tasks that keep connections ready for the next requests
_tls = None


async def connect_server(path):
    url = os.environ.get('PB_SERVER') or f"https://{settings.cfg['domain']}"     # PB_SERVER: local testing only
    u = urlsplit(url)
    global _tls
    if u.scheme == 'https' and not _tls:        # made once: loading Windows' certificates each time is slow
        _tls = ssl.create_default_context()
    tls = _tls if u.scheme == 'https' else None
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(u.hostname, u.port or (443 if tls else 80), ssl=tls), 10)
    writer.write((f"GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\nAuthorization: Bearer {settings.cfg['key']}\r\n"
                  'Upgrade: websocket\r\nConnection: Upgrade\r\n\r\n').encode())
    head = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 10)
    line = head.split(b'\r\n')[0].decode()
    if line.split()[1] != '101':
        writer.close()
        raise ConnectionError('wrong branch key' if ' 401' in line else line)
    return reader, writer


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()


async def open_link(ident, ip, port):
    if not network.allowed(ip):
        return
    try:
        sr, sw = await connect_server(f'/_tunnel/data?id={ident}')
        await join(sr, sw, ip, port)
    except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError) as e:
        print(f'{ip}:{port}: {e}', flush=True)


async def join(sr, sw, ip, port):
    """Passes bytes between a server connection and a device until either side ends."""
    writers = [sw]
    try:
        if not network.allowed(ip):
            return
        dr, dw = await asyncio.wait_for(asyncio.open_connection(ip, port), 6)
        writers.append(dw)
        await asyncio.gather(pipe(sr, dw), pipe(dr, sw))
    except (OSError, asyncio.TimeoutError) as e:
        print(f'{ip}:{port}: {e}', flush=True)
    finally:
        for w in writers:
            w.close()


async def slot():
    """Keeps one connection to the server waiting. When a request takes it, the next one is opened."""
    while True:
        sw = None
        try:
            sr, sw = await connect_server('/_tunnel/data?spare=1')
            opened = asyncio.get_running_loop().time()
            line = await asyncio.wait_for(sr.readline(), 70)
            if line:
                target = json.loads(line)
                background(join(sr, sw, target['ip'], target['port']))
                sw = None                       # now belongs to that request
            elif asyncio.get_running_loop().time() - opened < 5:
                await asyncio.sleep(5)          # refused at once: do not hammer the server
        except (OSError, ValueError, KeyError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            await asyncio.sleep(3)
        finally:
            if sw:
                sw.close()


def stop_slots():
    while slots:
        slots.pop().cancel()


async def send(message):
    if control:
        control.write((json.dumps(message) + '\n').encode())
        await control.drain()


async def hello():
    await send({'type': 'hello', 'subnet': network.lan_prefix()})


def background(coro):
    task = asyncio.create_task(coro)
    links.add(task)
    task.add_done_callback(links.discard)


async def send_scan(ident):
    await send({'type': 'scan', 'id': ident, 'found': await network.scan()})


async def heartbeat():
    n = 0
    while True:
        await asyncio.sleep(15)
        n += 1
        await (hello() if n % 4 == 0 else send({'type': 'ping'}))    # hello also follows a Wi-Fi change


async def run():
    global control
    while True:
        status.set_state('connecting')
        beat = None
        try:
            reader, control = await connect_server('/_tunnel/control')
            status.set_state('online', '')
            await hello()
            beat = asyncio.create_task(heartbeat())
            while line := await asyncio.wait_for(reader.readline(), 45):
                msg = json.loads(line)
                if msg['type'] == 'open':
                    background(open_link(msg['id'], msg['ip'], msg['port']))
                elif msg['type'] == 'config':
                    status.info.update(title=msg['title'], devices=msg['devices'])
                    if not slots:       # only servers that understand spare connections ask for them
                        slots.extend(asyncio.create_task(slot()) for _ in range(min(int(msg.get('spares', 0)), 16)))
                    await hello()
                elif msg['type'] == 'scan':
                    background(send_scan(msg['id']))
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError) as e:
            status.set_state('connecting', f'Server: {e or type(e).__name__}')
        finally:
            stop_slots()
            if beat:
                beat.cancel()
            if control:
                control.close()
                control = None
        status.set_state('connecting')
        await asyncio.sleep(3)


def stop():
    global runner
    if runner:
        runner.cancel()
        runner = None
    for task in list(links):
        task.cancel()
    status.set_state('stopped', '')


def start():
    global runner
    if not settings.cfg['domain'] or not settings.cfg['key']:
        raise ValueError('Save the domain and branch key first.')
    stop()
    settings.set_enabled(True)
    runner = asyncio.create_task(run())
