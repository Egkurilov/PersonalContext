"""Hold both current and legacy Windows single-instance names."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import win32api
import win32event
import winerror

from personalcontext.windows.lifecycle import legacy_mutex_name, mutex_name

if TYPE_CHECKING:
    from _win32typing import PyHANDLE


@dataclass(frozen=True)
class InstanceLock:
    name: str
    legacy: PyHANDLE
    current: PyHANDLE

    def close(self) -> None:
        self.legacy.Close()
        self.current.Close()


def acquire_instance(data_dir: Path) -> InstanceLock | None:
    name = mutex_name(data_dir)
    legacy_name = legacy_mutex_name(data_dir)
    legacy = win32event.CreateMutex(None, False, legacy_name)  # type: ignore[arg-type]
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        legacy.Close()
        return None
    try:
        current = win32event.CreateMutex(None, False, name)  # type: ignore[arg-type]
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            current.Close()
            legacy.Close()
            return None
    except BaseException:
        legacy.Close()
        raise
    return InstanceLock(name, legacy, current)
