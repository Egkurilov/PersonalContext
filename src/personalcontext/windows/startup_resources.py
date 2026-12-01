"""Release partially acquired Windows startup resources in reverse order."""

import socket
from typing import Any

import pywintypes
import win32api
import win32event

from personalcontext.windows.instance_lock import InstanceLock


def create_stop_event(name: str) -> Any:
    try:
        return win32event.CreateEvent(None, True, False, name + "-stop")
    except pywintypes.error:
        raise OSError("Unable to create shutdown event") from None


def close_startup_resources(listener: socket.socket | None, event: Any, lock: InstanceLock) -> None:
    try:
        if listener is not None:
            listener.close()
    finally:
        try:
            if event is not None:
                win32api.CloseHandle(event)
        finally:
            lock.close()
