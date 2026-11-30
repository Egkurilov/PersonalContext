"""Even an empty status fails closed on invalid owner privacy rules."""

import unittest
from functools import partial

import test_sources_http as fixture


class EmptyJobStatusPrivacyTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown

    def test_invalid_filters_do_not_report_healthy_zero(self):
        self.assertEqual(self.client.get("/api/v1/jobs/status").json()["pending"], 0)
        def operation(connection):
            connection.execute("INSERT INTO privacy_filter_rules(kind,value) VALUES ('allowed_apps','INVALID APP')")
        self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit, operation))
        response = self.client.get("/api/v1/jobs/status")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("INVALID APP", response.text)
