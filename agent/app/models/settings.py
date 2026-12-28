"""Saved settings of this laptop (config.json next to agent.py)."""
import json, os, re
from pathlib import Path

CFG_FILE = Path(os.environ.get('PB_CONFIG', Path(__file__).resolve().parents[2] / 'config.json'))
cfg = {'domain': '', 'key': '', 'enabled': False}
try:
    cfg.update(json.loads(CFG_FILE.read_text()))
except (OSError, ValueError):
    pass


def save():
    CFG_FILE.write_text(json.dumps(cfg, indent=2))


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
