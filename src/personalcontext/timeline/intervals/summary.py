"""Measured per-device activity and cross-device wall-clock union."""

from collections.abc import Iterable

from personalcontext.timeline.intervals.model import DeviceSummary, Interval, Summary
from personalcontext.timeline.intervals.ranges import Range, duration, subtract, union


def summarize(events: Iterable[Interval]) -> Summary:
    groups: dict[str, dict[str, list[Range]]] = {}
    for event in events:
        if not isinstance(event, Interval):
            raise TypeError("Invalid measured interval")
        device = groups.setdefault(event.device, {})
        device.setdefault(event.kind, []).append((event.start_ms, event.end_ms))

    devices: list[DeviceSummary] = []
    all_active: list[Range] = []
    for name in sorted(groups):
        rows = groups[name]
        blocked = union(rows.get("idle", []) + rows.get("lock", []))
        browser = subtract(union(rows.get("web_active", [])), blocked)
        app = subtract(subtract(union(rows.get("app_active", [])), blocked), browser)
        media = subtract(union(rows.get("media_play", [])), blocked)
        active = union(browser + app)
        devices.append(DeviceSummary(name, duration(browser), duration(app), duration(active), duration(media)))
        all_active.extend(active)
    wall = duration(union(all_active))
    return Summary(tuple(devices), wall, sum(device.active_ms for device in devices) > wall)
