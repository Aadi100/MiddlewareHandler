"""MongoDB connection and one-time setup."""
import json, time

from pymongo import AsyncMongoClient

from . import config

client = AsyncMongoClient(config.MONGO_URI, serverSelectionTimeoutMS=5000)
db = client[config.MONGO_DB]


async def setup():
    await client.admin.command('ping')
    await db.branches.create_index('keyhash', unique=True)
    await db.branches.create_index('gym')
    await db.branches.create_index('appkeyhash', sparse=True)
    await import_legacy()


async def import_legacy():
    """Copy an old registry.json into an empty database. Branch keys and logins keep working."""
    if not config.LEGACY_REGISTRY.exists() or await db.gyms.find_one():
        return
    old = json.loads(config.LEGACY_REGISTRY.read_text())
    await db.settings.update_one({'_id': 'secret'}, {'$set': {'value': old['secret']}}, upsert=True)
    order = time.time()
    for g, gym in old['gyms'].items():
        # Branches go first: an interrupted import has no gym yet, so it runs again.
        for b, branch in gym['branches'].items():
            order += 0.001
            await db.branches.replace_one({'_id': f'{g}/{b}'}, {**branch, 'gym': g, 'branch': b, 'created': order}, upsert=True)
        order += 0.001
        await db.gyms.replace_one({'_id': g}, {'name': gym['name'], 'created': order}, upsert=True)
    print(f'Imported {config.LEGACY_REGISTRY} into MongoDB.', flush=True)
