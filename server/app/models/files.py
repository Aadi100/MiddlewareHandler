"""Setup files, stored in MongoDB (GridFS). Scope '' is shared, 'gym/branch' belongs to one branch."""
import datetime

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


async def listing(scope=None):
    """One scope, or every file when scope is None."""
    query = {'metadata.kind': {'$ne': 'version'}, **({} if scope is None else {'metadata.scope': scope})}
    cursor = db['files.files'].find(query).sort('uploadDate', -1)
    return [{'id': str(f['_id']), 'name': f['filename'], 'size': f['length'], 'scope': f['metadata']['scope'],
             'date': f['uploadDate'].strftime('%d/%m/%Y')} async for f in cursor]


async def versions():
    """Middleware releases, newest release date first."""
    cursor = db['files.files'].find({'metadata.kind': 'version'}).sort([('metadata.date', -1), ('uploadDate', -1)])
    return [{'id': str(f['_id']), 'name': f['filename'], 'size': f['length'], **{k: f['metadata'][k] for k in ('version', 'date', 'notes')}}
            async for f in cursor]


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
    """(name, size, stream) or None."""
    oid = _oid(ident)
    doc = await db['files.files'].find_one({'_id': oid})
    return (doc['filename'], doc['length'], await bucket.open_download_stream(oid)) if doc else None


async def delete(ident):
    oid = _oid(ident)
    if await db['files.files'].find_one({'_id': oid}):
        await bucket.delete(oid)


async def delete_scopes(scopes):
    async for f in db['files.files'].find({'metadata.scope': {'$in': scopes}}, {'_id': 1}):
        await bucket.delete(f['_id'])
