"""Endpoints for the desktop middleware app: ping, SQL backups, log files and email.
The app key of the branch gets a token at /api/v1/token; every other request carries that token.

Every answer has the same JSON shape:
    {"success": true,  "data": {...}, "time": epoch}
    {"success": false, "error": {"code": "...", "message": "..."}, "time": epoch}"""
import asyncio, json, re, time, traceback
from urllib.parse import parse_qs

from pymongo.errors import PyMongoError

from .. import config
from ..models import apps, branch as branches, files, template as templates
from ..services import mailer, tokens, vault
from ..services.http import reply
from ..views import render


CODES = {400: 'bad_request', 401: 'unauthorized', 404: 'not_found', 405: 'method_not_allowed', 413: 'too_large',
         429: 'limit_reached', 500: 'server_error', 502: 'email_failed', 503: 'unavailable'}
HEADERS = {401: [('WWW-Authenticate', 'Bearer realm="MiddlewareHandler"')], 405: [('Allow', 'POST')],
           429: [('Retry-After', '3600')], 503: [('Retry-After', '60')]}      # seconds


async def respond(writer, status, body):
    code = int(status.split()[0])
    await reply(writer, status, render.as_json({**body, 'time': int(time.time())}), HEADERS.get(code, ()), 'application/json')


async def ok(writer, data):
    await respond(writer, '200 OK', {'success': True, 'data': data})


async def fail(writer, status, message):
    await respond(writer, status, {'success': False, 'error': {'code': CODES[int(status.split()[0])], 'message': message}})


async def read_json(reader, size, seconds):
    try:
        body = json.loads(await asyncio.wait_for(reader.readexactly(size), seconds))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError('The body is not valid JSON.')
    if not isinstance(body, dict):
        raise ValueError('Send a JSON object.')
    return body


async def ping(bid, size, reader, writer):
    if not 0 < size <= 4000:
        return await fail(writer, '413 Payload Too Large', 'A ping can be 1 to 4000 bytes.')
    body = await read_json(reader, size, 30)
    await apps.ping(*bid, body.get('pc'), body.get('version'), body.get('event'), body.get('utcOffset'))
    await ok(writer, {'pc': apps.clean_pc(body.get('pc')), 'event': body.get('event')})


async def email(bid, size, reader, writer):
    if not 0 < size <= mailer.MAX_BODY:
        return await fail(writer, '413 Payload Too Large', f'An email can be up to {mailer.MAX_BODY >> 20} MB.')
    body = await read_json(reader, size, 60)
    try:
        ident = await mailer.send('/'.join(bid), body)
    except mailer.Refused as e:
        return await fail(writer, e.status, str(e))
    await ok(writer, {'id': ident})


async def upload(bid, kind, query, size, reader, writer):
    """The body is the file. It is encrypted before it is stored."""
    if not 0 < size <= config.MAX_UPLOAD:
        return await fail(writer, '413 Payload Too Large', f'A file can be 1 byte to {config.MAX_UPLOAD >> 20} MB.')
    q = parse_qs(query)
    name = re.sub(r'[\x00-\x1f/\\]', '', q.get('name', [''])[0])[-150:] or f'{kind}.dat'
    pc, scope = apps.clean_pc(q.get('pc', [''])[0]), '/'.join(bid)
    try:
        await files.check_quota(scope, kind, pc, size)
    except ValueError as e:
        return await fail(writer, '429 Too Many Requests', str(e))
    details = {'kind': kind, 'pc': pc, 'encrypted': True, 'size': size}
    if kind == 'log' and (given := q.get('date', [''])[0]):
        if not (given.isdigit() and len(given) <= 12):
            raise ValueError('"date" is the time of the log in epoch seconds.')
        details['date'] = min(int(given), int(time.time()))     # a wrong PC clock cannot put a log in the future
    stream = files.new_upload(scope, name, details)
    sealer, left = vault.Sealer(), size
    try:
        while left:
            data = await asyncio.wait_for(reader.readexactly(min(left, vault.CHUNK)), 120)
            left -= len(data)
            await stream.write(sealer.seal(data, last=not left))
        await stream.close()
    except BaseException:
        await stream.abort()        # no half files
        raise
    await files.prune(scope, kind, pc)
    await ok(writer, {'name': name, 'pc': pc, 'size': size})


async def handle(req, method, parts, reader, writer):
    """Every request gets a JSON answer, also when something fails on the server."""
    try:
        await dispatch(req, method, parts, reader, writer)
    except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError):
        raise       # the app went away: nobody to answer
    except PyMongoError as e:
        print(f'database: {e}', flush=True)
        await fail(writer, '503 Service Unavailable', 'The database is not available. Try again later.')
    except Exception:
        traceback.print_exc()
        await fail(writer, '500 Internal Server Error', 'Something went wrong on the server.')


async def dispatch(req, method, parts, reader, writer):
    given = req.get('authorization').removeprefix('Bearer ').strip()
    signing_in = parts.path == '/api/v1/token'
    bid = await (branches.find_by_app_key(given) if signing_in else tokens.verify(given))
    if not bid:
        return await fail(writer, '401 Unauthorized', 'Wrong app key.' if signing_in else 'Missing, wrong or expired token.')
    if method != 'POST':
        return await fail(writer, '405 Method Not Allowed', 'Use POST.')
    if signing_in:
        return await ok(writer, await tokens.issue(bid))
    try:
        size = int(req.get('content-length', '0'))
        if req.get('expect'):       # .NET waits for this before it sends the body
            writer.write(b'HTTP/1.1 100 Continue\r\n\r\n')
        if parts.path == '/api/v1/ping':
            return await ping(bid, size, reader, writer)
        if parts.path == '/api/v1/templates':
            return await ok(writer, {'templates': await templates.listing()})
        if parts.path == '/api/v1/email':
            return await email(bid, size, reader, writer)
        kind = {'/api/v1/backups': 'backup', '/api/v1/logs': 'log'}.get(parts.path)
        if not kind:
            return await fail(writer, '404 Not Found', 'Unknown endpoint.')
        await upload(bid, kind, parts.query, size, reader, writer)
    except ValueError as e:
        await fail(writer, '400 Bad Request', str(e))
    except (TypeError, AttributeError):
        await fail(writer, '400 Bad Request', 'A field in the request has the wrong type.')
