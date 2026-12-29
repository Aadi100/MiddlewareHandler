"""Forwards a browser request to a device through its branch laptop."""
import asyncio, re

from .. import config
from ..models import branch as branches
from ..services import hub
from ..services.http import cookies, copy_chunked, copy_exact, pipe, read_head, reply
from ..views import render


STATIC = ('.js', '.css', '.png', '.jpg', '.jpeg', '.gif', '.svg', '.ico', '.woff', '.woff2', '.ttf')


def let_browser_keep(req, res, code):
    """Device pages rarely say their pictures and scripts may be cached, so every visit fetched them again."""
    method, path = req.first.split(' ')[:2]
    if method == 'GET' and code == 200 and path.split('?')[0].lower().endswith(STATIC) \
            and not any(res.get(h) for h in ('cache-control', 'expires', 'set-cookie', 'pragma')):
        res.set('cache-control', 'private, max-age=3600')


async def resolve(label):
    """'gym-branch-device' -> ((gym, branch), (ip, port)), or None."""
    parts = label.split('-', 2)
    if len(parts) != 3:
        return None
    g, b, dev = parts
    address = branches.address(await branches.get(g, b), dev)
    return ((g, b), address) if address else None


async def forward(req, found, upgrade, reader, writer):
    bid, (ip, port) = found
    length, chunked = req.get('content-length'), 'chunked' in req.get('transfer-encoding').lower()
    # Ambiguous framing is refused, so one request can never smuggle a second one past the login check.
    if req.count('content-length') > 1 or req.count('transfer-encoding') > 1 or (length and req.count('transfer-encoding')) \
            or (length and not length.isdigit()) or (req.get('transfer-encoding') and not chunked):
        return await reply(writer, '400 Bad Request')
    try:
        up_reader, up_writer, done = await hub.open_stream(bid, ip, port)
    except (OSError, asyncio.TimeoutError):
        return await reply(writer, '502 Bad Gateway', render.offline())
    try:
        host = ip if port == 80 else f'{ip}:{port}'
        rest = [c for c in cookies(req) if not c.startswith(config.COOKIE + '=')]
        req.set('cookie', '; '.join(rest) or None)
        if req.get('origin'):
            req.set('origin', f'http://{host}')
        expect = req.get('expect')
        for h in ('referer', 'expect'):
            req.set(h)
        req.set('host', host)
        if not upgrade:
            req.set('connection', 'close')
        up_writer.write(req.bytes())
        await up_writer.drain()
        if expect:
            writer.write(b'HTTP/1.1 100 Continue\r\n\r\n')
        if chunked:
            await copy_chunked(reader, up_writer)
        elif length:
            await copy_exact(reader, up_writer, int(length))

        try:
            res = await asyncio.wait_for(read_head(up_reader), 30)
            code = int(res.first.split()[1])
        except (OSError, ValueError, IndexError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            return await reply(writer, '502 Bad Gateway', render.offline())     # laptop could not reach the device
        if upgrade and code == 101:
            writer.write(res.bytes())
            await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))
            return
        # Keep redirects on the public address instead of the LAN IP.
        if res.get('location'):
            private = r'^https?://(192\.168|10\.|172\.(1[6-9]|2\d|3[01])\.|127\.)[^/]*'
            res.set('location', re.sub(private, '', res.get('location')) or '/')
        res.set('connection', 'close')
        let_browser_keep(req, res, code)
        writer.write(res.bytes())
        if req.first.startswith('HEAD ') or code in (204, 304):
            await writer.drain()
        elif 'chunked' in res.get('transfer-encoding').lower():
            await copy_chunked(up_reader, writer)
        elif res.get('content-length'):
            await copy_exact(up_reader, writer, int(res.get('content-length')))
        else:
            await pipe(up_reader, writer)
    finally:
        up_writer.close()
        done.done() or done.set_result(None)
