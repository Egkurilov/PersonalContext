"""Coordinate a cancellable read-only scan and guarded writer commit."""

import asyncio
import threading
from collections.abc import Callable
from concurrent.futures import Future
from functools import partial
from pathlib import Path

from personalcontext.ingest.deletion.snapshot_commit import commit_snapshot
from personalcontext.ingest.deletion.snapshot_scan import (
    ReconciliationSnapshot,
    scan_snapshot,
)
from personalcontext.jobs.ledger_token import capture_token
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch


def _discard(task: asyncio.Task[ReconciliationSnapshot]) -> None:
    if not task.cancelled() and task.exception() is None:
        task.result().close()


def _close(snapshot: ReconciliationSnapshot, _future: Future[int | None]) -> None:
    snapshot.close()


async def reconcile_snapshot(writer: Writer, *, root: Path, latch: CaptureLatch, generation: str,
                             identities: tuple[str, ...], recovery: int, content_identities: tuple[str, ...] = (),
                             clock_guard: Callable[[], int] | None = None) -> None:
    for _ in range(3):
        if clock_guard is not None:
            clock_guard()
        token = await writer.submit(capture_token)
        cancelled = threading.Event()
        task = asyncio.create_task(asyncio.to_thread(scan_snapshot, writer.path, root, cancelled, generation))
        try:
            snapshot = await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled.set()
            task.add_done_callback(_discard)
            raise
        if (not set(identities).issubset(event for event, _job in snapshot.remove)
                or not set(content_identities).issubset(snapshot.remove_content)):
            snapshot.close()
            raise RuntimeError("Retention unavailable")
        try:
            operation = partial(commit_snapshot, root=root, snapshot=snapshot, token=token)
            if clock_guard is not None:
                operation = partial(commit_snapshot, root=root, snapshot=snapshot, token=token, clock_guard=clock_guard)
            future: Future[int | None] = writer.submit_future(operation)
        except BaseException:
            snapshot.close()
            raise
        future.add_done_callback(partial(_close, snapshot))
        result = await asyncio.shield(asyncio.wrap_future(future))
        if result is not None:
            if not latch.recovery_completed(recovery):
                raise RuntimeError("Retention unavailable")
            return
    raise RuntimeError("Retention snapshot changed repeatedly")
