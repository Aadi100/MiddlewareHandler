"""Starts the agent."""
import asyncio

from .controllers import panel_controller
from .models import settings
from .services import tunnel


async def main():
    server = await asyncio.start_server(panel_controller.handle, '127.0.0.1', panel_controller.PANEL_PORT)
    print(f'MiddlewareHandler panel: http://localhost:{panel_controller.PANEL_PORT}', flush=True)
    if settings.cfg['enabled']:
        try:
            tunnel.start()
        except ValueError as e:
            print(e, flush=True)
    async with server:
        await server.serve_forever()
