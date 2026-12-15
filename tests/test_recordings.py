import tempfile
import unittest
from unittest.mock import patch

from repair_loop import langfuse, recordings
from repair_loop.application import DEFAULT, execute
from repair_loop.core import Refusal, canonical, digest
from repair_loop.demo import fixtures
from repair_loop.ledger import Ledger
from repair_loop.loop import investigate, promote


class RecordedIO(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.suite, grant, self.trace = fixtures("retrieval")
        self.store = Ledger.create(directory.name, DEFAULT, grant)
        self.data = self.suite["incident"][0]["input"]
        self.raw = {
            "traceId": "private-trace-name",
            "id": "private-span-name",
            "input": self.data,
            "output": {"answer": None},
            "metadata": {"customer": "internal"},
        }

    def test_recorded_input_is_linked_without_copying_text(self):
        receipt = recordings.bind(self.store, {"data": [self.raw]})
        for marker in ("North Pier", "private-trace-name", "internal"):
            self.assertNotIn(marker, canonical(receipt))
        self.assertFalse(receipt["recording"]["version_recorded"])
        self.assertEqual(recordings.validate(receipt), self.trace)
        with patch("repair_loop.loop.isolated", side_effect=execute):
            report = investigate(self.store, self.suite, receipt)
        self.assertEqual(report["context"]["source"], receipt["recording"])
        other = recordings.bind(self.store, self.raw | {"id": "another"})
        with self.assertRaises(Refusal):
            promote(self.store, self.suite, other, report["id"])
        self.assertEqual(promote(self.store, self.suite, receipt, report["id"])["kind"], "promote")

    def test_negative_and_ambiguous_inputs(self):
        for item in (
            self.raw | {"output": "invented"},
            self.raw | {"metadata": {"repair_release": digest("other")}},
            {"data": [self.raw, self.raw]},
            {"data": [{"id": "no io"}]},
        ):
            with self.assertRaises(Refusal):
                recordings.bind(self.store, item)
        data = {"data": [self.raw, self.raw | {"id": "another"}]}
        bound = recordings.bind(self.store, data, "another")
        self.assertEqual(bound["lookup"], self.trace)
        with self.assertRaises(Refusal):
            recordings.validate(bound, "production")

    def test_io_is_opt_in_for_langfuse_reads(self):
        client = langfuse.Client("https://example.org", "offline", "offline")
        urls = []

        def reply(method, url):
            urls.append(url)
            return canonical({"data": [self.raw], "meta": {}})

        client.request = reply
        client.observations(self.raw["traceId"])
        self.assertNotIn("%2Cio", urls[0])
        found = client.observations(self.raw["traceId"], include_io=True)
        self.assertIn("%2Cio", urls[-1])
        self.assertEqual(recordings.bind(self.store, found)["lookup"], self.trace)

    def test_exported_open_inference_io(self):
        def attr(k, v):
            return {"key": k, "value": {"stringValue": v}}

        attrs = [
            attr("input.value", canonical(self.data)),
            attr("output.value", "null"),
            attr("repair.release", digest(DEFAULT)),
        ]
        data = {
            "resourceSpans": [
                {
                    "scopeSpans": [
                        {"spans": [{"traceId": "12" * 16, "spanId": "34" * 8, "attributes": attrs}]}
                    ]
                }
            ]
        }
        result = recordings.bind(self.store, data)
        self.assertTrue(result["recording"]["version_recorded"])
        self.assertEqual(result["lookup"], self.trace)
