"""Email templates: {_id, name, subject, body, attachments, updated}.

A desktop app can only send one of these. It gives the template's id and a value for each {{field}};
it cannot write the subject or the message itself."""
import datetime, html, re

from ..database import db

FIELD = re.compile(r'\{\{\s*([A-Za-z][A-Za-z0-9_]{0,29})\s*\}\}')
# Filled in by the server from the branch of the app, so an app cannot pretend to be another gym.
AUTOMATIC = ('gym', 'branch', 'phone', 'address', 'email')
VALUE_LIMIT, BODY_LIMIT, MAX_TEMPLATES = 500, 100_000, 50


class Missing(ValueError):
    """The request does not fit the template."""


def fields(t):
    """The values an app has to send for this template, in the order they appear."""
    return [f for f in dict.fromkeys(FIELD.findall(f'{t["subject"]} {t["body"]}')) if f not in AUTOMATIC]


def _public(t):
    return {'id': t['_id'], 'name': t['name'], 'fields': fields(t), 'attachments': t['attachments']}


async def listing():
    """What an app may know: no wording, only what to send."""
    return [_public(t) async for t in db.templates.find().sort('name')]


async def full():
    return [{**_public(t), 'subject': t['subject'], 'body': t['body']} async for t in db.templates.find().sort('name')]


async def save(data):
    """A new template, or with 'id' a change to one. The id never changes, so apps keep working."""
    name = ' '.join(str(data.get('name') or '').split())[:60]
    subject = ' '.join(str(data.get('subject') or '').split())[:200]
    body = str(data.get('body') or '').replace('\r\n', '\n').strip()
    if not (name and subject and body):
        raise ValueError('A template needs a name, a subject and a message.')
    if len(body) > BODY_LIMIT:
        raise ValueError(f'The message can be up to {BODY_LIMIT // 1000},000 characters.')
    change = {'name': name, 'subject': subject, 'body': body, 'attachments': bool(data.get('attachments')),
              'updated': datetime.datetime.now(datetime.timezone.utc)}
    if ident := str(data.get('id') or ''):
        if not (await db.templates.update_one({'_id': ident}, {'$set': change})).matched_count:
            raise ValueError('This template no longer exists.')
        return ident
    ident = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40]
    if not ident:
        raise ValueError('Use English letters or numbers in the name.')
    if await db.templates.find_one({'_id': ident}):
        raise ValueError('A template with this name already exists.')
    if await db.templates.count_documents({}) >= MAX_TEMPLATES:
        raise ValueError(f'At most {MAX_TEMPLATES} templates.')
    await db.templates.insert_one({'_id': ident, **change})
    return ident


async def delete(ident):
    await db.templates.delete_one({'_id': str(ident or '')})


async def render(ident, data, automatic):
    """(subject, html, may have attachments) with every field filled in."""
    t = await db.templates.find_one({'_id': str(ident or '')})
    if not t:
        raise Missing(f'No email template called "{str(ident or "")[:40]}".')
    if data is not None and not isinstance(data, dict):
        raise Missing('"data" is an object such as {"name": "Ali"}.')
    values = {}
    for key in fields(t):
        value = (data or {}).get(key)
        if not isinstance(value, (str, int, float)) or isinstance(value, bool) or not str(value).strip():
            need = ', '.join(fields(t))
            raise Missing(f'Template "{t["_id"]}" needs these in "data": {need}.')
        values[key] = str(value)[:VALUE_LIMIT]
    values.update(automatic)
    fill = lambda text, clean: FIELD.sub(lambda m: clean(values.get(m.group(1), '')), text)   # one pass only
    body = t['body']
    if not re.search(r'<[A-Za-z!/]', body):     # written as plain text: keep its lines
        body = f'<p>{html.escape(body, quote=False)}</p>'.replace('\n\n', '</p><p>').replace('\n', '<br>')
    subject = ' '.join(fill(t['subject'], str).split())[:200]
    return subject, fill(body, lambda v: html.escape(v).replace('\n', '<br>')), t['attachments']
