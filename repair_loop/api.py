"""Small local WSGI application. Only the operator selects suites, state paths and grants."""

from __future__ import annotations

import base64
import hmac
import os
import sqlite3
import threading
from collections import deque
from http import HTTPStatus
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

from . import knowledge, observations, recordings, telemetry
from .application import DEFAULT, execute
from .checks import validate_suite
from .core import MAX_BYTES, Refusal, canonical, digest, fields, loads, read, require
from .demo import KINDS, fixtures
from .ledger import Ledger
from .loop import binding, investigate, promote

STATIC = Path(__file__).parent / "static"


class Project:
    """A fixed, owner-supplied application. Never accept objectives in a client request."""

    def __init__(self, store, suite, trace, allow_release=False, example=False):
        self.store, self.suite, self.trace = store, suite, trace
        self.allow_release = allow_release
        self.example = example
        self.experiment = None
        self.observations = deque(maxlen=128)

    def inputs(self):
        suite = read(self.suite) if isinstance(self.suite, Path) else self.suite
        trace = read(self.trace) if isinstance(self.trace, Path) else self.trace
        recordings.validate(trace)
        return validate_suite(suite), trace

    def summary(self):
        head, grant = self.store.snapshot()
        history = self.store.history()
        active = self.store.lineage(history)
        key = self.experiment or (active[-1]["ref"] if active[-1]["kind"] == "promote" else None)
        report = self.store.report(key) if key else None
        current = False
        check_allowed = False
        trace = None
        try:
            data, trace = self.inputs()
            context = binding(data, trace, head, grant, knowledge.key(self.store))
            check_allowed = True
            if report and report["context"] == context:
                if "held" in report:
                    with self.store.transaction() as db:
                        self.store.assert_fresh(db, report["held"])
                current = True
        except (Refusal, OSError):
            # Journal and reversion stay available even when the incident has gone away.
            pass
        return {
            "app": head["app"],
            "environment": head["environment"],
            "head": head["hash"],
            "active": head["release"],
            "kind": head["kind"],
            "budget": grant["budget"],
            "trace": trace,
            "current": current,
            "check_allowed": check_allowed,
            "release_depth": len(active) - 1,
            "release_allowed": bool(
                self.allow_release
                and current
                and grant["promote"]
                and report
                and report["verdict"] == "verified"
            ),
            "rollback_allowed": bool(self.allow_release and grant["rollback"] and len(active) > 1),
            "report": report,
            "events": history,
            "observations": list(self.observations),
            "source_observations": observations.list_records(self.store),
            "example": self.example,
        }

    def dispatch(self, action, body):
        if action == "check":
            suite, trace = self.inputs()
            fields(body, (), ("reply",))
            self.experiment = investigate(self.store, suite, trace, body.get("reply"))["id"]
        elif action == "promote":
            suite, trace = self.inputs()
            fields(body, ("experiment",))
            require(self.allow_release, "server is read-only for releases")
            promote(self.store, suite, trace, body["experiment"])
        elif action == "rollback":
            fields(body, ("head",))
            require(self.allow_release, "server is read-only for releases")
            self.store.rollback(body["head"])
        elif action == "lookup":
            fields(body, ("input",))
            return {"output": execute(body["input"], self.store.snapshot()[0]["config"])["output"]}
        else:
            raise Refusal("unknown action")
        return self.summary()


def demos(directory, *, verify=True):
    projects = []
    for kind in KINDS:
        suite, grant, trace = fixtures(kind)
        store = Ledger.create(Path(directory) / kind, DEFAULT, grant)
        app = Project(store, suite, trace, allow_release=True, example=True)
        if verify:
            app.dispatch("check", {})
        projects.append(app)
    return projects


def styles():
    text = (STATIC / "style.css").read_text()
    for font in STATIC.glob("*.woff2"):
        text = text.replace(
            "/" + font.name,
            "data:font/woff2;base64," + base64.b64encode(font.read_bytes()).decode(),
        )
    return text


def html(snapshot=None):
    doc = (STATIC / "index.html").read_text()
    if snapshot is not None:
        # Delimiters can never be supplied by data.
        payload = (
            canonical(snapshot)
            .replace("<", r"\u003c")
            .replace(">", r"\u003e")
            .replace("&", r"\u0026")
        )
        doc = doc.replace(
            '<link rel="stylesheet" href="/style.css">',
            "<style>"
            + styles()
            + "</style><!--"
            + (STATIC / "PLEX-LICENSE.txt").read_text().replace("--", "- -")
            + "-->",
        )
        doc = doc.replace(
            '<script src="/app.js" defer></script>',
            "<script>const snapshot="
            + payload
            + ";\n"
            + (STATIC / "app.js").read_text()
            + "</script>",
        )
    return doc


