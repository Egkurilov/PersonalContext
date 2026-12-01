"""Release partially acquired Windows startup resources in reverse order."""

import socket
from typing import Any

import win32api

from personalcontext.windows.instance_lock import InstanceLock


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
