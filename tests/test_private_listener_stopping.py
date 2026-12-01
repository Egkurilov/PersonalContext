"""Private listener startup fails closed across scheduler shutdown races."""

import unittest
from unittest.mock import patch

import test_private_listener_http as fixture

from personalcontext.network.listener.read import audit_attempt


class ListenerStoppingTests(unittest.TestCase):
    setUp = fixture.PrivateListenerHttpTests.setUp
    tearDown = fixture.PrivateListenerHttpTests.tearDown
    configured = fixture.PrivateListenerHttpTests.configured

    def test_scheduler_stopping_before_start_never_binds(self):
        owner, _ = self.configured()
        scheduler = self.client.app.state.scheduler
        with (patch.object(scheduler.stopping, "is_set", return_value=True),
              patch("personalcontext.network.listener.manager.firewall_status", return_value="restricted"),
              patch("personalcontext.network.listener.manager.private_server_config", return_value=object()),
              patch("personalcontext.network.listener.manager.bind_listener", return_value=fixture.FakeSocket()) as bind,
              patch("personalcontext.network.listener.manager.PrivateServer", fixture.FakeServer)):
            result = self.client.post(fixture.ROOT + "/start", headers=owner, json={"revision": 1})
        self.assertEqual(result.status_code, 503)
        bind.assert_not_called()

    def test_shutdown_during_audit_closes_socket_before_server_start(self):
        owner, _ = self.configured()
        app, fake_socket = self.client.app, fixture.FakeSocket()

        def finish_audit(*args):
            result = audit_attempt(*args)
            app.state.ready = False
            return result

        try:
            with (patch("personalcontext.network.listener.manager.firewall_status", return_value="restricted"),
                  patch("personalcontext.network.listener.manager.private_server_config", return_value=object()),
                  patch("personalcontext.network.listener.manager.bind_listener", return_value=fake_socket),
                  patch("personalcontext.network.listener.manager.audit_attempt", side_effect=finish_audit),
                  patch("personalcontext.network.listener.manager.PrivateServer") as server):
                result = self.client.post(fixture.ROOT + "/start", headers=owner, json={"revision": 1})
                self.assertEqual(result.status_code, 503)
                server.assert_not_called()
                self.assertTrue(fake_socket.closed)
        finally:
            app.state.ready = True
            self.client.portal.call(app.state.private_listener.stop)

    def test_shutdown_during_server_start_closes_socket(self):
        owner, _ = self.configured()
        app, fake_socket = self.client.app, fixture.FakeSocket()

        class StoppingServer(fixture.FakeServer):
            async def serve(self, sockets):
                self.started = True
                app.state.ready = False
                await super().serve(sockets)

        try:
            with (patch("personalcontext.network.listener.manager.firewall_status", return_value="restricted"),
                  patch("personalcontext.network.listener.manager.private_server_config", return_value=object()),
                  patch("personalcontext.network.listener.manager.bind_listener", return_value=fake_socket),
                  patch("personalcontext.network.listener.manager.PrivateServer", StoppingServer)):
                result = self.client.post(fixture.ROOT + "/start", headers=owner, json={"revision": 1})
                self.assertEqual(result.status_code, 503)
                self.assertTrue(fake_socket.closed)
        finally:
            app.state.ready = True
            self.client.portal.call(app.state.private_listener.stop)
