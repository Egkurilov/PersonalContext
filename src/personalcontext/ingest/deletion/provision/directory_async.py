"""Bound preliminary filesystem checks even when native I/O cannot be cancelled."""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from personalcontext.ingest.deletion.provision.eligibility import directory_state

_SLOT = threading.BoundedSemaphore(1)
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="journal-eligibility")
_TIMEOUT = 5.0


async def check_directory(root: Path) -> Literal["ready", "occupied"]:
    if not _SLOT.acquire(blocking=False):
        raise RuntimeError("Journal eligibility busy")
    try:
        future = _EXECUTOR.submit(directory_state, root)
    except BaseException:
        _SLOT.release()
        raise
    future.add_done_callback(lambda _future: _SLOT.release())
    wrapped = asyncio.wrap_future(future)
    wrapped.add_done_callback(lambda done: None if done.cancelled() else done.exception())
    return await asyncio.wait_for(asyncio.shield(wrapped), timeout=_TIMEOUT)
