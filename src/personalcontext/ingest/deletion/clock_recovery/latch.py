"""Reserve an already paused latch without replacing another recovery token."""

from personalcontext.privacy.runtime.latch import CaptureLatch


def reserve(latch: CaptureLatch) -> int | None:
    if type(latch) is not CaptureLatch:
        return None
    with latch._lock:
        if not latch._paused or latch._recovery_token is not None:
            return None
        latch._generation += 1
        latch._draining = True
        latch._recovery_token = latch._generation
        return latch._generation


def reserved(latch: CaptureLatch, token: object) -> bool:
    if type(latch) is not CaptureLatch or type(token) is not int:
        return False
    with latch._lock:
        return (latch._paused and not latch._draining and latch._generation == token
                and latch._recovery_token == token)
