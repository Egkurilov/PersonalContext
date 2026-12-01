"""Periodic work executed serially by the existing scheduler."""

import asyncio
import math
from collections.abc import Awaitable, Callable


class PeriodicMaintenance:
    def __init__(self, callback: Callable[[], Awaitable[bool | None]], *, interval: float,
                 retry_interval: float | None = None) -> None:
        if type(interval) not in (int, float) or not math.isfinite(interval) or interval <= 0:
            raise ValueError("Invalid maintenance interval")
        if retry_interval is not None and (type(retry_interval) not in (int, float)
                or not math.isfinite(retry_interval) or not 0 < retry_interval <= interval):
            raise ValueError("Invalid maintenance retry interval")
        self.callback = callback
        self.interval = interval
        self.retry_interval = retry_interval
        self.next_run = 0.0

    async def tick(self) -> None:
        loop = asyncio.get_running_loop()
        if loop.time() >= self.next_run:
            again = await self.callback()
            delay = self.retry_interval if again is True and self.retry_interval is not None else self.interval
            self.next_run = loop.time() + delay
