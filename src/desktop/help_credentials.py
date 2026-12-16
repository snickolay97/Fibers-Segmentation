"""Machine-local, per-user generic credential. No file or environment fallback."""

import ctypes as ct
from ctypes import wintypes as wt
import os
import re

_TARGET = 'SoLoData/OpenAI/Help'
_GENERIC = 1
_LOCAL_MACHINE = 2
_NOT_FOUND = 1168


class _Credential(ct.Structure):
    _fields_ = [
        ('Flags', wt.DWORD), ('Type', wt.DWORD), ('TargetName', wt.LPWSTR),
        ('Comment', wt.LPWSTR), ('LastWritten', wt.FILETIME),
        ('CredentialBlobSize', wt.DWORD), ('CredentialBlob', ct.c_void_p),
        ('Persist', wt.DWORD), ('AttributeCount', wt.DWORD),
        ('Attributes', ct.c_void_p), ('TargetAlias', wt.LPWSTR), ('UserName', wt.LPWSTR),
    ]


def _api():
    if os.name != 'nt':
        raise OSError('Windows Credential Manager unavailable')
    api = ct.WinDLL('advapi32.dll', use_last_error=True)
    pointer = ct.POINTER(_Credential)
    api.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.POINTER(pointer)]
    api.CredWriteW.argtypes = [pointer, wt.DWORD]
    api.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
    api.CredFree.argtypes = [ct.c_void_p]
    api.CredFree.restype = None
    return api


def save_key(key):
    if not re.fullmatch(r'sk-[A-Za-z0-9_-]{16,509}', key) or key.startswith('sk-admin-'):
        raise ValueError('Expected a project key')
    api = _api()
    blob = ct.create_string_buffer(key.encode('ascii'))
    credential = _Credential(Type=_GENERIC, TargetName=_TARGET, UserName='OpenAI',
                             Persist=_LOCAL_MACHINE, CredentialBlobSize=len(key),
                             CredentialBlob=ct.addressof(blob))
    try:
        if not api.CredWriteW(ct.byref(credential), 0):
            raise ct.WinError(ct.get_last_error())
    finally:
        ct.memset(blob, 0, len(blob))


def read_key(*, presence_only=False):
    api = _api()
    pointer = ct.POINTER(_Credential)()
    if not api.CredReadW(_TARGET, _GENERIC, 0, ct.byref(pointer)):
        error = ct.get_last_error()
        if error == _NOT_FOUND:
            return None
        raise ct.WinError(error)
    try:
        if presence_only:
            return True
        row = pointer.contents
        return ct.string_at(row.CredentialBlob, row.CredentialBlobSize).decode('ascii')
    finally:
        api.CredFree(pointer)


def delete_key():
    api = _api()
    if not api.CredDeleteW(_TARGET, _GENERIC, 0):
        error = ct.get_last_error()
        if error != _NOT_FOUND:
            raise ct.WinError(error)
