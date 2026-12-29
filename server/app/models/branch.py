"""Branches collection: {_id: 'gym/branch', gym, branch, name, keyhash, subnet, numbers, devices, created}."""
import hashlib, ipaddress, secrets, time

from pymongo.errors import DuplicateKeyError

from ..database import db
from ..services import vault
from . import record
from .validators import NAME, NUMBER, SUBNET, details, display_name, slug


def _id(g, b):
    return f'{g}/{b}'


def _hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


async def get(g, b):
    return await db.branches.find_one({'_id': _id(g, b)})


async def all_branches():
    return await db.branches.find().sort('created').to_list()


async def ids_for_gym(g):
    return [(g, d['branch']) async for d in db.branches.find({'gym': g}, {'branch': 1})]


async def find_by_key(key):
    doc = await db.branches.find_one({'keyhash': _hash(key)}, {'gym': 1, 'branch': 1})
    return (doc['gym'], doc['branch']) if doc else None


async def find_by_app_key(key):
    """(gym, branch) of the desktop app holding this key."""
    doc = await db.branches.find_one({'appkeyhash': _hash(key)}, {'gym': 1, 'branch': 1})
    return (doc['gym'], doc['branch']) if doc else None


async def new_app_key(g, b):
    """Replaces the app key. Only its hash is stored."""
    key = secrets.token_urlsafe(24)
    await _update(g, b, {'$set': {'appkeyhash': _hash(key)}})
    return key


async def remove_app_key(g, b):
    """The desktop app of this branch can no longer connect."""
    await _update(g, b, {'$unset': {'appkeyhash': ''}})


async def create(g, name, data=None):
    """Returns the branch key. Only its hash is stored."""
    extra = details(data or {})
    name = display_name(name)
    b = slug(name)
    if not b:
        raise ValueError('Enter a branch name using English letters or numbers.')
    key = secrets.token_urlsafe(24)
    try:
        await db.branches.insert_one({'_id': _id(g, b), 'gym': g, 'branch': b, 'name': name, 'keyhash': _hash(key),
                                      'subnet': '', 'numbers': [], 'devices': {}, **extra, 'created': time.time()})
    except DuplicateKeyError:
        raise ValueError('That branch already exists.')
    return key


async def _update(g, b, change):
    await db.branches.update_one({'_id': _id(g, b)}, change)


async def rename(g, b, name):
    name = display_name(name)
    if not name:
        raise ValueError('Enter a name.')
    await _update(g, b, {'$set': {'name': name}})


async def set_details(g, b, data):
    if extra := details(data):
        await _update(g, b, {'$set': extra})


async def new_key(g, b):
    key = secrets.token_urlsafe(24)
    await _update(g, b, {'$set': {'keyhash': _hash(key)}})
    return key


async def set_subnet(g, b, subnet):
    if SUBNET.fullmatch(subnet):
        await _update(g, b, {'$set': {'subnet': subnet}})


async def delete(g, b):
    await db.branches.delete_one({'_id': _id(g, b)})


async def delete_for_gym(g):
    await db.branches.delete_many({'gym': g})


# ---- devices ----
def address(branch, dev):
    """(ip, port) of a named device or a number link, else None."""
    if not branch:
        return None
    if dev in branch['devices']:
        d = branch['devices'][dev]
        return d['ip'], d['port']
    if dev in branch['numbers'] and branch['subnet']:
        return f"{branch['subnet']}.{dev}", 80
    return None


async def remember_number(branch, dev):
    """A number link starts working the first time it is opened, once the subnet is known."""
    if dev in branch['devices'] or dev in branch['numbers'] or not branch['subnet'] or not NUMBER.fullmatch(dev):
        return
    await _update(branch['gym'], branch['branch'], {'$addToSet': {'numbers': dev}})
    branch['numbers'].append(dev)


def check_address(data):
    """(ip, port) as they will be saved, or ValueError."""
    parsed = ipaddress.ip_address(str(data.get('ip', '')).strip())
    port = int(data.get('port') or 80)
    if parsed.version != 4 or not parsed.is_private:
        raise ValueError('Enter a local IP such as 192.168.18.67.')
    if not 1 <= port <= 65535:
        raise ValueError('Port must be between 1 and 65535.')
    return str(parsed), port


async def save_device(branch, data):
    devices = branch['devices']
    name = str(data.get('name') or '').strip().lower().replace(' ', '-')
    if not name:
        name = next(f'device{i}' for i in range(1, 1000) if f'device{i}' not in devices)
    if not NAME.fullmatch(name):
        raise ValueError('Device name: up to 20 letters, numbers or dashes.')
    ip, port = check_address(data)
    old = devices.get(name, {})
    # A field that is not sent keeps its saved value.
    value = lambda key, default: str(data.get(key, old.get(key, default))).strip()
    method, kind = value('method', 'both'), value('type', 'member')
    if method not in ('checkin', 'checkout', 'both'):
        raise ValueError('Method must be check-in, check-out or both.')
    if kind not in ('member', 'staff'):
        raise ValueError('Device type must be member or staff.')
    device = {'ip': ip, 'port': port, 'location': value('location', '')[:60],
              'department': value('department', '')[:60], 'method': method, 'type': kind}
    device['created'] = old.get('created') or float(data.get('created') or time.time())     # keeps the sheet order
    for key in record.PLAIN:
        device[key] = value(key, '')[:record.LIMIT]
    for key in record.SECRET:
        device[key] = vault.lock(str(data[key]).strip()[:record.LIMIT]) if key in data else old.get(key, '')
    await _update(branch['gym'], branch['branch'], {'$set': {f'devices.{name}': device}})


def full_record(branch, dev):
    """One device with its passwords readable."""
    device = branch['devices'].get(dev)
    if not device:
        raise ValueError('Unknown device.')
    return {**device, **{k: vault.unlock(device.get(k, '')) for k in record.SECRET}}


async def delete_device(g, b, dev):
    if NAME.fullmatch(dev):     # the name becomes part of a field path
        await _update(g, b, {'$unset': {f'devices.{dev}': ''}})
