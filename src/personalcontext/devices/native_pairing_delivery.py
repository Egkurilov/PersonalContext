"""Coordinate ownership of an issued code between the event loop and native UI."""

import asyncio
import threading
from concurrent.futures import Future

from personalcontext.auth.owner_login import OwnerLogin
from personalcontext.devices.native_pairing import (
    NativePairingResult,
    issue_local_pairing,
)
from personalcontext.devices.native_pairing_cleanup import discard_unshown_code
from personalcontext.jobs.writer import Writer


class PairingDelivery:
    def __init__(self, writer: Writer, loop: asyncio.AbstractEventLoop) -> None:
        self._writer, self._loop = writer, loop
        self._lock = threading.Lock()
        self._closed = False
        self._code: str | None = None

    async def _discard(self, code: str) -> None:
        try:
            await self._writer.submit(lambda connection: discard_unshown_code(connection, code))
        except Exception:  # noqa: BLE001,S110 - never expose code or storage details
            pass

    async def issue(self, login: OwnerLogin, password: str, mask: object, origin: object) -> NativePairingResult:
        with self._lock:
            closed = self._closed
        if closed:
            return NativePairingResult("unavailable")
        operation = issue_local_pairing(login, self._writer, password, mask, origin)
        password = ""
        result = await operation
        if result.code is None:
            return result
        with self._lock:
            closed = self._closed
            if not closed:
                self._code = result.code
        if closed:
            task = asyncio.create_task(self._discard(result.code))
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                await task
                raise
            return NativePairingResult("unavailable")
        return result

    def take(self, result: NativePairingResult) -> NativePairingResult | None:
        with self._lock:
            if self._closed or result.code is None or self._code != result.code:
                return None
            self._code = None
            return result

    def close(self) -> Future[None] | None:
        with self._lock:
            self._closed = True
            code, self._code = self._code, None
        if code is None:
            return None
        operation = self._discard(code)
        try:
            return asyncio.run_coroutine_threadsafe(operation, self._loop)
        except RuntimeError:
            operation.close()
            return None
