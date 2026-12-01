"""Wait for a specific scheduler generation and all its running leases."""

import asyncio
from typing import TYPE_CHECKING

from personalcontext.jobs import repository
from personalcontext.privacy.runtime.latch import CaptureLatch

if TYPE_CHECKING:
    from personalcontext.jobs.scheduler import Scheduler


async def quiesce_scheduler(scheduler: "Scheduler", *, timeout: float, latch: CaptureLatch | None) -> bool:
    if type(timeout) not in (int, float) or not 0 < timeout <= 30:
        raise ValueError("Invalid quiescence timeout")
    if latch is not None and scheduler._capture_latch is not latch:
        return False
    if not scheduler._quiescing:
        scheduler._quiescing = True
        scheduler._quiesce_latch = latch
        scheduler.stopping.set()
    elif scheduler._quiesce_latch is not latch:
        return False
    task, deadline = scheduler.task, asyncio.timeout(timeout)
    try:
        async with deadline:
            if task is not None:
                await asyncio.shield(task)
            running = await scheduler.writer.submit(repository.has_running)
            return (not running and scheduler.task is task and scheduler.stopping.is_set()
                    and scheduler._quiescing and scheduler._quiesce_latch is latch and not scheduler._shutdown)
    except TimeoutError:
        if not deadline.expired():
            raise
        return False
