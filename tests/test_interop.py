import importlib.util
import tempfile
import unittest

from repair_loop import langfuse, planner, telemetry
from repair_loop.application import DEFAULT
from repair_loop.core import Refusal, canonical
from repair_loop.demo import fixtures
from repair_loop.ledger import Ledger
from repair_loop.loop import prepare, proposal


class Interop(unittest.TestCase):
    def setUp(self):
        self.suite, grant, self.trace = fixtures("retrieval")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Ledger.create(tmp.name, DEFAULT, grant)

    def test_json_exchange(self):
        for emit in (telemetry.otlp, telemetry.langfuse):
            raw = emit(self.trace)
            self.assertEqual(self.trace, telemetry.ingest(raw))
            self.assertNotIn("North Pier", canonical(raw))
            self.assertEqual(telemetry.ingest(raw, summary=True)[0]["bound"], True)
        raw = {
            "observations": [
                {
                    "id": "s1",
                    "traceId": "t1",
                    "level": "ERROR",
                    "type": "TOOL",
                    "input": "personal",
                    "metadata": {"sensitive": "example"},
                }
            ]
        }
        info = telemetry.ingest(raw, summary=True)
        self.assertEqual(info[0]["component"], "tool")
        self.assertNotIn("personal", canonical(info))
        self.assertNotIn("sensitive", canonical(info))
        with self.assertRaises(Refusal):
            telemetry.ingest(raw)
        with self.assertRaises(Refusal):
            telemetry.ingest({"resourceSpans": [{}]})

    def test_sdk_metadata_encoding(self):
        item = telemetry.langfuse(self.trace)
        metadata = item["observations"][0]["metadata"]
        for candidate in (self.trace, canonical(self.trace), canonical(canonical(self.trace))):
            metadata[telemetry.KEY] = candidate
            self.assertEqual(self.trace, telemetry.ingest(item))
        metadata[telemetry.KEY] = canonical(canonical(canonical(self.trace)))
        with self.assertRaises(Refusal):
            telemetry.ingest(item)

    def test_provider_binding(self):
        envelope = proposal(self.store, self.suite, self.trace)
        _, case = prepare(self.store, self.suite, self.trace)
        response = {"binding": envelope["binding"], "order": [0, 6]}
        self.assertEqual(len(planner.returned(case, envelope, response)), 2)
        for bad in ([False], [0, 0], [-1], [999], "0"):
            with self.assertRaises(Refusal):
                planner.returned(case, envelope, response | {"order": bad})

    def test_observation_cursor_and_destination(self):
        for url in (
            "http://example.org",
            "https://user@example.org",
            "https://example.org?token=value",
        ):
            with self.assertRaises(Refusal):
                langfuse.Client(url, "offline", "offline")
        client = langfuse.Client("http://127.0.0.1:3000", "offline", "offline")
        row = telemetry.langfuse(self.trace)["observations"][0]
        calls = []

        def respond(method, path):
            calls.append((method, path))
            return canonical(
                {"data": [row], "meta": {}}
                if len(calls) > 1
                else {"data": [], "meta": {"cursor": "next"}}
            )

        client.request = respond
        self.assertEqual(telemetry.ingest(client.observations(row["traceId"])), self.trace)
        self.assertIn("cursor=next", calls[-1][1])
        self.assertIn("expandMetadata=", calls[0][1])

    @unittest.skipUnless(importlib.util.find_spec("opentelemetry"), "optional OTLP bindings")
    def test_protobuf_and_uncertain_send(self):
        try:
            from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
                ExportTraceServiceRequest,
            )
        except ImportError:
            self.skipTest("optional opentelemetry-proto")
        binary = telemetry.protobuf(self.trace)
        msg = ExportTraceServiceRequest.FromString(binary)
        span = msg.resource_spans[0].scope_spans[0].spans[0]
        self.assertEqual(span.trace_id.hex(), telemetry.identifiers(self.trace)[0])
        self.assertEqual(telemetry.ingest(telemetry.unpack_protobuf(binary)), self.trace)
        client = langfuse.Client("https://example.org", "offline", "offline")
        posts = []

        def uncertain(method, path, body=None):
            if method == "POST":
                posts.append(body)
                raise Refusal("timeout")
            return canonical({"data": [], "meta": {}})

        client.request = uncertain
        state = langfuse.send(self.store, client, self.trace)
        self.assertEqual(state["state"], "uncertain")
        self.assertEqual(langfuse.send(self.store, client, self.trace), state)
        self.assertEqual(len(posts), 1)
        parsed = telemetry.unpack_protobuf(posts[0])["resourceSpans"][0]["scopeSpans"][0]["spans"][
            0
        ]
        item = {
            "traceId": parsed["traceId"],
            "id": parsed["spanId"],
            "metadata": {telemetry.KEY: canonical(self.trace)},
        }
        client.request = lambda *_: canonical({"data": [item], "meta": {}})
        final = langfuse.reconcile(self.store, client, state["id"])
        self.assertEqual(final["state"], "confirmed")
        self.assertNotIn("offline", canonical(final))
