"""Purge expired identifier-free audit events on startup and periodically."""

import asyncio
import math
import sqlite3
import time
from collections.abc import Callable
from contextlib import suppress
from functools import partial

from personalcontext.audit.record import RETENTION
from personalcontext.audit.retention_clock import (
    observe_cleanup_time,
    validate_cleanup_time,
)
from personalcontext.jobs.writer import Writer

_BATCH = 400
_TOLERANCE = 5
_WARMUP = 60.0


def _monotonic() -> float:
    return time.monotonic()


def prune_audit(connection: sqlite3.Connection, now: int, *, clock_guard: Callable[[], int] | None = None) -> int:
    if type(now) is not int or not 0 <= now <= 2**53 - 1:
        raise ValueError("Invalid audit clock")
    connection.execute("BEGIN IMMEDIATE")
    if clock_guard is not None:
        now = clock_guard()
    observe_cleanup_time(connection, now)
    return connection.execute("DELETE FROM security_audit WHERE id IN (SELECT id FROM security_audit "
                              "WHERE occurred_at < ? ORDER BY occurred_at,id LIMIT ?)", (now - RETENTION, _BATCH)).rowcount


def check_audit_clock(connection: sqlite3.Connection, now: int) -> None:
    connection.execute("BEGIN IMMEDIATE")
    validate_cleanup_time(connection, now)
    connection.execute("SELECT id,occurred_at FROM security_audit LIMIT 0")


class AuditHousekeeping:
    def __init__(self, writer: Writer, *, clock: Callable[[], int] | None = None, interval: float = 3600,
                 on_failure: Callable[[], None] | None = None) -> None:
        if type(interval) not in (int, float) or not math.isfinite(interval) or interval <= 0:
            raise ValueError("Invalid audit interval")
        self.writer = writer
        self.clock = clock or (lambda: int(time.time()))
        self.interval = interval
        self.on_failure = on_failure
        self.stopping = False
        self.task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        wall, mono = self.clock(), _monotonic()
        if type(wall) is not int or not 0 <= wall <= 2**53 - 1 or not math.isfinite(mono):
            raise ValueError("Invalid audit clock")
        await self.writer.submit(partial(check_audit_clock, now=wall))
        fresh_wall, fresh_mono = self.clock(), _monotonic()
        if (type(fresh_wall) is not int or not 0 <= fresh_wall <= 2**53 - 1 or not math.isfinite(fresh_mono)
                or fresh_mono < mono or fresh_wall < wall
                or fresh_wall - wall > fresh_mono - mono + _TOLERANCE):
            raise ValueError("Invalid audit clock")
        self.task = asyncio.create_task(self._run(fresh_wall, fresh_mono), name="audit-retention")

    async def _run(self, anchor_wall: int, anchor_mono: float) -> None:
        last_wall, last_mono = anchor_wall, anchor_mono
        removed, warming = 0, True
        try:
            while True:
                await asyncio.sleep(min(1, self.interval) if warming or removed == _BATCH else self.interval)
                wall, mono = self.clock(), _monotonic()
                if (type(wall) is not int or not 0 <= wall <= 2**53 - 1 or not math.isfinite(mono)
                        or mono < last_mono or wall < last_wall
                        or wall - anchor_wall > mono - anchor_mono + _TOLERANCE):
                    raise RuntimeError("Audit clock unavailable")
                if not warming or mono - anchor_mono >= _WARMUP:
                    observed: list[tuple[int, float]] = []

                    def clock_guard(*, scheduled_wall: int = wall, scheduled_mono: float = mono,
                                    result: list[tuple[int, float]] = observed) -> int:
                        current, current_mono = self.clock(), _monotonic()
                        if (type(current) is not int or not 0 <= current <= 2**53 - 1 or not math.isfinite(current_mono)
                                or current_mono < scheduled_mono or current < scheduled_wall
                                or current - anchor_wall > current_mono - anchor_mono + _TOLERANCE):
                            raise RuntimeError("Audit clock unavailable")
                        result.append((current, current_mono))
                        return current

                    removed = await self.writer.submit(partial(prune_audit, now=wall, clock_guard=clock_guard))
                    wall, mono = observed[0]
                    warming = False
                last_wall, last_mono = wall, mono
        finally:
            if not self.stopping and self.on_failure is not None:
                self.on_failure()

    async def stop(self) -> None:
        if self.task is not None:
            self.stopping = True
            self.task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await self.task
