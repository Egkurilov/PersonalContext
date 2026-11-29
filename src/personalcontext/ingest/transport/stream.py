"""Stop consuming a batch if its original capture authorization is revoked."""

from collections.abc import AsyncIterable, AsyncIterator

from personalcontext.ingest.transport.body import read_bounded_body
from personalcontext.privacy.runtime.latch import CaptureLatch


class CapturePaused(ValueError):
    pass


async def read_active_body(stream: AsyncIterable[bytes], latch: CaptureLatch, ticket: int) -> bytes:
    async def checked() -> AsyncIterator[bytes]:
        async for chunk in stream:
            if not latch.allows(ticket):
                raise CapturePaused("Capture paused")
            yield chunk
        if not latch.allows(ticket):
            raise CapturePaused("Capture paused")

    return await read_bounded_body(checked())
