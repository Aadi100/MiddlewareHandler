"""Encrypts the passwords and API keys before they reach the database."""
import os

from cryptography.fernet import Fernet, InvalidToken

from .. import config

_box = None


def setup():
    """The key file is created once. Without it the saved passwords cannot be read, so back it up."""
    global _box
    if not config.RECORD_KEY.exists():
        fd = os.open(config.RECORD_KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(Fernet.generate_key())
    _box = Fernet(config.RECORD_KEY.read_bytes().strip())


def lock(text):
    return _box.encrypt(text.encode()).decode() if text else ''


def unlock(token):
    if not token:
        return ''
    try:
        return _box.decrypt(token.encode()).decode()
    except InvalidToken:
        raise ValueError(f'Cannot read saved passwords: {config.RECORD_KEY.name} is not the key they were saved with.')
