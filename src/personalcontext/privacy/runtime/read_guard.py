"""Short privacy reads fail closed around protected recovery."""

from personalcontext.privacy.runtime.latch import CaptureLatch


def read_epoch(latch: CaptureLatch) -> int | None:
    with latch._lock:
        return None if latch._recovery_token is not None else latch._generation


def read_current(latch: CaptureLatch, epoch: object) -> bool:
    with latch._lock:
        return type(epoch) is int and latch._recovery_token is None and latch._generation == epoch
