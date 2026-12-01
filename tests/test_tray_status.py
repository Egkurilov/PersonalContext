"""Tray status reports only observed state, without asserting capture consent."""

import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from personalcontext.windows.tray_status import show_status, status_text


class TrayStatusTests(unittest.TestCase):
    def app(self, *, ready=True, paused=True, classifier=None, stopped=False, audit_stopped=False, storage_failure=False, writer_closed=False):
        failure = threading.Event()
        if storage_failure:
            failure.set()
        state = SimpleNamespace(ready=ready, ingest_classifier=classifier,
                                capture_latch=SimpleNamespace(is_paused=lambda: paused),
                                scheduler=SimpleNamespace(task=SimpleNamespace(done=lambda: stopped),
                                                          writer=SimpleNamespace(safety_failed=failure, closed=writer_closed)),
                                audit_housekeeping=SimpleNamespace(task=SimpleNamespace(done=lambda: audit_stopped)))
        return SimpleNamespace(state=state)

    def test_paused_and_unavailable_ingest(self):
        text = status_text(self.app())
        self.assertIn("Локальная пауза: включена", text)
        self.assertIn("Сетевой приём: недоступен", text)

    def test_unpaused_does_not_claim_capture_or_consent(self):
        text = status_text(self.app(paused=False, classifier=lambda: None))
        self.assertIn("Локальная пауза: выключена", text)
        self.assertIn("зависит от разрешений", text)
        self.assertNotIn("Сбор включён", text)

    def test_unready_or_failed_scheduler_is_unavailable(self):
        for app in (self.app(ready=False), self.app(stopped=True), self.app(audit_stopped=True),
                    self.app(storage_failure=True), self.app(writer_closed=True)):
            with self.subTest(app=app):
                self.assertIn("Состояние недоступно", status_text(app))

    def test_unexpected_error_is_generic(self):
        app = self.app()
        app.state.capture_latch.is_paused = Mock(side_effect=RuntimeError("synthetic secret"))
        text = status_text(app)
        self.assertIn("Состояние недоступно", text)
        self.assertNotIn("synthetic secret", text)

    @unittest.skipUnless(sys.platform == "win32", "Windows message box required")
    def test_native_action_displays_the_observed_snapshot(self):
        with patch("win32api.MessageBox") as message:
            show_status(self.app())
        self.assertIn("Локальная пауза: включена", message.call_args.args[1])
