"""Owner-authorized internal deletion after cooperative scheduler quiescence."""

import asyncio
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from personalcontext.auth.owner_snapshot import authorize_snapshot
from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.jobs.resume_quiesced import resume_quiesced
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.privacy.runtime.latch import CaptureLatch


def _authorized(path: Path, token: object, csrf: object, now: int) -> bool:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as connection:
        connection.execute("BEGIN")
        return authorize_snapshot(connection, token, csrf, now)


async def delete_quiesced(scheduler: Scheduler, latch: CaptureLatch, *, root: Path, token: object,
                          csrf: object, event_id: object, clock: Callable[[], int] | None = None,
                          timeout: float = 5, expected_content: int | None = None,
                          expected_fingerprint: bytes | None = None) -> bool:
    """Not an HTTP API; detached tasks or blocking threads are not made safe here."""
    if (type(timeout) not in (int, float) or not 0 < timeout <= 30
            or not isinstance(event_id, str) or len(event_id) != 36):
        return False
    now = clock or (lambda: int(time.time()))
    try:
        allowed = await asyncio.to_thread(_authorized, scheduler.writer.path, token, csrf, now())
    except sqlite3.Error:
        latch.pause()
        raise RuntimeError("Deletion authorization unavailable") from None
    if not allowed:
        return False
    latch.require_recovery()
    if not await asyncio.to_thread(latch.drain, timeout) or not await scheduler.quiesce(timeout=timeout, latch=latch):
        return False
    deleted = await scheduler.writer.submit(lambda connection: delete_one(
        connection, root=root, latch=latch, token=token, csrf=csrf, event_id=event_id, now=now(), clock=now,
        expected_content=expected_content, expected_fingerprint=expected_fingerprint))
    if not deleted:
        return False
    if not await resume_quiesced(scheduler, latch, latch.generation()):
        raise RuntimeError("Scheduler recovery unavailable")
    return True
