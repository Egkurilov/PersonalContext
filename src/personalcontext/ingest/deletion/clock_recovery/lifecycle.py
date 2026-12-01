"""Initialize recovery state and close a confirmed recovered clock failure."""

import asyncio
from concurrent.futures import Future

from fastapi import FastAPI

from personalcontext.ingest.deletion.retention_clock import RetentionClockError
from personalcontext.jobs.scheduler import Scheduler


def initialize(app: FastAPI) -> None:
    app.state.retention_clock_recovery_lock = asyncio.Lock()
    app.state.retention_clock_recovery_attempted = False
    app.state.retention_clock_recovery_committed = False


def mark_completed(app: FastAPI, future: Future[str]) -> None:
    """Record writer completion even if the request stopped awaiting it."""
    if not future.cancelled() and future.exception() is None and future.result() == "ok":
        app.state.retention_clock_recovery_committed = True


async def stop_scheduler(app: FastAPI, scheduler: Scheduler) -> None:
    try:
        await scheduler.stop()
    except RetentionClockError:
        if not app.state.retention_clock_recovery_committed:
            raise
