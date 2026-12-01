"""Prepare classified Windows metadata before the shared atomic ledger write."""

import sqlite3
from collections.abc import Callable
from datetime import datetime

from personalcontext.ingest.ledger.record import (
    VisitResult,
    preflight,
    record_sanitized,
)
from personalcontext.ingest.windows.model import AppActive
from personalcontext.privacy.capture_policy import CaptureRequest
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.transaction import prepare_app


def record_app(connection: sqlite3.Connection, event: AppActive, request: CaptureRequest,
               context: SanitizerContext, latch: CaptureLatch, clock: Callable[[], datetime], *,
               insert: bool = True) -> VisitResult | None:
    info = preflight(connection, event, "windows", clock)
    if info is None:
        return None
    safe = prepare_app(connection, request, context, {"app": event.payload.app, "title": event.payload.title},
                       latch=latch, clock=clock)
    return record_sanitized(connection, event, request, {"app": safe.app, "title": safe.title}, *info, insert=insert) if safe else None
