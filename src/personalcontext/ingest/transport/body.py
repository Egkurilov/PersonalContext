"""Bound a future ingestion request while it is being received."""

from collections.abc import AsyncIterable

MAX_BODY_BYTES = 1024 * 1024


class BodyLimitExceeded(ValueError):
    """The streamed body exceeds the ingestion transport limit."""


async def read_bounded_body(stream: AsyncIterable[bytes], *, scratch: bytearray | None = None) -> bytes:
    buffer = bytearray() if scratch is None else scratch
    if buffer:
        raise ValueError("Body buffer must be empty")
    chunk = b""
    try:
        async for chunk in stream:
            if len(chunk) > MAX_BODY_BYTES - len(buffer):
                raise BodyLimitExceeded("ingest body exceeds limit")
            buffer.extend(chunk)
            chunk = b""
        return bytes(buffer)
    finally:
        buffer.clear()
        chunk = b""
