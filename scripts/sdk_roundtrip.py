"""Generate real SDK spans with outbound transport disabled in a disposable process."""

import os
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from langfuse import Langfuse
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from repair_loop import recordings, telemetry
from repair_loop.application import DEFAULT, execute
from repair_loop.core import canonical, require
from repair_loop.demo import fixtures
from repair_loop.ledger import Ledger
from repair_loop.loop import investigate, promote


def disabled(*args, **kwargs):
    raise RuntimeError("network operation disabled")


def main():

    # This verification program uses in-memory exporters and only synthetic data.
    # Refuse ambient SDK configuration and install a process-local network guard.
    require(
        not any(k.startswith(("LANGFUSE_", "OTEL_")) for k in os.environ),
        "run in a clean environment",
    )
    socket.socket.connect = disabled
    tp = TracerProvider()
    exporter = InMemorySpanExporter()
    client = Langfuse(
        public_key="offline",
        secret_key="offline",
        base_url="http://127.0.0.1:9",
        tracing_enabled=True,
        span_exporter=exporter,
        httpx_client=httpx.Client(transport=httpx.MockTransport(disabled), trust_env=False),
        tracer_provider=tp,
    )
    try:
        for kind in ("tool", "retrieval"):
            suite, grant, trace = fixtures(kind)
            for value in (trace, canonical(trace)):
                exporter.clear()
                with client.start_as_current_observation(
                    name="lookup.replay", as_type="span", metadata={telemetry.KEY: value}
                ):
                    pass
                client.flush()
                spans = exporter.get_finished_spans()
                require(len(spans) == 1, "expected a single SDK span")
                binary = encode_spans(spans).SerializeToString()
                require(
                    telemetry.ingest(telemetry.unpack_protobuf(binary)) == trace,
                    "SDK round trip failed",
                )
            exporter.clear()
            data = suite["incident"][0]["input"]
            with client.start_as_current_observation(
                name="lookup", as_type="span", input=data
            ) as event:
                event.update(output={"answer": execute(data, DEFAULT)["output"]})
            client.flush()
            binary = encode_spans(exporter.get_finished_spans()).SerializeToString()
            with tempfile.TemporaryDirectory() as temp:
                store = Ledger.create(temp, DEFAULT, grant)
                bound = recordings.bind(store, telemetry.unpack_protobuf(binary))
                require(bound["lookup"] == trace and "North Pier" not in canonical(bound))
                report = investigate(store, suite, bound)
                require(report["verdict"] == "verified")
                release = promote(store, suite, bound, report["id"])
                actual = execute(data, release["config"])["output"]
                require(actual == suite["incident"][0]["expected"])
                require(store.rollback(release["hash"])["config"] == DEFAULT)
            print(
                kind,
                "metadata and recorded I/O passed with",
                report["diagnosis"]["explanation"],
                flush=True,
            )
    finally:
        client.shutdown()


if __name__ == "__main__":
    main()
