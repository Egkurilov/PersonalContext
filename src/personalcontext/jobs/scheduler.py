import asyncio
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path

from personalcontext.jobs import repository
from personalcontext.jobs.maintenance import PeriodicMaintenance
from personalcontext.jobs.quiesce import quiesce_scheduler
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch

_HANDLER_TIMEOUT = 30
_STOP_TIMEOUT = 5
_CANCEL_DRAIN_TIMEOUT = 1


class Scheduler:
    def __init__(self, path: Path, handlers: dict[str, Callable[[str], Awaitable[None]]], poll_interval: float = 1.0,
                 *, on_storage_failure: Callable[[], None] | None = None,
                 leased_handlers: dict[str, Callable[[str, str], Awaitable[bool]]] | None = None,
                 capture_latch: CaptureLatch | None = None) -> None:
        if handlers.keys() & (leased_handlers or {}).keys():
            raise ValueError("Duplicate job handler")
        self.writer = Writer(path, on_storage_failure=on_storage_failure)
        self.on_storage_failure = on_storage_failure
        self.handlers = dict(handlers)
        self.leased_handlers = dict(leased_handlers or {})
        self.poll_interval = poll_interval
        self.stopping = asyncio.Event()
        self.task: asyncio.Task[None] | None = None
        self._active: asyncio.Future[bool] | None = None
        self._quiescing = self._shutdown = False
        self._quiesce_latch: CaptureLatch | None = None
        self._capture_latch = capture_latch
        self.maintenance: PeriodicMaintenance | None = None

    async def start(self) -> None:
        if self.task is not None or self.stopping.is_set() or self.writer.closed:
            raise RuntimeError("Scheduler cannot be restarted")
        await self.writer.start()
        if self.task is not None or self.stopping.is_set() or self.writer.closed:
            raise RuntimeError("Scheduler cannot be restarted")
        self.task = asyncio.create_task(self._run(), name="job-scheduler")

    async def enqueue(self, kind: str, key: str) -> bool:
        if not kind or not key or len(kind) > 128 or len(key) > 256:
            raise ValueError("Invalid job identity")
        return await self.writer.submit(partial(repository.enqueue, kind=kind, key=key))

    async def _run(self) -> None:
        try:
            await self._run_jobs()
        finally:
            if self.on_storage_failure is not None:
                self.on_storage_failure()

    async def _run_jobs(self) -> None:
        while not self.stopping.is_set():
            if self.maintenance is not None:
                await self.maintenance.tick()
            kinds = tuple(self.handlers) + tuple(self.leased_handlers)
            job = await self.writer.submit(partial(repository.claim, kinds=kinds, lease_seconds=60))
            if job is None:
                try:
                    await asyncio.wait_for(self.stopping.wait(), timeout=self.poll_interval)
                except TimeoutError:
                    pass
                continue
            key, kind, attempts, token = job
            if self._quiescing and self.stopping.is_set():
                await self.writer.submit(partial(repository.release, key=key, token=token, attempts=attempts))
                continue
            succeeded = False
            try:
                self._active = asyncio.ensure_future(self._dispatch(kind, key, token))
                completed, _ = await asyncio.wait({self._active}, timeout=_HANDLER_TIMEOUT)
                if completed:
                    succeeded = self._active.result()
                else:
                    await asyncio.shield(self._active)  # Do not mistake thread cancellation for completion.
            except asyncio.CancelledError:
                raise  # A cancelled coroutine may have left work running; retain its lease.
            except Exception:  # noqa: BLE001 - persist failure without logging job content
                succeeded = False
            finally:
                if self._active is not None and self._active.done():
                    self._active = None
            await self.writer.submit(partial(repository.finish, key=key, token=token, attempts=attempts, succeeded=succeeded))

    async def _dispatch(self, kind: str, key: str, token: str) -> bool:
        if kind in self.leased_handlers:
            return await self.leased_handlers[kind](key, token) is True
        await self.handlers[kind](key)
        return True

    async def quiesce(self, *, timeout: float = 5, latch: CaptureLatch | None = None) -> bool:
        """Stop claims and wait for the active coroutine without cancelling it."""
        return await quiesce_scheduler(self, timeout=timeout, latch=latch)

    async def stop(self) -> None:
        self._shutdown = True
        self.stopping.set()
        if self.task is not None:
            try:
                await asyncio.wait_for(self.task, timeout=_STOP_TIMEOUT)
            except TimeoutError:
                self.task.cancel()
                if self._active is not None:
                    self._active.cancel()
                    await asyncio.wait({self._active}, timeout=_CANCEL_DRAIN_TIMEOUT)
            finally:
                await self.writer.close()
        else:
            await self.writer.close()
