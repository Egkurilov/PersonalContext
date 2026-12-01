"""Stop consuming a batch if its original capture authorization is revoked."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterable, Callable
from contextlib import aclosing

from personalcontext.ingest.transport.body import read_bounded_body
from personalcontext.privacy.runtime.latch import CaptureLatch


class CapturePaused(ValueError):
    pass


class BodyReadTimeout(TimeoutError):
    pass


_BODY_TIMEOUT = 30.0


async def read_active_body(stream: AsyncIterable[bytes], latch: CaptureLatch, ticket: int, *,
                           on_detached: Callable[[asyncio.Task[bytes]], None] | None = None) -> bytes:
    buffer = bytearray()
    detached = False

    async def checked() -> AsyncGenerator[bytes]:
        iterator = aiter(stream)
        try:
            async for chunk in iterator:
                task = asyncio.current_task()
                if detached or (task is not None and task.cancelling()):
                    raise asyncio.CancelledError
                if not latch.allows(ticket):
                    raise CapturePaused("Capture paused")
                yield chunk
                chunk = b""
            if detached:
                raise asyncio.CancelledError
            if not latch.allows(ticket):
                raise CapturePaused("Capture paused")
        finally:
            close = getattr(iterator, "aclose", None)
            if close is not None:
                await close()

    loop = asyncio.get_running_loop()
    expires = loop.time() + _BODY_TIMEOUT

    async def consume() -> bytes:
        async with aclosing(checked()) as source:
            return await read_bounded_body(source, scratch=buffer)

    task = asyncio.create_task(consume())

    def detach() -> None:
        nonlocal detached
        detached = True
        buffer.clear()
        task.cancel()
        if on_detached is not None:
            on_detached(task)
        else:
            task.add_done_callback(lambda finished: None if finished.cancelled() else finished.exception())

    try:
        done, _ = await asyncio.wait({task}, timeout=max(0, expires - loop.time()))
    except asyncio.CancelledError:
        detach()
        raise
    if not done:
        detach()
        raise BodyReadTimeout("Ingest body timed out")
    body = task.result()
    if loop.time() >= expires:
        body = b""
        raise BodyReadTimeout("Ingest body timed out")
    return body
