"""Password check, signed session cookie and login rate limit."""
import base64, hashlib, hmac, time

from .. import config
from ..models import secret
from .http import cookies

_key = b''
_fails = {}             # ip -> (count, expires)


async def setup():
    global _key
    _key = hashlib.sha256(f'{await secret.load()}|{config.PASSWORD}'.encode()).digest()


def _sign(value):
    return base64.urlsafe_b64encode(hmac.new(_key, value.encode(), 'sha256').digest()).decode().rstrip('=')


def _same(a, b):
    return hmac.compare_digest(a.encode('utf-8', 'replace'), b.encode('utf-8', 'replace'))


def logged_in(req):
    for c in cookies(req):
        if c.startswith(config.COOKIE + '='):
            exp, _, sig = c[len(config.COOKIE) + 1:].partition('.')
            if sig and _same(sig, _sign(exp)) and exp.isdigit() and int(exp) > time.time():
                return True
    return False


def blocked(ip):
    count, until = _fails.get(ip, (0, 0))
    return until >= time.time() and count >= 5


def check_password(ip, password):
    count, until = _fails.get(ip, (0, 0))
    if until < time.time():
        count, until = 0, time.time() + 600
    if not _same(password, config.PASSWORD):
        _fails[ip] = (count + 1, until)
        return False
    _fails.pop(ip, None)
    return True


def session_cookie():
    exp = str(int(time.time()) + config.TTL)
    secure = '' if config.INSECURE else ' Secure;'
    return (f'{config.COOKIE}={exp}.{_sign(exp)}; HttpOnly;{secure} SameSite=Lax; '
            f'Domain={config.BASE}; Path=/; Max-Age={config.TTL}')


def expired_cookie():
    return f'{config.COOKIE}=; Domain={config.BASE}; Path=/; Max-Age=0'
