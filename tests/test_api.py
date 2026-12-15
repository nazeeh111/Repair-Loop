"""Run the real local HTTP application, including input streams and response headers."""

import io
import tempfile
import unittest
from pathlib import Path
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

from repair_loop.api import Project, Server, html
from repair_loop.application import DEFAULT
from repair_loop.core import Refusal, canonical, loads
from repair_loop.demo import fixtures
from repair_loop.ledger import Ledger
from repair_loop.telemetry import otlp


class API(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.suite, self.grant, self.trace = fixtures("retrieval")
        self.db = Ledger.create(Path(tmp.name) / "private", DEFAULT, self.grant)
        self.suite_path = Path(tmp.name) / "suite.json"
        self.suite_path.write_text(canonical(self.suite))
        self.project = Project(self.db, self.suite_path, self.trace, True)
        self.token = "local-test-" * 4
        self.server = validator(Server([self.project], "127.0.0.1:8731", self.token))

    def send(self, path, payload=None, **overrides):
        env = {}
        setup_testing_defaults(env)
        body = canonical(payload).encode() if payload is not None else b""
        env.update(
            HTTP_HOST="127.0.0.1:8731",
            HTTP_AUTHORIZATION="Bearer " + self.token,
            REQUEST_METHOD="POST" if body else "GET",
            PATH_INFO=path,
            QUERY_STRING="",
            CONTENT_TYPE="application/json",
            CONTENT_LENGTH=str(len(body)),
        )
        env["wsgi.input"] = io.BytesIO(body)
        env.update(overrides)

        def start(status, headers):
            self.response_status = int(status.split()[0])
            self.mime = dict(headers)["Content-Type"]
            self.assertIn("no-store", dict(headers)["Cache-Control"])

        result = self.server(env, start)
        try:
            blob = b"".join(result)
        finally:
            result.close()
        return self.response_status, loads(blob) if "json" in self.mime else blob.decode()

    def test_owner_bounds(self):
        with self.assertRaises(Refusal):
            Server([self.project], "127.0.0.1:8731", "")
        self.assertEqual(self.send("/api/projects", HTTP_HOST="other")[0], 403)
        self.assertEqual(self.send("/api/projects", HTTP_ORIGIN="https://example.org")[0], 403)
        self.assertEqual(self.send("/api/projects", HTTP_AUTHORIZATION="")[0], 401)
        self.assertEqual(
            self.send("/api/departures-retrieval/check", {"suite": self.suite})[0], 409
        )
        self.assertEqual(
            self.send("/api/departures-retrieval/check", {}, CONTENT_LENGTH="9000000")[0], 413
        )
        response = self.send("/api/projects")
        self.assertEqual(response[0], 200)
        self.assertNotIn("North Pier", canonical(response[1]))
        self.assertEqual(self.send("/v1/traces", otlp(self.trace)), (200, {}))
        self.assertEqual(len(self.send("/api/projects")[1][0]["observations"]), 1)
        self.assertIn("Repair Loop", self.send("/")[1])
        self.assertIn("data:font/woff2;base64", self.send("/style.css")[1])
        self.assertIn("render()", self.send("/app.js")[1])
        frozen = html([self.project.summary()])
        self.assertIn("const snapshot=", frozen)
        self.assertNotIn('href="/', frozen)
        self.assertNotIn("North Pier departure missing</h1>", frozen)

    def test_api_rehearsal(self):
        base = "/api/departures-retrieval/"
        data = {"input": self.suite["later"][0]["input"]}
        self.assertEqual(self.send(base + "lookup", data), (200, {"output": None}))
        status, checked = self.send(base + "check", {})
        self.assertEqual(status, 200)
        self.assertTrue(checked["release_allowed"])
        post = {"experiment": checked["report"]["id"]}
        self.project.allow_release = False
        self.assertEqual(self.send(base + "promote", post)[0], 409)
        self.project.allow_release = True
        self.suite_path.write_text(canonical(self.suite | {"feedback": "revised"}))
        self.assertEqual(self.send(base + "promote", post)[0], 409)
        self.suite_path.write_text(canonical(self.suite))
        status, active = self.send(base + "promote", post)
        self.assertEqual(status, 200)
        self.assertEqual(
            self.send(base + "lookup", data)[1]["output"], self.suite["later"][0]["expected"]
        )
        self.assertTrue(active["rollback_allowed"])
        self.assertEqual(self.send(base + "rollback", {"head": active["head"]})[0], 200)
        self.assertIsNone(self.send(base + "lookup", data)[1]["output"])
        self.assertFalse(self.send("/api/projects")[1][0]["current"])
