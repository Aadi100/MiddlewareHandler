"""Files stored in MongoDB (GridFS). Setup files are shared (scope ''); backups and logs belong to 'gym/branch'."""
import datetime, re, zlib

from bson import ObjectId
from bson.errors import InvalidId
from gridfs import AsyncGridFSBucket

from ..database import db

bucket = AsyncGridFSBucket(db, 'files')


def _oid(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        raise ValueError('Unknown file.')


def epoch(moment):
    """Seconds since 1970 (UTC). The database gives times without a zone; they are UTC."""
    return int(moment.replace(tzinfo=datetime.timezone.utc).timestamp())


async def share_setup_files():
    """Setup files were once kept per branch. They are all shared now."""
    await db['files.files'].update_many({'metadata.kind': {'$exists': False}, 'metadata.scope': {'$ne': ''}}, {'$set': {'metadata.scope': ''}})


async def listing():
    """Every setup file."""
    cursor = db['files.files'].find({'metadata.kind': {'$exists': False}}).sort('uploadDate', -1)
    return [{'id': str(f['_id']), 'name': f['filename'], 'size': f['length'],
             'date': epoch(f['uploadDate'])} async for f in cursor]


async def versions():
    """Middleware releases, newest release date first."""
    cursor = db['files.files'].find({'metadata.kind': 'version'}).sort([('metadata.date', -1), ('uploadDate', -1)])
    return [{'id': str(f['_id']), 'name': f['filename'], 'size': f['length'], 'missing': bool(f['metadata'].get('missing')),
             **{k: f['metadata'][k] for k in ('version', 'date', 'notes')}} async for f in cursor]


async def find_version(number):
    """The saved release with this number, written '2.1', 'v2.1' or '2.1.0'."""
    pattern = rf'^[vV]?\s*{re.escape(number)}(\.0)*$'
    f = await db['files.files'].find_one({'metadata.kind': 'version', 'metadata.version': {'$regex': pattern}})
    return {'id': str(f['_id']), 'missing': bool(f['metadata'].get('missing')), **{k: f['metadata'][k] for k in ('version', 'date')}} if f else None


async def describe_version(ident, notes, date):
    """Takes over what the changelog says. An empty value leaves what was there."""
    change = {f'metadata.{k}': v for k, v in (('notes', notes[:4000]), ('date', date)) if v}
    if change:
        await db['files.files'].update_one({'_id': _oid(ident)}, {'$set': change})


async def check_version(version, date, notes):
    """The details kept with a new release, or ValueError."""
    version, notes = version.strip()[:30], notes.strip()[:1000]
    if not version:
        raise ValueError('Enter the version number.')
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        raise ValueError('Enter the release date.')
    if await db['files.files'].find_one({'metadata.kind': 'version', 'metadata.version': version}):
        raise ValueError(f'Version {version} is already saved.')
    return {'kind': 'version', 'version': version, 'date': date, 'notes': notes}


def new_upload(scope, name, details=None):
    return bucket.open_upload_stream(name, metadata={'scope': scope, **(details or {})})


async def open_download(ident):
    """(name, size, stream, encrypted) or None."""
    oid = _oid(ident)
    doc = await db['files.files'].find_one({'_id': oid})
    if not doc:
        return None
    meta = doc.get('metadata') or {}
    size = meta.get('size', doc['length'])      # the size before encryption
    return doc['filename'], size, await bucket.open_download_stream(oid), bool(meta.get('encrypted'))


# ---- backups and logs sent by the desktop apps ----
KINDS = ('backup', 'log')
KEEP_BACKUPS, KEEP_LOG_DAYS = 14, 7
# Per branch, so a stolen app key cannot fill the disk.
DAILY_FILES, DAILY_BYTES, MAX_PCS = {'backup': 30, 'log': 200}, 5 * 1024 ** 3, 10
VIEW_BYTES = 2 * 1024 * 1024        # the viewer shows the end of a longer log


async def app_files(scope, kind):
    """Files of one branch, or of every branch when scope is None."""
    query = {'metadata.kind': kind, **({} if scope is None else {'metadata.scope': scope})}
    cursor = db['files.files'].find(query).sort('uploadDate', -1).limit(500)
    found = [{'id': str(f['_id']), 'name': f['filename'], 'size': f['metadata']['size'], 'pc': f['metadata']['pc'],
              'scope': f['metadata']['scope'], 'date': log_time(f)} async for f in cursor]
    return sorted(found, key=lambda f: f['date'], reverse=True)


async def check_quota(scope, kind, pc, size):
    """ValueError when a branch has sent more than a working app would."""
    # Counted apart from the files, because old backups are deleted as new ones arrive.
    now = datetime.datetime.now(datetime.timezone.utc)
    await db.uploads.delete_many({'time': {'$lt': now - datetime.timedelta(days=1)}})
    sent = await db.uploads.find({'scope': scope}, {'kind': 1, 'size': 1}).to_list()
    if sum(1 for m in sent if m['kind'] == kind) >= DAILY_FILES[kind] or sum(m['size'] for m in sent) + size > DAILY_BYTES:
        raise ValueError('This branch has reached its upload limit for today.')
    known = await db['files.files'].distinct('metadata.pc', {'metadata.scope': scope, 'metadata.kind': {'$in': list(KINDS)}})
    if pc not in known and len(known) >= MAX_PCS:
        raise ValueError(f'This branch already has files from {MAX_PCS} computers.')
    await db.uploads.insert_one({'scope': scope, 'kind': kind, 'size': size, 'time': now})


async def is_log(ident):
    return bool(await db['files.files'].find_one({'_id': _oid(ident), 'metadata.kind': 'log'}, {'_id': 1}))


async def log_text(pieces):
    """(text, cut) from the stored pieces of a log, gzipped or not. Only the last part of a big log is kept."""
    unzip, tail, total, first = None, b'', 0, True
    async for data in pieces:
        if first:
            unzip, first = zlib.decompressobj(47) if data[:2] == b'\x1f\x8b' else None, False
        while data:
            if unzip:
                out, data = unzip.decompress(data, 1 << 20), unzip.unconsumed_tail
            else:
                out, data = data, b''
            total += len(out)
            if total > 300 * 1024 * 1024:
                raise ValueError('This log is too big to view. Download it instead.')
            tail = (tail + out)[-VIEW_BYTES:]
    encoding = 'utf-16' if tail[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8'
    return tail.decode(encoding, 'replace'), total > len(tail)


def log_time(f):
    """When the log is from, in epoch seconds: the date the app sent, else when it arrived."""
    return f['metadata'].get('date') or epoch(f['uploadDate'])


async def delete_old_logs(scope=None, pc=None):
    """For each PC, keeps the logs of its 7 most recent days that have any, and removes older ones.
    A PC that has logs for fewer days loses nothing, however old they are. Returns how many were removed."""
    query = {'metadata.kind': 'log', **({} if scope is None else {'metadata.scope': scope, 'metadata.pc': pc})}
    found = await db['files.files'].find(query, {'metadata': 1, 'uploadDate': 1}).to_list()
    days = {}
    for f in found:
        days.setdefault((f['metadata']['scope'], f['metadata']['pc']), {}).setdefault(log_time(f) // 86400, []).append(f['_id'])
    old = [ident for by_day in days.values() for day in sorted(by_day, reverse=True)[KEEP_LOG_DAYS:] for ident in by_day[day]]
    for ident in old:
        await bucket.delete(ident)
    return len(old)


async def prune(scope, kind, pc):
    """For each PC: the newest 14 backups, and the last one of each of its 14 most recent days, so that
    many uploads in one day cannot push out the older days. Logs keep their 7 most recent days."""
    if kind == 'log':
        return await delete_old_logs(scope, pc)
    query = {'metadata.scope': scope, 'metadata.kind': kind, 'metadata.pc': pc}
    found = await db['files.files'].find(query, {'uploadDate': 1}).sort('uploadDate', -1).to_list()
    last_of_day = {}
    for f in found:
        last_of_day.setdefault(f['uploadDate'].date(), f['_id'])
    keep = {f['_id'] for f in found[:KEEP_BACKUPS]} | set(list(last_of_day.values())[:KEEP_BACKUPS])
    for f in found:
        if f['_id'] not in keep:
            await bucket.delete(f['_id'])


async def delete(ident):
    oid = _oid(ident)
    if await db['files.files'].find_one({'_id': oid}):
        await bucket.delete(oid)


async def delete_scopes(scopes):
    async for f in db['files.files'].find({'metadata.scope': {'$in': scopes}}, {'_id': 1}):
        await bucket.delete(f['_id'])
