"""Starts the server."""
import asyncio, sys

from pymongo.errors import PyMongoError

from . import config, database
from .router import handle
from .services import auth, vault


async def main():
    try:
        await database.setup()
        await auth.setup()
        vault.setup()
    except PyMongoError as e:
        sys.exit(f'Cannot use MongoDB at {config.MONGO_URI}: {e}')
    server = await asyncio.start_server(handle, config.HOST, config.PORT)
    print(f'MiddlewareHandler relay on {config.HOST}:{config.PORT}, database {config.MONGO_DB}', flush=True)
    async with server:
        await server.serve_forever()
