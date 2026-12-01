"""Internal Windows interval writer; no OS collector or ingress is connected."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

from pydantic import ValidationError

from personalcontext.ingest.browser.ledger.current_policy import current_request
from personalcontext.ingest.ledger.expiry import matches_live
from personalcontext.ingest.ledger.record import VisitResult
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.record import record_app
from personalcontext.jobs.capture_commit import submit_capture
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.capture_policy import CaptureRequest
from personalcontext.privacy.runtime.authorization import device_policy_allows
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext, valid_context


async def submit_app_active(writer: Writer, latch: CaptureLatch, token: object, device_id: object, value: object,
                            context: SanitizerContext, *, origin: object = None,
                            clock: Callable[[], datetime] | None = None) -> VisitResult:
    """Foreground and privacy classification must come from a verified OS adapter."""
    if type(value) is not dict:
        return "rejected"
    try:
        event = AppActive.model_validate(value)
    except (ValidationError, ValueError, TypeError):
        return "rejected"
    if event.device_id != device_id or not valid_context(context):
        return "rejected"
    now = clock or (lambda: datetime.now(UTC))
    request = CaptureRequest(event.source_id, event.consent_scope, event.policy_version, context.private, context.sensitivity)
    checked: list[AppActive] = []

    def authorize(connection: sqlite3.Connection) -> bool:
        current = current_request(connection, request)
        def valid() -> bool:
            return current is not None and device_policy_allows(connection, token=token, device_id=device_id,
                                                                  request=current, latch=latch, origin=origin, clock=now)
        return valid() and all(matches_live(connection, item, now) for item in checked) and (not checked or valid())

    def record(connection: sqlite3.Connection) -> VisitResult | None:
        current = current_request(connection, request)
        result = record_app(connection, event, current, context, latch, now) if current else None
        if result is not None:
            checked.append(event)
        return result

    result: VisitResult | None = await submit_capture(writer, latch, record, authorize)
    return result if result is not None else "rejected"
