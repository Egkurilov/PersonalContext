"""Periodic work executed serially by the existing scheduler."""

import asyncio
import math
from collections.abc import Awaitable, Callable


class PeriodicMaintenance:
    def __init__(self, callback: Callable[[], Awaitable[None]], *, interval: float) -> None:
        if type(interval) not in (int, float) or not math.isfinite(interval) or interval <= 0:
            raise ValueError("Invalid maintenance interval")
        self.callback = callback
        self.interval = interval
        self.next_run = 0.0

    async def tick(self) -> None:
        loop = asyncio.get_running_loop()
        if loop.time() >= self.next_run:
            await self.callback()
            self.next_run = loop.time() + self.interval
