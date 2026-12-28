"""The record sheet. One row is one device; its Gym and Branch columns link or create them."""
import re

from ..models import branch as branches, gym as gyms, record
from ..models.validators import slug
from . import hub

FIELDS = ('ip', 'port', 'location', 'department', 'method', 'type') + record.PLAIN + record.SECRET


def method_from(location):
    text = re.sub(r'[^a-z]', '', location.lower())
    return 'checkin' if 'checkin' in text else 'checkout' if 'checkout' in text else None


def free_name(location, devices, taken=()):
    base = re.sub(r'[^a-z0-9]+', '-', location.lower()).strip('-')[:17].strip('-') or 'device'
    name, n = base, 2
    while name in devices or name in taken:
        name, n = f'{base}-{n}', n + 1
    return name


async def find_or_create(gym_name, branch_name):
    """-> (gym id, branch id, key of a newly made branch or None). Matches the shown name first, then the id."""
    gym_name, branch_name = gym_name.strip(), branch_name.strip() or 'Main'
    if not slug(gym_name) or not slug(branch_name):
        raise ValueError('Gym or branch name is missing.')
    everything = await gyms.all_gyms()
    g = next((x['_id'] for x in everything if x['name'].lower() == gym_name.lower()), slug(gym_name))
    if not await gyms.get(g):
        await gyms.create(gym_name)
    g_branches = [b for b in await branches.all_branches() if b['gym'] == g]
    b = next((x['branch'] for x in g_branches if x['name'].lower() == branch_name.lower()), slug(branch_name))
    key = None if await branches.get(g, b) else await branches.create(g, branch_name)
    return g, b, key


async def listing(show_secrets):
    """Every row, oldest first. Passwords are only sent when asked for."""
    names = {g['_id']: g['name'] for g in await gyms.all_gyms()}
    rows = []
    for branch in await branches.all_branches():
        for name, device in branch['devices'].items():
            full = branches.full_record(branch, name) if show_secrets else \
                {**device, **{k: '••••••' if device.get(k) else '' for k in record.SECRET}}
            rows.append({**{k: full.get(k, '') for k in FIELDS}, 'gym': branch['gym'], 'branch': branch['branch'],
                         'device': name, 'gymName': names.get(branch['gym'], branch['gym']), 'branchName': branch['name'],
                         'created': device.get('created', 0)})
    return sorted(rows, key=lambda r: r['created'])


async def save(body):
    """Adds a row, or changes the one in body['original'] (which may move it to another branch)."""
    data = {k: str(body[k]).strip() for k in FIELDS if k in body}
    branches.check_address(data)        # before anything is created
    source = body.get('original') or None
    old_branch = old = None
    if source:
        old_branch = await branches.get(str(source.get('gym')), str(source.get('branch')))
        old = str(source.get('device'))
        if not old_branch or old not in old_branch['devices']:
            raise ValueError('This record no longer exists.')
        data = {**branches.full_record(old_branch, old), **data}
    g, b, key = await find_or_create(str(body.get('gym', '')), str(body.get('branch', '')))
    branch = await branches.get(g, b)
    same = bool(old) and old_branch['_id'] == branch['_id']
    ip, port = data['ip'], int(data.get('port') or 80)
    if any(d['ip'] == ip and d['port'] == port and not (same and n == old) for n, d in branch['devices'].items()):
        raise ValueError(f'{ip} is already recorded in this branch.')
    name = old if same else free_name(data.get('location', '') or str(body.get('name', '')), branch['devices'])
    if not same and body.get('name'):
        name = str(body['name']).strip().lower().replace(' ', '-')
        if name in branch['devices']:
            raise ValueError('That device name is already used in this branch.')
    if not data.get('method'):
        data['method'] = method_from(data.get('location', '')) or 'both'
    await branches.save_device(branch, {**data, 'name': name})
    if old and not same:
        await branches.delete_device(old_branch['gym'], old_branch['branch'], old)
        await hub.push_config((old_branch['gym'], old_branch['branch']))
    await hub.push_config((g, b))
    return {'key': key} if key else {}
