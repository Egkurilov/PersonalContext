"""A fail-closed WTS check; it does not collect activity or start an adapter."""

import ctypes
import sys
from typing import Any

from personalcontext.windows.session_guard.structures import session_is_unlocked


def _supported_system() -> bool:
    version = getattr(sys, "getwindowsversion", None)
    return bool(sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) == 8 and version is not None
                and version().major >= 10 and version().build >= 22000)


def _libraries() -> tuple[Any, Any]:
    loader = getattr(ctypes, "WinDLL")  # noqa: B009 - unavailable on non-Windows test hosts
    return loader("kernel32", use_last_error=True), loader("wtsapi32", use_last_error=True)


def current_session_unlocked() -> bool:
    """Check only this process's active, unlocked session; unknown always denies."""
    try:
        if not _supported_system():
            return False
        kernel, wts = _libraries()
        kernel.GetCurrentProcessId.argtypes, kernel.GetCurrentProcessId.restype = [], ctypes.c_uint32
        kernel.ProcessIdToSessionId.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        kernel.ProcessIdToSessionId.restype = ctypes.c_int32
        wts.WTSQuerySessionInformationW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32,
                                                    ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32)]
        wts.WTSQuerySessionInformationW.restype = ctypes.c_int32
        wts.WTSFreeMemory.argtypes, wts.WTSFreeMemory.restype = [ctypes.c_void_p], None
        own_session = ctypes.c_uint32()
        if not kernel.ProcessIdToSessionId(kernel.GetCurrentProcessId(), ctypes.byref(own_session)):
            return False
        buffer, size = ctypes.c_void_p(), ctypes.c_uint32()
        try:
            ok = wts.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(buffer), ctypes.byref(size))
            return bool(ok and buffer.value and session_is_unlocked(buffer.value, size.value, own_session.value))
        finally:
            if buffer.value:
                wts.WTSFreeMemory(buffer)
    except Exception:  # noqa: BLE001 - any OS or ABI failure denies without exposing session data
        return False
