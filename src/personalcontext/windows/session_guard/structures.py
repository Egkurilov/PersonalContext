"""Fixed-width Windows x64 WTSINFOEX layout; no user strings are read."""

import ctypes


class SessionLevel1(ctypes.Structure):
    _fields_ = [
        ("session_id", ctypes.c_uint32), ("state", ctypes.c_int32), ("flags", ctypes.c_int32),
        ("station", ctypes.c_uint16 * 33), ("user", ctypes.c_uint16 * 21), ("domain", ctypes.c_uint16 * 18),
        ("logon", ctypes.c_int64), ("connect", ctypes.c_int64), ("disconnect", ctypes.c_int64),
        ("last_input", ctypes.c_int64), ("current", ctypes.c_int64),
        ("incoming_bytes", ctypes.c_uint32), ("outgoing_bytes", ctypes.c_uint32),
        ("incoming_frames", ctypes.c_uint32), ("outgoing_frames", ctypes.c_uint32),
        ("incoming_compressed", ctypes.c_uint32), ("outgoing_compressed", ctypes.c_uint32),
    ]


class SessionInfo(ctypes.Structure):
    _fields_ = [("level", ctypes.c_uint32), ("data", SessionLevel1)]


def session_is_unlocked(address: int, size: int, expected_session: int) -> bool:
    if (type(address) is not int or address <= 0 or type(size) is not int or size < ctypes.sizeof(SessionInfo)
            or type(expected_session) is not int or not 1 <= expected_session < 2**32 - 1):
        return False
    info = ctypes.cast(address, ctypes.POINTER(SessionInfo)).contents
    return bool(info.level == 1 and info.data.session_id == expected_session
                and info.data.state == 0 and info.data.flags == 1)
