"""Internal guarded retry of a failed event job; no HTTP or UI entrypoint."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from personalcontext.audit.record import record_audit
from personalcontext.auth.owner_sessions import authorize_mutation
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.capture_commit import submit_capture
from personalcontext.jobs.event_guard.policy import event_allowed
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext, valid_context


async def retry_failed_event(writer: Writer, latch: CaptureLatch, event_id: str, owner: object, csrf: object,
                             context: SanitizerContext, *, root: Path,
                             clock: Callable[[], datetime] | None = None) -> bool | None:
    """Caller must supply independently trusted context; no classifier is installed here."""
    if not isinstance(event_id, str) or len(event_id) != 36 or not valid_context(context):
        return None
    gate = DeletionGate(root, latch)
    now = clock or (lambda: datetime.now(UTC))
    phase: Literal["failed", "pending"] = "failed"
    audit_time: int | None = None

    def validate(connection: sqlite3.Connection) -> bool:
        nonlocal audit_time
        instant = now()
        try:
            if not isinstance(instant, datetime) or instant.tzinfo is None or instant.utcoffset() is None:
                return False
            seconds = int(instant.timestamp())
        except (ValueError, TypeError, OverflowError, OSError):
            return False
        allowed = (authorize_mutation(connection, owner, csrf, seconds)
                   and event_allowed(connection, gate, latch, event_id, None, context, instant, phase=phase))
        if allowed and phase == "failed":
            audit_time = seconds
        return allowed

    def requeue(connection: sqlite3.Connection) -> bool | None:
        nonlocal phase
        changed = connection.execute("UPDATE jobs SET status='pending',attempts=0,retry_at=0 "
            "WHERE idempotency_key=? AND kind='event.normalize.v1' AND status='failed' AND attempts=5 "
            "AND lease_token IS NULL AND lease_until IS NULL", ("event:" + event_id,)).rowcount
        if changed != 1:
            return None
        if audit_time is None:
            raise RuntimeError("Retry authorization unavailable")
        record_audit(connection, "job_retry", "owner", audit_time)
        phase = "pending"
        return True

    return await submit_capture(writer, latch, requeue, validate, guard=gate.hold)
