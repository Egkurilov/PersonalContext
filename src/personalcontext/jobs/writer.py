import asyncio
import queue
import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from typing import Any, TypeVar

from personalcontext.jobs.queue_admission import (
    WriterOverloaded,
    stop_pending,
    submit_future,
)

T = TypeVar("T")


class Writer:
    def __init__(self, path: Path, capacity: int = 32, *, on_storage_failure: Callable[[], None] | None = None) -> None:
        self.path = path
        self.on_storage_failure = on_storage_failure
        self.safety_failed = threading.Event()
        self.queue: queue.Queue[tuple[Callable[[sqlite3.Connection], Any], Future[Any]] | None] = queue.Queue(maxsize=capacity)
        self.closed = False
        self.lock = threading.Lock()
        self.ready: Future[None] = Future()
        self.thread = threading.Thread(target=self._run, name="sqlite-writer", daemon=True)
        self.thread.start()
    def _fail_closed(self) -> None:
        if self.on_storage_failure is not None:
            try:
                self.on_storage_failure()
            except BaseException:  # noqa: BLE001 - stop if fail-closed signalling fails
                self.safety_failed.set()
    def _run(self) -> None:
        from personalcontext.jobs.ledger_token import LedgerConnection, run_tracked
        connection = None
        try:
            connection = sqlite3.connect(self.path, timeout=5, factory=LedgerConnection)
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=5000")
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("BEGIN IMMEDIATE")
            connection.rollback()
        except BaseException as error:  # noqa: BLE001 - settle fatal startup failures
            self._fail_closed()
            if connection is not None:
                connection.close()
            stop_pending(self)
            self.ready.set_exception(error if isinstance(error, Exception) else RuntimeError("Writer stopped"))
            return
        self.ready.set_result(None)
        try:
            while True:
                item = self.queue.get()
                try:
                    if item is None:
                        return
                    operation, future = item
                    if not future.set_running_or_notify_cancel():
                        continue
                    try:
                        result = run_tracked(connection, operation)
                        if self.safety_failed.is_set():
                            raise RuntimeError("Writer safety unavailable")
                        connection.commit()
                    except BaseException as error:  # noqa: BLE001 - settle fatal operations
                        if not isinstance(error, Exception) or isinstance(error, sqlite3.Error):
                            self._fail_closed()
                        try:
                            connection.rollback()
                        except sqlite3.Error as rollback_error:
                            if isinstance(error, Exception) and not isinstance(error, sqlite3.Error):
                                self._fail_closed()
                            future.set_exception(rollback_error)
                            return
                        future.set_exception(error if isinstance(error, Exception) else RuntimeError("Writer stopped"))
                        if self.safety_failed.is_set() or not isinstance(error, Exception):
                            return
                    else:
                        future.set_result(result)
                finally:
                    self.queue.task_done()
        finally:
            stop_pending(self)
            connection.close()

    async def start(self) -> None:
        waiter = asyncio.wrap_future(self.ready)
        waiter.add_done_callback(lambda result: None if result.cancelled() else result.exception())
        await asyncio.shield(waiter)

    def submit_future(self, operation: Callable[[sqlite3.Connection], T]) -> Future[T]:
        return submit_future(self, operation, rejectable=False)

    def submit_future_rejectable(self, operation: Callable[[sqlite3.Connection], T]) -> Future[T]:
        return submit_future(self, operation, rejectable=True)
    async def submit(self, operation: Callable[[sqlite3.Connection], T]) -> T:
        return await asyncio.wrap_future(self.submit_future(operation))

    async def submit_rejectable(self, operation: Callable[[sqlite3.Connection], T]) -> T:
        """Only use for operations whose rejection before admission is safe."""
        future = submit_future(self, operation, rejectable=True)
        try:
            return await asyncio.wrap_future(future)
        except WriterOverloaded:
            raise RuntimeError("Writer operation failed") from None

    async def close(self) -> None:
        with self.lock:
            should_stop = not self.closed
            self.closed = True
        if should_stop and self.thread.is_alive():
            await asyncio.to_thread(self.queue.put, None)
        await asyncio.to_thread(self.thread.join)
