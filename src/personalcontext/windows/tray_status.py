"""Expose a conservative, payload-free snapshot in the Windows tray."""

from typing import Any

_UNAVAILABLE = "Состояние недоступно. Откройте приложение и проверьте его работу."


def status_text(app: Any) -> str:
    try:
        state = app.state
        if (state.ready is not True or state.scheduler.task.done() or state.audit_housekeeping.task.done()
                or state.scheduler.writer.closed or state.scheduler.writer.safety_failed.is_set()):
            return _UNAVAILABLE
        paused = "включена" if state.capture_latch.is_paused() else "выключена"
        ingest = "доступность зависит от разрешений" if callable(state.ingest_classifier) else "недоступен"
        return (f"Локальная пауза: {paused}.\nСетевой приём: {ingest}.\n"
                "Проверьте разрешения и источники в портале.")
    except Exception:  # noqa: BLE001 - display no details from the application state
        return _UNAVAILABLE


def show_status(app: Any) -> None:
    import win32api
    import win32con

    flags = win32con.MB_OK | win32con.MB_ICONINFORMATION | win32con.MB_TOPMOST | win32con.MB_SETFOREGROUND
    win32api.MessageBox(0, status_text(app), "PersonalContext", flags)
