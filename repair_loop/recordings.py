"""Link an existing trace with recorded I/O to a local application snapshot.

A match establishes observed input/output parity only. Intermediate rankings and
calls remain reconstructed and can never stand for an observed production trace.
"""

from __future__ import annotations

from .application import observe, request
from .checks import validate_observation
from .core import STAGES, Refusal, digest, fields, fingerprint, loads, require


def _candidates(data):
    if "resourceSpans" in data:
        for resource in data["resourceSpans"]:
            for scope in resource["scopeSpans"]:
                for span in scope["spans"]:
                    attrs = {}
                    for entry in span.get("attributes", []):
                        require(entry["key"] not in attrs, "duplicate attribute")
                        attrs[entry["key"]] = entry["value"].get("stringValue")
                    for k, v in (
                        ("langfuse.observation.input", "langfuse.observation.output"),
                        ("input.value", "output.value"),
                    ):
                        if k in attrs and v in attrs:
                            yield (
                                "otlp",
                                span["traceId"],
                                span["spanId"],
                                attrs[k],
                                attrs[v],
                                attrs.get("repair.release"),
                            )
    else:
        for event in data.get("observations", data.get("data", [data])):
            if "input" in event and "output" in event:
                meta = event.get("metadata") or {}
                yield (
                    "langfuse",
                    event.get("traceId") or data.get("id"),
                    event["id"],
                    event["input"],
                    event["output"],
                    meta.get("repair_release"),
                )


def validate(trace, environment=None):
    if isinstance(trace, dict) and "recording" in trace:
        fields(trace, ("recording", "lookup"))
        source = trace["recording"]
        fields(source, ("format", "environment", "trace", "span", "document", "version_recorded"))
        require(
            source["format"] in ("otlp", "langfuse")
            and source["environment"] in STAGES
            and type(source["version_recorded"]) is bool,
            "invalid recording",
        )
        require(
            environment is None or environment == source["environment"],
            "recording environment mismatch",
        )
        for key in ("trace", "span", "document"):
            fingerprint(source[key])
        return validate_observation(trace["lookup"])
    return validate_observation(trace)


def bind(store, data, span=None):
    """Consume just one span. Redact external identifiers, payload and unrelated metadata."""
    require(isinstance(data, dict), "a trace object is required")
    try:
        choices = [row for row in _candidates(data) if span is None or row[2] == span]
        require(len(choices) == 1, "select one recorded input/output pair with --span")
        kind, tid, sid, raw_input, raw_answer, version = choices[0]
        require(
            all(type(value) is str and 0 < len(value) <= 256 for value in (tid, sid)),
            "recording requires trace and span IDs",
        )
        head, grant = store.snapshot()
        require(version is None or version == head["release"], "recorded release differs")
        payload = loads(raw_input) if type(raw_input) is str else raw_input
        item = request(payload)
        if type(raw_answer) is str:
            # Langfuse v2 returns JSON strings. Plain text is also an allowed answer.
            try:
                decoded = loads(raw_answer)
            except Refusal:
                decoded = raw_answer
            raw_answer = (
                decoded if isinstance(decoded, (dict, str)) or decoded is None else raw_answer
            )
        if type(raw_answer) is dict:
            fields(raw_answer, ("answer",))
            raw_answer = raw_answer["answer"]
        require(raw_answer is None or type(raw_answer) is str, "invalid recorded answer")
        local = observe(item, head["config"])
        require(local["response"] == digest(raw_answer), "recorded output does not reproduce")
        return {
            "lookup": local,
            "recording": {
                "format": kind,
                "trace": digest(tid),
                "span": digest(sid),
                "document": digest(data),
                "version_recorded": version is not None,
                "environment": grant["environment"],
            },
        }
    except (TypeError, KeyError, AttributeError, IndexError, OverflowError):
        raise Refusal("malformed recording") from None
