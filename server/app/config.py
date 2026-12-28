"""Settings from config.json."""
import json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG_FILE = Path(os.environ.get('PB_CONFIG', ROOT / 'config.json'))
cfg = json.loads(CFG_FILE.read_text())

PASSWORD = cfg.get('password', '')
if len(PASSWORD) < 10 or PASSWORD.startswith('CHANGE'):
    sys.exit(f'Set "password" in {CFG_FILE} (at least 10 characters).')
BASE = cfg.get('domain', '').lower()
if not BASE or BASE.endswith('yourdomain.com'):
    sys.exit(f'Set "domain" in {CFG_FILE}.')
PORT, HOST = cfg.get('port', 8765), cfg.get('host', '127.0.0.1')
INSECURE = cfg.get('insecureCookie', False)  # local testing only
MONGO_URI = cfg.get('mongoUri', 'mongodb://127.0.0.1:27017')
MONGO_DB = cfg.get('database', 'middlewarehandler')
COOKIE, TTL = 'pb_session', 7 * 24 * 3600

# Data file of the version without a database. Imported once if the database is empty.
STATE_DIR = Path(os.environ.get('STATE_DIRECTORY', ROOT))
LEGACY_REGISTRY = STATE_DIR / 'registry.json'

RECORD_KEY = STATE_DIR / 'record.key'       # decrypts the saved passwords
# Optional program that reads stored SQL backups for the database viewer.
DB_TOOL = Path(cfg.get('dbTool') or ROOT / 'tools' / ('bcdb.exe' if os.name == 'nt' else 'bcdb'))
RESEND_URL = cfg.get('resendUrl', 'https://api.resend.com/emails')
MAX_UPLOAD = cfg.get('maxUploadMB', 500) * 1024 * 1024
