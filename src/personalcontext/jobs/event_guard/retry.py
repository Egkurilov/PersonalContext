"""Internal guarded retry of a failed event job; no HTTP or UI entrypoint."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Literal

from personalcontext.audit.record import record_audit
from personalcontext.audit.retry_denial import record_retry_denial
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
    now = clock or (lambda: datetime.now(UTC))
    observed: int | None = None

    async def denied() -> None:
        nonlocal observed
        if observed is None:
            try:
                instant = now()
                if isinstance(instant, datetime) and instant.tzinfo is not None and instant.utcoffset() is not None:
                    observed = int(instant.timestamp())
            except (ValueError, TypeError, OverflowError, OSError, StopIteration):
                pass
        if observed is not None and 0 <= observed <= 2**53 - 1:
            await writer.submit(partial(record_retry_denial, now=observed))

    if not isinstance(event_id, str) or len(event_id) != 36 or not valid_context(context):
        await denied()
        return None
    gate = DeletionGate(root, latch)
    phase: Literal["failed", "pending"] = "failed"
    audit_time: int | None = None

    def validate(connection: sqlite3.Connection) -> bool:
        nonlocal audit_time, observed
        instant = now()
        try:
            if not isinstance(instant, datetime) or instant.tzinfo is None or instant.utcoffset() is None:
                return False
            seconds = int(instant.timestamp())
        except (ValueError, TypeError, OverflowError, OSError):
            return False
        observed = seconds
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

    result = await submit_capture(writer, latch, requeue, validate, guard=gate.hold)
    if result is None:
        await denied()
    return result
