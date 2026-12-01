"""Dormant, fail-closed input-desktop prerequisite; never collects activity."""

import ctypes
from typing import Any

from personalcontext.windows.session_guard.session import _supported_system


def _user32() -> Any:
    loader = getattr(ctypes, "WinDLL")  # noqa: B009 - unavailable on non-Windows test hosts
    return loader("user32", use_last_error=True)


def input_desktop_is_default() -> bool:
    """Check only the input desktop name; a True result never authorizes capture."""
    try:
        if not _supported_system():
            return False
        user = _user32()
        user.OpenInputDesktop.argtypes = [ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32]
        user.OpenInputDesktop.restype = ctypes.c_void_p
        user.GetUserObjectInformationW.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p,
                                                   ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        user.GetUserObjectInformationW.restype = ctypes.c_int32
        user.CloseDesktop.argtypes = [ctypes.c_void_p]
        user.CloseDesktop.restype = ctypes.c_int32
        handle = user.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS; never inherited.
        if not handle:
            return False
        try:
            buffer = ctypes.create_unicode_buffer(64)
            size = ctypes.c_uint32()
            valid = user.GetUserObjectInformationW(handle, 2, buffer, ctypes.sizeof(buffer), ctypes.byref(size))
            matches = bool(valid and size.value == 8 * ctypes.sizeof(ctypes.c_wchar) and buffer.value == "Default")
            if matches:
                active, length = ctypes.c_int32(), ctypes.c_uint32()
                valid = user.GetUserObjectInformationW(handle, 6, ctypes.byref(active), ctypes.sizeof(active), ctypes.byref(length))
                matches = bool(valid and length.value == ctypes.sizeof(active) and active.value == 1)
        finally:
            closed = user.CloseDesktop(handle)
        return bool(matches and closed)
    except Exception:  # noqa: BLE001 - any OS or ABI error denies without disclosing native state
        return False
