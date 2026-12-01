"""Shutdown must not observe its own legacy mutex after the global one closes."""

import sys
import tempfile
import threading
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == "win32", "Windows named objects required")
class ShutdownDualMutexOrderTests(unittest.TestCase):
    def test_shutdown_succeeds_while_final_handle_close_is_delayed(self):
        import win32event

        from personalcontext.windows.instance_lock import InstanceLock, acquire_instance
        from personalcontext.windows.lifecycle import request_shutdown

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            lock = acquire_instance(path)
            assert lock is not None
            event = win32event.CreateEvent(None, True, False, lock.name + "-stop")
            released, resume = threading.Event(), threading.Event()
            errors = []

            class DelayedClose:
                def Close(self):
                    lock.current.Close()
                    released.set()
                    if not resume.wait(5):
                        raise RuntimeError("Synthetic close timed out")

            delayed = InstanceLock(lock.name, lock.legacy, DelayedClose())

            def stop():
                try:
                    if win32event.WaitForSingleObject(event, 3000) != win32event.WAIT_OBJECT_0:
                        raise RuntimeError("Synthetic stop was not signalled")
                    delayed.close()
                except Exception as error:  # noqa: BLE001 - propagate worker failures to the test
                    errors.append(type(error).__name__)

            worker = threading.Thread(target=stop)
            worker.start()
            try:
                self.assertEqual(request_shutdown(path), 0)
                self.assertTrue(released.is_set())
            finally:
                resume.set()
                worker.join(6)
                event.Close()
            self.assertFalse(worker.is_alive())
            self.assertEqual(errors, [])
