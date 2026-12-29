#!/usr/bin/env python3
"""Puts a backup made by backup.py back on a server.

    systemctl stop middlewarehandler
    venv/bin/python deploy/restore.py middleware-YYYYMMDD-HHMMSS.zip
    systemctl start middlewarehandler

Restores the database, record.key and config.json. It asks for the backup password, and refuses to
touch a database that already has data unless --replace is given."""
import getpass, json, os, sys
from pathlib import Path

import pyzipper
from bson import decode_file_iter
from bson.codec_options import CodecOptions
from bson.json_util import loads
from bson.raw_bson import RawBSONDocument
from pymongo import MongoClient

APP = Path(__file__).resolve().parent.parent
CONFIG = Path(os.environ.get('PB_CONFIG', APP / 'server' / 'config.json'))
STATE = Path(os.environ.get('MH_STATE', '/var/lib/middlewarehandler'))


def keep_as(path, data, mode):
    """Writes the file; an existing one keeps its owner and permissions."""
    existed = path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if not existed:
        path.chmod(mode)
        if hasattr(os, 'chown'):     # the service must be able to read it, so give it its folder's owner
            os.chown(path, path.parent.stat().st_uid, path.parent.stat().st_gid)


def main():
    args = [a for a in sys.argv[1:] if a != '--replace']
    if len(args) != 1:
        sys.exit(__doc__)
    password = os.environ.get('MH_PASSWORD') or getpass.getpass('Backup password: ')
    with pyzipper.AESZipFile(args[0]) as z:
        z.setpassword(password.encode())
        try:
            config, key = z.read('config.json'), z.read('record.key')
        except RuntimeError:
            sys.exit('Wrong password.')
        settings = json.loads(config)
        db = MongoClient(settings.get('mongoUri', 'mongodb://127.0.0.1:27017'), serverSelectionTimeoutMS=5000)[settings.get('database', 'middlewarehandler')]
        names = [n[3:-5] for n in z.namelist() if n.startswith('db/') and n.endswith('.bson')]
        if '--replace' not in sys.argv and any(db[n].find_one() for n in db.list_collection_names()):
            sys.exit(f'The database "{db.name}" already has data. Run again with --replace to overwrite it.')
        for name in db.list_collection_names():
            db.drop_collection(name)
        for name in names:
            db.create_collection(name)
            batch, size = [], 0
            with z.open(f'db/{name}.bson') as source:
                for doc in decode_file_iter(source, CodecOptions(document_class=RawBSONDocument)):
                    batch.append(doc)
                    size += len(doc.raw)
                    if len(batch) >= 500 or size > 8 * 1024 * 1024:
                        db[name].insert_many(batch)
                        batch, size = [], 0
            if batch:
                db[name].insert_many(batch)
            for index in loads(z.read(f'db/{name}.indexes.json')):
                if index['name'] != '_id_':
                    options = {k: v for k, v in index.items() if k not in ('key', 'v', 'ns')}
                    db[name].create_index(list(index['key'].items()), **options)
            print(f'{name}: {db[name].count_documents({})}')
        keep_as(STATE / 'record.key', key, 0o600)
        keep_as(CONFIG, config, 0o640)
        for info in z.namelist():
            if info.startswith('system/'):
                keep_as(APP / 'restored-system-files' / info[7:], z.read(info), 0o600)
    print('Restored. nginx and systemd files of the old server are in restored-system-files/ to compare or copy.')


if __name__ == '__main__':
    main()
