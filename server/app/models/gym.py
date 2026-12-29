"""Gyms collection: {_id, name, created}."""
import time

from pymongo.errors import DuplicateKeyError

from ..database import db
from . import branch as branches
from .validators import details, display_name, slug


async def get(g):
    return await db.gyms.find_one({'_id': g})


async def all_gyms():
    return await db.gyms.find().sort('created').to_list()


async def create(name, data=None):
    extra = details(data or {})
    name = display_name(name)
    g = slug(name)
    if not g:
        raise ValueError('Enter a gym name using English letters or numbers.')
    try:
        await db.gyms.insert_one({'_id': g, 'name': name, **extra, 'created': time.time()})
    except DuplicateKeyError:
        raise ValueError('That gym already exists.')


async def rename(g, name):
    name = display_name(name)
    if not name:
        raise ValueError('Enter a name.')
    await db.gyms.update_one({'_id': g}, {'$set': {'name': name}})


async def set_details(g, data):
    if extra := details(data):
        await db.gyms.update_one({'_id': g}, {'$set': extra})


async def delete(g):
    await branches.delete_for_gym(g)
    await db.gyms.delete_one({'_id': g})
