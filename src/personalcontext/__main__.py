import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

import pystray
import uvicorn
import win32api
import win32con
import win32event
from PIL import Image, ImageDraw

from personalcontext.app import create_app
from personalcontext.network.loopback.config import loopback_server_config
from personalcontext.windows.instance_lock import acquire_instance
from personalcontext.windows.lifecycle import request_shutdown
from personalcontext.windows.pairing_window import PairingWindow
from personalcontext.windows.pause_capture import PauseCapture
from personalcontext.windows.setup_owner import OwnerSetupWindow
from personalcontext.windows.startup_resources import close_startup_resources
from personalcontext.windows.tray_status import show_status


def main() -> int:
    if sys.argv[1:] == ["--check-fts5"]:
        from personalcontext.storage.fts5_probe import verify_fts5_runtime

        return 0 if verify_fts5_runtime() else 1
    if sys.argv[1:] == ["--check-timezones"]:
        from personalcontext.ingest.visit.timezone_probe import verify_timezone_runtime

        return 0 if verify_timezone_runtime() else 1
    if len(sys.argv) > 1 and sys.argv[1] == "--restore":
        from personalcontext.storage.restore import main as restore_main

        sys.argv.pop(1)
        restore_main()
        return 0
    demo = "--demo" in sys.argv[1:]
    data_dir = Path(os.environ["LOCALAPPDATA"]) / "PersonalContext" / ("demo" if demo else "data")
    if "--shutdown" in sys.argv[1:]:
        return request_shutdown(data_dir)
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        win32api.MessageBox(0, "Не удалось открыть каталог данных PersonalContext.", "PersonalContext", win32con.MB_ICONERROR)
        return 1
    lock = acquire_instance(data_dir)
    if lock is None:
        webbrowser.open("http://127.0.0.1:17890/")
        return 0
    name = lock.name
    stop_event = None
    listener = None
    server: uvicorn.Server | None = None
    thread: threading.Thread | None = None
    try:
        stop_event = win32event.CreateEvent(None, True, False, name + "-stop")
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 17890))
        listener.listen(128)
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
        web_root = root / "frontend" / "dist"
        app = create_app(data_dir / "context.db", web_root, demo=demo)
        server = uvicorn.Server(loopback_server_config(app))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not server.started:
            server.should_exit = True
            win32api.MessageBox(0, "Не удалось запустить PersonalContext. Проверьте доступ к каталогу данных.", "PersonalContext", win32con.MB_ICONERROR)
            return 1
        image = Image.new("RGB", (64, 64), "#111820")
        ImageDraw.Draw(image).ellipse((12, 12, 52, 52), fill="#91cdb2")
        owner_setup = OwnerSetupWindow(app)
        pairing = PairingWindow(app)
        pause_capture = PauseCapture(app)
        icon = pystray.Icon("PersonalContext", image, "PersonalContext", menu=pystray.Menu(
            pystray.MenuItem("Открыть", lambda: webbrowser.open("http://127.0.0.1:17890/"), default=True),
            pystray.MenuItem("Настроить владельца", lambda: owner_setup.open()),
            pystray.MenuItem("Сопрячь устройство", lambda: pairing.open()),
            pystray.MenuItem("Состояние", lambda: show_status(app)),
            pystray.MenuItem("Приостановить сбор", lambda: pause_capture.open()),
            pystray.MenuItem("Выход", lambda icon: icon.stop()),
        ))
        def watch_shutdown() -> None:
            win32event.WaitForSingleObject(stop_event, win32event.INFINITE)
            icon.stop()

        watcher = threading.Thread(target=watch_shutdown, daemon=True)
        def setup_tray(tray: pystray.Icon) -> None:
            tray.visible = True
            watcher.start()

        try:
            icon.run(setup=setup_tray)
        finally:
            win32event.SetEvent(stop_event)
            if watcher.is_alive():
                watcher.join(timeout=5)
        return 0
    except OSError:
        win32api.MessageBox(0, "Не удалось открыть локальный порт или каталог данных.", "PersonalContext", win32con.MB_ICONERROR)
        return 1
    finally:
        if server is not None and thread is not None and thread.ident is not None:
            server.should_exit = True
            thread.join()
        close_startup_resources(listener, stop_event, lock)


if __name__ == "__main__":
    raise SystemExit(main())
