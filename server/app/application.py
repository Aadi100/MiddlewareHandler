"""Starts the server."""
import asyncio, sys

from pymongo.errors import PyMongoError

from . import config, database
from .models import files
from .router import handle
from .services import auth, tokens, updates, vault


async def cleanup():
    """Old logs are removed when the server starts and then every few minutes."""
    while True:
        try:
            await updates.daily()       # looks for new middleware versions once every 24 hours
            if count := await files.delete_old_logs():
                print(f'removed {count} old logs, keeping {files.KEEP_LOG_DAYS} days per PC', flush=True)
        except PyMongoError as e:
            print(f'cleanup: {e}', flush=True)
        await asyncio.sleep(300)


async def main():
    try:
        await database.setup()
        await auth.setup()
        await tokens.setup()
        await files.share_setup_files()
        vault.setup()
    except PyMongoError as e:
        sys.exit(f'Cannot use MongoDB at {config.MONGO_URI}: {e}')
    server = await asyncio.start_server(handle, config.HOST, config.PORT)
    print(f'MiddlewareHandler relay on {config.HOST}:{config.PORT}, database {config.MONGO_DB}', flush=True)
    async with server:
        cleaner = asyncio.create_task(cleanup())      # kept, so the task is not garbage collected
        await server.serve_forever()
