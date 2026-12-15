"""Local operator interface. Standard output is JSON unless noted."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__, api, handoff, knowledge, langfuse, observations, recordings, telemetry
from .application import DEFAULT, execute, observe
from .checks import grade
from .core import MAX_BYTES, Refusal, loads, read, require
from .demo import KINDS, demo, fixtures
from .ledger import Ledger
from .loop import investigate, promote, proposal


def arguments():
    parser = argparse.ArgumentParser(
        prog="repair-loop", description="Controlled tests and reversible local releases"
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--state", default=".repair-loop", help="private workspace directory")
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("demo", help="reproduce both failures, repair, verify and roll back")
    p.add_argument("--out", help="new directory for two retained journals")
    p.add_argument("--keep", action="store_true", help="leave local demo repairs active")
    p = commands.add_parser("example", help="emit an example file")
    p.add_argument("kind", choices=KINDS)
    p.add_argument("part", choices=("suite", "grant", "trace", "input", "base"))
    p = commands.add_parser("init", help="initialize an empty local workspace")
    p.add_argument("--grant", required=True)
    p.add_argument("--knowledge", help="advisory development examples")
    p.add_argument("--config")
    for verb in ("trace", "run"):
        p = commands.add_parser(verb)
        p.add_argument("input")
        p.add_argument("--config", help="use a file instead of a workspace")
    p = commands.add_parser("evaluate", help="compare an output and expected value, independently")
    p.add_argument("actual")
    p.add_argument("expected")
    for verb in ("propose", "check", "promote"):
        p = commands.add_parser(verb)
        p.add_argument("suite")
        p.add_argument("trace")
        if verb == "check":
            p.add_argument("--reply")
        if verb == "promote":
            p.add_argument("experiment")
    commands.add_parser("history")
    commands.add_parser("show").add_argument("experiment")
    commands.add_parser("rollback").add_argument("head")
    p = commands.add_parser("import", help="import OTLP JSON, protobuf or Langfuse JSON")
    p.add_argument("path", type=Path)
    p.add_argument("--binary", action="store_true")
    p.add_argument("--summary", action="store_true")
    p = commands.add_parser("export", help="export a minimal replay observation")
    p.add_argument("path", type=Path)
    p.add_argument("--format", choices=("otlp", "langfuse", "protobuf"), default="otlp")
    p = commands.add_parser(
        "langfuse", help="explicit pull, push or reconciliation with the configured project"
    )
    p.add_argument("operation", choices=("pull", "bind", "push", "reconcile"))
    p.add_argument("--span", help="select exactly one observation for binding")
    p.add_argument("reference", help="trace ID, observation file or effect ID, respectively")
    p.add_argument("--summary", action="store_true")
    p = commands.add_parser("codex", help="write a bounded proposal request to stdout")
    p.add_argument("suite")
    p.add_argument("trace")
    commands.add_parser(
        "x-factor", help="write an experiment as a research context note"
    ).add_argument("experiment")
    for action in ("serve", "report"):
        p = commands.add_parser(action)
        p.add_argument("--demo", action="store_true", help="two temporary departure board projects")
        p.add_argument("--suite", type=Path)
        p.add_argument("--trace", type=Path)
        if action == "serve":
            p.add_argument("--port", type=int, default=8731)
            p.add_argument(
                "--allow-release",
                action="store_true",
                help="enable already granted local release actions",
            )
        else:
            p.add_argument("--out", type=Path, required=True)
    commands.add_parser(
        "learn", help="derive advisory knowledge from development experiments"
    ).add_argument("experiments", nargs="+")
    p = commands.add_parser(
        "record", help="log separate observational evidence in the workspace environment"
    )
    p.add_argument("trace")
    p.add_argument("actual")
    p.add_argument("expected")
    commands.add_parser("observations")
    p = commands.add_parser(
        "bind", help="match recorded Langfuse or OTLP input/output against a local snapshot"
    )
    p.add_argument("path", type=Path)
    p.add_argument("--span")
    p.add_argument("--binary", action="store_true")
    return parser


def run(args):
    action = args.action
    if action == "demo":
        return demo(args.out, not args.keep)
    if action == "example":
        suite, grant, trace = fixtures(args.kind)
        return {
            "suite": suite,
            "grant": grant,
            "trace": trace,
            "base": DEFAULT,
            "input": suite["incident"][0]["input"],
        }[args.part]
    if action == "init":
        return Ledger.create(
            args.state,
            read(args.config) if args.config else DEFAULT,
            read(args.grant),
            read(args.knowledge) if args.knowledge else None,
        ).history()[0]
    if action == "evaluate":
        return {"pass": grade(read(args.expected), read(args.actual))}
    if action in ("trace", "run"):
        cfg = read(args.config) if args.config else Ledger(args.state).snapshot()[0]["config"]
        data = read(args.input)
        return observe(data, cfg) if action == "trace" else execute(data, cfg)["output"]
    if action == "bind":
        if args.binary:
            with args.path.open("rb") as f:
                raw = f.read(MAX_BYTES + 1)
            require(len(raw) <= MAX_BYTES, "trace too large")
            data = telemetry.unpack_protobuf(raw)
        else:
            data = read(args.path)
        return recordings.bind(Ledger(args.state), data, args.span)
    if action == "import":
        if args.binary:
            with args.path.open("rb") as f:
                raw = f.read(MAX_BYTES + 1)
            require(len(raw) <= MAX_BYTES, "trace too large")
            return telemetry.ingest(telemetry.unpack_protobuf(raw), summary=args.summary)
        return telemetry.ingest(read(args.path), summary=args.summary)
    if action == "export":
        emit = {
            "otlp": telemetry.otlp,
            "langfuse": telemetry.langfuse,
            "protobuf": telemetry.protobuf,
        }
        return emit[args.format](recordings.validate(read(args.path)))
    if action == "langfuse":
        client = langfuse.Client.configured()
        if args.operation == "pull":
            return telemetry.ingest(client.observations(args.reference), summary=args.summary)
        ledger = Ledger(args.state)
        if args.operation == "bind":
            return recordings.bind(
                ledger, client.observations(args.reference, include_io=True), args.span
            )
        if args.operation == "push":
            return langfuse.send(
                ledger,
                client,
                recordings.validate(read(args.reference), ledger.snapshot()[0]["environment"]),
            )
        return langfuse.reconcile(ledger, client, args.reference)
    if action in ("serve", "report"):
        with TemporaryDirectory() as directory:
            if args.demo:
                require(not args.suite and not args.trace, "choose a demo or supply files")
                projects = api.demos(directory)
            else:
                require(args.suite and args.trace, "supply --suite and --trace, or use --demo")
                projects = [
                    api.Project(
                        Ledger(args.state),
                        args.suite,
                        args.trace,
                        getattr(args, "allow_release", False),
                    )
                ]
                if action == "report" and projects[0].store.snapshot()[0]["kind"] != "promote":
                    projects[0].dispatch("check", {})
            if action == "report":
                return api.export(projects, args.out)
            require(0 <= args.port <= 65535, "invalid port")
            return api.serve(projects, args.port)
    store = Ledger(args.state)
    if action == "learn":
        return knowledge.derive(store, args.experiments)
    if action == "record":
        return observations.record(store, read(args.trace), read(args.actual), read(args.expected))
    if action == "observations":
        return observations.list_records(store)
    if action == "x-factor":
        return handoff.xfactor(store.report(args.experiment))
    if action == "codex":
        return handoff.codex(proposal(store, read(args.suite), read(args.trace)))
    if action == "history":
        return store.history()
    if action == "rollback":
        return store.rollback(args.head)
    if action == "show":
        return store.report(args.experiment)
    suite, trace = read(args.suite), read(args.trace)
    if action == "promote":
        return promote(store, suite, trace, args.experiment)
    if action == "propose":
        return proposal(store, suite, trace)
    require(action == "check")
    if args.reply == "-":
        return investigate(store, suite, trace, loads(sys.stdin.buffer.read(MAX_BYTES + 1)))
    return investigate(store, suite, trace, read(args.reply) if args.reply else None)


def main():
    args = arguments().parse_args()
    try:
        result = run(args)
        if isinstance(result, bytes):
            sys.stdout.buffer.write(result)
            return 0
        if args.action in ("codex", "x-factor"):
            print(result)
            return 0
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
        if (
            args.action == "langfuse"
            and isinstance(result, dict)
            and result.get("state") == "uncertain"
        ):
            return 4
        if args.action == "check" and result["verdict"] == "keep":
            return 3
        if args.action == "evaluate" and not result["pass"]:
            return 3
        return 0
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, sqlite3.Error) as exc:
        message = str(exc) if isinstance(exc, Refusal) else "local storage or input unavailable"
        print(json.dumps({"error": message}), file=sys.stderr)
        return 2
