"""Hold a private Windows journal directory and a process-exclusive lock."""

import os
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, cast

from personalcontext.network.ancestor_acl import check_ancestors


@contextmanager
def protected_store(root: Path) -> Iterator[None]:
    """The caller must validate each data file and never run on a network volume."""
    stack = ExitStack()
    try:
        if sys.platform != "win32" or not isinstance(root, Path) or not root.is_absolute():
            raise ValueError("Unsupported storage")
        import win32api
        import win32con
        import win32file
        import win32security

        base = root.absolute()
        handle = win32file.CreateFile(str(base), win32con.READ_CONTROL | 0x80,
                                      win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE, None,
                                      win32con.OPEN_EXISTING,
                                      win32file.FILE_FLAG_BACKUP_SEMANTICS | win32file.FILE_FLAG_OPEN_REPARSE_POINT, None)
        stack.callback(handle.Close)
        attributes = win32file.GetFileInformationByHandle(int(handle))[0]
        if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT or not attributes & win32con.FILE_ATTRIBUTE_DIRECTORY:
            raise ValueError("Invalid directory")
        resolved = base.resolve(strict=True)
        drive, _ = os.path.splitdrive(str(resolved))
        if (len(drive) != 2 or drive[1] != ":" or win32file.GetDriveType(drive + "\\") != win32file.DRIVE_FIXED
                or win32api.GetVolumeInformation(drive + "\\")[4].upper() != "NTFS"):
            raise ValueError("Invalid volume")
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
        stack.callback(cast(Any, token).Close)
        owner = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        trusted = {win32security.ConvertSidToStringSid(owner), "S-1-5-18", "S-1-5-32-544", "S-1-3-4"}
        descriptor = win32security.GetSecurityInfo(int(handle), win32security.SE_FILE_OBJECT,
                     win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION)
        owner_sid = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())
        if owner_sid not in trusted - {"S-1-3-4"}:
            raise ValueError("Invalid owner")
        acl = descriptor.GetSecurityDescriptorDacl()
        if acl is None:
            raise ValueError("Invalid ACL")
        for index in range(acl.GetAceCount()):
            ace = acl.GetAce(index)
            if ace[0][0] not in (win32security.ACCESS_ALLOWED_ACE_TYPE, win32security.ACCESS_DENIED_ACE_TYPE):
                raise ValueError("Invalid ACL")
            if ace[0][0] == win32security.ACCESS_ALLOWED_ACE_TYPE and win32security.ConvertSidToStringSid(ace[2]) not in trusted:
                raise ValueError("Invalid ACL")
        check_ancestors(resolved, trusted)
        lock = win32file.CreateFile(str(resolved / ".lock"), win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                                    0, None, win32con.OPEN_ALWAYS, win32file.FILE_FLAG_OPEN_REPARSE_POINT, None)
        stack.callback(lock.Close)
        info = win32file.GetFileInformationByHandle(int(lock))
        if info[0] & (win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY) or info[7] != 1:
            raise ValueError("Invalid lock")
    except Exception:  # noqa: BLE001 - never expose filesystem details
        stack.close()
        raise ValueError("Deletion storage unavailable") from None
    try:
        yield
    finally:
        stack.close()
