"""Native dialog handlers deliver or discard synthetic codes."""

import asyncio
import sys
import unittest
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from personalcontext.devices.native_pairing import NativePairingResult
from personalcontext.windows.pairing_window import PairingWindow


@unittest.skipUnless(sys.platform == "win32", "Windows native dialog")
class PairingWindowDeliveryTests(unittest.TestCase):
    def test_completed_result_is_discarded_on_close_before_ui_delivery(self):
        self.exercise(close_first=True)

    def test_display_marks_code_delivered_before_window_closes(self):
        self.exercise(close_first=False)

    def exercise(self, *, close_first):
        root, delivery = MagicMock(), MagicMock()
        delivery.issue = AsyncMock()
        origin, password = MagicMock(), MagicMock()
        origin.get.return_value = ""
        password.get.return_value = "synthetic-password"
        flags = [MagicMock(), MagicMock(), MagicMock()]
        for flag, value in zip(flags, (False, True, True), strict=True):
            flag.get.return_value = value
        future = Future()
        result = NativePairingResult("ok", "synthetic-code")
        future.set_result(result)
        commands = {}

        def button(*args, **kwargs):
            commands["submit"] = kwargs["command"]
            return MagicMock()

        def schedule(operation, loop):
            operation.close()
            return future

        state = SimpleNamespace(scheduler=SimpleNamespace(writer=object()), owner_login=object(), loop=object())
        with (patch("tkinter.Tk", return_value=root), patch("tkinter.Label"), patch("tkinter.Checkbutton"),
              patch("tkinter.Entry"), patch("tkinter.Button", side_effect=button),
              patch("tkinter.BooleanVar", side_effect=flags), patch("tkinter.StringVar", side_effect=[origin, password]),
              patch("personalcontext.windows.pairing_window.PairingDelivery", return_value=delivery),
              patch.object(asyncio, "run_coroutine_threadsafe", side_effect=schedule),
              patch("personalcontext.windows.pairing_window.show_pairing_code") as show):
            PairingWindow(SimpleNamespace(state=state))._dialog()
            commands["submit"]()
            password.set.assert_called_with("")
            delivery.issue.assert_called_once_with(state.owner_login, "synthetic-password", 6, None)
            close = root.protocol.call_args.args[1]
            if close_first:
                close()
                delivery.close.assert_called_once()
                show.assert_not_called()
                delivery.take.assert_not_called()
            else:
                root.after.call_args.args[1]()
                show.assert_called_once_with(root, "synthetic-code")
                delivery.take.assert_called_once_with(result)
                close()
