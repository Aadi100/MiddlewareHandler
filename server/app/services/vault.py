"""Encrypts the passwords and API keys before they reach the database."""
import hashlib, os, secrets, struct

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .. import config

_box = _files = None
CHUNK = 262144


def setup():
    """The key file is created once. Without it the saved passwords cannot be read, so back it up."""
    global _box, _files
    if not config.RECORD_KEY.exists():
        fd = os.open(config.RECORD_KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(Fernet.generate_key())
    key = config.RECORD_KEY.read_bytes().strip()
    _box = Fernet(key)
    _files = AESGCM(hashlib.sha256(b'files:' + key).digest())


class Sealer:
    """Encrypts a file piece by piece: 8 random bytes, then [length][ciphertext] for each piece.
    The last piece is marked, so a cut-off file is noticed."""
    def __init__(self):
        self.prefix, self.count = secrets.token_bytes(8), 0

    def seal(self, data, last):
        nonce = self.prefix + struct.pack('>I', self.count)
        sealed = _files.encrypt(nonce, data, b'last' if last else b'more')
        head = self.prefix if not self.count else b''
        self.count += 1
        return head + struct.pack('>I', len(sealed)) + sealed


async def unseal(stream):
    """Yields the original pieces of a sealed file."""
    async def exact(size):
        data = b''
        while len(data) < size:
            more = await stream.read(size - len(data))
            if not more:
                raise ValueError('The stored file is incomplete.')
            data += more
        return data

    prefix, count = await exact(8), 0
    while True:
        size = struct.unpack('>I', await exact(4))[0]
        sealed, nonce = await exact(size), prefix + struct.pack('>I', count)
        for mark in (b'more', b'last'):
            try:
                data = _files.decrypt(nonce, sealed, mark)
                break
            except InvalidTag:
                data = None
        if data is None:
            raise ValueError('The stored file cannot be decrypted with this key.')
        yield data
        if mark == b'last':
            return
        count += 1


def lock(text):
    return _box.encrypt(text.encode()).decode() if text else ''


def unlock(token):
    if not token:
        return ''
    try:
        return _box.decrypt(token.encode()).decode()
    except InvalidToken:
        raise ValueError(f'Cannot read saved passwords: {config.RECORD_KEY.name} is not the key they were saved with.')
