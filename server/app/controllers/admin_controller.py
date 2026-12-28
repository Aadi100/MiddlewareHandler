"""Dashboard page, its JSON API and the short /gym/branch/device links."""
import asyncio, json
from urllib.parse import parse_qs, urlsplit

from .. import config
from ..models import branch as branches, gym as gyms
from ..models.validators import slug
from ..services import hub
from ..services.http import public_url, reply
from ..views import render


async def state():
    return render.state_tree(config.BASE, await gyms.all_gyms(), await branches.all_branches(), hub.online)


# ---- actions ----
async def add_gym(body):
    await gyms.create(body.get('name'))
    return {}


async def add_branch(body, g):
    return {'key': await branches.create(g, body.get('name'))}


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
    for bid in await branches.ids_for_gym(g):
        hub.disconnect(bid)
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
    return {}


async def dispatch(action, body):
    if action == 'gym':
        return await add_gym(body)
    g, b = str(body.get('gym', '')), str(body.get('branch', ''))
    if not await gyms.get(g):
        raise ValueError('Unknown gym.')
    if action == 'branch':
        return await add_branch(body, g)
    if action == 'rename':
        return await rename(body, g, b)
    if action == 'remove' and not b:
        return await remove_gym(g)
    branch = await branches.get(g, b)
    if not branch:
        raise ValueError('Unknown branch.')
    bid = (g, b)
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
async def api(req, method, path, reader, writer):
    async def answer(status, data):
        await reply(writer, status, render.as_json(data))

    if path == '/_pb/api/state' and method == 'GET':
        return await answer('200 OK', await state())
    origin = req.get('origin')
    # The custom header and origin check stop device pages or other sites from changing anything.
    if method != 'POST' or req.get('x-middlewarehandler') != '1' or (origin and urlsplit(origin).netloc.lower() != req.get('host').lower()):
        return await answer('403 Forbidden', {'error': 'Forbidden'})
    size = int(req.get('content-length', '0'))
    if not 0 <= size <= 5000:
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
