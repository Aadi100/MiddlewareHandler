"""Sends email through Resend for the desktop apps.

The Resend key is saved here, encrypted, and never leaves the server: an app asks the server to send,
signing in with its own app key."""
import asyncio, datetime, json, re, urllib.error, urllib.request

from .. import config
from ..database import db
from ..models import template as templates
from . import vault

MAX_RECIPIENTS = 50             # Resend's own limit for one message
MAX_BODY = 10 * 1024 * 1024     # the whole request, attachments included
DAILY = 200                     # emails per branch per day unless changed, so a stolen app key cannot flood
KEEP = datetime.timedelta(days=30)
_ADDRESS = re.compile(r'^[^@\s<>,;"]+@[^@\s<>,;"]+\.[^@\s<>,;"]+$')


class Refused(ValueError):
    def __init__(self, message, status='400 Bad Request'):
        super().__init__(message)
        self.status = status


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _address(value):
    """'a@b.com' or 'Name <a@b.com>'."""
    text = str(value or '').strip()
    inner = re.fullmatch(r'[^<>\r\n]*<([^<>]+)>', text)
    if len(text) > 200 or not _ADDRESS.match(inner.group(1) if inner else text):
        raise Refused(f'Not an email address: {text[:80] or "(empty)"}')
    return text


def _addresses(value):
    values = value if isinstance(value, list) else [value] if value else []
    return [_address(v) for v in values]


# ---- settings ----
async def settings():
    """What the dashboard shows. The key itself is never given out."""
    doc = await db.settings.find_one({'_id': 'email'}) or {}
    return {'from': doc.get('from', ''), 'dailyLimit': doc.get('dailyLimit', DAILY), 'hasKey': bool(doc.get('key')), 'keyEnd': doc.get('keyEnd', '')}


async def save(key, sender, limit):
    change = {'from': _address(sender), 'dailyLimit': max(1, min(int(limit or DAILY), 10000))}
    key = str(key or '').strip()
    if key:                         # an empty box keeps the saved key
        if not re.fullmatch(r'[A-Za-z0-9_\-]{10,200}', key):
            raise ValueError('That does not look like a Resend API key.')
        change.update(key=vault.lock(key), keyEnd=key[-4:])
    elif not (await settings())['hasKey']:
        raise ValueError('Enter the Resend API key.')
    await db.settings.update_one({'_id': 'email'}, {'$set': change}, upsert=True)


async def forget():
    await db.settings.delete_one({'_id': 'email'})


async def history():
    cursor = db.emails.find().sort('time', -1).limit(100)
    return [{'scope': e['scope'], 'from': e.get('from', ''), 'to': e['to'], 'subject': e['subject'], 'ok': e['ok'], 'error': e.get('error', ''),
             'time': int(e['time'].replace(tzinfo=datetime.timezone.utc).timestamp())} async for e in cursor]


# ---- who an email is from ----
def _automatic(default, gym_name):
    """The gym's name in front of the default address."""
    address = re.search(r'<([^<>]+)>\s*$', default)
    address = address.group(1) if address else default
    name = ' '.join(re.sub(r'[<>"\\,;:@()\[\]\x00-\x1f]', ' ', gym_name).split())[:60]
    return f'{name} <{address}>' if name else default


def sender_of(gym, default, branch=None):
    """The branch's own sender, else the gym's, else the automatic one."""
    if branch and branch.get('sender'):
        return branch['sender']
    return gym.get('sender') or _automatic(default, gym.get('name', '')) if gym else default


async def senders():
    """Every gym with its branches: the sender that is set, and the one used when none is."""
    default = (await settings())['from']
    every = await db.branches.find({}, {'gym': 1, 'branch': 1, 'name': 1, 'sender': 1}).sort('created').to_list()
    return [{'id': g['_id'], 'name': g['name'], 'sender': g.get('sender', ''), 'automatic': _automatic(default, g['name']) if default else '',
             'branches': [{'id': b['branch'], 'name': b['name'], 'sender': b.get('sender', ''), 'automatic': sender_of(g, default) if default else g.get('sender', '')}
                          for b in every if b['gym'] == g['_id']]}
            async for g in db.gyms.find().sort('_id')]


async def set_sender(gym, sender, branch=None):
    """For a gym, or for one branch of it. An empty value goes back to the sender above it."""
    sender = str(sender or '').strip()
    change = {'$set': {'sender': _address(sender)}} if sender else {'$unset': {'sender': ''}}
    collection, ident = (db.branches, f'{gym}/{branch}') if branch else (db.gyms, str(gym or ''))
    if not (await collection.update_one({'_id': ident}, change)).matched_count:
        raise ValueError('Unknown branch.' if branch else 'Unknown gym.')


