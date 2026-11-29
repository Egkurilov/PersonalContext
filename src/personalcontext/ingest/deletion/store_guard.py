"""Hold a private Windows journal directory and a process-exclusive lock."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from personalcontext.ingest.deletion.provision.directory import protected_directory


@contextmanager
def protected_store(root: Path) -> Iterator[None]:
    """The caller must validate each data file and never run on a network volume."""
    with protected_directory(root) as resolved:
        lock = None
        try:
            import win32con
            import win32file

            lock = win32file.CreateFile(str(resolved / ".lock"), win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                                        0, None, win32con.OPEN_ALWAYS, win32file.FILE_FLAG_OPEN_REPARSE_POINT, None)
            info = win32file.GetFileInformationByHandle(int(lock))
            if info[0] & (win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY) or info[7] != 1:
                raise ValueError("Invalid lock")
        except Exception:  # noqa: BLE001 - never expose filesystem details
            if lock is not None:
                lock.Close()
            raise ValueError("Deletion storage unavailable") from None
        try:
            yield
        finally:
            lock.Close()
