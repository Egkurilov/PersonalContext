"""Exercise a lost HTTP response across an actual synthetic loopback socket."""

import multiprocessing
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import test_ingest_http_crash as existing
import test_ingest_transport_race as fixture
from support_http_socket_crash import socket_commit_server


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestSocketCrashTests(unittest.TestCase):
    def test_disconnect_after_commit_then_retry(self):
        sample = fixture.IngestTransportRaceTests(methodName="test_pause_and_resume_before_writer_cannot_revive_batch")
        sample.setUp()
        process = parent = child = None
        closed = False
        try:
            device, source, _ = sample.prepare_event()
            path, root = Path(sample.directory.name) / "context.db", sample.client.app.state.deletion_root
            sample.client.__exit__(None, None, None)
            closed = True
            parent, child = multiprocessing.get_context("spawn").Pipe()
            process = multiprocessing.get_context("spawn").Process(target=socket_commit_server,
                args=(str(path), str(root), child, device, source))
            process.start()
            child.close()
            self.assertTrue(parent.poll(30), "synthetic socket server did not start")
            marker, port, event = parent.recv()
            self.assertEqual(marker, "ready")
            headers = {"Host": "127.0.0.1:17890", "Authorization": "Bearer " + device["token"],
                       "X-Device-Id": device["device_id"]}
            with ThreadPoolExecutor(max_workers=1) as pool:
                request = pool.submit(httpx.post, f"http://127.0.0.1:{port}/api/v1/ingest/batch",
                                      json=[event], headers=headers, timeout=15, trust_env=False)
                self.assertTrue(parent.poll(30), "synthetic request did not commit")
                self.assertEqual(parent.recv(), "committed")
                self.assertFalse(request.done(), "response arrived before the process was killed")
                process.kill()
                process.join(10)
                self.assertFalse(process.is_alive())
                self.assertNotEqual(process.exitcode, 0)
                with self.assertRaises(httpx.TransportError):
                    request.result(timeout=10)
            existing.IngestHttpCrashTests().verify_restart(path, root, device, source, event)
        finally:
            if process is not None and process.is_alive():
                process.kill()
                process.join(10)
            if parent is not None:
                parent.close()
            if child is not None:
                child.close()
            if not closed:
                sample.client.__exit__(None, None, None)
            sample.directory.cleanup()
            if hasattr(sample, "journal_directory"):
                sample.journal_directory.cleanup()
