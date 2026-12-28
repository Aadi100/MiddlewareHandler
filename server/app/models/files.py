"""Setup files, stored in MongoDB (GridFS). Scope '' is shared, 'gym/branch' belongs to one branch."""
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
    query = {} if scope is None else {'metadata.scope': scope}
    cursor = db['files.files'].find(query).sort('uploadDate', -1)
    return [{'id': str(f['_id']), 'name': f['filename'], 'size': f['length'], 'scope': f['metadata']['scope'],
             'date': f['uploadDate'].strftime('%d/%m/%Y')} async for f in cursor]


def new_upload(scope, name):
    return bucket.open_upload_stream(name, metadata={'scope': scope})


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
