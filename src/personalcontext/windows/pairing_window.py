"""Native owner-controlled pairing; no collector is enabled here."""

import asyncio
import threading
import time
from concurrent.futures import Future
from typing import Any

from personalcontext.devices.extension_origin import valid_origin
from personalcontext.devices.native_pairing import NativePairingResult
from personalcontext.devices.native_pairing_delivery import PairingDelivery
from personalcontext.windows.pairing_code_window import show_pairing_code


class PairingWindow:
    def __init__(self, app: Any) -> None:
        self._app, self._lock = app, threading.Lock()

    def open(self) -> None:
        if self._lock.acquire(blocking=False):
            try:
                threading.Thread(target=self._run, name="device-pairing", daemon=True).start()
            except BaseException:
                self._lock.release()
                raise

    def _run(self) -> None:
        try:
            self._dialog()
        except Exception:  # noqa: BLE001 - never show secrets or runtime details
            import win32api
            import win32con

            win32api.MessageBox(0, "Не удалось открыть сопряжение.", "PersonalContext", win32con.MB_ICONERROR)
        finally:
            self._lock.release()

    def _dialog(self) -> None:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.title("PersonalContext — сопряжение устройства")
        root.attributes("-topmost", True)
        tk.Label(root, text="Код не включает сбор. Выберите только необходимые права.", wraplength=440).pack(padx=16, pady=10)
        permissions = [(tk.BooleanVar(value=False), "Приём событий", 1),
                       (tk.BooleanVar(value=True), "Состояние устройства", 2),
                       (tk.BooleanVar(value=True), "Получение настроек", 4)]
        for variable, label, _ in permissions:
            tk.Checkbutton(root, text=label, variable=variable).pack(anchor="w", padx=16)
        tk.Label(root, text="Origin расширения Chrome/Edge (для другого устройства оставьте пустым):").pack(padx=16, pady=(12, 0))
        origin = tk.StringVar()
        tk.Entry(root, textvariable=origin, width=55).pack(padx=16)
        tk.Label(root, text="Пароль владельца:").pack(padx=16, pady=(12, 0))
        password = tk.StringVar()
        tk.Entry(root, textvariable=password, show="*", width=40).pack(padx=16)
        pending: list[Future[NativePairingResult] | None] = [None]
        delivery = PairingDelivery(self._app.state.scheduler.writer, self._app.state.loop)

        def finish(future: Future[NativePairingResult], deadline: float) -> None:
            nonlocal delivery
            if not future.done() and time.monotonic() < deadline:
                root.after(100, lambda: finish(future, deadline))
                return
            if not future.done():
                delivery.close()
                future.cancel()
                delivery = PairingDelivery(self._app.state.scheduler.writer, self._app.state.loop)
                pending[0] = None
                button.configure(state="normal")
                messagebox.showerror("PersonalContext", "Результат не подтверждён. Повторите позже.", parent=root)
                return
            pending[0] = None
            button.configure(state="normal")
            try:
                result = future.result()
            except Exception:  # noqa: BLE001 - no secrets or storage details in diagnostics
                result = NativePairingResult("unavailable")
            if result.status == "ok" and result.code is not None:
                try:
                    show_pairing_code(root, result.code)
                    delivery.take(result)
                except Exception:  # noqa: BLE001 - do not expose code or UI internals
                    delivery.close()
                    delivery = PairingDelivery(self._app.state.scheduler.writer, self._app.state.loop)
                    messagebox.showerror("PersonalContext", "Не удалось показать код.", parent=root)
            else:
                messagebox.showerror("PersonalContext", "Не удалось выдать код. Проверьте пароль и повторите позже.", parent=root)

        def submit() -> None:
            mask = sum(bit for variable, _, bit in permissions if variable.get())
            extension = origin.get().strip() or None
            candidate = password.get()
            password.set("")
            if not candidate or not mask or (extension is not None and not valid_origin(extension)):
                messagebox.showerror("PersonalContext", "Проверьте пароль, выбранные права и Origin.", parent=root)
                return
            operation = delivery.issue(self._app.state.owner_login, candidate, mask, extension)
            candidate = ""
            try:
                future = asyncio.run_coroutine_threadsafe(operation, self._app.state.loop)
            except RuntimeError:
                operation.close()
                messagebox.showerror("PersonalContext", "Приложение недоступно.", parent=root)
                return
            pending[0] = future
            button.configure(state="disabled")
            root.after(100, lambda: finish(future, time.monotonic() + 30))

        def close() -> None:
            delivery.close()
            if pending[0] is not None:
                pending[0].cancel()
            password.set("")
            root.destroy()

        button = tk.Button(root, text="Выдать код", command=submit)
        button.pack(padx=16, pady=16)
        root.protocol("WM_DELETE_WINDOW", close)
        root.mainloop()
