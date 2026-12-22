"""Secrets in the Windows Credential Manager, readable only by this Windows user."""

import ctypes
from ctypes import wintypes

GENERIC = 1
PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.c_void_p),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_advapi32.CredWriteW.argtypes = (ctypes.POINTER(CREDENTIALW), wintypes.DWORD)
_advapi32.CredWriteW.restype = wintypes.BOOL
_advapi32.CredReadW.argtypes = (
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIALW)),
)
_advapi32.CredReadW.restype = wintypes.BOOL
_advapi32.CredDeleteW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
_advapi32.CredDeleteW.restype = wintypes.BOOL
_advapi32.CredFree.argtypes = (ctypes.c_void_p,)
_advapi32.CredFree.restype = None


def write(target, user, secret):
    """Save a secret under `target`, replacing any earlier one."""
    blob = ctypes.create_string_buffer(secret.encode("utf-16-le"))
    credential = CREDENTIALW(
        Type=GENERIC,
        TargetName=target,
        CredentialBlobSize=len(blob) - 1,  # without the NUL ctypes adds
        CredentialBlob=ctypes.cast(blob, ctypes.c_void_p),
        Persist=PERSIST_LOCAL_MACHINE,
        UserName=user,
    )
    if not _advapi32.CredWriteW(ctypes.byref(credential), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def read(target):
    """The secret saved under `target`, or None if there is none."""
    found = ctypes.POINTER(CREDENTIALW)()
    if not _advapi32.CredReadW(target, GENERIC, 0, ctypes.byref(found)):
        _raise_unless_missing()
        return None
    try:
        credential = found.contents
        return ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize).decode("utf-16-le")
    finally:
        _advapi32.CredFree(found)


def delete(target):
    """Remove the secret; False if there was none."""
    if _advapi32.CredDeleteW(target, GENERIC, 0):
        return True
    _raise_unless_missing()
    return False


def _raise_unless_missing():
    error = ctypes.get_last_error()
    if error != ERROR_NOT_FOUND:
        raise ctypes.WinError(error)
