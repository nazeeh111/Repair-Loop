"""Explicit, single-destination Langfuse transport with an outbox and readback."""

from __future__ import annotations

import base64
import http.client
import os
import re
from urllib.parse import urlencode, urlsplit

from . import telemetry
from .core import MAX_BYTES, Refusal, digest, loads, require


class Client:
    def __init__(self, origin, project, secret):
        u = urlsplit(origin)
        require(
            u.hostname
            and not u.username
            and not u.password
            and not u.query
            and not u.fragment
            and u.path in ("", "/")
            and (
                u.scheme == "https"
                or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1"))
            ),
            "configure a trusted HTTPS origin or local loopback",
        )
        require(project and secret, "configure the Langfuse project key pair")
        self.url = u
        self.target = digest([u.scheme, u.netloc, project])
        self.auth = "Basic " + base64.b64encode((project + ":" + secret).encode()).decode("ascii")

    @classmethod
    def configured(cls):
        return cls(
            os.environ.get("LANGFUSE_BASE_URL", ""),
            os.environ.get("LANGFUSE_PUBLIC_KEY", ""),
            os.environ.get("LANGFUSE_SECRET_KEY", ""),
        )

    def request(self, method, path, body=None):
        conn = None
        try:
            kind = (
                http.client.HTTPSConnection
                if self.url.scheme == "https"
                else http.client.HTTPConnection
            )
            conn = kind(self.url.hostname, self.url.port, timeout=10)
            headers = {"Authorization": self.auth}
            if body is not None:
                headers["Content-Type"] = "application/x-protobuf"
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            require(200 <= response.status < 300, "remote operation unconfirmed")
            data = response.read(MAX_BYTES + 1)
            require(len(data) <= MAX_BYTES, "remote response too large")
            return data
        except (http.client.HTTPException, ValueError, OSError):
            raise Refusal("remote operation unconfirmed") from None
        finally:
            if conn:
                conn.close()

    def observations(self, trace_id, *, include_io=False):
        require(
            isinstance(trace_id, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", trace_id),
            "invalid trace ID",
        )
        params = {
            "traceId": trace_id,
            "fields": "core,basic,metadata,io" if include_io else "core,basic,metadata",
            "expandMetadata": telemetry.KEY,
            "limit": 100,
        }
        rows = []
        seen = set()
        for _ in range(10):
            raw = self.request("GET", "/api/public/v2/observations?" + urlencode(params))
            page = loads(raw)
            require(
                type(page) is dict
                and type(page.get("data")) is list
                and type(page.get("meta")) is dict
            )
            require(
                all(type(x) is dict and x.get("traceId") == trace_id for x in page["data"]),
                "remote trace mismatch",
            )
            rows.extend(page["data"])
            cursor = page["meta"].get("cursor")
            if not cursor:
                return {"data": rows}
            require(
                type(cursor) is str and len(cursor) <= 4096 and cursor not in seen,
                "invalid page cursor",
            )
            seen.add(cursor)
            params["cursor"] = cursor
        raise Refusal("page budget exhausted")


def reconcile(store, client, key):
    state = store.effect(key)
    intent = state["intent"]
    require(intent["target"] == client.target, "different destination")
    if state["state"] == "confirmed":
        return state
    try:
        collection = client.observations(intent["trace_id"])
        matches = [r for r in collection["data"] if r["id"] == intent["span_id"]]
        if len(matches) == 1:
            receipt = telemetry.ingest({"data": matches})
            if digest(receipt) == intent["receipt"]:
                return store.confirm(key, intent)
    except (Refusal, KeyError, TypeError, AttributeError):
        pass
    return state


def send(store, client, trace):
    tid, sid = telemetry.identifiers(trace, client.target)
    body = telemetry.protobuf(trace, namespace=client.target)
    key, first = store.reserve(
        {
            "kind": "langfuse",
            "target": client.target,
            "receipt": digest(trace),
            "trace_id": tid,
            "span_id": sid,
        }
    )
    if first:
        try:
            client.request("POST", "/api/public/otel/v1/traces", body)
        except Refusal:
            pass
    return reconcile(store, client, key)
