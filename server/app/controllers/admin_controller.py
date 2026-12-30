"""Dashboard page, its JSON API and the short /gym/branch/device links."""
import asyncio, json, re, zlib
from urllib.parse import parse_qs, quote, urlsplit

from .. import config
from ..models import apps, branch as branches, files, gym as gyms, inventory, template as templates
from ..models.validators import slug
from ..services import hub, importer, mailer, records, sheets, updates, vault
from ..services.http import public_url, reply
from ..views import render


async def state():
    return render.state_tree(config.BASE, await gyms.all_gyms(), await branches.all_branches(), hub.online)


# ---- actions ----
async def add_gym(body):
    await gyms.create(body.get('name'), body)
    return {}


async def add_branch(body, g):
    return {'key': await branches.create(g, body.get('name'), body)}


async def rename(body, g, b):
    # Only the shown name changes. The id stays, so existing links keep working.
    if not b:
        await gyms.rename(g, body.get('name'))
        return {}
    if not await branches.get(g, b):
        raise ValueError('Enter a name.')
    await branches.rename(g, b, body.get('name'))
    await hub.push_config((g, b))
    return {}


async def remove_gym(g):
    ids = await branches.ids_for_gym(g)
    for bid in ids:
        hub.disconnect(bid)
    await files.delete_scopes([f'{g}/{b}' for _, b in ids])
    await apps.delete(g)
    await gyms.delete(g)
    return {}


async def scan(branch, bid):
    try:
        found = await hub.scan(bid)
    except (OSError, asyncio.TimeoutError):
        raise ValueError('The branch laptop is offline or did not answer.')
    used = {d['ip'] for d in branch['devices'].values()}
    return {'found': [ip for ip in found if ip not in used]}


async def rotate_key(bid):
    key = await branches.new_key(*bid)
    hub.disconnect(bid)
    return {'key': key}


async def save_device(body, branch, bid):
    await branches.save_device(branch, body)
    await hub.push_config(bid)
    return {}


async def remove(body, bid):
    dev = str(body.get('device', ''))
    if dev:
        await branches.delete_device(*bid, dev)
        await hub.push_config(bid)
    else:
        hub.disconnect(bid)
        await branches.delete(*bid)
        await files.delete_scopes(['/'.join(bid)])
        await apps.delete(*bid)
    return {}


async def file_scope(value):
    """'' for shared files, or an existing 'gym/branch'."""
    scope = str(value or '')
    if scope:
        g, _, b = scope.partition('/')
        if not await branches.get(g, b):
            raise ValueError('Unknown branch.')
    return scope


async def import_rows(body):
    result = await importer.run(body.get('rows'))
    for bid in result.pop('branches'):
        await hub.push_config(tuple(bid.split('/')))
    return result


async def log_text(ident):
    found = await files.open_download(ident) if await files.is_log(ident) else None
    if not found:
        raise ValueError('This log no longer exists.')
    name, _, stream, _ = found
    try:
        text, cut = await files.log_text(vault.unseal(stream))
    except zlib.error:
        raise ValueError('This file is damaged and cannot be shown.')
    return {'name': name, 'text': text, 'cut': cut}


