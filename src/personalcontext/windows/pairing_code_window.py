"""Display a short-lived pairing code without exposing it to the web page."""

from typing import Any


def show_pairing_code(parent: Any, code: str) -> None:
    import tkinter as tk

    window = tk.Toplevel(parent)
    window.title("PersonalContext — код сопряжения")
    window.attributes("-topmost", True)
    tk.Label(window, text="Одноразовый код действует не более пяти минут. Передайте его только своему устройству.",
             wraplength=420, justify="left").pack(padx=16, pady=(16, 8))
    field = tk.Entry(window, width=52)
    field.insert(0, code)
    field.configure(state="readonly", readonlybackground="white")
    field.pack(padx=16, pady=8)
    field.focus_set()
    field.selection_range(0, tk.END)
    tk.Label(window, text="Код не включает сбор активности.").pack(padx=16, pady=8)
    timer = window.after(300_000, window.destroy)

    def close() -> None:
        window.after_cancel(timer)
        window.destroy()

    window.protocol("WM_DELETE_WINDOW", close)
    tk.Button(window, text="Закрыть", command=close).pack(padx=16, pady=(8, 16))
