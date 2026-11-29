"""Internal guard for a trusted event job's short, local write transaction."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.jobs.capture_commit import submit_capture
from personalcontext.jobs.event_guard.policy import event_allowed
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext


async def submit_guarded_event_commit[T](writer: Writer, latch: CaptureLatch, event_id: str, token: str,
        context: SanitizerContext, operation: Callable[[sqlite3.Connection], T | None], *, root: Path,
        clock: Callable[[], datetime] | None = None) -> T | None:
    """Callbacks must not commit, perform I/O, detach work, or write outside this transaction."""
    gate = DeletionGate(root, latch)
    now = clock or (lambda: datetime.now(UTC))
    return await submit_capture(writer, latch, operation,
        lambda connection: event_allowed(connection, gate, latch, event_id, token, context, now()), guard=gate.hold)
