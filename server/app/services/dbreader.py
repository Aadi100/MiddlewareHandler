"""Shows the tables inside a stored SQL Server backup, without SQL Server.

The reading is done by bcdb (https://github.com/StefanMaron/BusinessCentral.DbReader, MIT), a separate
program installed next to the server. A backup is unpacked to a private folder while it is being looked
at and removed after 15 idle minutes."""
import asyncio, json, os, shutil, time, zlib

from .. import config
from ..models import files
from . import vault

CACHE = config.STATE_DIR / 'dbview'
IDLE, TIMEOUT = 15 * 60, 120
MAX_DATABASE = 4 * 1024 ** 3        # unpacked
KEEP_FREE = 1024 ** 3               # never fill the disk further than this
MAX_ROWS, CELL = 5000, 300
_busy = asyncio.Lock()              # one reader at a time, so a small server is not overloaded


def clean(everything=False):
    """Removes unpacked copies nobody has looked at for a while."""
    for path in CACHE.glob('*.bak*'):
        try:
            if everything or time.time() - path.stat().st_mtime > IDLE:
                path.unlink()
        except OSError:
            pass                    # still in use (Windows); removed next time


def _room(written):
    if written > MAX_DATABASE:
        raise ValueError('This database is too big to open here. Download the backup instead.')
    if shutil.disk_usage(CACHE).free < KEEP_FREE:
        raise ValueError('The server disk is too full to open this backup.')


async def _unpack(ident):
    """The plain .bak of a stored backup."""
    if not await files.is_backup(ident):
        raise ValueError('This backup no longer exists.')
    _, _, stream, _ = await files.open_download(ident)
    CACHE.mkdir(mode=0o700, exist_ok=True)
    target = CACHE / f'{ident}.bak'
    if target.exists():
        os.utime(target)
        return target
    part, unzip, written, first = CACHE / f'{ident}.bak.part', None, 0, True
    try:
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_BINARY', 0), 0o600)
        with os.fdopen(fd, 'wb') as out:
            async for data in vault.unseal(stream):
                if first:
                    unzip, first = zlib.decompressobj(47) if data[:2] == b'\x1f\x8b' else None, False
                while data:
                    if unzip:
                        plain, data = unzip.decompress(data, 1 << 20), unzip.unconsumed_tail
                    else:
                        plain, data = data, b''
                    written += len(plain)
                    _room(written)
                    out.write(plain)
        if unzip and not unzip.eof:
            raise ValueError('This backup is incomplete.')
        os.replace(part, target)
    except zlib.error:
        raise ValueError('This backup is damaged.')
    finally:
        part.unlink(missing_ok=True)
    return target


async def _ask(ident, request):
    """One request to the reader. Returns its answer."""
    if not config.DB_TOOL.is_file():
        raise ValueError('The database reader is not installed on this server yet (see README, "Database viewer").')
    async with _busy:
        path = await _unpack(ident)
        env = {**os.environ, 'HOME': str(CACHE), 'DOTNET_BUNDLE_EXTRACT_BASE_DIR': str(CACHE / 'runtime')}
        process = await asyncio.create_subprocess_exec(
            str(config.DB_TOOL), 'serve', str(path), env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(process.communicate((json.dumps(request) + '\n').encode()), TIMEOUT)
        except asyncio.TimeoutError:
            raise ValueError('Reading this backup took too long.')
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    try:
        return json.loads(out.decode('utf-8-sig').strip().splitlines()[0])
    except (IndexError, ValueError):
        reason = err.decode('utf-8', 'replace').strip().splitlines()
        raise ValueError(f'This backup cannot be read. {reason[-1][:300] if reason else ""}'.strip())


def _value(value):
    """Long values are cut for the screen; very large numbers stay exact as text."""
    if isinstance(value, str) and len(value) > CELL:
        return value[:CELL] + '…'
    if type(value) is int and abs(value) > 2 ** 53:
        return str(value)
    return value


async def tables(ident):
    answer = await _ask(ident, {'cmd': 'tables'})
    if not answer.get('ok'):
        raise ValueError(answer.get('error', 'This backup cannot be read.'))
    return {'tables': [{'name': t['name'], 'company': t.get('company'), 'rows': t.get('rows')} for t in answer['tables']]}


async def rows(ident, table, company, limit):
    """The first rows of a table. Columns the reader cannot decode are left out and named."""
    request = {'cmd': 'read', 'table': table, 'top': max(1, min(int(limit), MAX_ROWS))}
    if company:
        request['company'] = company
    skipped, columns = [], None
    while True:
        answer = await _ask(ident, request)
        if answer.get('ok'):
            return {'columns': answer['headers'], 'rows': [[_value(v) for v in r] for r in answer['rows']], 'skipped': skipped}
        error = str(answer.get('error', ''))
        if error.startswith('ambiguous table '):
            raise ValueError(f'More than one table is called {table} (in different schemas), and the reader cannot tell them apart.')
        bad = error[len('column '):error.find(': type ')] if error.startswith('column ') and ': type ' in error else ''
        if not bad or len(skipped) >= 20:
            raise ValueError(error or 'This table cannot be read.')
        if columns is None:         # asking for a column that does not exist makes the reader list them all
            listing = str((await _ask(ident, {**request, 'select': '?'})).get('error', ''))
            columns = listing.split('available: ', 1)[1].split(', ') if 'available: ' in listing else []
        if bad not in columns:
            raise ValueError(error)
        columns.remove(bad)
        skipped.append(bad)
        if not columns:
            raise ValueError(error)
        request['select'] = ','.join(columns)