# ---- sending ----
def _message(body, subject, content, attachments_allowed):
    """Recipients and attachments come from the app; the wording and the sender do not."""
    to, cc, bcc = _addresses(body.get('to')), _addresses(body.get('cc')), _addresses(body.get('bcc'))
    if not to:
        raise Refused('"to" is required.')
    if len(to) + len(cc) + len(bcc) > MAX_RECIPIENTS:
        raise Refused(f'At most {MAX_RECIPIENTS} recipients in one email.')
    message = {'to': to, 'subject': subject, **content, **({'cc': cc} if cc else {}), **({'bcc': bcc} if bcc else {})}
    if body.get('replyTo'):
        message['reply_to'] = _addresses(body['replyTo'])
    attached = body.get('attachments') or []
    if attached and not attachments_allowed:
        raise Refused('This template does not allow attachments.')
    if attached:
        if not isinstance(attached, list) or len(attached) > 10 or not all(isinstance(a, dict) and a.get('filename') and a.get('content') for a in attached):
            raise Refused('"attachments" is a list of up to 10 {"filename", "content"} with the content in base64.')
        message['attachments'] = [{'filename': str(a['filename'])[:150], 'content': str(a['content'])} for a in attached]
    return message


def _post(key, message):
    request = urllib.request.Request(config.RESEND_URL, json.dumps(message).encode(), {
        'Authorization': f'Bearer {key}', 'Content-Type': 'application/json', 'User-Agent': 'MiddlewareHandler'})
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            return json.loads(r.read(65536) or b'{}').get('id', '')
    except urllib.error.HTTPError as e:
        try:
            reason = str(json.loads(e.read(65536)).get('message', ''))
        except (ValueError, AttributeError):
            reason = ''
        raise Refused(f'Resend refused it ({e.code}). {reason[:300]}'.strip(), '502 Bad Gateway')
    except (OSError, ValueError):
        raise Refused('Could not reach Resend. Try again later.', '502 Bad Gateway')


async def send(scope, body, gym_id=None):
    """scope is the branch 'gym/branch', or 'dashboard' for a test. Returns Resend's id."""
    if not isinstance(body, dict):
        raise Refused('Send a JSON object.')
    doc = await db.settings.find_one({'_id': 'email'}) or {}
    if not doc.get('key'):
        raise Refused('Email is not set up on the server yet.', '503 Service Unavailable')
    gym = await db.gyms.find_one({'_id': gym_id or scope.split('/')[0]})
    branch = await db.branches.find_one({'_id': scope}, {'name': 1, 'sender': 1, 'email': 1, 'phone': 1, 'address': 1})
    if scope == 'dashboard' and 'template' not in body:     # the dashboard's own "is email working" test
        parts = body.get('subject'), {'text': body.get('text')}, False
    else:
        if any(k in body for k in ('subject', 'html', 'text')):
            raise Refused('Emails use a template. Send "template" and "data", not "subject", "html" or "text".')
        of = lambda key: (branch or {}).get(key) or (gym or {}).get(key, '')
        automatic = {'gym': (gym or {}).get('name', ''), 'branch': (branch or {}).get('name', ''),
                     'phone': of('phone'), 'address': of('address'), 'email': of('email')}
        try:
            subject, page, allowed = await templates.render(body.get('template'), body.get('data'), automatic)
        except templates.Missing as e:
            raise Refused(str(e))
        parts = subject, {'html': page}, allowed
    message = {'from': sender_of(gym, doc['from'], branch), **_message(body, *parts)}
    # Replies go to the branch's own email, else the gym's, unless the app says otherwise.
    reply_to = (branch or {}).get('email') or (gym or {}).get('email')
    if reply_to and 'reply_to' not in message:
        message['reply_to'] = [reply_to]
    now = _now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if await db.emails.count_documents({'scope': scope, 'time': {'$gte': today}}) >= doc.get('dailyLimit', DAILY):
        raise Refused('The daily email limit of this branch is used up.', '429 Too Many Requests')
    # Counted before sending, so many requests at once cannot slip past the limit.
    entry = await db.emails.insert_one({'scope': scope, 'from': message['from'], 'to': ', '.join(message['to'])[:500], 'subject': message['subject'], 'time': now, 'ok': False})
    try:
        ident = await asyncio.to_thread(_post, vault.unlock(doc['key']), message)
    except Refused as e:
        await db.emails.update_one({'_id': entry.inserted_id}, {'$set': {'error': str(e)}})
        raise
    await db.emails.update_one({'_id': entry.inserted_id}, {'$set': {'ok': True}})
    await db.emails.delete_many({'time': {'$lt': now - KEEP}})
    return ident