async def dispatch(action, body):
    if action.startswith('inv-'):
        return await inventory.action(action[4:], body)
    if action == 'files':
        return {'files': await files.listing()}
    if action == 'versions':
        return {'versions': await files.versions()}
    if action == 'file-delete':
        await files.delete(body.get('id'))
        return {}
    if action == 'apps':
        return {'apps': await apps.listing()}
    if action == 'app-files':
        kind = str(body.get('kind', ''))
        if kind not in files.KINDS:
            raise ValueError('Unknown file type.')
        scope = body.get('scope')
        return {'files': await files.app_files(None if scope is None else await file_scope(scope), kind)}
    if action == 'log-text':
        return await log_text(str(body.get('id', '')))
    if action == 'templates':
        return {'templates': await templates.full()}
    if action == 'template-save':
        return {'id': await templates.save(body)}
    if action == 'template-delete':
        await templates.delete(body.get('id'))
        return {}
    if action == 'template-test':
        ident = str(body.get('id', ''))
        wanted = next((t['fields'] for t in await templates.listing() if t['id'] == ident), [])
        await mailer.send('dashboard', {'to': body.get('to'), 'template': ident, 'data': {f: f'[{f}]' for f in wanted}}, str(body.get('gym') or ''))
        return {}
    if action == 'email-info':
        return {**await mailer.settings(), 'gyms': await mailer.senders(), 'sent': await mailer.history()}
    if action == 'email-sender':
        await mailer.set_sender(body.get('gym'), body.get('from'), body.get('branch'))
        return {}
    if action == 'email-save':
        await mailer.save(body.get('key'), body.get('from'), body.get('dailyLimit'))
        return {}
    if action == 'email-forget':
        await mailer.forget()
        return {}
    if action == 'email-test':
        await mailer.send('dashboard', {'to': body.get('to'), 'subject': 'MiddlewareHandler test email', 'text': 'Email is set up and working.'}, str(body.get('gym') or ''))
        return {}
    if action == 'update-info':
        return await updates.settings()
    if action == 'update-save':
        await updates.save(body.get('changelogUrl'), body.get('downloadUrl'))
        return {}
    if action == 'update-check':
        updates.start(body.get('version'))
        return {}
    if action == 'records':
        return {'rows': await records.listing(bool(body.get('secrets')))}
    if action == 'record-save':
        return await records.save(body)
    if action == 'import':
        return await import_rows(body)
    if action == 'gym':
        return await add_gym(body)
    g, b = str(body.get('gym', '')), str(body.get('branch', ''))
    if not await gyms.get(g):
        raise ValueError('Unknown gym.')
    if action == 'branch':
        return await add_branch(body, g)
    if action == 'rename':
        return await rename(body, g, b)
    if action == 'details' and not b:
        await gyms.set_details(g, body)
        return {}
    if action == 'remove' and not b:
        return await remove_gym(g)
    branch = await branches.get(g, b)
    if not branch:
        raise ValueError('Unknown branch.')
    bid = (g, b)
    if action == 'details':
        await branches.set_details(g, b, body)
        return {}
    if action == 'app-key-off':
        await branches.remove_app_key(*bid)
        return {}
    if action == 'app-key':
        return {'key': await branches.new_app_key(*bid)}
    if action == 'record':
        return branches.full_record(branch, str(body.get('device', '')))
    if action == 'scan':
        return await scan(branch, bid)
    if action == 'key':
        return await rotate_key(bid)
    if action == 'device':
        return await save_device(body, branch, bid)
    if action == 'remove':
        return await remove(body, bid)
    raise ValueError('Unknown action.')


# ---- requests ----
def trusted(req, method):
    """The custom header and origin check stop device pages or other sites from changing anything."""
    origin = req.get('origin')
    return method == 'POST' and req.get('x-middlewarehandler') == '1' \
        and (not origin or urlsplit(origin).netloc.lower() == req.get('host').lower())


async def answer_json(writer, status, data):
    await reply(writer, status, render.as_json(data), kind='application/json')


async def upload(req, parts, reader, writer):
    size = int(req.get('content-length', '-1'))
    if not 0 < size <= config.MAX_UPLOAD:
        return await answer_json(writer, '413 Payload Too Large', {'error': f'Files can be up to {config.MAX_UPLOAD >> 20} MB.'})
    q = parse_qs(parts.query)
    one = lambda key: q.get(key, [''])[0]
    try:
        details = await files.check_version(one('version'), one('date'), one('notes')) if one('kind') == 'version' else None
        if one('kind') == 'bill':       # a photo or PDF of a supplier's bill
            if not await inventory.is_purchase(one('purchase')):
                raise ValueError('This purchase no longer exists.')
            details = {'kind': 'bill', 'purchase': one('purchase')}
    except ValueError as e:
        return await answer_json(writer, '400 Bad Request', {'error': str(e)})
    name = re.sub(r'[\x00-\x1f/\\]', '', q.get('name', [''])[0])[-150:] or 'file'
    stream = files.new_upload('', name, details)
    try:
        while size:
            data = await asyncio.wait_for(reader.read(min(size, 262144)), 60)
            if not data:
                raise ConnectionError('upload stopped')
            await stream.write(data)
            size -= len(data)
        await stream.close()
    except BaseException:
        await stream.abort()        # no half files
        raise
    await answer_json(writer, '200 OK', {})


