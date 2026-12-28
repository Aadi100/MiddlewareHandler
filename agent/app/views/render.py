"""Response bodies of the local panel."""
import json
from pathlib import Path

PANEL = Path(__file__).with_name('panel.html')


def panel_page():
    return PANEL.read_bytes()


def as_json(data):
    return json.dumps(data).encode()


def status_view(cfg, status):
    """What the panel may see. The key itself is never sent."""
    return {'state': status.state, 'error': status.last_error, 'domain': cfg['domain'], 'title': status.info['title'],
            'devices': status.info['devices'], 'hasKey': bool(cfg['key'])}
