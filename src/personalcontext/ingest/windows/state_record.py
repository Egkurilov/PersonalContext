"""Record already classified state metadata under the existing policy gate."""

import sqlite3
from collections.abc import Callable
from datetime import datetime

from personalcontext.ingest.ledger.record import (
    VisitResult,
    preflight,
    record_sanitized,
)
from personalcontext.ingest.windows.state import WindowsState
from personalcontext.privacy.capture_policy import CaptureRequest


def record_state(connection: sqlite3.Connection, event: WindowsState, request: CaptureRequest,
                 clock: Callable[[], datetime], *, insert: bool = True) -> VisitResult | None:
    info = preflight(connection, event, "windows", clock)
    return record_sanitized(connection, event, request, {}, *info, insert=insert) if info else None
