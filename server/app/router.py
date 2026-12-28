"""Sends each request to its controller."""
import asyncio
from urllib.parse import urlsplit

from pymongo.errors import PyMongoError

from . import config
from .controllers import admin_controller, app_controller, auth_controller, proxy_controller, tunnel_controller
from .services import auth
from .services.http import read_head, reply
from .views import render


async def route(req, reader, writer):
    method, url, _ = req.first.split(' ', 2)
    parts = urlsplit(url)
    host = req.get('host').lower().split(':')[0]
    upgrade = bool(req.get('upgrade'))
    base = config.BASE

    if parts.path.startswith('/_tunnel/'):
        return await tunnel_controller.handle(req, parts, reader, writer)
    # The desktop apps sign in with their own key, not with the dashboard password.
    if parts.path.startswith('/api/v1/') and not host.endswith('.' + base):     # device addresses keep their own /api
        return await app_controller.handle(req, method, parts, reader, writer)
    if parts.path == '/_pb/login' and method == 'POST':
        return await auth_controller.login(req, reader, writer)
    if parts.path == '/_pb/logout':
        return await auth_controller.logout(writer)
    if not auth.logged_in(req):
        return await reply(writer, '401 Unauthorized', render.login())

    if host == base:
        if parts.path.startswith('/_pb/api/'):
            return await admin_controller.api(req, method, parts.path, reader, writer)
        if parts.path in ('/_pb/files', '/_pb/import/read') or parts.path.startswith('/_pb/files/'):
            return await admin_controller.file_request(req, method, parts, reader, writer)
        return await admin_controller.page(parts, writer)

    found = await proxy_controller.resolve(host[:-len(base) - 1]) if host.endswith('.' + base) else None
    if not found:
        return await reply(writer, '404 Not Found', render.unknown_device())
    # Block other websites from opening a socket with your cookie.
    if upgrade and req.get('origin') and urlsplit(req.get('origin')).netloc.lower() != req.get('host').lower():
        return await reply(writer, '403 Forbidden')
    await proxy_controller.forward(req, found, upgrade, reader, writer)


async def handle(reader, writer):
    try:
        req = await asyncio.wait_for(read_head(reader), 30)
        await route(req, reader, writer)
    except PyMongoError as e:
        print(f'database: {e}', flush=True)
        try:
            await reply(writer, '503 Service Unavailable', 'Database not available.')
        except OSError:
            pass
    except (OSError, ValueError, IndexError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        writer.close()
