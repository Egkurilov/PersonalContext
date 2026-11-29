"""Bound a future ingestion request while it is being received."""

from collections.abc import AsyncIterable

MAX_BODY_BYTES = 1024 * 1024


class BodyLimitExceeded(ValueError):
    """The streamed body exceeds the ingestion transport limit."""


async def read_bounded_body(stream: AsyncIterable[bytes]) -> bytes:
    buffer = bytearray()
    chunk = b""
    try:
        async for chunk in stream:
            if len(chunk) > MAX_BODY_BYTES - len(buffer):
                raise BodyLimitExceeded("ingest body exceeds limit")
            buffer.extend(chunk)
        return bytes(buffer)
    finally:
        buffer.clear()
        chunk = b""
