"""WebSocket smoke retries transient readiness timeouts without skipping the check."""

import unittest
from unittest.mock import MagicMock, patch

from scripts import smoke_frozen_websocket as smoke


class FrozenWebsocketWaitTests(unittest.TestCase):
    def test_timeout_then_websocket_rejected(self):
        response = MagicMock()
        client = MagicMock()
        client.recv.return_value = b"HTTP/1.1 403 Forbidden\r\n"
        with (patch.object(smoke.socket, "socket"), patch.object(smoke.socket, "create_connection") as connect,
              patch.object(smoke.subprocess, "Popen") as popen,
              patch.object(smoke, "urlopen", side_effect=[TimeoutError(), response]),
              patch.object(smoke.time, "sleep")):
            popen.return_value.poll.return_value = None
            connect.return_value.__enter__.return_value = client
            smoke.main()
        client.sendall.assert_called_once()
        self.assertIn(b"Upgrade: websocket", client.sendall.call_args.args[0])

    def test_persistent_timeout_still_fails_at_deadline(self):
        with (patch.object(smoke.socket, "socket"), patch.object(smoke.subprocess, "Popen") as popen,
              patch.object(smoke, "urlopen", side_effect=TimeoutError),
              patch.object(smoke.time, "monotonic", side_effect=[0, 0, 31]),
              patch.object(smoke.time, "sleep"), self.assertRaisesRegex(RuntimeError, "did not become ready")):
            popen.return_value.poll.return_value = None
            smoke.main()
