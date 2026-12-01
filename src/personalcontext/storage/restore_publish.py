"""Publish a complete restored SQLite snapshot without replacing a target."""

import os
import uuid
from collections.abc import Callable
from pathlib import Path

from personalcontext.ingest.deletion.provision.directory import protected_directory
from personalcontext.ingest.deletion.store_files import _protect


def publish_snapshot(destination: Path, data: bytes, *, before_publish: Callable[[], None] | None = None) -> None:
    """Use a private same-volume file and an atomic, non-replacing NTFS link."""
    if (not isinstance(destination, Path) or type(data) is not bytes or not data or not destination.name
            or (before_publish is not None and not callable(before_publish))):
        raise ValueError("Invalid restore destination")
    destination = destination.absolute()
    with protected_directory(destination.parent) as parent:
        target = parent / destination.name
        temporary = parent / (".restore-" + uuid.uuid4().hex + ".tmp")
        import win32con
        import win32file

        handle = win32file.CreateFile(
            str(temporary), win32con.GENERIC_WRITE | win32con.DELETE,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
            None, win32con.CREATE_NEW, win32con.FILE_ATTRIBUTE_NORMAL | win32con.FILE_FLAG_DELETE_ON_CLOSE, None,
        )
        try:
            _protect(temporary)
            view = memoryview(data)
            offset = 0
            while offset < len(view):
                chunk = view[offset:offset + 1024 * 1024]
                code, written = win32file.WriteFile(int(handle), chunk)
                if code != 0 or not 0 < written <= len(chunk):
                    raise OSError("Restore write failed")
                offset += written
            win32file.FlushFileBuffers(int(handle))
            if before_publish is not None:
                before_publish()
            os.link(temporary, target)
        finally:
            handle.Close()
