#!/usr/bin/env python3
"""Puts everything needed to rebuild the server into one password-protected zip and uploads it to Google Drive.

Run as root on the VPS (middleware-backup.timer does it once a day). Settings: /etc/middlewarehandler-backup.json
    {"password": "...", "remote": "gdrive:MiddlewareBackups", "keep": 7}

In the zip: db/ (every collection, so all records, files, backups and logs), record.key, config.json,
and the nginx and systemd files of this server. Get it back with restore.py."""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

import pyzipper
from bson.codec_options import CodecOptions
from bson.json_util import dumps
from bson.raw_bson import RawBSONDocument
from pymongo import MongoClient

APP = Path(__file__).resolve().parent.parent
SETTINGS = Path(os.environ.get('MH_BACKUP_SETTINGS', '/etc/middlewarehandler-backup.json'))
CONFIG = Path(os.environ.get('PB_CONFIG', APP / 'server' / 'config.json'))
STATE = Path(os.environ.get('MH_STATE', '/var/lib/middlewarehandler'))
RCLONE = json.loads(os.environ.get('MH_RCLONE', '["rclone"]'))       # replaced by the tests
SYSTEM_FILES = ['/etc/nginx/sites-available/zz-middlewarehandler.conf', '/etc/systemd/system/middlewarehandler.service']
NAME = re.compile(r'middleware-\d{8}-\d{6}\.zip')


def rclone(*args):
    done = subprocess.run([*RCLONE, *args], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f'rclone {args[0]} failed: {done.stderr.strip()[-600:]}')
    return done.stdout


def write_zip(target, password, config):
    db = MongoClient(config.get('mongoUri', 'mongodb://127.0.0.1:27017'), serverSelectionTimeoutMS=5000)[config.get('database', 'middlewarehandler')]
    db.client.admin.command('ping')
    # files.chunks goes last: a file is listed only after its pieces are saved, so every listed file is complete.
    names = sorted(db.list_collection_names(), key=lambda n: (n == 'files.chunks', n))
    raw = CodecOptions(document_class=RawBSONDocument)
    with pyzipper.AESZipFile(target, 'w', compression=pyzipper.ZIP_DEFLATED, compresslevel=1, encryption=pyzipper.WZ_AES) as z:
        z.setpassword(password.encode())
        for name in names:
            collection = db.get_collection(name, codec_options=raw)
            z.writestr(f'db/{name}.indexes.json', dumps(list(collection.list_indexes())))
            with z.open(f'db/{name}.bson', 'w', force_zip64=True) as out:     # same format as mongodump
                for doc in collection.find():
                    out.write(doc.raw)
        z.write(STATE / 'record.key', 'record.key')     # no backup without it: saved passwords could not be read
        z.write(CONFIG, 'config.json')
        for path in map(Path, SYSTEM_FILES):
            if path.exists():
                z.write(path, f'system/{path.name}')


def main():
    settings = json.loads(SETTINGS.read_text())
    password, remote, keep = settings.get('password', ''), settings['remote'].rstrip('/'), int(settings.get('keep', 7))
    if len(password) < 12:
        sys.exit(f'Set a "password" of at least 12 characters in {SETTINGS}.')
    name = time.strftime('middleware-%Y%m%d-%H%M%S.zip', time.gmtime())
    # /var/tmp is on disk. /tmp can be held in memory, which a large backup would fill.
    with tempfile.TemporaryDirectory(dir=os.environ.get('MH_TMP', '/var/tmp' if os.name == 'posix' else None)) as folder:
        target = Path(folder) / name
        write_zip(target, password, json.loads(CONFIG.read_text()))
        size = target.stat().st_size
        rclone('copyto', str(target), f'{remote}/{name}')
    # Only after a good upload, so a broken backup job never removes the copies that work.
    old = sorted(n for n in rclone('lsf', remote, '--files-only').split('\n') if NAME.fullmatch(n))[:-max(keep, 1)]
    for n in old:
        rclone('deletefile', f'{remote}/{n}', '--drive-use-trash=false')     # the trash also uses Drive space
    print(f'backup uploaded: {name}, {size / 1048576:.1f} MB; removed {len(old)} older', flush=True)


if __name__ == '__main__':
    main()
