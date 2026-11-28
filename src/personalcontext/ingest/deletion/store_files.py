"""Private new-file and replacement operations inside a held store guard."""

import os
import re
import uuid
from pathlib import Path
from typing import Any, cast


def require_single_link(path: Path) -> None:
    """Caller holds the directory guard and the validated file open for reading."""
    import win32con
    import win32file

    handle = win32file.CreateFile(str(path), win32con.GENERIC_READ, win32con.FILE_SHARE_READ, None,
                                  win32con.OPEN_EXISTING, win32file.FILE_FLAG_OPEN_REPARSE_POINT, None)
    try:
        info = win32file.GetFileInformationByHandle(int(handle))
        if info[0] & (win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY) or info[7] != 1:
            raise ValueError("Invalid deletion storage file")
    finally:
        handle.Close()


def _protect(path: Path) -> None:
    import win32api
    import win32con
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        owner = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    finally:
        cast(Any, token).Close()
    acl = win32security.ACL()
    for sid in (owner, win32security.CreateWellKnownSid(win32security.WinLocalSystemSid, None),
                win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid, None)):
        acl.AddAccessAllowedAce(win32security.ACL_REVISION, win32con.GENERIC_ALL, sid)
    win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
        None, None, acl, None)


def write_new(root: Path, name: str, value: bytes) -> None:
    """Caller holds protected_store; creation never overwrites an existing file."""
    if (not isinstance(name, str) or name not in {".initialized", "key.dpapi", "journal.bin", "checkpoint.dpapi"}
            and re.fullmatch(r"\.anchor-[0-9a-f]{32}\.tmp", name) is None or type(value) is not bytes):
        raise ValueError("Invalid deletion storage file")
    path = root / name
    with path.open("xb") as output:
        _protect(path)
        output.write(value)
        output.flush()
        os.fsync(output.fileno())


def replace_anchor(root: Path, value: bytes) -> None:
    """Flush a new protected file before replacing the anchor in the same directory."""
    name = ".anchor-" + uuid.uuid4().hex + ".tmp"
    temporary = root / name
    created = False
    try:
        write_new(root, name, value)
        created = True
        os.replace(temporary, root / "checkpoint.dpapi")
    finally:
        if created:
            temporary.unlink(missing_ok=True)
