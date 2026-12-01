"""Clean up partially started resources without skipping later steps."""

from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack

from personalcontext.audit.retention import AuditHousekeeping
from personalcontext.auth.password_executor import PasswordExecutor


async def cleanup_startup(audit: AuditHousekeeping, executor: PasswordExecutor,
                          stop_scheduler: Callable[[], Awaitable[None]]) -> None:
    async with AsyncExitStack() as cleanup:
        cleanup.push_async_callback(stop_scheduler)
        cleanup.push_async_callback(executor.close)
        cleanup.push_async_callback(audit.stop)
