"""Rearm a quiesced scheduler without resuming activity collection."""

import asyncio

from personalcontext.jobs import repository
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.privacy.runtime.latch import CaptureLatch


async def resume_quiesced(scheduler: Scheduler, latch: CaptureLatch, generation: int) -> bool:
    """Require finished protected recovery, a settled task and no running leases."""
    task = scheduler.task
    def eligible() -> bool:
        return (task is not None and scheduler.task is task and task.done() and not task.cancelled()
                and task.exception() is None and scheduler._active is None and scheduler._quiescing
                and scheduler._capture_latch is latch and scheduler._quiesce_latch is latch
                and scheduler.stopping.is_set() and not scheduler._shutdown and not scheduler.writer.closed
                and not scheduler.writer.safety_failed.is_set() and latch.recovery_ready(generation))

    if not eligible() or await scheduler.writer.submit(repository.has_running) or not eligible():
        return False
    scheduler.stopping.clear()
    scheduler._quiescing = False
    scheduler._quiesce_latch = None
    scheduler.task = asyncio.create_task(scheduler._run(), name="job-scheduler")
    return True
