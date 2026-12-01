"""Attempt each shutdown step even if an earlier step fails."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack

from fastapi import FastAPI

from personalcontext.audit.retention import AuditHousekeeping
from personalcontext.auth.password_executor import PasswordExecutor


async def shutdown_app(app: FastAPI, audit: AuditHousekeeping, executor: PasswordExecutor,
                       stop_scheduler: Callable[[], Awaitable[None]]) -> None:
    app.state.ready = False
    app.state.capture_latch.pause()
    async with AsyncExitStack() as cleanup:
        cleanup.push_async_callback(stop_scheduler)
        cleanup.push_async_callback(executor.close)
        cleanup.push_async_callback(audit.stop)
        cleanup.push_async_callback(asyncio.to_thread, app.state.capture_latch.drain, 10)
        cleanup.push_async_callback(app.state.private_listener.stop)
