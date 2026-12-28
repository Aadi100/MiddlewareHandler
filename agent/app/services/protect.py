"""Encrypts the branch key with Windows DPAPI. Only the account that saved it (the agent's service) can read it."""
import base64, ctypes, sys

AVAILABLE = sys.platform == 'win32'
NO_UI, THIS_MACHINE = 0x1, 0x4


class _Blob(ctypes.Structure):
    _fields_ = [('size', ctypes.c_ulong), ('data', ctypes.POINTER(ctypes.c_char))]


def _call(function, data, flags):
    crypt32, kernel32 = ctypes.WinDLL('crypt32', use_last_error=True), ctypes.WinDLL('kernel32')
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(data, len(data))
    source, result = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), _Blob()
    if not getattr(crypt32, function)(ctypes.byref(source), None, None, None, None, flags, ctypes.byref(result)):
        raise OSError(ctypes.get_last_error(), f'{function} failed')
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


def lock(text):
    try:
        data = _call('CryptProtectData', text.encode(), NO_UI)
    except OSError:     # an account without its own key store: tie it to this computer instead
        data = _call('CryptProtectData', text.encode(), NO_UI | THIS_MACHINE)
    return base64.b64encode(data).decode()


def unlock(token):
    return _call('CryptUnprotectData', base64.b64decode(token), NO_UI).decode()
