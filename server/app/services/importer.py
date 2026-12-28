"""Saves imported rows as gyms, branches and devices."""
import re

from ..models import branch as branches, gym as gyms
from ..models.validators import slug
from .sheets import MAX_ROWS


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


async def run(rows):
    """rows: [{field: text}]. Returns how many were saved and why any others were not."""
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError(f'Import up to {MAX_ROWS} rows at a time.')
    saved, errors, used = 0, [], {}
    for number, raw in enumerate(rows, 1):
        try:
            row = {str(k): str(v).strip() for k, v in raw.items() if str(v).strip() not in ('', '-')}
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
            data = {k: v for k, v in row.items() if k not in ('gym', 'branch', 'name', 'method', 'type')}
            await branches.save_device(branch, {**data, 'name': name, **({'method': method} if method else {})})
            taken.add(name)
            saved += 1
        except ValueError as e:
            errors.append(f'Row {number}: {e}')
    return {'saved': saved, 'errors': errors[:50], 'branches': [f'{g}/{b}' for g, b in used]}
