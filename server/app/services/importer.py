"""Turns cells pasted from a spreadsheet (or CSV text) into gyms, branches and devices."""
import csv, io, re

from ..models import branch as branches, gym as gyms
from ..models.validators import slug

# Column title (letters and digits only, lowercase) -> field.
COLUMNS = {
    'gym': 'gym', 'branch': 'branch', 'location': 'location', 'ip': 'ip', 'ipaddress': 'ip', 'port': 'port',
    'department': 'department', 'serialno': 'serial', 'serialnumber': 'serial', 'model': 'model',
    'installer': 'installer', 'machineno': 'machineNo', 'installationdate': 'installDate',
    'serverpassword': 'serverPass', 'adminid': 'adminId', 'adminpassbackupcode': 'adminPass',
    'userid': 'userId', 'userpassbackupcode': 'userPass', 'deviceid': 'deviceId', 'devicepass': 'devicePass',
    'apikey': 'apiKey', 'accountemail': 'accountEmail', 'accountpass': 'accountPass',
}


def parse(text):
    delimiter = '\t' if '\t' in text.split('\n', 1)[0] else ','
    table = list(csv.reader(io.StringIO(text.strip('\r\n')), delimiter=delimiter))
    if len(table) < 2:
        raise ValueError('Paste the column titles and at least one row.')
    titles = [COLUMNS.get(re.sub(r'[^a-z0-9]', '', t.lower())) for t in table[0]]
    missing = [name for name in ('gym', 'ip') if name not in titles]
    if missing:
        raise ValueError(f'The first row must be the column titles. Missing: {", ".join(missing)}.')
    rows = []
    for number, cells in enumerate(table[1:], 2):
        row = {k: v.strip() for k, v in zip(titles, cells) if k and v.strip() not in ('', '-')}
        if row.get('gym') or row.get('ip'):
            rows.append((number, row))
    return rows


def _method(location):
    text = re.sub(r'[^a-z]', '', location.lower())
    return 'checkin' if 'checkin' in text else 'checkout' if 'checkout' in text else None


def _name(row, devices, taken):
    """The same device keeps its name when imported again (found by serial number or IP)."""
    for name, d in devices.items():
        if name not in taken and ((row.get('serial') and d.get('serial') == row['serial']) or d['ip'] == row.get('ip')):
            return name
    base = re.sub(r'[^a-z0-9]+', '-', row.get('location', '').lower()).strip('-')[:17].strip('-') or 'device'
    name, n = base, 2
    while name in devices or name in taken:
        name, n = f'{base}-{n}', n + 1
    return name


async def run(text):
    """Returns how many rows were saved and why any others were not."""
    saved, errors, used = 0, [], {}
    for number, row in parse(text):
        try:
            gym_name, branch_name = row.get('gym', ''), row.get('branch') or 'Main'
            g, b = slug(gym_name), slug(branch_name)
            if not g or not b:
                raise ValueError('Gym or branch name is missing.')
            if not await gyms.get(g):
                await gyms.create(gym_name)
            if not await branches.get(g, b):
                await branches.create(g, branch_name)
            branch = await branches.get(g, b)
            taken = used.setdefault((g, b), set())
            name = _name(row, branch['devices'], taken)
            method = _method(row.get('location', ''))
            data = {k: v for k, v in row.items() if k not in ('gym', 'branch')}
            await branches.save_device(branch, {**data, 'name': name, **({'method': method} if method else {})})
            taken.add(name)
            saved += 1
        except ValueError as e:
            errors.append(f'Row {number}: {e}')
    return {'saved': saved, 'errors': errors[:20], 'branches': [f'{g}/{b}' for g, b in used]}
