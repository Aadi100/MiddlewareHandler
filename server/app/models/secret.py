"""The random value that signs login cookies."""
import secrets

from pymongo import ReturnDocument

from ..database import db


async def load():
    doc = await db.settings.find_one_and_update(
        {'_id': 'secret'}, {'$setOnInsert': {'value': secrets.token_hex(32)}},
        upsert=True, return_document=ReturnDocument.AFTER)
    return doc['value']
