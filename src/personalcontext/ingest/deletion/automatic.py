"""Scheduled, bounded expiry; failure never enables capture."""

import sqlite3
import time
from functools import partial
from pathlib import Path

from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.expire_batch import MAX_BATCH, expire_batch
from personalcontext.ingest.deletion.retention_clock import (
    _MONO_ANCHOR,
    _read,
    observe_retention_time,
)
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch

_WARMUP = 60


def _wall_seconds() -> int:
    return int(time.time())


def automatic_expiry(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, now: int) -> int:
    try:
        return _automatic_expiry(connection, root=root, latch=latch, now=now)
    except Exception:
        if not latch.is_paused():
            latch.pause()
        raise


def _automatic_expiry(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, now: int) -> int:
    row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
    if row is None:
        return 0
    if not isinstance(row[0], str) or _GENERATION.fullmatch(row[0]) is None:
        raise RuntimeError("Retention unavailable")
    old_anchor = _read(connection, _MONO_ANCHOR)
    current = observe_retention_time(connection, now)
    anchor = _read(connection, _MONO_ANCHOR)
    if old_anchor is None or anchor is None or current - anchor < _WARMUP:
        return 0
    if connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone() is not None:
        return 0
    return expire_batch(connection, root=root, latch=latch, now=now)


async def run_automatic_expiry(writer: Writer, *, root: Path, latch: CaptureLatch) -> bool:
    return await writer.submit(partial(automatic_expiry, root=root, latch=latch, now=_wall_seconds())) == MAX_BATCH
