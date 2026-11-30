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
