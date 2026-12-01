"""Initialize recovery state and close a confirmed recovered clock failure."""

import asyncio

from fastapi import FastAPI

from personalcontext.ingest.deletion.retention_clock import RetentionClockError
from personalcontext.jobs.scheduler import Scheduler


def initialize(app: FastAPI) -> None:
    app.state.retention_clock_recovery_lock = asyncio.Lock()
    app.state.retention_clock_recovery_attempted = False
    app.state.retention_clock_recovery_committed = False


async def stop_scheduler(app: FastAPI, scheduler: Scheduler) -> None:
    try:
        await scheduler.stop()
    except RetentionClockError:
        if not app.state.retention_clock_recovery_committed:
            raise
