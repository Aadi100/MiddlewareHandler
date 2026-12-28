"""Saves imported rows as gyms, branches and devices."""
from ..models import branch as branches
from .records import find_or_create, free_name, method_from
from .sheets import MAX_ROWS


def _name(row, devices, taken):
    """The same device keeps its name when imported again (found by serial number or IP)."""
    for name, d in devices.items():
        if name not in taken and ((row.get('serial') and d.get('serial') == row['serial']) or d['ip'] == row.get('ip')):
            return name
    return free_name(row.get('location', ''), devices, taken)


async def run(rows):
    """rows: [{field: text}]. Returns how many were saved and why any others were not."""
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError(f'Import up to {MAX_ROWS} rows at a time.')
    saved, errors, used = 0, [], {}
    for number, raw in enumerate(rows, 1):
        try:
            row = {str(k): str(v).strip() for k, v in raw.items() if str(v).strip() not in ('', '-')}
            branches.check_address(row)
            g, b, _ = await find_or_create(row.get('gym', ''), row.get('branch', ''))
            branch = await branches.get(g, b)
            taken = used.setdefault((g, b), set())
            name = _name(row, branch['devices'], taken)
            method = method_from(row.get('location', ''))
            data = {k: v for k, v in row.items() if k not in ('gym', 'branch', 'name', 'method', 'type')}
            await branches.save_device(branch, {**data, 'name': name, **({'method': method} if method else {})})
            taken.add(name)
            saved += 1
        except ValueError as e:
            errors.append(f'Row {number}: {e}')
    return {'saved': saved, 'errors': errors[:50], 'branches': [f'{g}/{b}' for g, b in used]}
