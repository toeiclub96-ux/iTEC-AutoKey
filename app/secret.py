"""Encrypts text with Windows DPAPI: only the same Windows user on the same computer can read it back."""
import base64
import ctypes
from ctypes import wintypes as w

NO_PROMPT = 1


class _Blob(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


_crypt = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel = ctypes.WinDLL("kernel32")
_kernel.LocalFree.argtypes = [ctypes.c_void_p]


def _run(function, data: bytes) -> bytes:
    source, result = _Blob(len(data), ctypes.create_string_buffer(data, len(data))), _Blob()
    if not function(ctypes.byref(source), None, None, None, None, NO_PROMPT, ctypes.byref(result)):
        raise OSError(ctypes.get_last_error(), "Windows could not encrypt or decrypt the saved login")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        _kernel.LocalFree(result.data)


def protect(text: str) -> str:
    return base64.b64encode(_run(_crypt.CryptProtectData, text.encode())).decode()


def unprotect(text: str) -> str:
    """Raises OSError when the text was saved by another user or computer."""
    return _run(_crypt.CryptUnprotectData, base64.b64decode(text)).decode()
