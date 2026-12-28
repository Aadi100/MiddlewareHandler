"""Local control panel on http://localhost:7070."""
import asyncio, json, os

from ..models import settings, status
from ..services import network, tunnel
from ..views import render

PANEL_PORT = int(os.environ.get('PB_PANEL_PORT', 7070))


def view():
    return render.status_view(settings.cfg, status)


async def api(path, body):
    if path == '/api/start':
        tunnel.start()
    elif path == '/api/stop':
        tunnel.stop()
        settings.set_enabled(False)
    elif path == '/api/test':
        d = status.find_device(body.get('name'))
        return {'reachable': bool(d) and await network.reachable(d['ip'], d['port'])}
    elif path == '/api/config':
        if settings.update(body.get('domain', ''), body.get('key')):
            status.info.update(title='', devices=[])
        if settings.cfg['enabled']:
            tunnel.start()
    else:
        raise LookupError
    return view()


async def handle(reader, writer):
    async def reply(code, data, kind='application/json'):
        writer.write((f'HTTP/1.1 {code}\r\nContent-Type: {kind}; charset=utf-8\r\nCache-Control: no-store\r\n'
                      f'Content-Length: {len(data)}\r\nConnection: close\r\n\r\n').encode() + data)
        await writer.drain()

    try:
        head = (await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 10)).decode('latin-1').split('\r\n')
        method, path, _ = head[0].split(' ', 2)
        headers = {k.strip().lower(): v.strip() for k, _, v in (l.partition(':') for l in head[1:] if l)}
        # Local only: reject other hostnames (DNS rebinding) and cross-site requests.
        if headers.get('host') not in (f'localhost:{PANEL_PORT}', f'127.0.0.1:{PANEL_PORT}'):
            return await reply('403 Forbidden', b'{"error":"Forbidden"}')
        if method == 'GET' and path == '/':
            return await reply('200 OK', render.panel_page(), 'text/html')
        if method == 'GET' and path == '/api/status':
            return await reply('200 OK', render.as_json(view()))
        if method != 'POST' or headers.get('x-middlewarehandler') != '1':
            return await reply('404 Not Found', b'{"error":"Not found"}')
        size = int(headers.get('content-length', 0))
        if not 0 <= size <= 10000:
            return await reply('413 Payload Too Large', b'{"error":"Too large"}')
        try:
            result = await api(path, json.loads(await reader.readexactly(size) or b'{}'))
            await reply('200 OK', render.as_json(result))
        except LookupError:
            await reply('404 Not Found', b'{"error":"Not found"}')
        except (ValueError, TypeError, OSError) as e:
            await reply('400 Bad Request', render.as_json({'error': str(e)}))
    except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()
