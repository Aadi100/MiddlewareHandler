"""Saved settings of this laptop (config.json next to agent.py)."""
import json, os, re
from pathlib import Path

from ..services import protect

CFG_FILE = Path(os.environ.get('PB_CONFIG', Path(__file__).resolve().parents[2] / 'config.json'))
cfg = {'domain': '', 'key': '', 'enabled': False}
SECRET = ('domain', 'key')     # never written to the file as plain text
_locked = {}                   # name -> the encrypted value as it is in the file


def save():
    """cfg holds the values readable in memory; the file holds them encrypted."""
    stored = dict(cfg)
    if protect.AVAILABLE:
        for name in SECRET:
            value = stored.pop(name)
            if value:
                _locked[name] = protect.lock(value)
            if name in _locked:
                stored[f'{name}Protected'] = _locked[name]
    CFG_FILE.write_text(json.dumps(stored, indent=2))


def load():
    try:
        stored = json.loads(CFG_FILE.read_text())
    except (OSError, ValueError):
        return
    plain = False
    for name in SECRET:
        token = stored.pop(f'{name}Protected', '')
        if token:
            _locked[name] = token
            try:
                stored[name] = protect.unlock(token)
            except (OSError, ValueError):
                print(f'The saved {name} cannot be read on this account. Enter it again.', flush=True)
        elif stored.get(name):
            plain = True
    cfg.update(stored)
    if plain and protect.AVAILABLE:        # written by an older version
        try:
            save()
        except OSError as e:
            print(f'Could not encrypt the saved settings: {e}', flush=True)


load()


def set_enabled(value):
    cfg['enabled'] = value
    save()


def update(domain, key):
    """Returns True if a new key was saved."""
    domain = str(domain).strip().lower()
    if not re.fullmatch(r'([a-z0-9-]+\.)+[a-z]{2,}', domain):
        raise ValueError('Domain must look like middleware.yourdomain.com')
    cfg['domain'] = domain
    if key:
        cfg['key'] = str(key).strip()
    save()
    return bool(key)
