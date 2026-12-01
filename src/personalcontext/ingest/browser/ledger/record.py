"""Prepare browser metadata before an atomic ledger write."""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlsplit

from personalcontext.ingest.active.model import WebActive
from personalcontext.ingest.ledger.record import (
    VisitResult,
    preflight,
    record_sanitized,
)
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.privacy.capture_policy import CaptureRequest
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.transaction import prepare_web

__all__ = ["VisitResult", "_record_browser"]


def _record_browser(connection: sqlite3.Connection, event: WebVisit | WebActive | MediaPlay, request: CaptureRequest,
                    context: SanitizerContext, latch: CaptureLatch, clock: Callable[[], datetime], *,
                    insert: bool = True) -> VisitResult | None:
    info = preflight(connection, event, "browser", clock)
    if info is None:
        return None
    safe = prepare_web(connection, request, context, {"url": event.payload.url, "title": event.payload.title},
                       latch=latch, clock=clock)
    if safe is None or urlsplit(safe.url).hostname != event.payload.domain:
        return None
    payload: dict[str, str | bool | None] = {"domain": event.payload.domain, "url": safe.url, "title": safe.title}
    if isinstance(event, (WebActive, MediaPlay)):
        payload["foreground"] = True
    if isinstance(event, MediaPlay):
        payload.update(media_id=event.payload.media_id, author=event.payload.author)
    return record_sanitized(connection, event, request, payload, *info, insert=insert)
