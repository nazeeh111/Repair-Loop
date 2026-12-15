"""Run a disposable WSGI session and replay each exchange against the JS event handlers."""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from repair_loop.api import Server, demos
from repair_loop.core import canonical, loads, require
from repair_loop.demo import fixtures


def exchanges(work):
    host = "127.0.0.1:8731"
    app = validator(Server(demos(work), host, None))
    log = []
    results = []

    def request(path, data=None, *, record=True, drop=False):
        raw = b"" if data is None else canonical(data).encode()
        env = {}
        setup_testing_defaults(env)
        method = "GET" if data is None else "POST"
        env.update(
            REQUEST_METHOD=method,
            HTTP_HOST=host,
            HTTP_ORIGIN="http://" + host,
            PATH_INFO=path,
            QUERY_STRING="",
            CONTENT_TYPE="application/json",
            CONTENT_LENGTH=str(len(raw)),
        )
        env["wsgi.input"] = io.BytesIO(raw)

        def start(status, headers):
            require(
                status == "200 OK" and dict(headers)["Content-Type"].startswith("application/json")
            )

        response = app(env, start)
        try:
            result = loads(b"".join(response))
        finally:
            response.close()
        if record:
            # For one call, discard the response after the successful operation.
            log.append(
                {"url": path, "method": method, "body": data, "response": None if drop else result}
            )
        return result

    initial = request("/api/projects")
    for kind, p in zip(("retrieval", "tool"), initial, strict=True):
        suite, _, _ = fixtures(kind)
        require(p["app"] == suite["app"] and p["release_allowed"])
        base = "/api/" + p["app"] + "/"
        query = {"input": suite["incident"][0]["input"]}

        def read_live(base=base, query=query):
            return request(base + "lookup", query, record=False)["output"]

        before = read_live()
        lost = kind == "tool"
        released = request(base + "promote", {"experiment": p["report"]["id"]}, drop=lost)
        if lost:
            reread = request("/api/projects")
            require(reread[1] == released and len(reread[1]["events"]) == 2)
        during = read_live()
        restored = request(base + "rollback", {"head": released["head"]})
        after = read_live()
        require([before, during, after] == [None, "07:40", None])
        require(restored["active"] == p["active"] and not restored["current"])
        require(
            [event["kind"] for event in restored["events"]] == ["initialize", "promote", "rollback"]
        )
        results.append(
            {"scenario": kind, "readback": [before, during, after], "lost_promotion_response": lost}
        )
    return log, results


def run():
    with tempfile.TemporaryDirectory(prefix="review-") as temp:
        log, results = exchanges(Path(temp))
        checked = subprocess.run(
            ["node", str(ROOT / "scripts/check_interactions.mjs")],
            input=canonical(log),
            check=False,
            capture_output=True,
            text=True,
        )
        if checked.returncode:
            raise RuntimeError(checked.stderr)
        actions = json.loads(checked.stdout)
    return {
        "scope": "Scripted actions on two prechecked demo projects. Excludes preparation and reading time.",
        "transport": "WSGI in process with JS event handlers on test elements, no browser",
        "exchanges": len(log),
        "actions": actions,
        "projects": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = run()
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(canonical(result))
