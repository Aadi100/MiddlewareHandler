"""Endpoints for the desktop middleware app: ping, SQL backups, log files and email.
Every request carries 'Authorization: Bearer <app key of the branch>'."""
import asyncio, json, re
from urllib.parse import parse_qs

from .. import config
from ..models import apps, branch as branches, files
from ..services import mailer, vault
from ..services.http import reply
from ..views import render


async def answer(writer, status, data):
    await reply(writer, status, render.as_json(data), kind='application/json')


async def ping(bid, size, reader, writer):
    if not 0 < size <= 4000:
        return await answer(writer, '413 Payload Too Large', {'error': 'Too large'})
    body = json.loads(await asyncio.wait_for(reader.readexactly(size), 30))
    await apps.ping(*bid, body.get('pc'), body.get('version'), body.get('event'), body.get('utcOffset'))
    await answer(writer, '200 OK', {'ok': True})


async def email(bid, size, reader, writer):
    if not 0 < size <= mailer.MAX_BODY:
        return await answer(writer, '413 Payload Too Large', {'error': f'An email can be up to {mailer.MAX_BODY >> 20} MB.'})
    body = json.loads(await asyncio.wait_for(reader.readexactly(size), 60))
    try:
        ident = await mailer.send('/'.join(bid), body)
    except mailer.Refused as e:
        return await answer(writer, e.status, {'error': str(e)})
    await answer(writer, '200 OK', {'ok': True, 'id': ident})


async def upload(bid, kind, query, size, reader, writer):
    """The body is the file. It is encrypted before it is stored."""
    if not 0 < size <= config.MAX_UPLOAD:
        return await answer(writer, '413 Payload Too Large', {'error': f'Files can be up to {config.MAX_UPLOAD >> 20} MB.'})
    q = parse_qs(query)
    name = re.sub(r'[\x00-\x1f/\\]', '', q.get('name', [''])[0])[-150:] or f'{kind}.dat'
    pc, scope = apps.clean_pc(q.get('pc', [''])[0]), '/'.join(bid)
    try:
        await files.check_quota(scope, kind, pc, size)
    except ValueError as e:
        return await answer(writer, '429 Too Many Requests', {'error': str(e)})
    stream = files.new_upload(scope, name, {'kind': kind, 'pc': pc, 'encrypted': True, 'size': size})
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
    await answer(writer, '200 OK', {'ok': True})


async def handle(req, method, parts, reader, writer):
    bid = await branches.find_by_app_key(req.get('authorization').removeprefix('Bearer ').strip())
    if not bid:
        return await answer(writer, '401 Unauthorized', {'error': 'Wrong app key.'})
    if method != 'POST':
        return await answer(writer, '405 Method Not Allowed', {'error': 'Use POST.'})
    try:
        size = int(req.get('content-length', '0'))
        if req.get('expect'):       # .NET waits for this before it sends the body
            writer.write(b'HTTP/1.1 100 Continue\r\n\r\n')
        if parts.path == '/api/v1/ping':
            return await ping(bid, size, reader, writer)
        if parts.path == '/api/v1/email':
            return await email(bid, size, reader, writer)
        kind = {'/api/v1/backups': 'backup', '/api/v1/logs': 'log'}.get(parts.path)
        if not kind:
            return await answer(writer, '404 Not Found', {'error': 'Unknown endpoint.'})
        await upload(bid, kind, parts.query, size, reader, writer)
    except (ValueError, TypeError, AttributeError) as e:
        await answer(writer, '400 Bad Request', {'error': str(e)})
