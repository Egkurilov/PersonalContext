"""Scheduled, bounded expiry; failure never enables capture."""

import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from personalcontext.ingest.deletion import retention_clock
from personalcontext.ingest.deletion.binding import _BINDING, _GENERATION
from personalcontext.ingest.deletion.content_expire_markers import (
    append_expired_content_locked,
)
from personalcontext.ingest.deletion.expire_batch import (
    MAX_BATCH,
    expire_batch,
    prepare_expiry,
)
from personalcontext.ingest.deletion.expire_markers import append_expired_locked
from personalcontext.ingest.deletion.retention_clock import (
    _MONO_ANCHOR,
    _read,
    observe_retention_time,
)
from personalcontext.ingest.deletion.retention_queue_clock import RetentionPassClock
from personalcontext.ingest.deletion.snapshot_async import reconcile_snapshot
from personalcontext.ingest.deletion.store_guard import protected_store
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


def _ready(connection: sqlite3.Connection, now: int, *, clock_guard: Callable[[], int] | None = None) -> bool:
    row = connection.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()
    if row is None:
        return False
    if not isinstance(row[0], str) or _GENERATION.fullmatch(row[0]) is None:
        raise RuntimeError("Retention unavailable")
    old_anchor = _read(connection, _MONO_ANCHOR)
    current = observe_retention_time(connection, now, clock_guard=clock_guard)
    anchor = _read(connection, _MONO_ANCHOR)
    if old_anchor is None or anchor is None or current - anchor < _WARMUP:
        return False
    return connection.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone() is None


def _automatic_expiry(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch, now: int) -> int:
    if not _ready(connection, now):
        return 0
    return expire_batch(connection, root=root, latch=latch, now=now)


def _prepare_scheduled(connection: sqlite3.Connection, *, root: Path, latch: CaptureLatch,
                       now: int, clock_guard: Callable[[], int] | None = None) -> tuple[str, tuple[str, ...], tuple[str, ...], int] | None:
    try:
        if not _ready(connection, now, clock_guard=clock_guard):
            return None
        recovery = prepare_expiry(connection, latch=latch, now=now, clock_guard=clock_guard)
        if recovery is None:
            return None
        with protected_store(root):
            generation, identities = append_expired_locked(connection, root=root, now=now, limit=MAX_BATCH, clock_guard=clock_guard)
            contents = append_expired_content_locked(connection, root=root, now=now, limit=MAX_BATCH - len(identities),
                                                    generation=generation, clock_guard=clock_guard)
        return generation, identities, contents, recovery
    except Exception:
        if not latch.is_paused():
            latch.pause()
        raise


async def run_automatic_expiry(writer: Writer, *, root: Path, latch: CaptureLatch) -> bool:
    try:
        guard = RetentionPassClock(_wall_seconds, retention_clock._monotonic_seconds)
    except Exception:
        if not latch.is_paused():
            latch.pause()
        raise

    def prepare(connection: sqlite3.Connection) -> tuple[str, tuple[str, ...], tuple[str, ...], int] | None:
        try:
            return _prepare_scheduled(connection, root=root, latch=latch, now=guard.check(), clock_guard=guard.check)
        except Exception:
            if not latch.is_paused():
                latch.pause()
            raise

    stage = await writer.submit(prepare)
    if stage is None:
        return False
    generation, identities, contents, recovery = stage
    await reconcile_snapshot(writer, root=root, latch=latch, generation=generation, identities=identities,
                             content_identities=contents, recovery=recovery, clock_guard=guard.check)
    return len(identities) + len(contents) == MAX_BATCH
