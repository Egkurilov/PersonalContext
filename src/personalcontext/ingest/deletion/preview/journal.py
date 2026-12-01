"""Bounded off-writer verification of the selected journal identities."""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from personalcontext.ingest.deletion.content_marker import content_marker
from personalcontext.ingest.deletion.gate import DeletionGate
from personalcontext.ingest.deletion.marker import deletion_marker
from personalcontext.ingest.deletion.preview.snapshot import PreviewSnapshot
from personalcontext.privacy.runtime.latch import CaptureLatch

_SLOT = threading.BoundedSemaphore(1)
_READER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preview-journal")


def _scan(root: Path, latch: CaptureLatch, event_id: str, selected: PreviewSnapshot) -> None:
    gate = DeletionGate(root, latch)
    with gate.hold():
        view = gate.snapshot()
        if view.checkpoint.generation.hex() != selected.binding:
            latch.pause()
            raise RuntimeError("Preview unavailable")
        if selected.identity is not None:
            source, source_key = selected.identity
            marker = deletion_marker(view.key, event_id, source, source_key)
            if marker.event_mac in view.events or marker.source_mac in view.sources:
                latch.require_recovery()
                raise RuntimeError("Preview unavailable")
            if selected.value["contents"]:
                content = content_marker(view.key, event_id, source, source_key)
                if content.event_mac in view.events or content.source_mac in view.sources:
                    latch.require_recovery()
                    raise RuntimeError("Preview unavailable")


async def verify(root: Path, latch: CaptureLatch, event_id: str, selected: PreviewSnapshot) -> None:
    if selected.binding is None:
        return
    if not _SLOT.acquire(blocking=False):
        raise RuntimeError("Preview unavailable")
    try:
        future = _READER.submit(_scan, root, latch, event_id, selected)
    except BaseException:
        _SLOT.release()
        raise
    future.add_done_callback(lambda _future: _SLOT.release())
    task = asyncio.wrap_future(future)
    task.add_done_callback(lambda done: None if done.cancelled() else done.exception())
    await asyncio.shield(task)
