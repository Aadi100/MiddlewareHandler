"""Connections that branch laptops open to the server."""
import asyncio, json
from urllib.parse import parse_qs

from pymongo.errors import PyMongoError

from ..models import branch as branches
from ..services import hub
from ..services.http import reply


async def serve_control(bid, reader, writer):
    if bid in hub.controls:
        hub.controls[bid].close()
    hub.controls[bid] = writer
    print('online', bid, flush=True)
    try:
        await hub.push_config(bid)
        while line := await asyncio.wait_for(reader.readline(), 45):
            msg = json.loads(line)
            if msg['type'] == 'hello':
                await branches.set_subnet(*bid, msg['subnet'])
            elif msg['type'] == 'ping':
                await hub.send(writer, {'type': 'pong'})
            elif msg['type'] == 'scan':
                owner, future = hub.scans.get(msg['id'], (None, None))
                if owner == bid and not future.done():
                    future.set_result([str(ip) for ip in msg['found']][:254])
    except (OSError, ValueError, KeyError, TypeError, asyncio.TimeoutError, PyMongoError):
        pass
    finally:
        writer.close()
        if hub.controls.get(bid) is writer:
            del hub.controls[bid]
            hub.drop_spares(bid)
            print('offline', bid, flush=True)


async def handle(req, parts, reader, writer):
    bid = await branches.find_by_key(req.get('authorization').removeprefix('Bearer '))
    if not bid:
        return await reply(writer, '401 Unauthorized')
    writer.write(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n')
    await writer.drain()
    if parts.path == '/_tunnel/control':
        return await serve_control(bid, reader, writer)
    query = parse_qs(parts.query)
    if 'spare' in query:
        return await hub.keep_spare(bid, reader, writer)
    owner, future = hub.pending.get(query.get('id', [''])[0], (None, None))
    if owner != bid or future.done():      # a branch can only answer its own requests
        return
    done = asyncio.get_running_loop().create_future()
    future.set_result((reader, writer, done))
    await done