async def download(ident, writer):
    try:
        found = await files.open_download(ident)
    except ValueError:
        found = None
    if not found:
        return await reply(writer, '404 Not Found', render.not_found())
    name, size, stream, encrypted = found
    writer.write((f'HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nContent-Length: {size}\r\n'
                  f"Content-Disposition: attachment; filename*=UTF-8''{quote(name)}\r\n"
                  'X-Content-Type-Options: nosniff\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n').encode('latin-1'))
    if encrypted:
        async for data in vault.unseal(stream):
            writer.write(data)
            await writer.drain()
    else:
        while data := await stream.read(262144):
            writer.write(data)
            await writer.drain()


async def read_sheet(req, parts, reader, writer):
    """Shows what a file contains. Nothing is saved until the import action."""
    size = int(req.get('content-length', '-1'))
    if not 0 < size <= 15 * 1024 * 1024:
        return await answer_json(writer, '413 Payload Too Large', {'error': 'Import files can be up to 15 MB.'})
    data = await asyncio.wait_for(reader.readexactly(size), 120)
    name = parse_qs(parts.query).get('name', [''])[0]
    try:        # in a thread, so reading a big file does not stall the tunnels
        result = await asyncio.to_thread(sheets.read, name, data)
    except ValueError as e:
        return await answer_json(writer, '400 Bad Request', {'error': str(e)})
    await answer_json(writer, '200 OK', result)


async def file_request(req, method, parts, reader, writer):
    if parts.path == '/_pb/import/read':
        if not trusted(req, method):
            return await answer_json(writer, '403 Forbidden', {'error': 'Forbidden'})
        return await read_sheet(req, parts, reader, writer)
    if parts.path == '/_pb/files':
        if not trusted(req, method):
            return await answer_json(writer, '403 Forbidden', {'error': 'Forbidden'})
        return await upload(req, parts, reader, writer)
    await download(parts.path.rsplit('/', 1)[1], writer)


async def api(req, method, path, reader, writer):
    async def answer(status, data):
        await answer_json(writer, status, data)

    if path == '/_pb/api/state' and method == 'GET':
        return await answer('200 OK', await state())
    if not trusted(req, method):
        return await answer('403 Forbidden', {'error': 'Forbidden'})
    size = int(req.get('content-length', '0'))
    if not 0 <= size <= 3_000_000:
        return await answer('413 Payload Too Large', {'error': 'Too large'})
    try:
        body = json.loads(await reader.readexactly(size) or b'{}')
        return await answer('200 OK', await dispatch(path.rsplit('/', 1)[1], body))
    except (ValueError, TypeError, AttributeError) as e:
        return await answer('400 Bad Request', {'error': str(e)})


async def page(parts, writer):
    """Links: /gym/branch/device or /?gym=..&branch=..&device=.. Anything else is the dashboard."""
    wanted = parts.path.strip('/').split('/') if parts.path.strip('/') else []
    if not wanted:
        q = parse_qs(parts.query)
        wanted = [q[k][0] for k in ('gym', 'branch', 'device') if k in q]
    if len(wanted) != 3:
        return await reply(writer, '200 OK', render.dashboard())
    g, b, dev = slug(wanted[0]), slug(wanted[1]), wanted[2].lower()
    branch = await branches.get(g, b)
    if branch:
        await branches.remember_number(branch, dev)
    if not branches.address(branch, dev):
        return await reply(writer, '404 Not Found', render.not_found())
    await reply(writer, '302 Found', headers=[('Location', public_url(f'{g}-{b}-{dev}'))])
