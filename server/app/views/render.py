"""Turns templates and data into response bodies."""
import base64, json
from html import escape
from pathlib import Path
from string import Template

from ..models.validators import DETAILS
from ..models import record

VIEWS = Path(__file__).parent
LOGO = 'data:image/x-icon;base64,' + base64.b64encode((VIEWS / 'assets/favicon.ico').read_bytes()).decode()


def _read(name):
    return (VIEWS / name).read_text(encoding='utf-8')


def _page(title, template, **values):
    body = Template(_read(template)).substitute({k: escape(v) for k, v in values.items()})
    return Template(_read('layout.html')).substitute(title=title, css=_read('style.css'), body=body, logo=LOGO)


def login(error=''):
    return _page('Sign in', 'login.html', message=error or 'Enter the password to reach your device.')


def offline():
    return _page('Device offline', 'offline.html')


def not_found():
    return _page('Not found', 'not_found.html', heading='Not found', message='Check the gym, branch and device '
                 'names. A number works after that branch laptop has connected once.')


def unknown_device():
    return _page('Unknown device', 'not_found.html', heading='Unknown device', message='Open it from your dashboard.')


def dashboard():
    """One response: the page with its styles and script put in."""
    return _read('dashboard.html').replace('/*css*/', _read('assets/app.css')).replace('/*js*/', _read('assets/app.js') + _read('assets/inventory.js')).replace('/*logo*/', LOGO)


def as_json(data):
    return json.dumps(data)


def state_tree(domain, gyms, branches, online):
    """The dashboard's data. Key hashes, logins and passwords are never included."""
    return {'domain': domain, 'gyms': [
        {'id': g['_id'], 'name': g['name'], **{k: g.get(k, '') for k in DETAILS}, 'branches': [
            {'id': b['branch'], 'name': b['name'], **{k: b.get(k, '') for k in DETAILS}, 'online': online((b['gym'], b['branch'])), 'subnet': b['subnet'],
             'devices': [{'id': n, **record.only(d, record.LIST)} for n, d in b['devices'].items()]}
            for b in branches if b['gym'] == g['_id']]}
        for g in gyms]}
