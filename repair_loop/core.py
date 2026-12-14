"""Strict boundaries shared by the single-tenant controller and its adapters."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

MAX_BYTES = 4 * 1024 * 1024
STAGES = ("replay", "staging", "production")


class Refusal(ValueError):
    """Safe, fixed error message for an operator. Never include raw inputs."""


def require(condition, reason="invalid input"):
    if not condition:
        raise Refusal(reason)


def strict_object(pairs):
    obj = dict(pairs)
    require(len(pairs) == len(obj), "duplicate JSON fields")
    return obj


def loads(data):
    require(isinstance(data, (str, bytes)) and len(data) <= MAX_BYTES, "invalid payload size")
    try:
        obj = json.loads(
            data, object_pairs_hook=strict_object, parse_constant=lambda _: invalid_number()
        )
        canonical(obj)
        return obj
    except (UnicodeError, ValueError, RecursionError, TypeError):
        raise Refusal("invalid JSON") from None


def invalid_number():
    raise Refusal("finite numbers required")


def read(path):
    with Path(path).open("rb") as stream:
        return loads(stream.read(MAX_BYTES + 1))


def canonical(obj):
    return json.dumps(
        obj, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(",", ":")
    )


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def fields(obj, keys, optional=()):
    require(
        type(obj) is dict and set(keys) <= obj.keys() <= set(keys) | set(optional),
        "unexpected or missing fields",
    )


def name(value):
    require(
        type(value) is str and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value),
        "invalid identifier",
    )
    return value


def text(value, limit=512):
    require(type(value) is str and 0 < len(value) <= limit and value.strip(), "invalid text")
    return value


def integer(value, low, high):
    require(type(value) is int and low <= value <= high, "invalid integer")
    return value


def fingerprint(value):
    require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value), "invalid fingerprint")
    return value


def revision():
    """Bind cached checks to the controller, planner, workload and grader source."""
    root = Path(__file__).parent
    return digest(
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob("*.py"))}
    )


def safe_metric(value):
    return type(value) in (int, float) and -1e12 <= value <= 1e12 and math.isfinite(value)
