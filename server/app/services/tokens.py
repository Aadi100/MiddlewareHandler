"""Short-lived JSON Web Tokens (HS256) for the desktop apps.

An app sends its long-lived app key only to /api/v1/token and uses the token it gets for everything else.
A token stops working after an hour, or at once when the branch's app key is replaced or turned off."""
import base64, hashlib, hmac, json, time

from ..models import branch as branches, secret

LIFETIME = 3600
_key = b''


def _encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


# The only header ever issued or accepted, so a token cannot choose how it is checked.
HEADER = _encode(b'{"alg":"HS256","typ":"JWT"}')


async def setup():
    global _key
    _key = hashlib.sha256(f'jwt|{await secret.load()}'.encode()).digest()


def _sign(signed):
    return _encode(hmac.new(_key, signed.encode(), 'sha256').digest())


async def issue(bid):
    """A token for this branch. Its expiry is in epoch seconds."""
    now = int(time.time())
    branch = await branches.get(*bid)
    claims = {'sub': '/'.join(bid), 'kid': branch['appkeyhash'][:16], 'iat': now, 'exp': now + LIFETIME}
    signed = f'{HEADER}.{_encode(json.dumps(claims, separators=(",", ":")).encode())}'
    return {'token': f'{signed}.{_sign(signed)}', 'tokenType': 'Bearer', 'expiresIn': LIFETIME, 'expiresAt': claims['exp']}


async def verify(token):
    """(gym, branch) of a good token, else None."""
    parts = token.split('.')
    if len(parts) != 3 or parts[0] != HEADER or not token.isascii() \
            or not hmac.compare_digest(parts[2], _sign(f'{parts[0]}.{parts[1]}')):
        return None
    claims = json.loads(base64.urlsafe_b64decode(parts[1] + '=' * (-len(parts[1]) % 4)))   # signed by us
    if claims['exp'] <= time.time():
        return None
    gym, _, name = claims['sub'].partition('/')
    branch = await branches.get(gym, name)
    return (gym, name) if branch and branch.get('appkeyhash', '')[:16] == claims['kid'] else None
