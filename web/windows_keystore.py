"""Read generic credentials (username & password) from Windows Credential Manager."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass

CRED_TYPE_GENERIC = 1


class KeystoreError(RuntimeError):
    """Raised when a Windows Credential Manager entry cannot be read."""


@dataclass(frozen=True)
class KeystoreCredentials:
    """Username and password read from Windows Credential Manager."""

    target_name: str
    username: str
    password: str


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def _decode_credential_blob(raw_bytes: bytes) -> str:
    """Decode Windows CredentialBlob bytes (typically UTF-16LE, fallback UTF-8)."""
    if not raw_bytes:
        return ""
    if len(raw_bytes) % 2 == 0:
        try:
            decoded = raw_bytes.decode("utf-16-le")
            return decoded.rstrip("\x00")
        except UnicodeDecodeError:
            pass
    return raw_bytes.decode("utf-8", errors="replace").rstrip("\x00")


def read_windows_credential(target_name: str) -> KeystoreCredentials:
    """Read a Generic Credential by TargetName from Windows Credential Manager.

    Args:
        target_name: Exact target name as stored in Windows Credential Manager
            (Anmeldeinformationsverwaltung -> Generische Anmeldeinformationen).

    Returns:
        KeystoreCredentials containing target_name, username and password.

    Raises:
        KeystoreError: If the entry does not exist, cannot be read, or lacks username/password.
    """
    cleaned = target_name.strip()
    if not cleaned:
        raise KeystoreError("Keystore Name darf nicht leer sein.")
    if sys.platform != "win32":
        raise KeystoreError("Windows-Anmeldeinformationsverwaltung ist nur unter Windows verfügbar.")

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    cred_read = advapi32.CredReadW
    cred_read.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
    ]
    cred_read.restype = wintypes.BOOL

    cred_free = advapi32.CredFree
    cred_free.argtypes = [ctypes.c_void_p]
    cred_free.restype = None

    cred_ptr = ctypes.POINTER(_CREDENTIALW)()
    ok = cred_read(cleaned, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr))
    if not ok:
        err_code = ctypes.get_last_error()
        if err_code == 1168:  # ERROR_NOT_FOUND
            raise KeystoreError(
                f"Keystore-Eintrag '{cleaned}' nicht in der Windows-Anmeldeinformationsverwaltung gefunden."
            )
        raise KeystoreError(
            f"Keystore-Eintrag '{cleaned}' konnte nicht gelesen werden (Win32-Fehler {err_code})."
        )

    try:
        cred = cred_ptr.contents
        username = (cred.UserName or "").strip()
        blob_size = int(cred.CredentialBlobSize or 0)
        raw_blob = bytes(ctypes.string_at(cred.CredentialBlob, blob_size)) if blob_size > 0 and cred.CredentialBlob else b""
        password = _decode_credential_blob(raw_blob)
    finally:
        cred_free(cred_ptr)

    if not username or not password:
        raise KeystoreError(
            f"Keystore-Eintrag '{cleaned}' enthält keinen vollständigen Benutzername/Passwort-Eintrag."
        )

    return KeystoreCredentials(target_name=cleaned, username=username, password=password)
