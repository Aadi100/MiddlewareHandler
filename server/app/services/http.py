"""Tiny HTTP helpers on asyncio streams."""
import asyncio
from email.utils import formatdate

from .. import config


class Head:
    def __init__(self, raw):
        lines = raw.decode('latin-1').split('\r\n')
        self.first = lines[0]
        self.headers = [(k.strip(), v.strip()) for k, _, v in (l.partition(':') for l in lines[1:] if l)]

    def get(self, name, default=''):
        return next((v for k, v in self.headers if k.lower() == name), default)

    def count(self, name):
        return sum(k.lower() == name for k, _ in self.headers)

    def set(self, name, value=None):
        self.headers = [(k, v) for k, v in self.headers if k.lower() != name]
        if value is not None:
            self.headers.append((name, value))

    def bytes(self):
        return ('\r\n'.join([self.first] + [f'{k}: {v}' for k, v in self.headers]) + '\r\n\r\n').encode('latin-1')


def cookies(req):
    return [c.strip() for k, v in req.headers if k.lower() == 'cookie' for c in v.split(';') if c.strip()]


def public_url(label):
    return f'http://{label}.{config.BASE}:{config.PORT}/' if config.INSECURE else f'https://{label}.{config.BASE}/'


async def read_head(reader):
    return Head((await reader.readuntil(b'\r\n\r\n'))[:-4])


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (OSError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()


async def copy_exact(reader, writer, size):
    while size:
        data = await reader.read(min(size, 65536))
        if not data:
            raise ConnectionError('short body')
        writer.write(data)
        await writer.drain()
        size -= len(data)


async def copy_chunked(reader, writer):
    while True:
        line = await reader.readuntil(b'\r\n')
        size = int(line.split(b';')[0], 16)
        writer.write(line)
        if size == 0:
            while (line := await reader.readuntil(b'\r\n')) != b'\r\n':
                writer.write(line)
            writer.write(b'\r\n')
            return await writer.drain()
        await copy_exact(reader, writer, size + 2)


async def reply(writer, status, body='', headers=(), kind='text/html'):
    data = body.encode()
    lines = [f'HTTP/1.1 {status}', f'Content-Type: {kind}; charset=utf-8', 'Cache-Control: no-store',
             'X-Content-Type-Options: nosniff',
             f'Content-Length: {len(data)}', f'Date: {formatdate(usegmt=True)}', 'Connection: close', *[f'{k}: {v}' for k, v in headers]]
    writer.write(('\r\n'.join(lines) + '\r\n\r\n').encode('latin-1') + data)
    await writer.drain()
