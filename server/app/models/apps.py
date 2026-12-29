"""The desktop middleware apps: one document per branch and PC.
{_id: 'gym/branch/pc', gym, branch, pc, version, lastSeen, lastOpened, closed, days: {'2026-12-28': seconds}}"""
import datetime, re

from ..database import db

ONLINE_SECONDS = 180        # the app pings every minute; after this silence it counts as closed
KEEP_DAYS = 90
MAX_PCS = 10


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def clean_pc(name):
    return re.sub(r'[^A-Za-z0-9_-]', '-', str(name or '').strip())[:40] or 'pc'


async def ping(g, b, pc, version, event, utc_offset):
    if event not in ('opened', 'running', 'closed'):
        raise ValueError('event must be opened, running or closed.')
    pc, now = clean_pc(pc), _now()
    ident = f'{g}/{b}/{pc}'
    old = await db.apps.find_one({'_id': ident}) or {}
    if not old and await db.apps.count_documents({'gym': g, 'branch': b}) >= MAX_PCS:
        raise ValueError(f'This branch already has {MAX_PCS} computers.')
    change = {'gym': g, 'branch': b, 'pc': pc, 'version': str(version or '')[:30], 'lastSeen': now, 'closed': event == 'closed'}
    if event == 'opened' or not old.get('lastOpened'):
        change['lastOpened'] = now
    update = {'$set': change}
    # Time counts only between pings of one run, so a PC that was off adds nothing.
    last = old.get('lastSeen')
    if last and event != 'opened' and not old.get('closed'):
        seconds = (now - last.replace(tzinfo=datetime.timezone.utc)).total_seconds()
        if 0 < seconds <= ONLINE_SECONDS:
            offset = max(-840, min(840, int(utc_offset or 0)))
            day = (now + datetime.timedelta(minutes=offset)).date()
            update['$inc'] = {f'days.{day}': round(seconds)}
            stale = [d for d in old.get('days', {}) if d < str(day - datetime.timedelta(days=KEEP_DAYS))]
            if stale:
                update['$unset'] = {f'days.{d}': '' for d in stale}
    await db.apps.update_one({'_id': ident}, update, upsert=True)


async def listing():
    now = _now()
    since = str((now - datetime.timedelta(days=30)).date())
    result = []
    async for a in db.apps.find().sort('_id'):
        seen = a['lastSeen'].replace(tzinfo=datetime.timezone.utc)
        days = a.get('days', {})
        today = max((d for d in days if d >= str((now - datetime.timedelta(days=1)).date())), default=None)
        opened = a.get('lastOpened')
        result.append({'gym': a['gym'], 'branch': a['branch'], 'pc': a['pc'], 'version': a['version'],
                       'open': not a['closed'] and (now - seen).total_seconds() <= ONLINE_SECONDS,
                       'lastSeen': int(seen.timestamp()), 'lastOpened': int(opened.replace(tzinfo=datetime.timezone.utc).timestamp()) if opened else None,
                       'today': days.get(today, 0) if today else 0, 'month': sum(s for d, s in days.items() if d >= since)})
    return result


async def delete(g, b=None):
    await db.apps.delete_many({'gym': g, **({'branch': b} if b else {})})
