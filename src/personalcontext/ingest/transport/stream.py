"""Stop consuming a batch if its original capture authorization is revoked."""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator

from personalcontext.ingest.transport.body import read_bounded_body
from personalcontext.privacy.runtime.latch import CaptureLatch


class CapturePaused(ValueError):
    pass


class BodyReadTimeout(TimeoutError):
    pass


_BODY_TIMEOUT = 30.0


async def read_active_body(stream: AsyncIterable[bytes], latch: CaptureLatch, ticket: int) -> bytes:
    async def checked() -> AsyncIterator[bytes]:
        async for chunk in stream:
            if not latch.allows(ticket):
                raise CapturePaused("Capture paused")
            yield chunk
        if not latch.allows(ticket):
            raise CapturePaused("Capture paused")

    loop = asyncio.get_running_loop()
    expires = loop.time() + _BODY_TIMEOUT
    deadline = asyncio.timeout_at(expires)
    try:
        async with deadline:
            body = await read_bounded_body(checked())
    except TimeoutError:
        if not deadline.expired():
            raise
        raise BodyReadTimeout("Ingest body timed out") from None
    if deadline.expired() or loop.time() >= expires:
        body = b""
        raise BodyReadTimeout("Ingest body timed out")
    return body
