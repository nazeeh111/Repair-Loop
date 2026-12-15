"""Content-minimal OTLP and Langfuse interchange; no hosts, keys or SDK required."""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime

from .checks import validate_observation
from .core import Refusal, canonical, digest, loads, require

META = "langfuse.observation.metadata."
KEY = "repair_loop_v1"
KINDS = {
    "retriever": "retrieval",
    "retrieval": "retrieval",
    "retrieve": "retrieval",
    "tool": "tool",
    "execute_tool": "tool",
    "generation": "model",
    "chat": "model",
    "embedding": "model",
}


def identifiers(trace, namespace="local"):
    validate_observation(trace)
    h = digest([namespace, trace])
    return h[:32], h[32:48]


def otlp(trace, *, namespace="local", timestamp=None):
    """OTLP/HTTP JSON for a single observation of a lookup. Time is export time."""
    trace_id, span_id = identifiers(trace, namespace)
    now = time.time_ns() if timestamp is None else timestamp
    meta = {
        "repair.loop": canonical(trace),
        META + KEY: canonical(trace),
        "langfuse.observation.type": "span",
        "langfuse.trace.name": "lookup.replay",
    }
    span = {
        "traceId": trace_id,
        "spanId": span_id,
        "name": "lookup.replay",
        "kind": 1,
        "startTimeUnixNano": str(now),
        "endTimeUnixNano": str(now),
        "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in meta.items()],
        "status": {"code": 2 if trace["miss"] else 1},
    }
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [{"key": "service.name", "value": {"stringValue": "repair-loop"}}]
                },
                "scopeSpans": [{"scope": {"name": "repair_loop"}, "spans": [span]}],
            }
        ]
    }


def protobuf(trace, *, namespace="local"):
    """Optional OTLP/protobuf for Langfuse. Uses the official generated bindings."""
    try:
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
            ExportTraceServiceRequest,
        )
    except ImportError:
        raise Refusal("install opentelemetry-proto for binary transport") from None
    envelope = otlp(trace, namespace=namespace)
    raw = envelope["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    result = ExportTraceServiceRequest()
    resource = result.resource_spans.add()
    resource.resource.attributes.add(key="service.name").value.string_value = "repair-loop"
    scope = resource.scope_spans.add()
    scope.scope.name = "repair_loop"
    span = scope.spans.add(
        trace_id=bytes.fromhex(raw["traceId"]),
        span_id=bytes.fromhex(raw["spanId"]),
        kind=1,
        name=raw["name"],
        start_time_unix_nano=int(raw["startTimeUnixNano"]),
        end_time_unix_nano=int(raw["endTimeUnixNano"]),
    )
    for item in raw["attributes"]:
        span.attributes.add(key=item["key"]).value.string_value = item["value"]["stringValue"]
    span.status.code = raw["status"]["code"]
    return result.SerializeToString()


def unpack_protobuf(body):
    try:
        from google.protobuf.message import DecodeError
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
            ExportTraceServiceRequest,
        )
    except ImportError:
        raise Refusal("install opentelemetry-proto for binary transport") from None
    try:
        msg = ExportTraceServiceRequest.FromString(body)
    except DecodeError:
        raise Refusal("invalid OTLP message") from None
    spans = []
    for res in msg.resource_spans:
        for scope in res.scope_spans:
            for span in scope.spans:
                spans.append(
                    {
                        "traceId": span.trace_id.hex(),
                        "spanId": span.span_id.hex(),
                        "attributes": [
                            {"key": a.key, "value": {"stringValue": a.value.string_value}}
                            for a in span.attributes
                        ],
                        "status": {"code": span.status.code},
                    }
                )
    return {"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}


def langfuse(trace):
    """Portable trace/observation JSON for file interchange, not a POST body."""
    tid, sid = identifiers(trace)
    iso = datetime.now(UTC).isoformat()
    return {
        "id": tid,
        "name": "lookup.replay",
        "timestamp": iso,
        "observations": [
            {
                "id": sid,
                "traceId": tid,
                "startTime": iso,
                "endTime": iso,
                "type": "SPAN",
                "name": "lookup.replay",
                "level": "ERROR" if trace["miss"] else "DEFAULT",
                "metadata": {KEY: canonical(trace)},
            }
        ],
    }


def spans(data):
    require(isinstance(data, dict))
    if "resourceSpans" in data:
        for resource in data["resourceSpans"]:
            for scope in resource["scopeSpans"]:
                for span in scope["spans"]:
                    tid, sid = span["traceId"], span["spanId"]
                    for value, size in ((tid, 32), (sid, 16)):
                        require(
                            isinstance(value, str)
                            and re.fullmatch("[a-fA-F0-9]{" + str(size) + "}", value)
                            and int(value, 16),
                            "invalid OTLP identifier",
                        )
                    attrs = {}
                    for a in span.get("attributes", []):
                        require(a["key"] not in attrs, "duplicate attribute")
                        attrs[a["key"]] = a["value"].get("stringValue")
                    payload = attrs.get("repair.loop", attrs.get(META + KEY))
                    if META + KEY in attrs:
                        require(
                            payload == attrs[META + KEY]
                            or binding_value(payload) == binding_value(attrs[META + KEY]),
                            "conflicting observations",
                        )
                    category = attrs.get(
                        "gen_ai.operation.name", attrs.get("langfuse.observation.type", "")
                    )
                    yield (
                        tid.lower(),
                        sid.lower(),
                        payload,
                        category,
                        span.get("status", {}).get("code") == 2,
                    )
    else:
        records = data.get("observations", data.get("data", [data]))
        for item in records:
            meta = item.get("metadata") or {}
            tid = item.get("traceId") or data.get("id")
            sid = item.get("id")
            require(
                isinstance(tid, str) and tid and isinstance(sid, str) and sid,
                "invalid observation identifier",
            )
            yield tid, sid, meta.get(KEY), item.get("type", ""), item.get("level") == "ERROR"


def binding_value(value):
    """The SDK serializes metadata values, including pre-serialized JSON strings."""
    for _ in range(2):
        if not isinstance(value, str):
            break
        value = loads(value)
    return validate_observation(value)


def ingest(data, *, summary=False):
    """Generic imports return counts and hashed identifiers; release needs exact binding."""
    try:
        records = list(spans(data))
        require(0 < len(records) <= 4096, "empty or oversized trace collection")
        require(len({(r[0], r[1]) for r in records}) == len(records), "duplicate observations")
        if summary:
            return [
                {
                    "trace": digest(tid),
                    "span": digest(sid),
                    "component": KINDS.get(str(kind).lower(), "span"),
                    "error": error,
                    "bound": payload is not None,
                }
                for tid, sid, payload, kind, error in records
            ]
        values = [binding_value(p) for _, _, p, _, _ in records if p is not None]
        require(len(values) == 1, "expected one bound lookup observation")
        return values[0]
    except (TypeError, AttributeError, KeyError, IndexError, OverflowError):
        raise Refusal("malformed trace collection") from None
