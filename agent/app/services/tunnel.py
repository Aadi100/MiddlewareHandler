"""The connection to the server and the links it asks for."""
import asyncio, json, os, ssl
from urllib.parse import urlsplit

from ..models import settings, status
from . import network

runner = None           # task holding the server connection
control = None          # writer of that connection
links = set()


async def connect_server(path):
    url = os.environ.get('PB_SERVER') or f"https://{settings.cfg['domain']}"     # PB_SERVER: local testing only
    u = urlsplit(url)
    tls = ssl.create_default_context() if u.scheme == 'https' else None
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
    writers = []
    try:
        sr, sw = await connect_server(f'/_tunnel/data?id={ident}')
        writers.append(sw)
        dr, dw = await asyncio.wait_for(asyncio.open_connection(ip, port), 6)
        writers.append(dw)
        await asyncio.gather(pipe(sr, dw), pipe(dr, sw))
    except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError) as e:
        print(f'{ip}:{port}: {e}', flush=True)
    finally:
        for w in writers:
            w.close()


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
                    await hello()
                elif msg['type'] == 'scan':
                    background(send_scan(msg['id']))
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError) as e:
            status.set_state('connecting', f'Server: {e or type(e).__name__}')
        finally:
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
