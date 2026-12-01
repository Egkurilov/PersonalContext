"""Read, authenticate the journal off-writer, then reauthorize the snapshot."""

from functools import partial
from pathlib import Path

from personalcontext.ingest.deletion.preview.journal import verify
from personalcontext.ingest.deletion.preview.snapshot import (
    PreviewSnapshot,
    Scope,
    snapshot,
)
from personalcontext.jobs.writer import Writer
from personalcontext.privacy.runtime.latch import CaptureLatch
from personalcontext.privacy.runtime.read_guard import read_epoch


async def guarded_snapshot(writer: Writer, latch: CaptureLatch, root: Path, *, token: object, csrf: object,
                           event_id: str, scope: Scope) -> PreviewSnapshot | None:
    epoch = read_epoch(latch)
    if epoch is None:
        raise RuntimeError("Preview unavailable")
    operation = partial(snapshot, token=token, csrf=csrf, event_id=event_id, scope=scope, latch=latch, epoch=epoch)
    first = await writer.submit_rejectable(operation)
    if first is None:
        return None
    if not first.current(latch):
        raise RuntimeError("Preview unavailable")
    await verify(root, latch, event_id, first)
    final = await writer.submit_rejectable(operation)
    if final is None:
        return None
    if (not first.current(latch) or not final.current(latch) or final.observed_at < first.observed_at
            or first.value != final.value or first.expires_at != final.expires_at
            or first.binding != final.binding or first.identity != final.identity or first.fingerprint != final.fingerprint):
        raise RuntimeError("Preview unavailable")
    return final
