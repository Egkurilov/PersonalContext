"""Bounded internal batches; caller must supply a trusted classification context."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

from personalcontext.ingest.browser.ledger.current_policy import current_request
from personalcontext.ingest.browser.ledger.record import VisitResult
from personalcontext.ingest.browser.ledger.record import _record_browser as _record
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.ingest.ledger.expiry import matches_live
from personalcontext.ingest.ledger.record import Event
from personalcontext.ingest.visit.events import parse_events
from personalcontext.ingest.visit.parse import InvalidBatch
from personalcontext.ingest.visit.parse import parse as _parse
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.record import record_app
from personalcontext.ingest.windows.state import WindowsState
from personalcontext.ingest.windows.state_record import record_state
from personalcontext.jobs.capture_commit import submit_capture
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.capture_policy import CaptureRequest
from personalcontext.privacy.runtime.authorization import device_policy_allows
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext, valid_context


async def submit_visit_batch(writer: Writer, latch: CaptureLatch, token: object, device_id: object, raw: object,
                             context: SanitizerContext, *, origin: object = None,
                             clock: Callable[[], datetime] | None = None,
                             _deletion_gate: DeletionGate | None = None,
                             _capture_ticket: int | None = None, _reject_overload: bool = False,
                             _confirm_only: bool = False) -> list[VisitResult]:
    """Commit the batch atomically; no result is returned before durable commit."""
    try:
        values = _parse(raw)
    except InvalidBatch:
        token = device_id = raw = origin = None
        raise
    if type(_confirm_only) is not bool or (_confirm_only and _deletion_gate is None):
        raise ValueError("Invalid batch operation")
    if not values:
        return []
    events = parse_events(values, device_id)
    if not valid_context(context):
        return ["rejected"] * len(events)
    now = clock or (lambda: datetime.now(UTC))
    authorized: list[CaptureRequest] = []
    checked: list[Event] = []

    def allowed(connection: sqlite3.Connection, request: CaptureRequest) -> bool:
        return device_policy_allows(connection, token=token, device_id=device_id, request=request,
                                    latch=latch, origin=origin, clock=now)

    def execute(connection: sqlite3.Connection) -> list[VisitResult]:
        results: list[VisitResult] = []
        slots = _deletion_gate.available_slots(connection, required=len(events)) if _deletion_gate is not None and not _confirm_only else None
        for event in events:
            if event is None:
                results.append("rejected")
                continue
            if _deletion_gate is not None and _deletion_gate.blocks(event):
                results.append("rejected")
                continue
            request = CaptureRequest(event.source_id, event.consent_scope, event.policy_version,
                                     context.private, context.sensitivity)
            current = current_request(connection, request)
            outcome = None
            if current and allowed(connection, current):
                existing = slots is None or slots > 0 or connection.execute(
                    "SELECT 1 FROM events WHERE event_id=? OR (source_id=? AND source_event_key=?) LIMIT 1",
                    (event.event_id, event.source_id, event.source_event_key)).fetchone() is not None
                if existing:
                    kwargs = {"insert": False} if _confirm_only else {}
                    outcome = (record_state(connection, event, current, now, **kwargs) if isinstance(event, WindowsState)
                               else record_app(connection, event, current, context, latch, now, **kwargs) if isinstance(event, AppActive)
                               else _record(connection, event, current, context, latch, now, **kwargs))
                    if _confirm_only and outcome != "duplicate":
                        outcome = None
                    if outcome == "accepted" and slots is not None:
                        if slots <= 0:
                            raise RuntimeError("Deletion capacity unavailable")
                        slots -= 1
            results.append(outcome if outcome is not None else "rejected")
            if outcome is not None:
                assert current is not None
                authorized.append(current)
                checked.append(event)
        return results

    def validate(connection: sqlite3.Connection) -> bool:
        if _deletion_gate is not None:
            _deletion_gate.require_binding(connection)
        return (all(allowed(connection, item) for item in dict.fromkeys(authorized))
                and all(matches_live(connection, item, now) for item in checked)
                and all(allowed(connection, item) for item in dict.fromkeys(authorized)))

    def execute_readonly(connection: sqlite3.Connection) -> list[VisitResult]:
        if not _confirm_only:
            return execute(connection)
        if connection.execute("PRAGMA query_only").fetchone() != (0,):
            raise RuntimeError("Confirmation unavailable")
        connection.execute("PRAGMA query_only=ON")
        try:
            return execute(connection)
        finally:
            connection.execute("PRAGMA query_only=OFF")

    result = await submit_capture(writer, latch, execute_readonly, validate,
                                  guard=_deletion_gate.hold if _deletion_gate is not None else None,
                                  expected_ticket=_capture_ticket, _reject_overload=_reject_overload)
    return result if result is not None else ["rejected"] * len(events)
