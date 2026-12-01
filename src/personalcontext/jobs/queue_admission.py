"""Atomic bounded admission for the single writer."""

import queue
import sqlite3
from collections.abc import Callable
from concurrent.futures import Future
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from personalcontext.jobs.writer import Writer

class WriterOverloaded(RuntimeError):
    """The submitted operation was not enqueued or executed."""


def stop_pending(writer: "Writer") -> None:
    """Reject queued work when the writer cannot run it."""
    pending = []
    with writer.lock:
        writer.closed = True
        while True:
            try:
                item = writer.queue.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                pending.append(item[1])
            writer.queue.task_done()
    for future in pending:
        if future.set_running_or_notify_cancel():
            future.set_exception(RuntimeError("Writer stopped"))


def submit_future[T](writer: "Writer", operation: Callable[[sqlite3.Connection], T], *, rejectable: bool) -> Future[T]:
    future: Future[T] = Future()
    with writer.lock:
        if writer.safety_failed.is_set():
            raise RuntimeError("Writer safety unavailable")
        if writer.closed:
            writer._fail_closed()
            raise RuntimeError("Writer is closed")
        try:
            writer.queue.put_nowait((operation, future))
        except queue.Full as error:
            if writer.safety_failed.is_set():
                raise RuntimeError("Writer safety unavailable") from None
            if not rejectable:
                writer._fail_closed()
            raise WriterOverloaded("Writer queue is full") from error
    return future
