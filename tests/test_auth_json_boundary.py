"""Reject ambiguous and non-standard JSON at the owner API boundary."""

import json
import secrets
import tempfile
import time
import unittest
from functools import partial
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.auth.bootstrap_store import issue_bootstrap
from personalcontext.auth.http_input import read_json

ORIGIN = "http://127.0.0.1:17890"


class StrictJsonTests(unittest.TestCase):
    def test_reader_rejects_nonstandard_json_and_ambiguous_content_type(self):
        app = FastAPI()

        @app.post("/")
        async def parse(request: Request):
            return JSONResponse({"accepted": await read_json(request) is not None})

        with TestClient(app) as client:
            content_type = [("Content-Type", "application/json")]
            for body in (b'{"value":NaN}', b'{"value":Infinity}', b'{"value":-Infinity}', b'{"value":1e999}',
                         '{"value":"synthetic"}'.encode("utf-16"), b'\xef\xbb\xbf{"value":1}'):
                with self.subTest(body=body):
                    self.assertFalse(client.post("/", content=body, headers=content_type).json()["accepted"])
            headers = [("Content-Type", "application/json"), ("Content-Type", "text/plain")]
            self.assertFalse(client.post("/", content=b'{"value":1}', headers=headers).json()["accepted"])
            self.assertTrue(client.post("/", content='{"value":"синтетика"}'.encode(),
                                        headers=content_type).json()["accepted"])

    def test_owner_bootstrap_rejects_utf16_without_consuming_code(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / "context.db")
            with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
                code = client.portal.call(app.state.scheduler.writer.submit, partial(issue_bootstrap, now=int(time.time())))
                password = secrets.token_urlsafe(24)
                body = json.dumps({"code": code, "password": password}).encode("utf-16")
                headers = {"Origin": ORIGIN, "Content-Type": "application/json"}
                response = client.post("/api/v1/auth/bootstrap", content=body, headers=headers)
                self.assertEqual(response.status_code, 400)
                self.assertNotIn(code, response.text)
                self.assertEqual(client.post("/api/v1/auth/bootstrap", json={"code": code, "password": password},
                                             headers={"Origin": ORIGIN}).status_code, 204)
