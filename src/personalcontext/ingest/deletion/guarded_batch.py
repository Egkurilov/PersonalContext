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
                                       origin: object = None, clock: Callable[[], datetime] | None = None,
                                       _capture_ticket: int | None = None, _reject_overload: bool = False,
                                       _confirm_only: bool = False) -> list[VisitResult]:
    gate = DeletionGate(root, latch)
    try:
        return await submit_visit_batch(writer, latch, token, device_id, raw, context, origin=origin, clock=clock,
                                        _deletion_gate=gate, _capture_ticket=_capture_ticket, _reject_overload=_reject_overload,
                                        _confirm_only=_confirm_only)
    except BaseException:
        token = device_id = raw = origin = None
        raise
