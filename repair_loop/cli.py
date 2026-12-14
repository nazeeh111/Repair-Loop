"""Local operator interface. Standard output is JSON unless noted."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from . import __version__
from .application import DEFAULT, execute, observe
from .checks import grade
from .core import Refusal, read, require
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
            args.state, read(args.config) if args.config else DEFAULT, read(args.grant)
        ).history()[0]
    if action == "evaluate":
        return {"pass": grade(read(args.expected), read(args.actual))}
    if action in ("trace", "run"):
        cfg = read(args.config) if args.config else Ledger(args.state).snapshot()[0]["config"]
        data = read(args.input)
        return observe(data, cfg) if action == "trace" else execute(data, cfg)["output"]
    store = Ledger(args.state)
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
    return investigate(store, suite, trace, read(args.reply) if args.reply else None)


def main():
    args = arguments().parse_args()
    try:
        result = run(args)
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
        if args.action == "check" and result["verdict"] == "keep":
            return 3
        if args.action == "evaluate" and not result["pass"]:
            return 3
        return 0
    except (Refusal, OSError, sqlite3.Error) as exc:
        message = str(exc) if isinstance(exc, Refusal) else "local storage or input unavailable"
        print(json.dumps({"error": message}), file=sys.stderr)
        return 2