def export(projects, path):
    entries = [p.summary() for p in projects]
    for entry in entries:
        entry["release_allowed"] = entry["rollback_allowed"] = False
    with Path(path).open("x", encoding="utf8") as f:
        f.write(html(entries))
    return {"applications": len(entries), "content": digest(entries)}


class Server:
    """WSGI entry point. Same-origin JSON only, no remote shell, egress or file picker."""

    def __init__(self, projects, host, token):
        self.projects = {p.store.snapshot()[0]["app"]: p for p in projects}
        self.host = host
        self.token = token
        self.lock = threading.Lock()
        require(len(self.projects) == len(projects) > 0)
        require(
            all(p.example for p in projects)
            or (isinstance(token, str) and len(token) >= 32 and token.isascii()),
            "a private project requires REPAIR_LOOP_TOKEN (32+ ASCII characters)",
        )

    def __call__(self, env, start_response):
        def response(code, obj, mime="application/json"):
            blob = (canonical(obj) if mime == "application/json" else obj).encode()
            start_response(
                str(code) + " " + HTTPStatus(code).phrase,
                [
                    ("Content-Type", mime + "; charset=utf-8"),
                    ("Cache-Control", "no-store"),
                    (
                        "Content-Security-Policy",
                        "default-src 'self'; font-src data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
                    ),
                    ("X-Content-Type-Options", "nosniff"),
                    ("Referrer-Policy", "no-referrer"),
                    ("Content-Length", str(len(blob))),
                ],
            )
            return [blob]

        try:
            path, method = env["PATH_INFO"], env["REQUEST_METHOD"]
            if (
                env.get("HTTP_HOST") != self.host
                or env.get("HTTP_ORIGIN", "http://" + self.host) != "http://" + self.host
            ):
                return response(403, {"error": "use the configured loopback origin"})
            if method == "GET" and path in ("/", "/style.css", "/app.js"):
                if path == "/style.css":
                    return response(200, styles(), "text/css")
                if path == "/":
                    return response(200, html(), "text/html")
                return response(
                    200,
                    (STATIC / path[1:]).read_text(),
                    "text/css" if path == "/style.css" else "text/javascript",
                )
            auth = env.get("HTTP_AUTHORIZATION", "")
            if self.token and not hmac.compare_digest(
                auth.encode(), ("Bearer " + self.token).encode()
            ):
                return response(401, {"error": "local operator token required"})
            with self.lock:
                if path == "/api/projects" and method == "GET":
                    return response(200, [p.summary() for p in self.projects.values()])
                if method != "POST":
                    return response(405, {"error": "POST required"})
                size = env.get("CONTENT_LENGTH", "")
                if not size.isdigit() or len(size) > 9 or not 0 < int(size) <= MAX_BYTES:
                    return response(413, {"error": "invalid payload size"})
                body = env["wsgi.input"].read(int(size))
                require(len(body) == int(size), "incomplete request")
                mime = env.get("CONTENT_TYPE", "").split(";")[0].strip()
                if path == "/v1/traces":
                    require(mime in ("application/x-protobuf", "application/json"))
                    binary = mime == "application/x-protobuf"
                    payload = telemetry.unpack_protobuf(body) if binary else loads(body)
                    require(type(payload) is dict and "resourceSpans" in payload)
                    summaries = telemetry.ingest(payload, summary=True)
                    # Receive only where the destination is unambiguous.
                    require(len(self.projects) == 1, "select a single project for trace intake")
                    next(iter(self.projects.values())).observations.extend(summaries)
                    return (
                        response(200, "", "application/x-protobuf") if binary else response(200, {})
                    )
                require(mime == "application/json", "application/json required")
                parts = path.strip("/").split("/")
                if len(parts) != 3 or parts[0] != "api" or parts[1] not in self.projects:
                    return response(404, {"error": "unknown project or operation"})
                return response(200, self.projects[parts[1]].dispatch(parts[2], loads(body)))
        except Refusal as exc:
            return response(409, {"error": str(exc)})
        except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, AttributeError):
            return response(400, {"error": "operation unavailable"})


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def serve(projects, port):
    token = None if all(p.example for p in projects) else os.environ.get("REPAIR_LOOP_TOKEN", "")
    app = Server(projects, f"127.0.0.1:{port}", token)
    with make_server("127.0.0.1", port, app, handler_class=Quiet) as server:
        app.host = f"127.0.0.1:{server.server_port}"
        print("http://" + app.host, flush=True)
        server.serve_forever()
