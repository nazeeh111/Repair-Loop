"""Fresh interpreter for a fixed, reviewed adapter. Receives no answers or grants."""

from __future__ import annotations

import sys
from pathlib import Path


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from repair_loop.application import execute
    from repair_loop.core import MAX_BYTES, canonical, loads

    job = loads(sys.stdin.buffer.read(MAX_BYTES + 1))
    result = execute(job["request"], job["config"], cache=job["cache"])
    sys.stdout.write(canonical(result))


if __name__ == "__main__":
    main()
