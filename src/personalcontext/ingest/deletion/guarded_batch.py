"""Internal journal-protected batch entry point; no HTTP transport or collector."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.ingest.ledger.record import VisitResult
from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.sanitizer.rules import SanitizerContext


async def submit_journal_guarded_batch(writer: Writer, latch: CaptureLatch, token: object, device_id: object,
                                       raw: object, context: SanitizerContext, *, root: Path,
                                       origin: object = None, clock: Callable[[], datetime] | None = None) -> list[VisitResult]:
    gate = DeletionGate(root, latch)
    try:
        return await submit_visit_batch(writer, latch, token, device_id, raw, context, origin=origin, clock=clock,
                                        _deletion_gate=gate)
    except BaseException:
        token = device_id = raw = origin = None
        raise
